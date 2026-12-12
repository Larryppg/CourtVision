"""Fit two source clocks against independently selected common events."""

from dataclasses import dataclass
from fractions import Fraction
from math import isfinite


@dataclass(frozen=True)
class SyncEvent:
    event_id: str
    camera_ms: int
    reference_ms: int


@dataclass(frozen=True)
class SyncResult:
    scale: float
    offset_ms: float
    fit_residuals_ms: tuple[float, ...]
    check_residuals_ms: tuple[float, ...]
    limit_ms: float

    @property
    def accepted(self):
        return max(map(abs, self.check_residuals_ms)) <= self.limit_ms

    def to_reference_ms(self, camera_ms: int) -> float:
        if not self.accepted:
            raise ValueError("independent synchronization check failed")
        if type(camera_ms) is not int or camera_ms < 0:
            raise ValueError("camera time must be a nonnegative integer")
        return self.scale * camera_ms + self.offset_ms


def fit_sync(fit_events, check_events, *, reference_frame_interval_ms, camera_frame_interval_ms):
    """Fit t_ref = a*t_cam+b, then check held-out events at two slower-frame intervals."""
    fit = tuple(fit_events)
    checks = tuple(check_events)
    if len(fit) < 2 or not checks:
        raise ValueError("at least two fit events and one independent check event are required")
    intervals = reference_frame_interval_ms, camera_frame_interval_ms
    if any(not isfinite(interval) or interval <= 0 for interval in intervals):
        raise ValueError("frame intervals must be finite and positive")

    events = fit + checks
    if any(not isinstance(row.event_id, str) or not row.event_id.strip()
           or type(row.camera_ms) is not int or row.camera_ms < 0
           or type(row.reference_ms) is not int or row.reference_ms < 0 for row in events):
        raise ValueError("events must have nonempty labels and nonnegative source timestamps")
    if len({row.event_id for row in events}) != len(events):
        raise ValueError("fit and check event IDs must be distinct")
    if len({row.camera_ms for row in events}) != len(events) or len({row.reference_ms for row in events}) != len(events):
        raise ValueError("each event must use a distinct frame time in both recordings")

    by_camera = sorted(fit, key=lambda row: row.camera_ms)
    if any(before.reference_ms >= after.reference_ms for before, after in zip(by_camera, by_camera[1:])):
        raise ValueError("fit events disagree on chronological order")
    count = len(fit)
    sum_camera = sum(row.camera_ms for row in fit)
    sum_reference = sum(row.reference_ms for row in fit)
    numerator = count * sum(row.camera_ms * row.reference_ms for row in fit) - sum_camera * sum_reference
    denominator = count * sum(row.camera_ms**2 for row in fit) - sum_camera**2
    if denominator <= 0:
        raise ValueError("fit events do not span distinct times")
    scale = Fraction(numerator, denominator)
    offset = (sum_reference - scale * sum_camera) / count
    fit_residuals = tuple(float(scale * row.camera_ms + offset - row.reference_ms) for row in fit)
    check_residuals = tuple(float(scale * row.camera_ms + offset - row.reference_ms) for row in checks)
    return SyncResult(float(scale), float(offset), fit_residuals, check_residuals, 2 * max(intervals))
