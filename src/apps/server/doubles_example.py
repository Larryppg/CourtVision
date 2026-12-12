"""A private review room copied from four same-match, rear-camera study clips."""
import hashlib
import json
from fractions import Fraction
from functools import lru_cache

from src.apps.server.example import ROSTER
from src.apps.server.media import DOUBLES_VIDEO
from src.packages.contracts import check
from src.packages.geometry.court import COURT
from src.packages.session_core.commands import command
from src.packages.session_core.store import Fault, new_id

# Source display-frame ordinals (zero based). Zones are visual readings from each
# player's own baseline; an obscured teammate has no entry. No metric calibration.
READINGS = {
    1: (61, ("back-center", "mid-right", "back-center", "mid-center"), None,
        "远灰在中路出手，近蓝靠前，近白在后。"),
    10: (133, ("back-center", "mid-center", None, "mid-left"), "lost",
         "远灰出手后近蓝向前扑救。球从其身后落向近场，近队未救回。远绿与队友重叠，分区留空。"),
    12: (87, ("front-center", "back-center", "back-center", "mid-center"), "saved",
         "近白在前，近蓝在后；继续播放可见近蓝移动到后场一侧回球，双方继续对打。"),
    19: (112, ("mid-center", "back-left", "mid-center", "mid-right"), None,
         "远灰横向跨步，近白守前，近蓝偏左靠后。"),
}
# Manually read centers of the visible shuttle on nine successive 3840×2160
# rear-camera images. The airborne shuttle has no ground-plane observation here.
R10_BALL = [(145, 1925, 1258), (146, 1906, 1274), (147, 1883, 1291),
            (148, 1861, 1313), (149, 1838, 1338), (150, 1816, 1366),
            (151, 1794, 1399), (152, 1774, 1435), (153, 1754, 1474)]
SOURCE_TIMELINES_SHA = "52138dbc6438ef6e8552214c64b46895bec56c0ff925a1069033b4b7b3c41a5b"


@lru_cache(maxsize=1)
def _verified_manifest(video_stamp, index_stamp):
    manifest = json.loads(DOUBLES_VIDEO.with_suffix(".json").read_text(encoding="utf-8"))
    with DOUBLES_VIDEO.open("rb") as video:
        digest = hashlib.file_digest(video, "sha256").hexdigest()
    timelines = [[s[k] for k in ("number", "file", "sha256", "start_index", "count", "time_base", "original_pts")]
                 for s in manifest["segments"]]
    signature = hashlib.sha256(json.dumps(timelines, separators=(",", ":")).encode()).hexdigest()
    if (digest != manifest["sha256"] or signature != SOURCE_TIMELINES_SHA or len(manifest["pts"]) != 1007
            or (manifest["width"], manifest["height"]) != (3840, 2160)):
        raise ValueError("Source manifest does not match the prepared four-rally recording")
    return manifest


def open_doubles_review(store):
    try:
        index = DOUBLES_VIDEO.with_suffix(".json")
        m = _verified_manifest(DOUBLES_VIDEO.stat().st_mtime_ns, index.stat().st_mtime_ns)
    except (OSError, ValueError, KeyError) as exc:
        raise Fault(503, "PROVIDER_UNAVAILABLE",
                    "四回合研究素材未就绪。请在项目根运行 python -m src.tests.vision.prepare_doubles_review") from exc
    players = [dict(id=new_id(), name=name, team=team) for _, name, team in ROSTER]
    state = store.new_room("BD12 · 四回合补位复盘", players, COURT)
    media_id = new_id()
    public = check("Media", dict(id=media_id, match_id=state["match"]["id"], camera_id="reference",
                                 duration_ms=m["duration_ms"], width_px=m["width"], height_px=m["height"],
                                 pts_file=f"media:{media_id}:pts", state="READY", license_state="authorized"))
    base = Fraction(*m["time_base"])
    frames = [dict(media_id=media_id, frame_index=i, frame_id=f"{media_id}:{i}", pts=p,
                   time_base_num=base.numerator, time_base_den=base.denominator,
                   t_ms=round((p - m["pts"][0]) * base * 1000)) for i, p in enumerate(m["pts"])]
    provenance = dict(example_id="doubles-review", sha256=m["sha256"], segments=m["segments"],
                      source="Ding 等 · BD12 后场 Rally 1、10、12、19 · https://github.com/Ning-D/Drone_BD_ControlArea",
                      rights="作者公开研究录像，本地非商业复核", synthetic=False)
    state["media"] = dict(public=public, example_id="doubles-review", mime="video/mp4", offset=m["offset"],
                          frames=frames, frames_count=len(frames), provenance=provenance)
    for s in m["segments"]:
        start, count = s["start_index"], s["count"]
        end = frames[start + count]["t_ms"] - 1 if start + count < len(frames) else m["duration_ms"]
        state["rallies"].append(dict(id=new_id(), media_id=media_id, start_ms=frames[start]["t_ms"], end_ms=end))
    with store.connection(write=True) as db:
        credentials = store.insert_room(db, state)
        member = store.member(db, credentials["token"], state["room_id"])
        db.execute("INSERT INTO media VALUES (?, ?)", (media_id, state["room_id"]))
        for s, rally in zip(m["segments"], state["rallies"], strict=True):
            idx, zones, outcome, note = READINGS[s["number"]]
            start = s["start_index"]
            frame = frames[start + idx]
            zone_map = {p["id"]: z for p, z in zip(players, zones, strict=True) if z}
            marks = [dict(frame_id=frames[start+i]["frame_id"], pixel=[x,y])
                     for i,x,y in R10_BALL] if s["number"] == 10 else []
            shot = dict(rally_id=rally["id"], frame_id=frame["frame_id"], hitter_id=players[3]["id"],
                        hitter_confirmed=True, hitting_team="B", zones=zone_map, stroke=None, landing_zone=None,
                        outcome=outcome, outcome_team="A" if outcome else None, ball_marks=marks,
                        note=f"示例读片 · Rally {s['number']} · {note}", adjustment="")
            shot_id = new_id()
            actor = member["actor_id"]
            payload = dict(id=shot_id, actor_id=actor, media_id=media_id, t_ms=frame["t_ms"], rev=0,
                           pixel_norm=None, text=shot["note"], shot=shot)
            command(store, db, state, member, dict(type="annotation.upsert", base_rev=0, resource_id=shot_id,
                    op_id=new_id(), actor_id=actor, room_id=state["room_id"], payload=payload))
    return credentials
