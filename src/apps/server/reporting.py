"""Resolve report scope against the authorized snapshot without rewriting historical data."""
from src.apps.server.shots import similar_shots, source_reference
from src.packages.session_core.commands import resolve_frame
from src.packages.session_core.store import invalid, read_frames


def in_interval(item, interval):
    return interval["start_ms"] <= item["t_ms"] <= interval["end_ms"]


def branch_rally(branch, state):
    if branch.get("rally_id"):
        return branch["rally_id"]
    if branch.get("shot_ref"):
        return state["annotations"][branch["shot_ref"]]["shot"]["rally_id"]
    return None


def near_team_for(branch, state, rally):
    owner = branch_rally(branch, state)
    if rally:
        if not in_interval(branch, rally) or (owner and owner != rally["id"]):
            raise invalid("方案原始帧或所属回合与报告范围不符")
        owner = rally["id"]
    if not owner:
        matches = [r["id"] for r in state["rallies"] if in_interval(branch, r)]
        if len(matches) == 1:
            owner = matches[0]
        else:
            # A legacy plan has no rally link. Respect its saved half when the roster is clear.
            ids = {p["player_id"] for p in branch["positions"]}
            teams = {p["team"] for p in state["match"]["players"] if p["id"] in ids}
            if len(teams) == 1:
                team = teams.pop()
                return team if branch["half"] == "near" else ("B" if team == "A" else "A")
    return state.get("rally_sides", {}).get(owner, {}).get("near_team", "A")


def scoped_shots(shots, rally):
    if not rally:
        return shots
    return [dict(s, branches=[b for b in s["branches"] if in_interval(b, rally)])
            for s in shots if s["rally_id"] == rally["id"] and in_interval(s, rally)]


def selected_pair(shots, shot_id, compare_id, criteria):
    if not shot_id:
        if compare_id:
            raise invalid("请先选择争议拍")
        return None
    result = similar_shots(shots, shot_id, criteria)
    other = next((m for m in result["matches"] if m["shot"]["id"] == compare_id), None)
    if compare_id and not other:
        raise invalid("对照拍不在报告范围内或不再满足检索条件，请重新检索")
    if not other and result["matches"]:
        team = result["source"].get("outcome_team")
        outcome = {"lost": "saved", "saved": "lost"}.get(result["source"]["outcome"])
        other = next((m for m in result["matches"] if outcome and team and m["shot"]["outcome"] == outcome
                      and m["shot"]["outcome_team"] == team), result["matches"][0])
    missing = result["source_missing"]
    why = "证据不足，待补" + "、".join(missing) if missing else "当前范围及条件下未找到对照拍"
    return dict(source=result["source"], comparison=other["shot"] if other else None,
                reasons=other["reasons"] if other else [why])


def report_annotations(store, state, interval):
    notes = [a for a in state["annotations"].values()
             if not a.get("shot") and not a.get("shot_ref") and in_interval(a, interval)]
    if not notes:
        return []
    frames = read_frames(store, state["media"])
    legacy = {a["t_ms"] for a in notes if not a.get("frame_id")}
    unique = {}
    if legacy:
        for frame in frames:
            t = frame["t_ms"]
            if t in legacy:
                unique[t] = None if t in unique else frame
    output = []
    for note in sorted(notes, key=lambda a: a["t_ms"]):
        frame = resolve_frame(frames, note["frame_id"]) if "frame_id" in note else unique.get(note["t_ms"])
        # v1.1 and earlier stored milliseconds only. Never guess between duplicate PTS.
        ref = source_reference(state["media"], frames, frame) if frame else {}
        output.append({**note, **ref, "source": "manual",
                       "frame_link": "explicit" if "frame_id" in note else "unique_time" if frame else "time_only"})
    return output
