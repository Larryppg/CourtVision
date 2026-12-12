"""Dimensionless shuttle visualization, constrained by two human contact estimates.

The trajectory is a hypothesis even when it also fits image evidence. Ground
coordinates alone cannot supply height. No estimated point is a track sample.
"""
from math import hypot

import numpy as np

from src.packages.geometry.court import COURT


def approximate_camera(calibration, width, height):
    """Assume centered principal point and square pixels, reject ill-conditioned views."""
    if not calibration or calibration["state"] != "ACCEPTED" or not calibration.get("H"):
        return None
    try:
        ground = np.linalg.inv(np.asarray(calibration["H"], dtype=float))
    except (ValueError, np.linalg.LinAlgError):
        return None
    if abs(ground[2, 2]) < 1e-9:
        return None
    ground /= ground[2, 2]
    # Solve both orthogonality and equal axis length for f². A front-facing
    # baseline has a vanishing point at infinity, so either constraint may vanish.
    center = np.array([[1, 0, -width/2], [0, 1, -height/2], [0, 0, 1]])
    a, b = (center @ ground[:, :2]).T
    eq = np.array([2*a[2]*b[2], a[2]**2 - b[2]**2])
    rhs = np.array([-2*a[:2] @ b[:2], b[:2] @ b[:2] - a[:2] @ a[:2]])
    if eq @ eq < 1e-12:
        return None
    f2 = (eq @ rhs) / (eq @ eq)
    if not (.1*width)**2 < f2 < (10*width)**2:
        return None
    intrinsic = np.array([[np.sqrt(f2), 0, width/2], [0, np.sqrt(f2), height/2], [0, 0, 1]])
    x, y = np.linalg.solve(intrinsic, ground[:, :2]).T
    scale = np.linalg.norm(x)
    if (scale < 1e-9 or abs(x @ y) > .08*scale**2
            or abs(np.linalg.norm(y)/scale - 1) > .08):
        return None
    w, length = COURT["width_m"], COURT["length_m"]
    vertical = intrinsic @ (np.cross(x, y) / scale)
    camera = np.column_stack((w*ground[:, 0], length*ground[:, 1], w*vertical, ground[:, 2]))
    if np.linalg.det(camera[:, [0, 1, 3]]) >= 0 or not np.isfinite(camera).all():
        return None
    return camera


def basis(u, drag):
    """Linear-drag horizontal progress, plus vertical sag relative to the chord."""
    progress = np.expm1(-drag*u) / np.expm1(-drag)
    return progress, progress-u


def _net_lift(a, delta, drag):
    """Minimum coefficient to clear the rendered net when the ends straddle it."""
    if (a[1]-.5)*(a[1]+delta[1]-.5) >= 0:
        return 0.
    fraction = (.5-a[1])/delta[1]
    when = -np.log1p(fraction*np.expm1(-drag))/drag
    chord = a[2] + fraction*delta[2]
    return max(0., (.272-chord)/max(1e-8, fraction-when))


def _fit(a, delta, times, pixels, camera, diagonal):
    # For a fixed drag the vertical coefficient is a 1-D linear solve in
    # homogeneous image coordinates. Use the median to resist detector jumps.
    if camera is None or len(np.unique(times)) < 4:
        return None
    best = None
    vertical = camera[:, 2]
    offset = vertical[:2] - pixels*vertical[2]
    for drag in np.linspace(.2, 4.0, 20):
        progress, shape = basis(times, drag)
        line = a + progress[:, None]*delta
        projected = line @ camera[:, :3].T + camera[:, 3]
        error = pixels*projected[:, 2:] - projected[:, :2]
        denominator = shape * (offset*offset).sum(axis=1)
        valid = denominator > 1e-6
        if valid.sum() < 4:
            continue
        lift = float(np.median((offset*error).sum(axis=1)[valid] / denominator[valid]))
        if lift < _net_lift(a, delta, drag) or lift * shape.max() > 1.6:
            continue
        predicted = projected + (shape*lift)[:, None]*vertical
        if (predicted[:, 2] <= 1e-6).any():
            continue
        residual = np.linalg.norm(predicted[:, :2]/predicted[:, 2:] - pixels, axis=1)
        inliers = residual <= .025*diagonal
        if inliers.sum() < .6*len(times) or len(np.unique(times[inliers])) < 4:
            continue
        cost = np.minimum(residual, .04*diagonal).mean()
        if best is None or cost < best[0]:
            best = cost, float(drag), lift, int(inliers.sum()), float(np.median(residual))
    return best


def estimate(start, end, frames, evidence, camera, dimensions):
    """Sample at the media's actual presentation timestamps, including duplicates."""
    a, b = np.array(start, dtype=float), np.array(end, dtype=float)
    delta = b - a
    ticks = np.array([f["pts"] - frames[0]["pts"] for f in frames], dtype=float)
    seconds = ticks[-1] * frames[0]["time_base_num"] / frames[0]["time_base_den"]
    if not 0 < seconds <= 4:
        return None
    u = ticks / ticks[-1]
    seen = [(t, evidence[f["frame_index"]]) for t, f in zip(u, frames)
            if .05 < t < .95 and f["frame_index"] in evidence]
    fit = _fit(a, delta, np.array([t for t, _ in seen]),
               np.array([p["pixel"] for _, p in seen]), camera, hypot(*dimensions))
    if fit:
        _, drag, lift, count, median = fit
    else:
        # A conservative visual prior in units of court width. No pixel-to-floor
        # projection is applied to the shuttle. Opposite halves imply a clearance.
        drag = min(3.0, 1.5*seconds)
        lift = max(1.61*seconds**2/drag, _net_lift(a, delta, drag))
        count = median = None
    progress, shape = basis(u, drag)
    points = a + progress[:, None]*delta
    points[:, 2] += lift*shape
    if not np.isfinite(points).all() or points[:, 2].max() > 2 or lift*drag > 20:
        return None
    points[0], points[-1] = a, b
    return dict(method="image_fit" if fit else "anchor_estimate",
                evidence_count=len(seen), manual_count=sum(p["source"] == "manual" for _, p in seen),
                inlier_count=count, median_error_px=round(median, 2) if fit else None,
                samples=[dict(frame_index=f["frame_index"], t_ms=f["t_ms"], point=point)
                         for f, point in zip(frames, points.tolist(), strict=True)])
