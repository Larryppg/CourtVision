"""Run a local 2D detector on a verified upload and suggest frames for review."""
from concurrent.futures import CancelledError
from fractions import Fraction
from functools import lru_cache
from math import acos, degrees, dist, hypot
from pathlib import Path


PRIVATE = Path(__file__).resolve().parents[3] / "local-data" / "wfbar-ball"
WEIGHTS = PRIVATE / "tracknetv3_int8.onnx"
RUNTIME = PRIVATE / "runtime"


@lru_cache(maxsize=2)
def _weight_ok(path, size, modified):
    from src.plugins.vision import shuttle
    return shuttle.sha(path) == shuttle.WEIGHT_SHA


def available() -> bool:
    try:
        stat = WEIGHTS.stat()
        from src.plugins.vision import shuttle
        return (_weight_ok(WEIGHTS, stat.st_size, stat.st_mtime_ns)
                and "CPUExecutionProvider" in shuttle.runtime(RUNTIME).get_available_providers())
    except (OSError, RuntimeError, ImportError, AttributeError):
        return False


def detect(path, record, frames, *, start_ms=0, end_ms=None, progress=None, cancelled=None, threads=4,
           selected=None, checkpoint=None):
    """Generate an importable v1 bundle. MediaProvider owns the complete verified frame table."""
    try:
        from src.plugins.vision import shuttle
    except ImportError as exc:
        raise ValueError("缺少本地球检测组件") from exc
    shuttle.check_cancel(cancelled)
    media = record["public"]
    rotation = record.get("rotation")
    display = [media["width_px"], media["height_px"]]
    if rotation not in (0, 90, 180, 270) or (rotation and
            record.get("encoded_size") != (display[::-1] if rotation % 180 else display)):
        raise ValueError("本地二维球检测需要核对原片旋转方向及尺寸")
    if not frames or len(frames) != record["frames_count"]:
        raise ValueError("原片展示帧表不完整")
    if end_ms is None:
        end_ms = media["duration_ms"]
    if type(start_ms) is not int or type(end_ms) is not int or not 0 <= start_ms <= end_ms <= media["duration_ms"]:
        raise ValueError("检测时间超出原片范围")
    num, den = frames[0]["time_base_num"], frames[0]["time_base_den"]
    if min(num, den) <= 0:
        raise ValueError("无效的原片时间基")
    base = Fraction(num * 1000, den)
    first = last = None
    pts = []
    for i, frame in enumerate(frames):
        if not i % 1024:
            shuttle.check_cancel(cancelled)
        if (frame["frame_index"] != i or frame["media_id"] != media["id"]
                or frame["frame_id"] != f'{media["id"]}:{i}'
                or (frame["time_base_num"], frame["time_base_den"]) != (num, den)
                or (i and frame["pts"] < pts[-1])
                or frame["t_ms"] != round((frame["pts"] - frames[0]["pts"]) * base)):
            raise ValueError("原片帧序、时间基或时间戳不匹配")
        pts.append(frame["pts"])
        if start_ms <= frame["t_ms"] <= end_ms:
            if first is None:
                first = i
            last = i
    if first is None:
        raise ValueError("所选区间没有展示帧")
    if selected is not None:
        if (not selected or selected[0]<first or selected[-1]>last or
                any(i>=j for i,j in zip(selected,selected[1:]))):
            raise ValueError("续算帧序越界、重复或倒序")
        first,last=selected[0],selected[-1]
    try:
        digest = shuttle.sha(path)
        if digest != record["provenance"]["sha256"]:
            raise ValueError("原片哈希与导入记录不符")
        source = dict(sha256=digest, width_px=media["width_px"], height_px=media["height_px"],
                      rotation=rotation, time_base_num=num, time_base_den=den, pts=pts)
        return shuttle.infer(path, source, first, last, weights=WEIGHTS, runtime_dir=RUNTIME,
                             threads=threads, progress=progress, cancelled=cancelled,
                             selected=selected, checkpoint=checkpoint)
    except (CancelledError, ValueError):
        raise
    except Exception as exc:
        raise ValueError("无法完成本地球检测，请检查原片、模型和 ONNX Runtime 环境") from exc


def _possible_hitter(pixel, people):
    nearby = []
    for p in people:
        box = p.get("bbox")
        if not box or len(box) != 4:
            continue
        left, top, right, bottom = box
        height = bottom - top
        if right > left and height > 0 and dist(pixel, ((left + right)/2, top + height/3)) <= .9 * height:
            nearby.append(p)
    if len(nearby) == 1 and nearby[0].get("state") == "observed":
        return nearby[0].get("player_id")
    return None


def _turn(window, diagonal):
    """Two samples on each side distinguish a direction change from an isolated spike."""
    xy = [r["pixel"] for r in window]
    steps = [dist(a, b) for a, b in zip(xy, xy[1:])]
    if not min(steps) or max(steps) > .12 * diagonal:
        return None
    for i in (0, 2):
        chord = dist(xy[i], xy[i+2])
        if chord < max(.004 * diagonal, .8 * sum(steps[i:i+2])):
            return None
        speeds = [steps[j] / (window[j+1]["pts"] - window[j]["pts"]) for j in (i, i+1)]
        if max(speeds) > 4 * min(speeds):
            return None
    a, b, c = xy[0], xy[2], xy[-1]
    cosine = sum((y-x)*(z-y) for x, y, z in zip(a, b, c)) / (dist(a, b) * dist(b, c))
    angle = degrees(acos(max(-1., min(1., cosine))))
    if angle >= 60:
        return angle, steps
    return None


def contact_candidates(rows, frames, rallies, *, width, height, people=None):
    """Read-only shortlist of 2D changes. No player, contact or landing is confirmed here."""
    diagonal = hypot(width, height)
    people = people or {}
    candidates = []
    window = []
    run = 0
    for row in rows:
        i, p = row["frame_index"], row.get("pixel")
        if not 0 <= i < len(frames):
            window.clear()
            continue
        f = frames[i]
        if (row["state"] != "observed" or not p or not (0 <= p[0] < width and 0 <= p[1] < height)
                or i != f["frame_index"]
                or row["frame_id"] != f["frame_id"] or row["pts"] != f["pts"]
                or row["source"] not in ("manual", "model")
                or (row["source"] == "model" and not .35 < (row.get("score") or 0) <= 1)):
            window.clear()
            continue
        if window:
            dt = (f["pts"] - window[-1]["pts"]) * f["time_base_num"]
            if (i != window[-1]["frame_index"] + 1 or not 0 < dt * 10 <= f["time_base_den"]
                    or f["media_id"] != frames[i-1]["media_id"]):
                window.clear()
        if not window:
            run += 1
        window.append(row)
        if len(window) < 5:
            continue
        if len(window) > 5:
            window.pop(0)
        turn = _turn(window, diagonal)
        if not turn:
            continue
        start, end = frames[i-4]["t_ms"], f["t_ms"]
        scope = [r for r in rallies if r["start_ms"] <= end and r["end_ms"] >= start]
        if rallies and (len(scope) != 1 or start < scope[0]["start_ms"] or end > scope[0]["end_ms"]):
            continue
        rally_id = scope[0]["id"] if scope else None
        angle, steps = turn
        center, frame = window[2], frames[i-2]
        hitter = _possible_hitter(center["pixel"], people.get(i-2, ()))
        sources = {sample["source"] for sample in window}
        evidence = [f"连续 5 帧有球点，画面运动方向改变约 {angle:.0f}°",
                    "仅一名已跟踪球员靠近球点" if hitter else "击球人待确认"]
        item = dict(frame_id=frame["frame_id"], frame_index=i-2, t_ms=frame["t_ms"], pts=frame["pts"],
                    rally_id=rally_id, pixel=list(center["pixel"]), raw_pixel=center.get("raw_pixel"),
                    steps_px=[round(s, 2) for s in steps], turn_deg=round(angle, 1),
                    source=sources.pop() if len(sources) == 1 else "mixed", evidence=evidence, hitter_id=hitter)
        # Suppress adjacent turns on the same observed run, never across a missing frame.
        if (candidates and candidates[-1][0] == run and candidates[-1][1]["rally_id"] == rally_id
                and frame["t_ms"] - candidates[-1][1]["t_ms"] <= 120):
            if item["turn_deg"] > candidates[-1][1]["turn_deg"]:
                candidates[-1] = (run, item)
        else:
            candidates.append((run, item))
    return [item for _, item in candidates]
