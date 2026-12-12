"""Movement measurements for a reviewed, frame-indexed tracking run."""
from collections import Counter
from math import ceil, dist

from src.packages.analytics.replay import CELL, LENGTH, WIDTH
from src.packages.geometry.court import project


def cell_for(point):
    x, y = point
    if 0 <= x <= WIDTH and 0 <= y <= LENGTH:
        return min(int(x / CELL), ceil(WIDTH / CELL) - 1), min(int(y / CELL), ceil(LENGTH / CELL) - 1)
    return None


def add_gap(gaps, start, end, reason):
    if gaps and gaps[-1]["state"] == reason and gaps[-1]["end_ms"] == start:
        gaps[-1]["end_ms"] = end
    else:
        gaps.append(dict(start_ms=start, end_ms=end, state=reason))


def tracking_analytics(run, media_frames, duration, calibrations, players, start, end):
    # Original presentation timestamps define frame durations, including the final frame.
    candidates = {c["id"]: c for c in run["candidates"]}
    rows = {f["frame_id"]: {r["player_id"]: r for r in f["players"]} for f in run["tracking"]["frames"]}
    accepted = [c for c in reversed(calibrations) if c["state"] == "ACCEPTED"]
    report = {}
    visited = {}
    previous = {}
    for player in players:
        pid = player["id"]
        report[pid] = dict(player_id=pid, measured=0, estimated=0, missing=0, distance_m=None,
                           estimated_distance_m=None, observed_ms=0, duration_ms=end - start,
                           point_bins=Counter(), dwell_bins=Counter(), gaps=[],
                           source_counts=dict(model=0, reviewed_model=0, manual=0))
        visited[pid] = set()
    spacing = []
    for i, frame in enumerate(media_frames):
        t = frame["t_ms"]
        until = media_frames[i + 1]["t_ms"] if i + 1 < len(media_frames) else duration
        left, right = max(start, t), min(end, until)
        if until <= start:
            continue
        if t >= end:
            break
        visible = left < right
        calibration = next((c for c in accepted if c["start_ms"] <= t <= c["end_ms"]), None)
        positions = {}
        for pid, result in report.items():
            row = rows.get(frame["frame_id"], {}).get(pid, {})
            status = row.get("state", "lost")
            candidate = candidates.get(row.get("candidate_id"), {})
            foot = row.get("foot_px") or candidate.get("foot_px")
            point = project(calibration["H"], foot) if status == "observed" and calibration and foot else None
            if point is None:
                previous.pop(pid, None)
                if visible:
                    reason = status if status in ("lost", "ambiguous", "uninitialized") else "uncalibrated"
                    add_gap(result["gaps"], left, right, reason)
                    result["missing"] += 1
                continue
            if pid in previous:
                last_t, last_point, last_cal = previous[pid]
                dt = t - last_t
                if last_t >= start and last_cal == calibration["id"] and 0 < dt <= 500:
                    step = dist(point, last_point)
                    if step <= 8 * dt / 1000:
                        result["distance_m"] = (result["distance_m"] or 0) + step
            previous[pid] = t, point, calibration["id"]
            if visible:
                positions[pid] = point
                result["measured"] += 1
                result["observed_ms"] += right - left
                source = "manual" if row.get("source") == "manual" else (
                    "reviewed_model" if row.get("correction_id") else "model")
                result["source_counts"][source] += 1
                cell = cell_for(point)
                if cell is not None:
                    key = f"{cell[0]},{cell[1]}"
                    visited[pid].add(cell)
                    result["point_bins"][key] += 1
                    result["dwell_bins"][key] += right - left
        for team in ("A", "B"):
            pair = [positions[p["id"]] for p in players if p["team"] == team and p["id"] in positions]
            if len(pair) == 2:
                spacing.append(dict(team=team, t_ms=left, distance_m=dist(*pair)))
    for pid, result in report.items():
        area = sum(min(CELL, WIDTH - x * CELL) * min(CELL, LENGTH - y * CELL) for x, y in visited[pid])
        court_area = WIDTH * LENGTH
        measured = result["measured"] > 0
        result.update(coverage=result["observed_ms"] / (end - start) if end > start else 0,
                      covered_area_m2=area if measured else None, court_area_m2=court_area,
                      spatial_coverage=area / court_area if measured else None)
    coverage = {k: sum(r[k] for r in report.values()) for k in ("measured", "estimated", "missing")}
    coverage["expected"] = sum(coverage.values())
    return dict(players=list(report.values()), coverage=coverage, partner_spacing=spacing)
