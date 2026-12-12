"""Read-only join of contact hypotheses, source frames and optional pixel evidence."""
import json
from collections import Counter
from pathlib import Path

from src.apps.server import ball_track
from src.apps.server.example import VIDEO_SHA
from src.packages.geometry.court import COURT
from src.packages.geometry.flight import approximate_camera, estimate
from src.packages.session_core.commands import resolve_frame
from src.packages.session_core.store import Fault, read_frames

# Keep the extra review tables scoped to the prepared example. A direct R12
# import remains a clean recording for the manual two-point workflow.
SEEDS = {VIDEO_SHA: ("rally19-flight.json", 380), ball_track.R10_SHA: ("rally10-flight.json", 174)}
DOUBLES_SEEDS = {
    "52e45b704dc32cb049b879673087e7935e4b4172b43e06f734684de250f0e118": ("rally1-flight.json", 132),
    "dbf710bb8c2595da614329ab48888045bf4f0ff2fef772d3c18256c46a50dab8": ("rally12-flight.json", 321),
}
R19_BUNDLE = ball_track.R10_BUNDLE.with_name("r19-flight.json")
DEFAULT_COLOR = "#e3ff48"


def _source_clips(record, frames, warnings):
    provenance = record["provenance"]
    clips = provenance.get("segments")
    if not clips and (record.get("example_id") or provenance.get("example_id")) != "doubles-review":
        return [dict(start_index=0, count=len(frames), sha256=provenance.get("sha256"))]
    # Do not collapse a broken montage into one apparently continuous recording.
    cursor = 0
    for clip in clips or []:
        if (not isinstance(clip, dict) or clip.get("start_index") != cursor
                or type(clip.get("count")) is not int or clip["count"] < 1):
            break
        cursor += clip["count"]
    else:
        if clips and cursor == len(frames):
            if any(not c.get("sha256") for c in clips):
                warnings.append("部分片段缺少原片哈希，已停用对应读片记录。")
            return clips
    warnings.append("合片分段索引不完整，已暂停连线。请重开新示例核对原片。")
    return []


def _load_seeds(record, clips, warnings):
    result = {}
    for clip in clips:
        sha = clip.get("sha256")
        entry = SEEDS.get(sha)
        if not entry and (record.get("example_id") or record["provenance"].get("example_id")) == "doubles-review":
            entry = DOUBLES_SEEDS.get(sha)
        if not entry:
            continue
        name, count = entry
        try:
            seed = json.loads(Path(__file__).with_name(name).read_text(encoding="utf-8"))
            if (seed["sha256"] != sha or clip["count"] != count or not seed["anchors"] or
                    any(not 0 <= a["frame_index"] < clip["count"] for a in seed["anchors"])):
                raise ValueError
            reviewed = {}
            for item in seed["anchors"]:
                index = clip["start_index"] + item["frame_index"]
                reviewed[index] = dict(kind=item["kind"], point=item["point"], pixel=item["pixel"],
                                       source="review_estimate")
            if seed.get("end_note"):
                reviewed[max(reviewed)]["end_note"] = seed["end_note"]
            result.update(reviewed)
        except (OSError, ValueError, KeyError, TypeError):
            warnings.append("本机读片记录不完整，可手动添加击球点。")
    return result


def _evidence(store, db, state, frames, clips, enabled, warnings):
    evidence, states = {}, {}
    if enabled:
        record = state["media"]
        track = ball_track.read_track(db, state, frames)
        if track:
            for row in track["rows"]:
                index = row["frame_index"]
                if row["pixel"] is not None:
                    evidence[index] = row
                    states[index] = row["source"]
                else:
                    states[index] = "manual_hidden" if row["source"] == "manual" else row["state"]
        # Optional precomputed detections on the verified R19 source. Never
        # replace the room's imported model or its invisible/manual decisions.
        if (not record.get("clean_analysis") and not track and R19_BUNDLE.is_file()
                and any(c.get("sha256") == VIDEO_SHA for c in clips)):
            try:
                data = ball_track.Bundle.model_validate_json(R19_BUNDLE.read_bytes())
                if data.source.sha256 != VIDEO_SHA:
                    raise ValueError
                start = ball_track.locate(store, record, frames, data.source)
                actual, preview_states = {}, {}
                for row in data.results:
                    index = start + row.frame_id
                    if row.frame_id >= len(data.source.pts) or index in preview_states:
                        raise ValueError
                    preview_states[index] = "model" if row.track.visible else "invisible"
                    if row.track.visible:
                        ball_track.check_pixel(row.track.ball_xy, record["public"])
                        actual[index] = dict(pixel=row.track.ball_xy, source="model", preview=True)
                evidence.update(actual)
                states.update(preview_states)
            except (Fault, OSError, ValueError, KeyError, TypeError, IndexError):
                warnings.append("本地二维球路未通过原片核对，仅用击球点估算。")
    for annotation in state["annotations"].values():
        for mark in annotation.get("shot", {}).get("ball_marks", []):
            frame = resolve_frame(frames, mark["frame_id"])
            evidence[frame["frame_index"]] = dict(pixel=mark["pixel"], source="manual")
            states[frame["frame_index"]] = "manual"
    # Describe per-frame availability without copying the complete pixel track.
    runs = []
    for index, status in sorted(states.items()):
        if runs and runs[-1][1]+1 == index and runs[-1][2] == status:
            runs[-1][1] = index
        else:
            runs.append([index, index, status])
    return evidence, runs


def _stance_index(state):
    if not state["revisions"]:
        return {}
    accepted = {c["id"]: c for c in state["calibrations"] if c["state"] == "ACCEPTED"}
    observations = {o["id"]: o for o in state["observations"]}
    positions = {}
    for sample in state["revisions"][-1]["samples"]:
        cal = accepted.get(sample["calibration_id"])
        if (not cal or not cal["start_ms"] <= sample["t_ms"] <= cal["end_ms"]
                or sample["state"] != "observed" or not sample["xy_m"]):
            continue
        for oid in sample["observation_ids"]:
            obs = observations.get(oid)
            if obs and obs["player_id"] == sample["player_id"]:
                positions[obs["frame_id"], obs["player_id"]] = sample["xy_m"]
    return positions


def _shot_anchor(state, annotation, stances):
    """Approximate contact from a confirmed hitter, never from a tactical branch."""
    shot = annotation["shot"]
    hitter = shot["hitter_id"]
    if not hitter or not shot["hitter_confirmed"]:
        return None
    xy = stances.get((shot["frame_id"], hitter))
    if xy:
        x, y = xy[0]/COURT["width_m"], xy[1]/COURT["length_m"]
        if -.25 <= x <= 1.25 and -.25 <= y <= 1.25:
            return dict(kind="hit", point=[x, y, .26], source="stance_estimate")
    zone = shot["zones"].get(hitter)
    if not zone:
        return None
    depth, lane = zone.split("-")
    x = (["left", "center", "right"].index(lane)+.5)/3
    y = (["back", "mid", "front"].index(depth)+.5)/6
    near = state.get("rally_sides", {}).get(shot["rally_id"], {}).get("near_team", "A")
    if near != shot["hitting_team"]:
        x, y = 1-x, 1-y
    return dict(kind="hit", point=[x, y, .26], source="zone_estimate")


def _anchors(state, frames, clips, warnings):
    by_index = {} if state["media"].get("clean_analysis") else _load_seeds(state["media"], clips, warnings)
    stances = _stance_index(state)
    # Unknown contacts stop a sequence. Do not bridge over an unresolved shot.
    for a in state["annotations"].values():
        if not a.get("shot"):
            continue
        index = resolve_frame(frames, a["shot"]["frame_id"])["frame_index"]
        if index not in by_index:
            data = _shot_anchor(state, a, stances) or dict(kind="unknown", point=None, source="missing")
            by_index[index] = dict(**data, rally_id=a["shot"]["rally_id"])
    edits = state.get("flight.anchor", {})
    for fid, edit in edits.items():
        index = resolve_frame(frames, fid)["frame_index"]
        if edit["kind"] != "reset":
            by_index[index] = dict(kind=edit["kind"], point=edit["point"], source="manual_estimate")
    for index, item in sorted(by_index.items()):
        f = frames[index]
        rally = next((r["id"] for r in state["rallies"] if r["start_ms"] <= f["t_ms"] <= r["end_ms"]), None)
        clip = next(c for c in clips if c["start_index"] <= index < c["start_index"] + c["count"])
        item.setdefault("rally_id", rally)
        yield dict(**item, frame_index=index, frame_id=f["frame_id"], t_ms=f["t_ms"], pts=f["pts"],
                   clip_start=clip["start_index"], rev=edits.get(f["frame_id"], {}).get("rev", 0))


def read_flight(store, db, state, ball_enabled):
    record = state["media"]
    frames = read_frames(store, record)
    warnings, segments = [], []
    clips = _source_clips(record, frames, warnings)
    anchors = list(_anchors(state, frames, clips, warnings)) if clips else []
    obs, pixel_ranges = _evidence(store, db, state, frames, clips, ball_enabled, warnings)
    size = record["public"]["width_px"], record["public"]["height_px"]
    numbers = Counter()
    for a, b in zip(anchors, anchors[1:]):
        key = a["clip_start"], a["rally_id"]
        if a["kind"] == "landing":
            numbers[key] = 0
            continue
        numbers[key] += 1
        if (key != (b["clip_start"], b["rally_id"]) or not a["point"] or not b["point"]
                or b["t_ms"] <= a["t_ms"] or b["t_ms"] - a["t_ms"] > 4000):
            continue
        # A legacy annotation may still name a deleted or shortened rally.
        if a["rally_id"] is not None and not any(
                r["id"] == a["rally_id"] and r["start_ms"] <= a["t_ms"] and b["t_ms"] <= r["end_ms"]
                for r in state["rallies"]):
            warnings.append("击球点已超出所属回合，已断开。")
            continue
        # Two unassigned ends can still enclose an entire rally. Overlapping
        # rallies are ambiguous too, even when the first matching ID is equal.
        if any(r["id"] != a["rally_id"] and r["end_ms"] >= a["t_ms"] and r["start_ms"] <= b["t_ms"]
               for r in state["rallies"]):
            warnings.append("球路经过不同或重叠的回合，已断开。")
            continue
        span = frames[a["frame_index"]:b["frame_index"]+1]
        if ball_enabled and (state.get("ball_track") or {}).get("local"):
            # Keep independent manual-only estimates outside the processed window.
            runs = [(lo,hi,status) for lo,hi,status in pixel_ranges
                    if lo<=b["frame_index"] and hi>=a["frame_index"]]
            if any(s!="missing" for _,_,s in runs) and (
                    any(s in ("invisible","manual_hidden","missing","filtered") for _,_,s in runs)
                    or any(not 0 < (v["pts"]-u["pts"])*u["time_base_num"]*10 <= u["time_base_den"]
                           for u,v in zip(span,span[1:]))):
                warnings.append("该拍有不可见、已筛除、未计算球点或长时间间隔，已断开。")
                continue
        calibration = next((c for c in reversed(state["calibrations"]) if c["state"] == "ACCEPTED"
                            and c["start_ms"] <= a["t_ms"] and c["end_ms"] >= b["t_ms"]), None)
        camera = approximate_camera(calibration, *size)
        result = estimate(a["point"], b["point"], span, obs, camera, size)
        if not result:
            warnings.append("击球点或时间不足以估算该拍，请复核。")
            continue
        # Uploaded observations already have their own review overlay. Only
        # expose a local preview dot at an actual inlier, never an interpolated pixel.
        if result["method"] == "image_fit":
            for sample in result["samples"]:
                row = obs.get(sample["frame_index"])
                if not row or not row.get("preview"):
                    continue
                x, y, depth = camera @ [*sample["point"], 1.]
                if depth > 1e-6 and ((x/depth-row["pixel"][0])**2 + (y/depth-row["pixel"][1])**2
                                     <= .025**2 * (size[0]**2+size[1]**2)):
                    sample["model_pixel"] = row["pixel"]
        if result["method"] == "image_fit":
            result["fit_status"] = "image_fit"
        elif not calibration:
            result["fit_status"] = "no_calibration"
        elif camera is None:
            result["fit_status"] = "camera_unavailable"
        elif not result["evidence_count"]:
            result["fit_status"] = "no_pixels"
        else:
            result["fit_status"] = "insufficient_fit"
        style = state.get("flight.color", {}).get(a["frame_id"], {})
        segments.append(dict(**result, number=numbers[key], frame_id=a["frame_id"],
                             start_index=a["frame_index"], end_index=b["frame_index"],
                             start_ms=a["t_ms"], end_ms=b["t_ms"], rally_id=a["rally_id"],
                             clip_start=a["clip_start"], color=style.get("color", DEFAULT_COLOR),
                             color_rev=style.get("rev", 0)))
    return dict(enabled=True, format="courtvision.flight.v1", media_id=record["public"]["id"],
                rev=state.get("flight_revision", 0), simulated=record["public"]["license_state"] == "synthetic",
                anchors=anchors, segments=segments, warnings=list(dict.fromkeys(warnings)),
                pixel_ranges=pixel_ranges, model_enabled=ball_enabled,
                anchor_revs={k: v["rev"] for k, v in state.get("flight.anchor", {}).items()})
