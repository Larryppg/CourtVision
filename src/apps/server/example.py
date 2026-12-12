"""Open the pinned research example as an independent, editable local match."""
import hashlib
import json
from functools import cache
from pathlib import Path

from src.apps.server.media import RALLY19_VIDEO
from src.packages.contracts import check
from src.packages.geometry.court import COURT
from src.packages.session_core.store import Fault, encode, new_id

VIDEO_SHA = "5e43846bb1b7af567bf16b2adae2283926810cb9f7ce92821b3f05b6553121c6"
TRACK_SHA = "20d44f70f95d646f71da84db3f21a420bdc5a3f4dbc800234b2bedeadf266aa9"
TRACK_FILE = RALLY19_VIDEO.with_name("BD12-r19-alt-nanodet-tracking-final.json")
CALIBRATION_FILE = Path(__file__).with_name("rally19-calibration.json")
FOOT_REVIEW_FILE = Path(__file__).with_name("rally19-foot-review.json")

ROSTER = (
    ("near-left", "近端白衣", "A"), ("near-right", "近端蓝衣", "A"),
    ("far-left", "远端绿衣", "B"), ("far-right", "远端灰白衣", "B"),
)


@cache
def _reviewed_feet():
    review = json.loads(FOOT_REVIEW_FILE.read_text(encoding="utf-8"))
    if review["video_sha256"] != VIDEO_SHA or review["prediction_sha256"] != TRACK_SHA:
        raise ValueError("样例脚点复核与原片或预测版本不匹配")
    return {(int(index), cid): group["reason"] for group in review["groups"]
            for index, cid in group["candidates_by_frame"].items()}


def apply_rally19_foot_review(tracking, media):
    """Withhold visually verified mixed-player boxes before applying the room's edits."""
    if (not media or media.get("example_id") != "rally-19"
            or media.get("provenance", {}).get("sha256") != VIDEO_SHA):
        return tracking
    rejected = _reviewed_feet()
    frames = []
    for frame in tracking["frames"]:
        rows = []
        for row in frame["players"]:
            candidate = row["candidate_id"]
            reason = rejected.get((frame["frame_index"], candidate))
            if reason and row["state"] == "observed":
                row = dict(row, candidate_id=None, track_id=None, foot_px=None, state="ambiguous",
                           sample_review=dict(source="visual_review", candidate_id=candidate, reason=reason))
            rows.append(row)
        frames.append(dict(frame, players=rows))
    return dict(tracking, frames=frames)


def load_example():
    try:
        with RALLY19_VIDEO.open("rb") as video:
            video_hash = hashlib.file_digest(video, "sha256").hexdigest()
        prediction = TRACK_FILE.read_bytes()
        calibration = json.loads(CALIBRATION_FILE.read_text(encoding="utf-8"))
    except OSError as exc:
        raise Fault(503, "PROVIDER_UNAVAILABLE", "本机示例缺少录像、跟踪结果或标定文件") from exc
    if video_hash != VIDEO_SHA or hashlib.sha256(prediction).hexdigest() != TRACK_SHA:
        raise Fault(503, "PROVIDER_UNAVAILABLE", "示例素材校验失败，请恢复 Rally 19 原始录像和分析结果")
    return json.loads(prediction), calibration


RECOVERED_FILE = TRACK_FILE.with_name("BD12-r19-alt-recovered-v2.json")
RECOVERED_SHA = "07189d14ea8aa1ae536cf52cc74a4b2506f14051cff05fbc067b42f50981099c"


@cache
def recovered_prediction():
    try:
        raw = RECOVERED_FILE.read_bytes()
    except OSError as exc:
        raise Fault(503, "PROVIDER_UNAVAILABLE", "本机缺少示例的遮挡恢复结果") from exc
    try:
        result = json.loads(raw)
        payload = json.dumps({k: result[k] for k in ("tracking", "candidates")}, separators=(",", ":"))
    except (ValueError, KeyError, TypeError) as exc:
        raise Fault(503, "PROVIDER_UNAVAILABLE", "本机示例的遮挡恢复文件不完整") from exc
    if hashlib.sha256(payload.encode()).hexdigest() != RECOVERED_SHA:
        raise Fault(503, "PROVIDER_UNAVAILABLE", "示例的遮挡恢复结果校验失败")
    return result


def recovered_seed(output, state):
    """Map the pinned reanalysis onto seed rooms, preserving their media and candidate IDs."""
    media = state.get("media") or {}
    tracking = output.get("tracking") or {}
    if (media.get("example_id") != "rally-19" or not state.get("match")
            or media.get("provenance", {}).get("sha256") != VIDEO_SHA
            or tracking.get("version") != "rear-doubles-iou-shirt-v1"):
        return output
    # New jobs on the same video have independently generated observation IDs.
    if not output["candidates"] or output["candidates"][0]["id"] != "9ee5e991-183e-4919-a08d-bc70e0fb415f":
        return output
    analysis = recovered_prediction()
    media_id = media["public"]["id"]
    mapped = {slot: player["id"] for (slot, _, _), player in zip(ROSTER, state["match"]["players"], strict=True)}
    recovered = analysis["tracking"]
    ids = {f["frame_id"]: f"{media_id}:{f['frame_index']}" for f in recovered["frames"]}
    frames = [dict(f, frame_id=ids[f["frame_id"]], players=[
        dict(r, player_id=mapped[r["player_id"]]) for r in f["players"]
    ]) for f in recovered["frames"]]
    candidates = [dict(c, media_id=media_id, frame_id=ids[c["frame_id"]]) for c in analysis["candidates"]]
    return dict(output, tracking=dict(recovered, frames=frames, initial_frame_id=ids[recovered["initial_frame_id"]]),
                candidates=candidates, diagnostics=dict(output["diagnostics"], candidate_count=len(candidates),
                elapsed_ms=round(analysis["elapsed_seconds"] * 1000)))


def open_rally19(store):
    analysis, calibration = load_example()
    recovered_prediction()  # Validate the prepared result before creating an editable room.
    players = [dict(id=new_id(), name=name, team=team) for _, name, team in ROSTER]
    player_ids = {slot: p["id"] for (slot, _, _), p in zip(ROSTER, players, strict=True)}
    state = store.new_room("BD12 Rally 19 · 示例复盘", players, COURT)
    media_id = new_id()
    media = check("Media", dict(id=media_id, match_id=state["match"]["id"], camera_id="reference",
                                duration_ms=12699, width_px=3840, height_px=2160,
                                pts_file=f"media:{media_id}:pts", state="READY", license_state="authorized"))
    tracking = analysis["tracking"]
    frames = []
    frame_ids = {}
    for frame in tracking["frames"]:
        old_id = frame["frame_id"]
        frame["frame_id"] = frame_ids[old_id] = f"{media_id}:{frame['frame_index']}"
        for row in frame["players"]:
            row["player_id"] = player_ids[row["player_id"]]
        frames.append({**{k: v for k, v in frame.items() if k != "players"}, "media_id": media_id})
    tracking["initial_frame_id"] = frame_ids[tracking["initial_frame_id"]]
    candidates = analysis["candidates"]
    for item in candidates:
        item.update(media_id=media_id, frame_id=frame_ids[item["frame_id"]])
    provenance = dict(example_id="rally-19", sha256=VIDEO_SHA,
                      source="https://github.com/Ning-D/Drone_BD_ControlArea · BD12 Rally 19 后场",
                      rights="作者公开研究视频，本地非商业评估", synthetic=False)
    state["media"] = dict(public=media, example_id="rally-19", mime="video/mp4", offset=0,
                          frames=frames, frames_count=len(frames), provenance=provenance)
    state["calibrations"] = [check("Calibration", dict(**calibration, id=new_id(), media_id=media_id))]
    job = check("Job", dict(id=new_id(), media_id=media_id, calibration_id=None,
                            model_version=candidates[0]["model_version"], status="SUCCEEDED",
                            progress=1, error=None))
    diagnostics = dict(elapsed_ms=round(analysis["elapsed_seconds"] * 1000), interval_ms=0,
                       processed_frames=len(frames), candidate_count=len(candidates), source="model")
    result = encode(dict(job=job, candidates=candidates, diagnostics=diagnostics, tracking=tracking))
    with store.connection(write=True) as db:
        credentials = store.insert_room(db, state)
        db.execute("INSERT INTO media VALUES (?, ?)", (media_id, state["room_id"]))
        db.execute("INSERT INTO jobs VALUES (?, ?, ?)", (job["id"], state["room_id"], result))
    return credentials
