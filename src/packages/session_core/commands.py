import json
import time
from uuid import NAMESPACE_URL, uuid5

from src.packages.contracts import check
from src.packages.geometry.court import COURT, revision_samples
from src.packages.session_core.store import Fault, encode, forbidden, invalid, new_id, read_frames


def host(member):
    if member["role"] != "host":
        raise forbidden()


def source_media(state, member):
    if not member["media_access"]:
        raise forbidden("此会话没有素材授权")
    if not state["media"]:
        raise invalid("请先导入参考视频")
    return state["media"]["public"]


def playback_now(state):
    playback = dict(state["playback"])
    if playback["playing"] and state["playback_started"] is not None:
        elapsed = (time.monotonic() - state["playback_started"]) * playback["rate"] * 1000
        limit = state["media"]["public"]["duration_ms"]
        playback["position_ms"] = min(limit, playback["position_ms"] + round(elapsed))
        playback["playing"] = playback["position_ms"] < limit
    return playback


def snapshot(state, member):
    access = bool(member["media_access"])
    media = state["media"] if access else None
    live_calibration = state["calibrations"][-1] if access and state["calibrations"] else None
    room = check("RoomSnapshot", dict(
        room_id=state["room_id"], match_id=state["match"]["id"], seq=state["seq"],
        playback=playback_now(state) if access else dict(position_ms=0, rate=1, playing=False, rev=0),
        revision=state["revisions"][-1] if access and state["revisions"] else None,
        annotations=[{**a, "t_ms": state["annotations"][a["shot_ref"]]["t_ms"]} if a.get("shot_ref") else a
                     for a in state["annotations"].values()] if access else [],
        branches=[b["value"] for b in state["branches"].values()
                  if access or (b["value"]["reference_revision"] is None and not b["value"].get("shot_ref")
                                and not b["value"].get("rally_id") and not b["value"].get("frame_id"))],
    ))
    return dict(room=room, match=state["match"], role=member["role"], actor_id=member["actor_id"],
                media=media["public"] if media else None, calibration=live_calibration,
                calibrations=state["calibrations"] if access else [],
                frames_count=media["frames_count"] if media else 0,
                rallies=state["rallies"] if access else [],
                rally_sides=state.get("rally_sides", {}) if access else {},
                ball_track_revision=state.get("ball_track_revision", 0) if access else 0,
                contact_revision=state.get("contact_revision", 0) if access else 0,
                line_revision=state.get("line_analysis", {}).get("rev", 0) if access else 0,
                flight_revision=state.get("flight_revision", 0) if access else 0,
                observations=state["observations"] if access else [],
                provenance=media["provenance"] if media else None,
                server_epoch_ms=time.time_ns() // 1_000_000)


def assemble_revision(state, revision_id=None):
    previous = state["revisions"][-1] if state["revisions"] else None
    mode = "simulated" if state["media"]["public"]["license_state"] == "synthetic" else "manual"
    samples = revision_samples(state["observations"], state["calibrations"])
    if not samples:
        raise invalid("没有绑定到有效标定的关键帧")
    if mode != "simulated" and any(sample["source"] == "model" for sample in samples):
        mode = "mixed"
    return dict(id=revision_id or new_id(), match_id=state["match"]["id"],
                rev=previous["rev"] if previous else 0, supersedes=previous["id"] if previous else None,
                samples=samples, mode=mode, state="PUBLISHED")


def require_time(t_ms, media):
    if not isinstance(t_ms, int) or isinstance(t_ms, bool) or not 0 <= t_ms <= media["duration_ms"]:
        raise invalid("时间点超出参考视频")


def resolve_frame(frames, frame_id):
    suffix = frame_id.rsplit(":", 1)[-1]
    if suffix.isascii() and suffix.isdecimal() and len(suffix) <= 8:
        index = int(suffix)
        if index < len(frames) and frames[index]["frame_id"] == frame_id:
            return frames[index]
    raise invalid("击球记录需要当前素材的原始帧")


def action_id(room_id, shot_id, actor_id):
    return uuid5(NAMESPACE_URL, f"courtvision:shot-action:{room_id}:{actor_id}:{shot_id}").hex


def branch_samples(state, branch, samples):
    anchor = branch.get("shot_frame_id") or branch.get("frame_id")
    ids = {p["id"] for p in state["observations"] if p["frame_id"] == anchor} if anchor else set()
    return [s for s in samples if s["state"] == "observed" and s["t_ms"] == branch["t_ms"]
            and (not anchor or s["observation_ids"] and ids.issuperset(s["observation_ids"]))]


def command(store, db, state, member, data):
    check("Command", data)
    actor, op_id = member["actor_id"], data["op_id"]
    kind, rid, base = data["type"], data["resource_id"], data["base_rev"]
    payload = dict(data["payload"])
    room_id = state["room_id"]
    if data["actor_id"] != actor or data["room_id"] != room_id or member["role"] == "viewer":
        raise forbidden()
    previous_branch = state["branches"].get(rid, {}).get("value", {}) if kind == "branch.upsert" else {}
    if (kind == "branch.upsert" and payload["reference_revision"] is None and not payload.get("shot_ref")
            and not payload.get("rally_id") and not previous_branch.get("rally_id")
            and not payload.get("frame_id") and not previous_branch.get("frame_id")
            and not previous_branch.get("shot_ref") and not previous_branch.get("reference_revision")):
        media = state["media"]["public"] if member["media_access"] and state["media"] else {"duration_ms": 0}
    else:
        media = source_media(state, member)
    previous_op = db.execute(
        "SELECT request, event FROM operations WHERE room_id = ? AND actor_id = ? AND op_id = ?",
        (room_id, actor, op_id),
    ).fetchone()
    canonical = encode(data)
    if previous_op:
        if canonical != previous_op["request"]:
            raise Fault(409, "OP_CONFLICT", "相同操作 ID 已用于不同请求", op_id)
        ev = json.loads(previous_op["event"])
        return dict(op_id=op_id, seq=ev["seq"], rev=ev["rev"])

    if kind == "playback.set":
        host(member)
        require_time(payload["position_ms"], media)
        if rid != "playback":
            raise invalid("播放资源 ID 无效")
        current = state["playback"]["rev"]
    elif kind == "annotation.upsert":
        require_time(payload["t_ms"], media)
        old = state["annotations"].get(rid)
        if old and old["actor_id"] != actor and member["role"] != "host":
            raise forbidden("只能编辑自己创建的批注")
        if (payload["media_id"] != media["id"] or payload["id"] != rid
                or payload["actor_id"] != (old["actor_id"] if old else actor)
                or not payload["text"].strip() or len(payload["text"]) > 2000):
            raise invalid("批注的素材、作者或文字无效")
        shot = payload.get("shot")
        if old and bool(old.get("shot")) != bool(shot):
            raise invalid("逐拍和普通批注必须分别编辑")
        ref = payload.get("shot_ref")
        if "frame_id" in payload:
            frame = resolve_frame(read_frames(store, state["media"]), payload["frame_id"])
            if shot or ref or frame["t_ms"] != payload["t_ms"]:
                raise invalid("画面批注的原始帧与时间不符")
        if old and ref != old.get("shot_ref"):
            raise invalid("不能改变行动项所引用的拍")
        if ref:
            parent = state["annotations"].get(ref, {})
            if shot or not parent.get("shot") or parent["t_ms"] != payload["t_ms"]:
                raise invalid("行动项必须引用当前房间的击球记录")
            if rid != action_id(room_id, ref, actor) or payload["actor_id"] != actor:
                raise forbidden("只能编辑自己对该拍的调整")
        if shot:
            if (old and old["shot"]["rally_id"] != shot["rally_id"]
                    and any(b["value"].get("shot_ref") == rid and not b["value"].get("rally_id")
                            for b in state["branches"].values())):
                raise invalid("旧版方案仅通过本拍关联回合，请在新回合另建记录")
            rally = next((r for r in state["rallies"] if r["id"] == shot["rally_id"]), None)
            if not rally or not rally["start_ms"] <= payload["t_ms"] <= rally["end_ms"]:
                raise invalid("击球帧必须位于所选回合内")
            frames = read_frames(store, state["media"])
            frame = resolve_frame(frames, shot["frame_id"])
            if frame["t_ms"] != payload["t_ms"]:
                raise invalid("击球时间与原始帧不符")
            teams = {p["id"]: p["team"] for p in state["match"]["players"]}
            hitter = shot["hitter_id"]
            if (hitter is not None and (hitter not in teams or shot["hitting_team"] not in (None, teams[hitter]))
                    or shot["hitter_confirmed"] and (hitter is None or shot["hitting_team"] is None)
                    or not shot["zones"].keys() <= teams.keys()):
                raise invalid("击球者、队伍或分区球员与本场名单不符")
            seen = set()
            for mark in shot.get("ball_marks", []):
                observed = resolve_frame(frames, mark["frame_id"])
                x, y = mark["pixel"]
                if (observed["frame_id"] in seen or not rally["start_ms"] <= observed["t_ms"] <= rally["end_ms"]
                        or not 0 <= x < media["width_px"] or not 0 <= y < media["height_px"]):
                    raise invalid("羽球点必须是回合内不重复的真实帧和画面内像素")
                seen.add(observed["frame_id"])
        current = old["rev"] if old else 0
    elif kind == "rally.side":
        if rid != payload["rally_id"] or not any(r["id"] == rid for r in state["rallies"]):
            raise invalid("换边记录必须属于当前回合")
        current = state.get("rally_sides", {}).get(rid, {}).get("rev", 0)
    elif kind in ("flight.anchor", "flight.color"):
        if rid != payload["frame_id"]:
            raise invalid("球路修改必须绑定当前素材的原始帧")
        resolve_frame(read_frames(store, state["media"]), rid)
        if kind == "flight.anchor":
            point, action = payload["point"], payload["kind"]
            if ((action == "reset") != (point is None)
                    or point is not None and (action == "landing") != (point[2] == 0)):
                raise invalid("击球高度应大于零，落地高度为零，撤销估计点时坐标留空")
        current = state.get(kind, {}).get(rid, {}).get("rev", 0)
    elif kind == "branch.upsert":
        require_time(payload["t_ms"], media)
        old = state["branches"].get(rid)
        shot_id = payload.get("shot_ref")
        rally_id = payload.get("rally_id", previous_branch.get("rally_id"))
        if rally_id:
            payload["rally_id"] = rally_id
        if old and payload.get("frame_id") != previous_branch.get("frame_id"):
            raise invalid("不能更改已存方案的原始帧")
        if "frame_id" in payload:
            frame = resolve_frame(read_frames(store, state["media"]), payload["frame_id"])
            if shot_id or frame["t_ms"] != payload["t_ms"]:
                raise invalid("战术方案的原始帧与时间不符")
        if old and (rally_id != previous_branch.get("rally_id") or payload["t_ms"] != previous_branch["t_ms"]):
            raise invalid("不能更改已存方案的回合或原始时间")
        if rally_id:
            rally = next((r for r in state["rallies"] if r["id"] == rally_id), None)
            if not rally or not rally["start_ms"] <= payload["t_ms"] <= rally["end_ms"]:
                raise invalid("方案原始帧必须位于所选回合内")
        if old and shot_id != previous_branch.get("shot_ref"):
            raise invalid("已存方案的关联拍不能更改")
        if shot_id:
            item = state["annotations"].get(shot_id)
            if not item or not item.get("shot") or item["media_id"] != media["id"]:
                raise invalid("方案必须关联本房间同一素材的拍")
            if not old and rally_id and rally_id != item["shot"]["rally_id"]:
                raise invalid("方案回合与关联拍不符")
            payload["rally_id"] = rally_id or item["shot"]["rally_id"]
            anchor_id = previous_branch["shot_frame_id"] if old else item["shot"]["frame_id"]
            anchor_time = previous_branch["t_ms"] if old else item["t_ms"]
            if payload.get("shot_frame_id", anchor_id) != anchor_id or payload["t_ms"] != anchor_time:
                raise invalid("方案源帧与所选拍不符，请刷新后重试")
            payload["shot_frame_id"] = anchor_id
        elif "shot_frame_id" in payload:
            raise invalid("原始方案帧必须关联到拍")
        if old and old["owner"] != actor and member["role"] != "host" and not old.get("shared", True):
            raise forbidden()
        if (payload["id"] != rid or payload["match_id"] != state["match"]["id"]
                or payload["state"] not in {"SAVED", "ARCHIVED"}
                or old and old["value"]["state"] == "ARCHIVED"):
            raise invalid("战术分支状态或资源无效")
        reference = payload["reference_revision"]
        revision = next((r for r in state["revisions"] if r["id"] == reference), None)
        if reference and not revision:
            raise invalid("找不到战术分支参考版本")
        observed = {s["player_id"]: s["xy_m"] for s in branch_samples(state, payload, revision["samples"] if revision else [])}
        players = {p["id"] for p in state["match"]["players"]}
        seen = set()
        for point in payload["positions"]:
            pid = point["player_id"]
            x, y = point["xy_m"]
            if (pid not in players or pid in seen
                    or not (0 <= x <= COURT["width_m"] and 0 <= y <= COURT["length_m"])
                    or (point["source"] == "actual_reference" and observed.get(pid) != [x, y])):
                raise invalid("战术分支包含无效或重复的站位")
            seen.add(pid)
        current = old["value"]["rev"] if old else 0
    else:
        host(member)
        previous = state["revisions"][-1] if state["revisions"] else None
        current = previous["rev"] if previous else 0
        if base != current:
            raise Fault(409, "STALE_REV", "轨迹版本已更新，刷新后重试", op_id)
        if rid != payload["id"] or any(item["id"] == rid for item in state["revisions"]):
            raise invalid("轨迹版本 ID 无效")
        expected = assemble_revision(state, rid)
        if payload != expected:
            raise invalid("轨迹数据必须由服务器使用已保存的观测生成")

    if base != current or payload["rev"] != base:
        raise Fault(409, "STALE_REV", "资源版本已更新，刷新后重试", op_id)
    payload["rev"] = current + 1
    if kind == "playback.set":
        state["playback"] = payload
        state["playback_started"] = time.monotonic() if payload["playing"] else None
    elif kind == "annotation.upsert":
        state["annotations"][rid] = payload
    elif kind == "rally.side":
        state.setdefault("rally_sides", {})[rid] = payload
    elif kind in ("flight.anchor", "flight.color"):
        state.setdefault(kind, {})[rid] = payload
        state["flight_revision"] = state.get("flight_revision", 0) + 1
    elif kind == "branch.upsert":
        state["branches"][rid] = dict(owner=old["owner"] if old else actor, value=payload, shared=True)
    else:
        state["revisions"].append(payload)
    state["seq"] += 1
    event = check("Event", dict(seq=state["seq"], room_id=room_id, actor_id=actor, op_id=op_id,
                                resource_id=rid, rev=payload["rev"], type=kind, payload=payload))
    db.execute("INSERT INTO operations VALUES (?, ?, ?, ?, ?)", (room_id, actor, op_id, canonical, encode(event)))
    store.save(db, state)
    return dict(op_id=op_id, seq=event["seq"], rev=event["rev"])
