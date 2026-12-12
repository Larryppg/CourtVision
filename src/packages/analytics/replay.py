from collections import defaultdict
from math import ceil, dist, fsum

from src.packages.geometry.court import COURT

WIDTH = COURT["width_m"]
LENGTH = COURT["length_m"]
NET = COURT["net_y_m"]
CELL = .25


def _cells(half):
    low = 0 if half == "near" else NET
    high = low + NET
    for ix in range(ceil(WIDTH / CELL)):
        x = ix * CELL
        dx = min(CELL, WIDTH - x)
        for iy in range(ceil(NET / CELL)):
            y = low + iy * CELL
            dy = min(CELL, high - y)
            yield (x + dx / 2, y + dy / 2), dx * dy


def _footprint(positions, radius, half):
    if not positions:
        return {}
    return {center: (area, hits) for center, area in _cells(half)
            if (hits := sum(dist(center, p) <= radius for p in positions))}


def _fraction(areas):
    return min(1., fsum(areas) / (WIDTH * NET))


def _summary(footprint):
    union = _fraction(area for area, _ in footprint.values())
    overlap = _fraction(area for area, count in footprint.values() if count > 1)
    return dict(union=union, overlap=overlap, gap=1 - union)


def reachability(positions, speed, window, half):
    return _summary(_footprint(positions, speed * window, half)) if positions else None


def tactics(branch, players, samples, target=None, *, near_team="A"):
    teams = {p["id"]: p["team"] for p in players}
    owners = {teams[p["player_id"]] for p in branch["positions"]}
    # A correction to the rally orientation never changes the players a plan belongs to.
    far_team = "B" if near_team == "A" else "A"
    team = next(iter(owners)) if len(owners) == 1 else (near_team if branch["half"] == "near" else far_team)
    half = "near" if team == near_team else "far"
    ids = {p["id"] for p in players if p["team"] == team}
    speed, window = branch["speed_m_s"], branch["window_s"]
    proposed = {p["player_id"]: p["xy_m"] for p in branch["positions"] if p["player_id"] in ids}
    actual = {p["player_id"]: p["xy_m"] for p in samples if p["player_id"] in ids
              and p["t_ms"] == branch["t_ms"] and p["state"] == "observed" and p["xy_m"]}
    before = _footprint(actual.values(), speed * window, half)
    after = _footprint(proposed.values(), speed * window, half)
    assumption = _summary(after) if proposed else None
    difference = None
    if actual and actual.keys() == proposed.keys():
        difference = dict(gained=_fraction(after[k][0] for k in after.keys() - before.keys()),
                          lost=_fraction(before[k][0] for k in before.keys() - after.keys()),
                          overlap=assumption["overlap"])
    arrival = None
    if target is not None:
        arrival = {player: dist(point, target) / speed if speed else (0 if point == target else None)
                   for player, point in proposed.items()}
    return dict(assumption=assumption, actual=_summary(before) if actual else None, difference=difference,
                team=team, near_team=near_team, actual_count=len(actual), proposed_count=len(proposed),
                target_arrival_s=arrival, speed_m_s=speed, window_s=window, half=half)


def analytics(samples, players, start, end):
    grid = range(start, end + 1, 100)
    grouped = defaultdict(list)
    for point in samples:
        if start <= point["t_ms"] <= end:
            grouped[point["player_id"]].append(point)

    output = []
    simultaneous = defaultdict(dict)
    for player in players:
        points = sorted(grouped[player["id"]], key=lambda p: p["t_ms"])
        bins = defaultdict(int)
        dwell = defaultdict(int)
        matched = {}
        for p in points:
            if p["xy_m"] is None:
                continue
            x, y = p["xy_m"]
            key = (round((p["t_ms"] - start) / 100) * 100 + start)
            if key in grid:
                rank = (p["state"] != "observed", abs(key - p["t_ms"]))
                if key not in matched or rank < matched[key][0]:
                    matched[key] = rank, p
            if p["state"] == "observed":
                simultaneous[p["t_ms"]][player["id"]] = p["xy_m"]
                if 0 <= x <= WIDTH and 0 <= y <= LENGTH:
                    bins[f"{min(ceil(WIDTH / CELL) - 1, int(x / CELL))},{min(ceil(LENGTH / CELL) - 1, int(y / CELL))}"] += 1
        measured = sum(p["state"] == "observed" for _, p in matched.values())
        estimated = len(matched) - measured
        distance_m = estimated_distance = None
        direct = [p for p in points if p["state"] != "interpolated"]
        for first, second in zip(direct, direct[1:]):
            delta = second["t_ms"] - first["t_ms"]
            if not 0 < delta <= 500 or first["xy_m"] is None or second["xy_m"] is None:
                continue
            if first["calibration_id"] != second["calibration_id"]:
                continue
            step = dist(first["xy_m"], second["xy_m"])
            if step > 8 * delta / 1000:
                continue
            distance_m = (distance_m or 0) + step
            x, y = first["xy_m"]
            if 0 <= x <= WIDTH and 0 <= y <= LENGTH:
                dwell[f"{min(ceil(WIDTH / CELL) - 1, int(x / CELL))},{min(ceil(LENGTH / CELL) - 1, int(y / CELL))}"] += delta
        for first, second in zip(points, points[1:]):
            if ("interpolated" in (first["state"], second["state"])
                    and first["xy_m"] is not None and second["xy_m"] is not None
                    and first["calibration_id"] == second["calibration_id"]):
                estimated_distance = (estimated_distance or 0) + dist(first["xy_m"], second["xy_m"])
        output.append(dict(player_id=player["id"], measured=measured, estimated=estimated,
                           missing=len(grid) - len(matched), coverage=measured / len(grid),
                           distance_m=distance_m, estimated_distance_m=estimated_distance,
                           point_bins=dict(bins), dwell_bins=dict(dwell) or None))
    spacing = []
    for t_ms, positions in simultaneous.items():
        for team in ("A", "B"):
            pair = [positions[p["id"]] for p in players if p["team"] == team and p["id"] in positions]
            if len(pair) == 2:
                spacing.append(dict(team=team, t_ms=t_ms, distance_m=dist(*pair)))
    coverage = {key: sum(player[key] for player in output) for key in ("measured", "estimated", "missing")}
    coverage["expected"] = len(grid) * len(players)
    return dict(players=output, coverage=coverage, partner_spacing=sorted(spacing, key=lambda p: (p["t_ms"], p["team"])))
