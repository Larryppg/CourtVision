"""Resolve frame-bound shot annotations against current, authorized room evidence."""
import json
from collections import defaultdict
from fractions import Fraction

from src.apps.server.media import read_frames
from src.apps.server.tracking_review import reviewed_job
from src.packages.geometry.court import COURT, project
from src.packages.session_core.commands import resolve_frame
from src.packages.session_core.store import absent, invalid


def court_zone(xy, near):
    if xy is None:
        return None
    x, y = xy
    width, length = COURT["width_m"], COURT["length_m"]
    if not near:
        x, y = width - x, length - y
    half = length / 2
    if not 0 <= x <= width or not 0 <= y <= half:
        return None
    depth = ("back", "mid", "front")[min(2, int(3 * y / half))]
    across = ("left", "center", "right")[min(2, int(3 * x / width))]
    return f"{depth}-{across}"


def source_reference(record, frames, frame):
    media = record["public"]
    ref = {k: frame[k] for k in ("frame_id", "t_ms", "frame_index", "pts", "time_base_num", "time_base_den")}
    ref["media_id"] = media["id"]
    for segment in record["provenance"].get("segments", []):
        start, count = segment.get("start_index"), segment.get("count")
        if (type(start) is not int or type(count) is not int or start < 0 or start+count > len(frames)
                or not segment.get("file") or not segment.get("sha256")):
            continue
        if start <= frame["frame_index"] < start + count:
            ticks = frame["pts"] - frames[start]["pts"]
            elapsed = Fraction(ticks * frame["time_base_num"], frame["time_base_den"])
            ref["original"] = dict(file=segment["file"], sha256=segment["sha256"],
                                   frame_index=frame["frame_index"] - start,
                                   relative_ms=round(elapsed * 1000))
            ordinal = frame["frame_index"] - start
            original_pts = segment.get("original_pts")
            if original_pts and ordinal < len(original_pts) and segment.get("time_base"):
                num, den = segment["time_base"]
                value = original_pts[ordinal]
                ref["original"].update(pts=value, time_base_num=num, time_base_den=den,
                                       relative_ms=round(Fraction((value - original_pts[0]) * num * 1000, den)))
            elif "original_first_pts" in segment and segment.get("time_base"):
                num, den = segment["time_base"]
                value = segment["original_first_pts"] + elapsed / Fraction(num, den)
                if value.denominator == 1:
                    ref["original"].update(pts=int(value), time_base_num=num, time_base_den=den)
            break
    return ref


def read_shots(store, db, state):
    annotations = [a for a in state["annotations"].values() if a.get("shot")]
    if not annotations:
        return []
    actions = defaultdict(list)
    for a in state["annotations"].values():
        if a.get("shot_ref"):
            parent = state["annotations"][a["shot_ref"]]
            actions[a["shot_ref"]].append(dict(id=a["id"], actor_id=a["actor_id"], text=a["text"],
                                                shot_id=a["shot_ref"], rev=a["rev"], t_ms=parent["t_ms"],
                                                frame_id=parent["shot"]["frame_id"]))
    frames = read_frames(store, state["media"])
    required = {a["shot"]["frame_id"] for a in annotations}
    media = state["media"]["public"]
    row = db.execute("""
        SELECT result FROM jobs WHERE room_id=? AND json_extract(result,'$.job.media_id')=?
        AND json_extract(result,'$.job.status')='SUCCEEDED' AND json_type(result,'$.tracking.frames')='array'
        ORDER BY rowid DESC LIMIT 1""", (state["room_id"], media["id"])).fetchone()
    run = reviewed_job(json.loads(row["result"]), state) if row else {}
    candidates = {c["id"]: c for c in run.get("candidates", []) if c["frame_id"] in required}
    positions = {}
    for f in (run.get("tracking") or {}).get("frames", []):
        if f["frame_id"] not in required:
            continue
        for p in f["players"]:
            candidate = candidates.get(p["candidate_id"]) or {}
            source = p.get("source") or candidate.get("source") or "model"
            if p.get("correction_id") and source == "model":
                source = "reviewed_model"
            positions[f["frame_id"], p["player_id"]] = (p["state"], p.get("foot_px") or candidate.get("foot_px"),
                                                         source, p.get("correction_id") or p.get("candidate_id"))
    for p in state["observations"]:
        if p["frame_id"] not in required:
            continue
        link = state.get("review_links", {}).get(p["id"])
        if link and run and link["job_id"] != run["job"]["id"]:
            continue
        source = "reviewed_model" if link and p["source"] == "model" else p["source"]
        positions[p["frame_id"], p["player_id"]] = p["state"], p["foot_px"], source, p["id"]
    output = []
    for a in annotations:
        saved = dict(a["shot"])
        if "outcome_team" not in saved:
            saved["outcome_team"] = saved["hitting_team"] if saved["outcome"] else None
        saved.setdefault("ball_marks", [])
        ball_evidence = []
        for mark in saved["ball_marks"]:
            ball_frame = resolve_frame(frames, mark["frame_id"])
            ball_evidence.append(dict(**ball_frame, pixel=mark["pixel"], source="manual", state="observed"))
        f = resolve_frame(frames, saved["frame_id"])
        calibration = next((c for c in reversed(state["calibrations"]) if c["state"] == "ACCEPTED"
                            and c["start_ms"] <= f["t_ms"] <= c["end_ms"]), None)
        side = state.get("rally_sides", {}).get(saved["rally_id"], {})
        near_team = side.get("near_team", "A")
        branches = []
        for entry in state["branches"].values():
            b = entry["value"]
            ref = b.get("shot_ref")
            if b.get("rally_id", saved["rally_id"]) != saved["rally_id"]:
                continue
            if b.get("frame_id", f["frame_id"]) != f["frame_id"]:
                continue
            if ref == a["id"] or (not ref and b["t_ms"] == f["t_ms"]):
                anchor = resolve_frame(frames, b["shot_frame_id"]) if ref else None
                branches.append(dict(**b, link_method="shot_id" if ref else "legacy_time",
                                     anchor=source_reference(state["media"], frames, anchor) if anchor else None))
        players = []
        for p in state["match"]["players"]:
            status, foot, source, evidence = positions.get((f["frame_id"], p["id"]), ("missing", None, None, None))
            xy = project(calibration["H"], foot) if status == "observed" and foot and calibration else None
            manual = saved["zones"].get(p["id"])
            zone = manual or court_zone(xy, near_team == p["team"])
            players.append(dict(player_id=p["id"], team=p["team"], xy_m=xy, zone=zone, foot_px=foot,
                                state=status, source=source, evidence_id=evidence,
                                zone_source="manual" if manual else source if zone else None))
        output.append(dict(**saved, id=a["id"], rev=a["rev"], actor_id=a["actor_id"], media_id=media["id"],
                           **{k: f[k] for k in ("frame_index", "pts", "t_ms", "time_base_num", "time_base_den")},
                           near_team=near_team, side_rev=side.get("rev", 0), positions=players, ball_evidence=ball_evidence,
                           actions=actions[a["id"]], branches=branches,
                           calibration_id=calibration["id"] if calibration else None,
                           source_ref=source_reference(state["media"], frames, f)))
    return sorted(output, key=lambda s: (s["frame_index"], s["id"]))


CRITERIA = {"team": "击球方", "hitter_depth": "击球者前后场位置", "pair_zones": "击球方两人分区"}
DEPTH = {"front": "前场", "mid": "中场", "back": "后场"}
ACROSS = {"left": "左区", "center": "中区", "right": "右区"}


def reason(key, value):
    if key == "team":
        return f"均由 {value} 队击球"
    if key == "hitter_depth":
        return "击球者均位于" + DEPTH[value]
    zones = [DEPTH[z.split("-")[0]] + ACROSS[z.split("-")[1]] for z in value]
    return "击球方两人分区均为" + "、".join(zones)


def conditions(shot):
    team = shot["hitting_team"]
    players = [p for p in shot["positions"] if p["team"] == team]
    hitter = next((p for p in players if p["player_id"] == shot["hitter_id"] and shot["hitter_confirmed"]), None)
    depth = hitter["zone"].split("-")[0] if hitter and hitter["zone"] else None
    # The formation belongs to the team, so swapping partners within it preserves that condition.
    zones = tuple(sorted(p["zone"] for p in players)) if len(players) == 2 and all(p["zone"] for p in players) else None
    return dict(team=team, hitter_depth=depth, pair_zones=zones)


def similar_shots(shots, shot_id, criteria):
    source = next((s for s in shots if s["id"] == shot_id), None)
    if not source:
        raise absent()
    criteria = list(dict.fromkeys(criteria.split(",")))
    if not criteria or any(c not in CRITERIA for c in criteria):
        raise invalid("未知或空的相似条件")
    target = conditions(source)
    missing = [CRITERIA[k] for k in criteria if target[k] is None]
    matches, insufficient = [], []
    if not missing:
        for shot in shots:
            if shot["rally_id"] == source["rally_id"]:
                continue
            values = conditions(shot)
            if any(values[k] is not None and values[k] != target[k] for k in criteria):
                continue
            gaps = [CRITERIA[k] for k in criteria if values[k] is None]
            if gaps:
                insufficient.append(dict(shot=shot, missing=gaps))
            else:
                matches.append(dict(shot=shot, score=1, reasons=[reason(k, target[k]) for k in criteria],
                                    values={k: target[k] for k in criteria}))
    return dict(source=source, criteria=criteria, source_missing=missing, matches=matches, insufficient=insufficient)
