"""Conservative review hints for direct 2D observations. No repair or inference."""
from math import dist, hypot, isfinite


_JUMP = "短时大幅跳离后返回，请核对球影"
_CLUSTER = "球点在原处持续聚集且多次跳离后返回，可能是固定背景"


def flag_kind(reason: str) -> str:
    """Identify a known hint without guessing from partial or external text."""
    if reason == _JUMP:
        return "jump"
    if reason == _CLUSTER:
        return "cluster"
    return "unknown"


def _valid_frame(row, frames, width, height):
    i = row.get("frame_index")
    if type(i) is not int or not 0 <= i < len(frames):
        return None
    frame = frames[i]
    xy, score = row.get("pixel"), row.get("score")
    if (row.get("source") != "model" or row.get("state") != "observed"
            or not isinstance(score, (int, float)) or not .35 < score <= 1
            or not isinstance(xy, (tuple, list)) or len(xy) != 2
            or not all(isinstance(v, (int, float)) for v in xy)
            or not (0 <= xy[0] < width and 0 <= xy[1] < height)
            or i != frame["frame_index"] or row.get("frame_id") != frame["frame_id"]
            or row.get("pts") != frame["pts"]
            or frame["time_base_num"] <= 0 or frame["time_base_den"] <= 0):
        return None
    return frame


def _runs(rows, frames, width, height):
    run = []
    previous = None
    for row in rows:
        frame = _valid_frame(row, frames, width, height)
        if frame is None:
            if run:
                yield run, previous["time_base_den"]
                run = []
            previous = None
            continue
        num, den = frame["time_base_num"], frame["time_base_den"]
        if previous is not None and (
                frame["frame_index"] != previous["frame_index"] + 1
                or frame["media_id"] != previous["media_id"]
                or (num, den) != (previous["time_base_num"], previous["time_base_den"])
                or not 0 < (frame["pts"] - previous["pts"]) * num * 10 <= den):
            yield run, previous["time_base_den"]
            run = []
        # Compare unrounded PTS ticks inside a single time base.
        run.append((frame["frame_index"], frame["pts"] * num, row["pixel"]))
        previous = frame
    if run:
        yield run, previous["time_base_den"]


def short_observations(rows, frames, *, width, height) -> set[int]:
    """Mark runs too short for five-frame motion evidence, without rejecting detections."""
    maximum = .12 * hypot(width, height)
    short = set()
    for run, _ in _runs(rows, frames, width, height):
        start = 0
        for end in range(1, len(run) + 1):
            if end == len(run) or dist(run[end - 1][2], run[end][2]) > maximum:
                if end - start < 5:
                    short.update(index for index, _, _ in run[start:end])
                start = end
    return short


def _excursions(run, diagonal):
    """Return the two support indices bracketing each isolated 1–2 frame jump."""
    jumps = [dist(a[2], b[2]) > .12 * diagonal for a, b in zip(run, run[1:])]
    possible = []
    for left, jumped in enumerate(jumps):
        if jumped:
            for right in (left + 2, left + 3):
                if (right < len(run) and jumps[right - 1]
                        and dist(run[left][2], run[right][2]) <= .04 * diagonal):
                    possible.append((left, right))

    # Alternation A/B/A/B admits conflicting explanations. A shared support
    # point in A/B/A/C/A is fine, a shared jump or suspect point is not.
    for i, (left, right) in enumerate(possible):
        if i and possible[i - 1][1] > left:
            continue
        if i + 1 < len(possible) and possible[i + 1][0] < right:
            continue
        yield left, right


def quality_flags(rows, frames, *, width, height) -> dict[int, str]:
    """Map presentation indices to Chinese hints. Never change a point or fill a gap.

    A steady hand and a stationary reflection can look identical. Flag a cluster
    only with repeated, independently bracketed jumps away from that cluster.
    Bound each neighborhood to half a second and 32 samples on either side.
    """
    diagonal = hypot(width, height)
    if min(width, height) <= 0 or not isfinite(diagonal):
        return {}
    flags = {}
    for run, den in _runs(rows, frames, width, height):
        excursions = dict(_excursions(run, diagonal))
        for left, right in excursions.items():
            for j in range(left + 1, right):
                flags[run[j][0]] = _JUMP
        if len(excursions) < 2:
            continue
        for i, (index, ticks, xy) in enumerate(run):
            if index in flags:
                continue
            neighbors = range(max(0, i - 32), min(len(run), i + 33))
            count = 0
            close = set()
            for j in neighbors:
                if 2 * abs(run[j][1] - ticks) <= den:
                    count += 1
                    if dist(xy, run[j][2]) <= .005 * diagonal:
                        close.add(j)
            if (len(close) >= 8 and 3 * len(close) >= 2 * count
                    and 5 * (run[max(close)][1] - run[min(close)][1]) >= 2 * den
                    and sum(excursions.get(j) in close for j in close) >= 2):
                flags[index] = _CLUSTER
    return flags
