from collections import defaultdict
from math import dist

import cv2
import numpy as np

from src.packages.contracts import check
from src.packages.session_core.store import invalid

COURT = dict(id="badminton-doubles", width_m=6.1, length_m=13.4, net_y_m=6.7, team_size=2)


def project(matrix, pixel):
    x, y = pixel
    a, b, c = (sum(value * coefficient for value, coefficient in zip((x, y, 1), row)) for row in matrix)
    if abs(c) < 1e-9 or not np.isfinite([a, b, c]).all():
        return None
    point = [a / c, b / c]
    return point if np.isfinite(point).all() else None


def build_calibration(calibration, media):
    check("Calibration", calibration)
    fit, independent = calibration["fit_points"], calibration["check_points"]
    if len(fit) > 40 or len(independent) > 40:
        raise invalid("每组最多支持 40 个地面点")
    sets = []
    for pairs in (fit, independent):
        pixels, ground = set(), set()
        for pair in pairs:
            pixel, court = tuple(pair["pixel"]), tuple(pair["court_m"])
            if not (0 <= pixel[0] < media["width_px"] and 0 <= pixel[1] < media["height_px"]):
                raise invalid("标定像素超出画面")
            if not (0 <= court[0] <= COURT["width_m"] and 0 <= court[1] <= COURT["length_m"]):
                raise invalid("标定点须在球场地面")
            if pixel in pixels or court in ground:
                raise invalid("标定点不能重复")
            ground.add(court)
            pixels.add(pixel)
        sets.append((ground, pixels))
    if sets[0][0] & sets[1][0] or sets[0][1] & sets[1][1]:
        raise invalid("独立检查点不能参与拟合")
    if len(fit) < 6:
        raise invalid("至少需要 6 个分散的拟合交点")
    ground = np.array([pair["court_m"] for pair in fit], dtype=np.float64)
    image = np.array([pair["pixel"] for pair in fit], dtype=np.float64)
    transform, inliers = cv2.findHomography(ground, image, cv2.RANSAC, 5)
    if transform is None or inliers is None:
        return {**calibration, "state": "FAILED"}
    quadrants = {(x >= COURT["width_m"] / 2, y >= COURT["net_y_m"])
                 for (x, y), valid in zip(ground, inliers.ravel()) if valid}
    if len(quadrants) < 4 or abs(np.linalg.det(transform)) < 1e-12:
        return {**calibration, "state": "FAILED"}
    matrix = np.linalg.inv(transform).tolist()
    if len(independent) < 6:
        return calibration
    estimates = [project(matrix, p["pixel"]) for p in independent]
    if any(point is None for point in estimates):
        return {**calibration, "state": "FAILED"}
    errors = [dist(estimate, p["court_m"]) for estimate, p in zip(estimates, independent)]
    p95 = float(np.percentile(errors, 95))
    return {**calibration, "H": matrix if p95 <= .4 else None, "p95_m": p95,
            "state": "ACCEPTED" if p95 <= .4 else "FAILED"}


def revision_samples(observations, calibrations):
    accepted = {entry["id"]: entry for entry in calibrations if entry["state"] == "ACCEPTED"}
    by_player = defaultdict(dict)
    for item in observations:
        calibration = accepted.get(item["calibration_id"])
        if not calibration:
            continue
        t_ms = item["t_ms"]
        point = project(calibration["H"], item["foot_px"]) if item["foot_px"] else None
        status = item["state"] if point is not None or item["state"] != "observed" else "missing"
        by_player[item["player_id"]][t_ms] = dict(
            player_id=item["player_id"], t_ms=t_ms, xy_m=point, state=status,
            source=item["source"], score=item["score"], observation_ids=[item["id"]],
            calibration_id=calibration["id"],
        )
    output = []
    for observations_at in by_player.values():
        points = sorted(observations_at.values(), key=lambda p: p["t_ms"])
        output.extend(points)
        for first, second in zip(points, points[1:]):
            delta = second["t_ms"] - first["t_ms"]
            if (not first["xy_m"] or not second["xy_m"] or not 0 < delta <= 500
                    or first["calibration_id"] != second["calibration_id"]
                    or dist(first["xy_m"], second["xy_m"]) > 8 * delta / 1000):
                continue
            for t_ms in range((first["t_ms"] // 100 + 1) * 100, second["t_ms"], 100):
                ratio = (t_ms - first["t_ms"]) / delta
                output.append({**first, "t_ms": t_ms, "state": "interpolated", "source": "interpolated",
                               "xy_m": [a + ratio * (b - a) for a, b in zip(first["xy_m"], second["xy_m"])],
                               "observation_ids": first["observation_ids"] + second["observation_ids"]})
    return sorted(output, key=lambda point: (point["t_ms"], point["player_id"]))
