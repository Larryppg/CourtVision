"""GEN-2 image registration. Local videos are optional and never uploaded."""
import json
from pathlib import Path
import unittest

import cv2
import numpy as np

from src.plugins.vision.court_lines import CourtTracker, iter_courts


def fixture():
    # Distinctive, distributed texture on a fixed background.
    rng = np.random.default_rng(106)
    gray = cv2.GaussianBlur(rng.integers(0, 220, (400, 640), np.uint8), (7, 7), 1.6)
    im = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    corners = [(35, 380), (605, 380), (475, 104), (165, 104)]
    cv2.polylines(im, [np.int32(corners)], True, (250, 250, 250), 3)
    pairs = [dict(court=xy, pixel=p) for xy, p in zip([(0, 0), (1, 0), (1, 1), (0, 1)], corners)]
    return im, pairs


class CourtRecoveryTest(unittest.TestCase):
    def test_partial_stripes_stay_on_their_own_frame_and_never_supply_mapping(self):
        image = np.full((360, 640, 3), (68, 90, 25), np.uint8)
        cv2.line(image, (15, 301), (598, 281), (223, 223, 222), 3)
        cv2.line(image, (180, 355), (379, 211), (223, 223, 222), 3)
        # Isolated horizontal tape near the net, disconnected from floor lines.
        cv2.line(image, (410, 190), (618, 190), (230, 230, 230), 3)
        tracker = CourtTracker()
        row = tracker.update(image, dict(frame_index=0, pts=0, t_ms=0))
        self.assertEqual(row["status"], "unavailable")
        self.assertIsNone(row["H"])
        self.assertGreaterEqual(len(row["raw_lines"]), 2)
        self.assertTrue(all(p[1] > 196 for s in row["raw_lines"] for p in s))
        self.assertFalse(row["inferred_lines"] or row["visible_lines"] or row["matches"])
        next_row = tracker.update(np.zeros_like(image), dict(frame_index=1, pts=20, t_ms=20))
        self.assertFalse(next_row.get("raw_lines"))

    def test_reacquire_after_full_occlusion_without_using_old_projection(self):
        image, points = fixture()
        tracker = CourtTracker()

        def update(i, im, pairs=()):
            return tracker.update(im, dict(frame_index=i, pts=i*40, t_ms=i*40), pairs)

        first = update(0, image, points)
        self.assertEqual(first["status"], "manual")
        for i in range(1, 7):
            self.assertIsNone(update(i, np.zeros_like(image))["H"])
        moved = cv2.warpAffine(image, np.float32([[1, 0, 8], [0, 1, -6]]), (640, 400))
        result = update(7, moved)
        self.assertEqual(result["status"], "manual", result["reason"])
        self.assertFalse(result["verified"])
        self.assertNotEqual(result["H"], first["H"])
        estimated = cv2.perspectiveTransform(np.float64([[[0, 0], [1, 1]]]), np.linalg.inv(result["H"]))[0]
        np.testing.assert_allclose(estimated, [[43, 374], [483, 98]], atol=1.5)

    def test_discontinuity_and_contradictory_manual_points_forget_old_view(self):
        image, points = fixture()
        tracker = CourtTracker()
        def step(i, p=()):
            return tracker.update(image, dict(frame_index=i, pts=i*40, t_ms=i*40), p)
        self.assertEqual(step(0, points)["status"], "manual")
        self.assertNotEqual(step(2)["status"], "manual")
        self.assertEqual(step(3, points)["status"], "manual")
        self.assertIsNone(step(4, [points[0]]*4)["H"])
        self.assertNotEqual(step(5)["status"], "manual")

    def test_low_camera_and_side_manual_control_recovery(self):
        root = Path("local-data/gen-1")
        for key, index in (("B", 11), ("C3", 112)):
            with self.subTest(key=key):
                info = root / "eval-lines" / (key + "-source.json")
                manual = root / "manual" / (key + ".json")
                if not info.is_file() or not manual.is_file():
                    self.skipTest("requires local, authorized GEN-1 data")
                spec = json.loads(info.read_text(encoding="utf-8"))
                source = Path(spec["input"])
                if not source.is_file():
                    self.skipTest("requires local, authorized GEN-1 video")
                points = json.loads(manual.read_text(encoding="utf-8"))["points"]
                rows = list(iter_courts(source, spec["frames"], corrections={0: points}))
                self.assertTrue(any(r["status"] == "manual" for r in rows[index:]))
                for r in rows:
                    if not r["H"]:
                        self.assertFalse(r["inferred_lines"])
                    self.assertFalse(r["verified"])
