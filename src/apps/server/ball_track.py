"""Import offline WFBARNet image observations and keep frame-level reviews separate."""
import hashlib
import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from src.apps.server.media import MAX_FRAMES, rotation_degrees, run, video_path
from src.packages.session_core.store import Fault, encode, invalid, new_id

SHA = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Number = Annotated[float, Field(strict=True, allow_inf_nan=False)]
Score = Annotated[Number, Field(ge=0, le=1)]
Pixel = tuple[Number, Number]
Rev = Annotated[StrictInt, Field(ge=0)]
Positive = Annotated[StrictInt, Field(gt=0)]
R10_SHA = "cf32c8add78186078481653b0e50451589f7522fc2b658e058ed8abb942f42b1"
R10_BUNDLE = Path(__file__).resolve().parents[3] / "local-data/wfbar-ball/r10-ball.json"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Manifest(Input):
    sha256: SHA
    width_px: Positive
    height_px: Positive
    rotation: StrictInt
    time_base_num: Positive
    time_base_den: Positive
    pts: list[StrictInt] = Field(min_length=1, max_length=MAX_FRAMES)


class BallModel(Input):
    name: Literal["WFBARNet"]
    revision: str = Field(min_length=1, max_length=100)
    weight_name: str = Field(min_length=1, max_length=128)
    weight_sha256: SHA
    pipeline: str = Field(min_length=1, max_length=512)


class Candidate(Input):
    ball_xy: Pixel
    visible: Annotated[StrictInt, Field(ge=0, le=1)]
    score: Score
    heatmap_shape: list[Positive] | None = Field(None, max_length=4)


class Result(Input):
    frame_id: Rev  # upstream zero-based presentation ordinal
    track: Candidate


class Bundle(Input):
    format: Literal["courtvision.wfbar-ball.v1"]
    source: Manifest
    model: BallModel
    results: list[Result] = Field(max_length=MAX_FRAMES)


class ImportRequest(Input):
    bundle: Bundle
    base_rev: Rev


class Correction(Input):
    track_id: str = Field(min_length=1, max_length=100)
    base_rev: Rev
    mode: Literal["point", "invisible", "restore"]
    pixel: Pixel | None = None


def has_example(record):
    if record.get("clean_analysis"):
        return False
    provenance = record["provenance"]
    return (provenance.get("sha256") == R10_SHA
            or any(s.get("sha256") == R10_SHA and s.get("original_pts") and s.get("time_base")
                   and s.get("start_index") is not None and s.get("count")
                   for s in provenance.get("segments", []))) and R10_BUNDLE.is_file()


def stale():
    return Fault(409, "STALE_REV", "球路或该帧修订已更新，请重新读取")


def check_pixel(pixel, media):
    if not (0 <= pixel[0] < media["width_px"] and 0 <= pixel[1] < media["height_px"]):
        raise invalid("球点在原片像素范围以外")


def locate(store, record, frames, source, *, local=False):
    media, provenance = record["public"], record["provenance"]
    if (source.rotation != 0 and not local) or (source.width_px, source.height_px) != (media["width_px"], media["height_px"]):
        raise invalid("球路方向或尺寸与录像不符，外部包仅支持未旋转原片")
    if source.sha256 == provenance.get("sha256"):
        rotation = record.get("rotation")
        if rotation is None and not record.get("example_id"):
            stream = run("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_streams",
                         "-of", "json", video_path(store, record, "original"))
            rotation = rotation_degrees(json.loads(stream)["streams"][0])
        if (rotation or 0) != source.rotation or (rotation and not local):
            raise invalid("旋转视频需要先统一原片坐标方向")
        start, pts = 0, [f["pts"] for f in frames]
        base = [frames[0]["time_base_num"], frames[0]["time_base_den"]]
    else:
        matches = [s for s in provenance.get("segments", []) if s.get("sha256") == source.sha256]
        if len(matches) != 1:
            raise invalid("球路素材哈希与当前录像或其唯一原片片段不匹配")
        segment = matches[0]
        start, pts, base = segment.get("start_index"), segment.get("original_pts"), segment.get("time_base")
        if (type(start) is not int or not isinstance(pts, list) or len(pts) != segment.get("count")
                or start < 0 or start + len(pts) > len(frames)):
            raise invalid("房间原片分段索引不完整")
    if [source.time_base_num, source.time_base_den] != base or source.pts != pts:
        raise invalid("原片的完整展示帧 PTS 或时间基不匹配")
    return start


def changed(store, db, state):
    state["ball_track_revision"] = state.get("ball_track_revision", 0) + 1
    store.save(db, state)


def import_bundle(store, db, state, actor, body, frames, *, local=False):
    record = state["media"]
    bundle = body.bundle
    start = locate(store, record, frames, bundle.source, local=local)
    seen = set()
    for result in bundle.results:
        i, observation = result.frame_id, result.track
        if i in seen or i >= len(bundle.source.pts):
            raise invalid("候选包含重复或越界的原片帧序")
        seen.add(i)
        if observation.visible:
            check_pixel(observation.ball_xy, record["public"])
    raw = encode(bundle.model_dump(exclude_none=True))
    digest = hashlib.sha256(raw.encode()).hexdigest()
    pointer = state.get("ball_track")
    if pointer and pointer["digest"] == digest:
        return
    if body.base_rev != state.get("ball_track_revision", 0):
        raise stale()
    track_id = new_id()
    db.execute("INSERT INTO ball_imports(id,room_id,actor_id,payload) VALUES (?,?,?,?)",
               (track_id, state["room_id"], actor, raw))
    state["ball_track"] = dict(id=track_id, digest=digest, start=start, count=len(bundle.source.pts))
    changed(store, db, state)


def review_frame(store, db, state, actor, index, body):
    pointer = state.get("ball_track")
    if not pointer or body.track_id != pointer["id"]:
        raise stale()
    if not pointer["start"] <= index < pointer["start"] + pointer["count"]:
        raise invalid("此帧不在已导入的原片范围内")
    if (body.mode == "point") != (body.pixel is not None):
        raise invalid("修订球点需要像素坐标，标记不可见和还原须留空")
    if body.pixel is not None:
        check_pixel(body.pixel, state["media"]["public"])
    row = db.execute("SELECT MAX(rev) FROM ball_reviews WHERE room_id=? AND frame_index=?",
                     (state["room_id"], index)).fetchone()
    rev = row[0] or 0
    if body.base_rev != rev:
        raise stale()
    db.execute("INSERT INTO ball_reviews VALUES (?,?,?,?,?,?,?)",
               (state["room_id"], index, rev+1, pointer["id"], actor, body.mode,
                encode(body.pixel) if body.pixel is not None else None))
    changed(store, db, state)


def load_bundle(db, state):
    pointer = state["ball_track"]
    saved = db.execute("SELECT payload FROM ball_imports WHERE id=? AND room_id=?",
                       (pointer["id"], state["room_id"])).fetchone()
    if not saved or hashlib.sha256(saved["payload"].encode()).hexdigest() != pointer["digest"]:
        raise invalid("原有球点校验失败，已停止续算")
    bundle = json.loads(saved["payload"])
    if pointer.get("local"):
        seen = {r["frame_id"] for r in bundle["results"]}
        for segment in db.execute("SELECT digest,payload FROM ball_segments WHERE track_id=? ORDER BY first_index",
                                  (pointer["id"],)):
            if hashlib.sha256(segment["payload"].encode()).hexdigest() != segment["digest"]:
                raise invalid("续算段校验失败")
            for r in json.loads(segment["payload"]):
                if r["frame_id"] in seen:
                    raise invalid("续算段和原始记录重叠")
                seen.add(r["frame_id"])
                bundle["results"].append(r)
        bundle["results"].sort(key=lambda r:r["frame_id"])
    return bundle


def append_segment(store,db,state,actor,bundle,frames,track_id):
    """Add immutable raw detections without replacing the room's track or reviews."""
    previous = state.get("ball_track")
    if (previous or {}).get("id") != track_id:
        raise stale()
    if not previous:
        body=ImportRequest(bundle=bundle,base_rev=state.get("ball_track_revision",0))
        import_bundle(store,db,state,actor,body,frames,local=True)
        state["ball_track"]["local"]=True
        store.save(db,state)
        return state["ball_track"]["id"]
    if not previous.get("local"):
        raise invalid("外部球路包不能与本机续算结果混用")
    locate(store,state["media"],frames,bundle.source,local=True)
    prior=load_bundle(db,state)
    if prior["model"]!=bundle.model.model_dump() or prior["source"]!=bundle.source.model_dump():
        raise invalid("原片、模型或处理方式已改变，保留原有数据并停止续算")
    known={r["frame_id"] for r in prior["results"]}
    for r in bundle.results:
        if r.frame_id in known or r.frame_id>=len(frames):
            raise invalid("已有原始球点或帧序越界，未写入")
        known.add(r.frame_id)
        if r.track.visible:
            check_pixel(r.track.ball_xy,state["media"]["public"])
    raw=encode([r.model_dump(exclude_none=True) for r in bundle.results])
    db.execute("INSERT INTO ball_segments(track_id,first_index,actor_id,digest,payload) VALUES(?,?,?,?,?)",
               (track_id,bundle.results[0].frame_id,actor,hashlib.sha256(raw.encode()).hexdigest(),raw))
    changed(store,db,state)
    return track_id


def read_track(db, state, frames):
    pointer = state.get("ball_track")
    if not pointer:
        return None
    bundle = load_bundle(db,state)
    raw = {r["frame_id"]: r["track"] for r in bundle["results"]}
    start, end = pointer["start"], pointer["start"] + pointer["count"]
    reviews = {r["frame_index"]: r for r in db.execute("""
        SELECT * FROM ball_reviews WHERE room_id=? AND frame_index>=? AND frame_index<? ORDER BY rev
        """, (state["room_id"], start, end))}
    rows = []
    for i, frame in enumerate(frames[start:end]):
        index = frame["frame_index"]
        candidate = raw.get(i)
        raw_pixel = candidate["ball_xy"] if candidate and candidate["visible"] else None
        raw_status = "observed" if raw_pixel is not None else "invisible" if candidate else "missing"
        status = raw_status
        pixel, source = raw_pixel, "model"
        edit = reviews.get(index)
        if edit and edit["mode"] != "restore":
            pixel = json.loads(edit["pixel"]) if edit["pixel"] else None
            status, source = ("observed" if pixel is not None else "invisible"), "manual"
        rows.append(dict(frame_id=frame["frame_id"], frame_index=index, pts=frame["pts"], source_index=i,
                         source_pts=bundle["source"]["pts"][i], raw_pixel=raw_pixel, pixel=pixel,
                         raw_state=raw_status, state=status, source=source, score=candidate["score"] if candidate else None,
                         correction_rev=edit["rev"] if edit else 0,
                         correction_actor_id=edit["actor_id"] if edit else None,
                         correction_track_id=edit["track_id"] if edit else None))
    digest = pointer["digest"]
    if pointer.get("local"):
        from src.plugins.vision.shuttle_quality import flag_kind, quality_flags, short_observations
        media=state["media"]["public"]
        flags=quality_flags(rows,frames,width=media["width_px"],height=media["height_px"])
        for row in rows:
            reason=flags.get(row["frame_index"])
            if reason and row["source"]=="model":
                row.update(pixel=None,state="filtered",filter_reason=reason,filter_kind=flag_kind(reason))
        for index in short_observations(rows,frames,width=media["width_px"],height=media["height_px"]):
            rows[index-start]["short_run"]=True
        digest = hashlib.sha256(encode(bundle).encode()).hexdigest()
    return dict(id=pointer["id"], rev=state["ball_track_revision"], model=bundle["model"],local=bool(pointer.get("local")),
                source_sha256=bundle["source"]["sha256"], source_time_base_num=bundle["source"]["time_base_num"],
                source_time_base_den=bundle["source"]["time_base_den"], bundle_sha256=digest, rows=rows)
