"""Project append-only point edits onto a stored image-space tracking run."""
from collections import defaultdict

from src.apps.server.example import apply_rally19_foot_review, recovered_seed
from src.packages.session_core.store import invalid


def reviewed_job(output, state, revision=None):
    tracking = output.get("tracking")
    if not tracking or not tracking.get("frames"):
        return output
    original_segments = tracking.get("candidate_tracks", {})
    original_version = tracking.get("version")
    if not (state.get("media") or {}).get("clean_analysis"):
        output = recovered_seed(output, state)
        tracking = apply_rally19_foot_review(output["tracking"], state.get("media"))
    batches = state.get("review_batches", [])
    latest = len(batches)
    revision = latest if revision is None else revision
    if revision > latest:
        raise invalid("像素轨迹版本不存在")
    tracking = {**tracking, "review_rev": revision}
    result = {**output, "tracking": tracking}
    if not revision:
        return result
    saved = {item["id"]: item for item in state["observations"]}
    links = state.get("review_links", {})
    edits = defaultdict(dict)
    for batch in batches[:revision]:
        for key in batch:
            edit = saved[key]
            link = links.get(key, {})
            if link and link["job_id"] != output["job"]["id"]:
                continue
            edits[edit["frame_id"]][edit["player_id"]] = (edit, link.get("candidate_id"), link.get("tracking_version", original_version))
    segments = tracking.get("candidate_tracks", {})
    maps = {original_version: original_segments, tracking.get("version"): segments}
    by_frame = defaultdict(dict)
    for candidate in output["candidates"]:
        for version, mapping in maps.items():
            segment = mapping.get(candidate["id"])
            if segment is not None:
                by_frame[candidate["frame_id"]][version, segment] = candidate
    bindings = {}
    frames = []
    for frame in tracking["frames"]:
        fid = frame["frame_id"]
        rows = {p["player_id"]: dict(p) for p in frame["players"]}
        changes = edits.get(fid, {})
        for player, (edit, cid, version) in changes.items():
            segment = maps[version].get(cid)
            if segment is not None:
                bindings = {key: val for key, val in bindings.items() if val[0] != player}
                bindings[version, segment] = player, edit["id"]
        # Key by actual candidate so an old correction can supersede a newer model binding.
        active = {}
        for key, (player, edit_id) in bindings.items():
            candidate = by_frame[fid].get(key)
            if candidate:
                active[candidate["id"]] = player, edit_id, candidate
        for row in rows.values():
            match = active.get(row["candidate_id"])
            if match and match[0] != row["player_id"]:
                row.update(state="ambiguous", candidate_id=None, track_id=None, foot_px=None,
                           correction_id=match[1])
        for cid, (player, key, candidate) in active.items():
            rows[player].update(state="observed", candidate_id=cid, track_id=segments.get(cid),
                                foot_px=candidate["foot_px"], source=candidate["source"], correction_id=key)
        for player, (edit, cid, _) in changes.items():
            rows[player].update(state="lost" if edit["state"] == "missing" else edit["state"],
                                candidate_id=cid, track_id=segments.get(cid), foot_px=edit["foot_px"],
                                source=edit["source"], correction_id=edit["id"])
        frames.append({**frame, "players": list(rows.values())})
    tracking["frames"] = frames
    return result
