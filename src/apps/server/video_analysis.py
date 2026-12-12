"""Local, cancellable analysis. Geometry proposals never enter calibration or player metrics."""
import json
import logging
from concurrent.futures import CancelledError, ThreadPoolExecutor
from fractions import Fraction
from threading import Event, Lock
from time import perf_counter
from typing import Annotated, Literal

from fastapi import Header
from pydantic import Field, StrictInt

from src.apps.server import ball_track, shuttle_detection
from src.apps.server.ball_track import Input, Rev, Number
from src.apps.server.media import video_path
from src.packages.session_core.commands import host, resolve_frame, source_media
from src.packages.session_core.store import Fault, forbidden, invalid, new_id, read_frames

Kind = Literal["court", "shuttle"]
Auth = Annotated[str | None, Header(alias="Authorization")]
Unit = Annotated[Number, Field(ge=0, le=1)]


class Mark(Input):
    pixel: tuple[Number, Number]
    court: tuple[Unit, Unit]


class Correction(Input):
    frame_id: str
    points: list[Mark] = Field(min_length=4, max_length=12)


class Window(Input):
    start_ms: Rev
    end_ms: Rev
    rev: Rev = 0
    correction: Correction | None = None


class Cancel(Input):
    id: str


class Contact(Input):
    track_id: str
    frame_id: str
    target_frame_id: str
    hitter_id: str | None
    rev: Rev
    state: Literal["accepted","rejected"]


def stale():
    return Fault(409, "STALE_REV", "分析或人工记录已更新，请重新读取")


def pixel_aspect(record):
    try:
        value = float(Fraction(str(record.get("sar", "1:1")).replace(":", "/")))
        return value if value > 0 else 1.
    except (ValueError, ZeroDivisionError):
        return 1.


def contacts(db, state, frames):
    track = ball_track.read_track(db, state, frames)
    if not track:
        return []
    players = {}
    latest = db.execute("SELECT result FROM jobs WHERE room_id=? ORDER BY rowid DESC LIMIT 1",
                        (state["room_id"],)).fetchone()
    if latest:
        # Use original observations only. Corrections are kept as a separate review.
        output = json.loads(latest["result"])
        if output["job"]["media_id"] == state["media"]["public"]["id"]:
            lookup = {c["id"]: c["bbox"] for c in output["candidates"]}
            for frame in (output.get("tracking") or {}).get("frames", []):
                players[frame["frame_index"]] = [
                    dict(player_id=row["player_id"], state=row["state"], bbox=lookup.get(row["candidate_id"]))
                    for row in frame["players"] if row["state"] == "observed"]
    public = state["media"]["public"]
    candidates = shuttle_detection.contact_candidates(track["rows"], frames, state["rallies"],
        width=public["width_px"], height=public["height_px"], people=players)
    reviews = state.get("contact_reviews", {}).get(track["id"], {})
    for c in candidates:
        history = reviews.get(c["frame_id"])
        if history:
            c["review"] = history[-1]
    return candidates


def review_contact(store, db, state, member, action):
    if member["role"] == "viewer":
        raise forbidden()
    if (state.get("ball_track") or {}).get("id") != action.track_id:
        raise stale()
    frames = read_frames(store, state["media"])
    source = next((c for c in contacts(db, state, frames) if c["frame_id"] == action.frame_id), None)
    if not source:
        raise stale()
    target = resolve_frame(frames, action.target_frame_id)
    if action.hitter_id and not any(p["id"] == action.hitter_id for p in state["match"]["players"]):
        raise invalid("击球人不在本场名单")
    begin, end = sorted((source["t_ms"], target["t_ms"]))
    if any(r["id"] != source["rally_id"] and r["end_ms"] >= begin and r["start_ms"] <= end
           for r in state["rallies"]) or (source["rally_id"] and not any(
               r["id"] == source["rally_id"] and r["start_ms"] <= begin and end <= r["end_ms"]
               for r in state["rallies"])):
        raise invalid("修订不能跨越回合或重叠区间")
    history = state.setdefault("contact_reviews", {}).setdefault(action.track_id, {}).setdefault(action.frame_id, [])
    if len(history) != action.rev:
        raise stale()
    history.append(dict(**target, actor_id=member["actor_id"], hitter_id=action.hitter_id,
                        rev=len(history)+1, state=action.state))
    state["contact_revision"] = state.get("contact_revision", 0)+1
    store.save(db, state)
    return history[-1]


class LocalAnalysis:
    def __init__(self, store, features):
        self.store = store
        self.enabled = {"court": features["vision"], "shuttle": features["vision"] and features["ball_track"]}
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="local-analysis")
        self.lock = Lock()
        self.active = {}

    def close(self):
        with self.lock:
            for _, stop in self.active.values():
                stop.set()
        self.pool.shutdown(wait=True)

    def ready(self, kind):
        return self.enabled[kind] and (kind == "court" or shuttle_detection.available())

    def status(self, db, state, kind):
        if not self.enabled[kind] or state["media"].get("example_id"):
            return dict(enabled=False, ready=False, job=None, **(
                dict(ranges=[],rev=0) if kind=="court" else dict(candidates=[],track_id=None)))
        with self.lock:
            live = self.active.get((state["room_id"],kind))
            job = dict(live[0]) if live else state.get("last_analysis",{}).get(kind)
        # A reader may hold an older SQLite snapshot while the worker commits.
        # Never report completion until that snapshot also contains the new results.
        saved = state.get("last_analysis",{}).get(kind)
        if live and job["status"] not in ("QUEUED","RUNNING") and job != saved:
            job.update(status="RUNNING",error=None)
        info = dict(enabled=True, ready=self.ready(kind), job=job)
        if kind == "court":
            return dict(**info, **state.get("line_analysis",dict(rev=0,ranges=[])))
        pointer = state.get("ball_track")
        return dict(**info,track_id=pointer["id"] if pointer else None,
                    candidates=contacts(db,state,read_frames(self.store,state["media"])) if pointer else [])

    def submit(self, state, member, kind, window):
        if not self.ready(kind):
            raise Fault(503,"PROVIDER_UNAVAILABLE","分析已关闭或缺少本地模型和运行环境")
        record = state["media"]
        start, end = window.start_ms, window.end_ms
        if not start < end <= record["public"]["duration_ms"] or end-start > 60000:
            raise invalid("请在录像内选择最多 60 秒的分析区间")
        if kind == "court" and window.rev != state.get("line_analysis",{}).get("rev",0):
            raise stale()
        frames = read_frames(self.store,record)
        if window.correction:
            f = resolve_frame(frames,window.correction.frame_id)
            if kind != "court" or not start <= f["t_ms"] <= end:
                raise invalid("校正帧须在场线分析范围内")
            for p in window.correction.points:
                ball_track.check_pixel(p.pixel,record["public"])
        count = sum(start <= f["t_ms"] <= end for f in frames)
        if not count:
            raise invalid("分析范围内没有展示帧")
        key = state["room_id"],kind
        job = dict(id=new_id(),status="QUEUED",done=0,total=count,elapsed_ms=0,error=None,start_ms=start,end_ms=end)
        flag = Event()
        with self.lock:
            if key in self.active or len(self.active)>=3:
                raise Fault(409,"STALE_REV","已有任务运行或队列已满")
            self.active[key] = job, flag
        self.pool.submit(self.run,key,job,flag,record,window,frames,member["actor_id"],state.get("ball_track_revision",0))
        return dict(job)

    def cancel(self, key, ident):
        with self.lock:
            live = self.active.get(key)
            if not live or live[0]["id"] != ident or live[0]["status"] not in ("RUNNING","QUEUED"):
                raise stale()
            live[1].set()
            return dict(live[0])

    def run(self,key,job,flag,record,window,frames,actor,base_rev):
        room,kind=key
        started=perf_counter()
        def progress(done,total):
            if flag.is_set():
                raise CancelledError
            with self.lock:
                job.update(status="RUNNING",done=done,total=total,elapsed_ms=round(1000*(perf_counter()-started)))
        def complete(status,error=None):
            job.update(status=status,error=error,elapsed_ms=round(1000*(perf_counter()-started)))
        try:
            progress(0,job["total"])
            path=video_path(self.store,record,"original")
            if kind=="court":
                ranges = self.outlines(path,frames,window,record,progress,flag,job["total"])
            else:
                raw=shuttle_detection.detect(path,record,frames,start_ms=window.start_ms,end_ms=window.end_ms,
                                             progress=progress,cancelled=flag.is_set)
                bundle=ball_track.Bundle.model_validate(raw)
            with self.store.connection(write=True,room_changed=room) as db:
                current=self.store.state(db,room_id=room)
                if current["media"]["public"]["id"] != record["public"]["id"]:
                    raise stale()
                with self.lock:
                    if flag.is_set():
                        raise CancelledError
                    if kind=="court":
                        prior=current.get("line_analysis",{})
                        if prior.get("rev",0)!=window.rev:
                            raise stale()
                        current["line_analysis"]=dict(rev=window.rev+1,ranges=ranges)
                        if window.correction:
                            current.setdefault("line_edits",[]).append(dict(actor_id=actor,rev=window.rev+1,
                                                                           **window.correction.model_dump()))
                    else:
                        if current.get("ball_track_revision",0)!=base_rev:
                            raise stale()
                        previous=current.get("ball_track")
                        if previous and previous.get("local"):
                            # Combine closed windows only when both source and pipeline are identical.
                            saved=db.execute("SELECT payload FROM ball_imports WHERE id=? AND room_id=?",
                                             (previous["id"],room)).fetchone()
                            old=ball_track.Bundle.model_validate_json(saved["payload"])
                            if old.source==bundle.source and old.model==bundle.model:
                                rows={r.frame_id:r for r in old.results}
                                rows.update({r.frame_id:r for r in bundle.results})
                                bundle.results=[rows[index] for index in sorted(rows)]
                        ball_track.import_bundle(self.store,db,current,actor,ball_track.ImportRequest(bundle=bundle,base_rev=base_rev),frames,local=True)
                        current["ball_track"]["local"]=True
                        if previous and previous["id"]!=current["ball_track"]["id"]:
                            history=current.get("contact_reviews",{}).get(previous["id"])
                            if history and previous.get("local") and old.source==bundle.source and old.model==bundle.model:
                                current["contact_reviews"][current["ball_track"]["id"]]=history
                    job["done"]=job["total"]
                    complete("SUCCEEDED")
                    current.setdefault("last_analysis",{})[kind]=dict(job)
                    self.store.save(db,current)
        except CancelledError:
            complete("CANCELED")
        except Fault as exc:
            complete("FAILED",exc.data["message"])
        except Exception:
            logging.exception("Local analysis failed")
            complete("FAILED","分析失败，请核对原片方向、展示帧与本机模型")
        finally:
            try:
                if job["status"]!="SUCCEEDED":
                    with self.store.connection(write=True,room_changed=room) as db:
                        state=self.store.state(db,room_id=room)
                        state.setdefault("last_analysis",{})[kind]=dict(job)
                        self.store.save(db,state)
            finally:
                with self.lock:
                    self.active.pop(key,None)

    @staticmethod
    def outlines(path,frames,window,record,progress,flag,total):
        from src.plugins.vision.court_lines import iter_courts
        prefix=[f for f in frames if f["t_ms"]<=window.end_ms]
        edits={}
        if window.correction:
            index=resolve_frame(frames,window.correction.frame_id)["frame_index"]
            edits[index]=[p.model_dump() for p in window.correction.points]
        ranges=[]
        done=0
        for row in iter_courts(path,prefix,rotation=record.get("rotation",0),sar=pixel_aspect(record),corrections=edits):
            if flag.is_set():
                raise CancelledError
            if row["t_ms"] < window.start_ms:
                continue
            if not ranges or row["changed"]:
                ranges.append(row)
            ranges[-1]["end_index"]=row["frame_index"]
            done+=1
            progress(done,total)
        if done!=total:
            raise invalid("解码未覆盖所选范围")
        return ranges


def register_analysis(api, service, lookup):
    route="/api/v1/rooms/{room_id}/analysis/{kind}"

    def access(db, room_id, authorization, kind, write=False):
        state,member=lookup(db,authorization,room_id=room_id)
        source_media(state,member)
        if write and (not service.enabled[kind] or state["media"].get("example_id")):
            raise Fault(503,"PROVIDER_UNAVAILABLE","此房间未启用普通原片分析")
        return state,member

    @api.get(route)
    def status(room_id:str,kind:Kind,authorization:Auth=None):
        with service.store.connection() as db:
            state,_=access(db,room_id,authorization,kind)
            return service.status(db,state,kind)

    @api.post(route,status_code=202)
    def start(room_id:str,kind:Kind,body:Window,authorization:Auth=None):
        with service.store.connection() as db:
            state,member=access(db,room_id,authorization,kind,True)
            host(member)
        return service.submit(state,member,kind,body)

    @api.post(route+"/cancel")
    def cancel(room_id:str,kind:Kind,body:Cancel,authorization:Auth=None):
        with service.store.connection() as db:
            _,member=access(db,room_id,authorization,kind,True)
            host(member)
        return service.cancel((room_id,kind),body.id)

    @api.post("/api/v1/rooms/{room_id}/analysis/shuttle/review")
    def review(room_id:str,body:Contact,authorization:Auth=None):
        with service.store.connection(write=True,room_changed=room_id) as db:
            state,member=access(db,room_id,authorization,"shuttle",True)
            return review_contact(service.store,db,state,member,body)
