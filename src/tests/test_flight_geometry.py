"""Synthetic projection checks. These do not validate real shuttle heights."""
from math import cos, exp, sin
from unittest import TestCase

import numpy as np

from src.packages.geometry.flight import approximate_camera, estimate


SIZE = (1920, 1080)
START = [.34, .15, .23]
END = [.64, .82, .27]


def synthetic_camera():
    # A pinhole camera centered behind the near baseline, looking down at the net.
    c, s = cos(.37), sin(.37)
    rotation = np.array([[1, 0, 0], [0, -s, -c], [0, c, -s]])
    center = np.array([3.05, -6., 5.])
    intrinsic = np.array([[1300, 0, 960], [0, 1300, 540], [0, 0, 1]])
    matrix = intrinsic @ np.column_stack((rotation, -rotation @ center))
    ground = matrix[:, [0, 1, 3]]
    return matrix, dict(state="ACCEPTED", H=np.linalg.inv(ground).tolist())


def position(t):
    # Known horizontal slowdown and lift, independent of the implementation.
    distance = (1 - exp(-1.6 * t)) / (1 - exp(-1.6))
    x, y, z = [(1 - distance) * a + distance * b for a, b in zip(START, END)]
    return [x, y, z + 1.25 * (distance - t)]


class FlightGeometryTest(TestCase):
    def setUp(self):
        matrix, calibration = synthetic_camera()
        self.camera = approximate_camera(calibration, *SIZE)
        self.assertIsNotNone(self.camera)
        ticks = [0, 800, 1750, 3850, 3850, 6973, 7800, 9978, 13000, 16450, 20567, 24123, 24832, 26783, 27000]
        self.frames = []
        self.evidence = {}
        self.expected = []
        for i, tick in enumerate(ticks):
            index = i + 61
            self.frames.append(dict(frame_index=index, pts=tick + 75000, time_base_num=1,
                                    time_base_den=30000, t_ms=2100 + round(tick / 30)))
            point = position(tick / ticks[-1])
            self.expected.append(point)
            pixel = matrix @ [point[0] * 6.1, point[1] * 13.4, point[2] * 6.1, 1.]
            self.evidence[index] = dict(pixel=(pixel[:2] / pixel[2]).tolist(),
                                        source="manual" if i in (0, 2, 8, 14) else "model")

    def test_robust_image_fit_preserves_vfr_and_exact_anchors(self):
        self.evidence[68]["pixel"] = [55, 980]  # isolated detector jump
        result = estimate(START, END, self.frames, self.evidence, self.camera, SIZE)
        self.assertEqual(result["method"], "image_fit")
        self.assertEqual(result["evidence_count"], 11)  # omit contact windows
        self.assertEqual(result["manual_count"], 2)
        self.assertEqual(result["inlier_count"], 10)
        self.assertEqual(result["median_error_px"], 0)
        samples = result["samples"]
        self.assertEqual(samples[0]["point"], START)
        self.assertEqual(samples[-1]["point"], END)
        self.assertEqual(samples[3]["point"], samples[4]["point"])
        for key in ("frame_index", "t_ms"):
            self.assertEqual([p[key] for p in samples], [f[key] for f in self.frames])
        np.testing.assert_allclose([p["point"] for p in samples], self.expected, atol=1e-10)

    def test_rejected_and_degenerate_calibrations_cannot_enable_image_fit(self):
        _, calibration = synthetic_camera()
        for candidate in (None, dict(calibration, state="INVALID"),
                          dict(calibration, H=np.zeros((3, 3)).tolist()),
                          dict(calibration, H=np.eye(3).tolist())):
            with self.subTest(calibration=candidate):
                self.assertIsNone(approximate_camera(candidate, *SIZE))

    def test_missing_camera_or_sparse_evidence_uses_only_anchors(self):
        baseline = estimate(START, END, self.frames, {}, None, SIZE)
        sparse = {i: self.evidence[i] for i in (66, 67, 69)}
        for camera, evidence, count in ((None, self.evidence, 11), (self.camera, sparse, 3)):
            with self.subTest(count=count):
                result = estimate(START, END, self.frames, evidence, camera, SIZE)
                self.assertEqual(result["method"], "anchor_estimate")
                self.assertEqual(result["evidence_count"], count)
                self.assertIsNone(result["inlier_count"])
                self.assertIsNone(result["median_error_px"])
                self.assertEqual(result["samples"], baseline["samples"])

    def test_duplicate_or_long_contact_interval_has_no_trajectory(self):
        start = self.frames[0]
        for ticks in (0, 120001):  # duplicate or one original time-base tick over four seconds
            with self.subTest(ticks=ticks):
                end = dict(self.frames[-1], pts=start["pts"] + ticks, t_ms=start["t_ms"] + round(ticks / 30))
                self.assertIsNone(estimate(START, END, [start, end], {}, self.camera, SIZE))

    def test_repeated_pts_are_not_independent_fitting_evidence(self):
        evidence = {i:self.evidence[i] for i in (63,64,65,66)}
        result = estimate(START, END, self.frames, evidence, self.camera, SIZE)
        self.assertEqual(result["method"], "anchor_estimate")

    def test_image_fit_must_not_go_through_the_net(self):
        frames = [dict(self.frames[0], frame_index=i, pts=75000+i*300, t_ms=i*10) for i in range(101)]
        observations = {}
        for i in range(101):
            x, y, _ = position(i/100)
            projection = self.camera @ [x,y,.1,1.]
            observations[i] = dict(pixel=(projection[:2]/projection[2]).tolist(), source="model")
        result = estimate([*START[:2],.1], [*END[:2],.1], frames, observations, self.camera, SIZE)
        crossing = min(result["samples"], key=lambda s:abs(s["point"][1]-.5))
        self.assertGreater(crossing["point"][2], .254)
