"""Synthetic geometry checks plus optional local development video regressions."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

from src.plugins.vision.court_lines import CourtTracker, detect_court, iter_courts


def court_image():
    # Synthetic fixture. Coordinates and lines are independent of the detector.
    image = np.full((600, 960, 3), (95, 100, 18), np.uint8)
    corners = np.float32([[95, 550], [870, 545], [607, 149], [350, 150]])
    units = np.float32([[0, 0], [1, 0], [1, 1], [0, 1]])
    projection = cv2.getPerspectiveTransform(units, corners)

    def mark(a, b):
        start, stop = cv2.perspectiveTransform(np.float32([[a, b]]), projection)[0]
        cv2.line(image, start.round().astype(int), stop.round().astype(int), (240, 245, 245), 3)

    for x in [0, .46/6.1, 5.64/6.1, 1]:
        mark((x, 0), (x, 1))
    for y in [0, .76, 4.72, 8.68, 12.64, 13.4]:
        mark((0, y/13.4), (1, y/13.4))
    mark((.5, 0), (.5, 4.72/13.4))
    mark((.5, 8.68/13.4), (.5, 1))
    return image, [dict(court=c.tolist(), pixel=p.tolist()) for c, p in zip(units, corners)]


def pixels(result, court):
    return cv2.perspectiveTransform(np.float32([court]), np.linalg.inv(result["H"]))[0]


class CourtLineTest(unittest.TestCase):
    def test_synthetic_rear_court_and_occlusion(self):
        image, controls = court_image()
        image[290:405, 170:430] = 25
        result = detect_court(image)
        self.assertEqual(result["status"], "candidate", result["reason"])
        self.assertFalse(result["verified"])
        self.assertGreater(len(result["visible_lines"]), 5)
        self.assertTrue(result["inferred_lines"])
        self.assertGreaterEqual(len(result["matches"]), 4)
        estimated = pixels(result, [p["court"] for p in controls])
        np.testing.assert_allclose(estimated, [p["pixel"] for p in controls], atol=10)
        json.dumps(result, allow_nan=False)

    def test_partial_frame_manual_mapping_and_sar_are_in_encoded_pixels(self):
        image, controls = court_image()
        partial = image[:475, 190:800]
        transform = cv2.getPerspectiveTransform(np.float32([p["court"] for p in controls]),
                                               np.float32([p["pixel"] for p in controls]) - np.float32([190, 0]))
        court = [[0, 1], [1, 1], [1, .35], [0, .35]]
        matches = [dict(court=c, pixel=p.tolist()) for c, p in zip(
            court, cv2.perspectiveTransform(np.float32([court]), transform)[0])]
        result = detect_court(partial, matches, sar=619/848)
        self.assertEqual(result["status"], "manual")
        np.testing.assert_allclose(pixels(result, [[0, 0], [1, 0]]), [[-95, 550], [680, 545]], atol=.1)
        self.assertLess(abs(cv2.contourArea(np.float32(result["coverage"]))), 1)
        for key in ["visible_lines", "inferred_lines"]:
            for line in result[key]:
                for u, v in line:
                    self.assertTrue(0 <= u < 610 and 0 <= v < 475)

    def test_manual_local_frustum_does_not_mirror_behind_camera(self):
        # Denominator y - 0.4 crosses the court. Only the far end projects in front.
        projection=np.array([[300.,320.,-278.],[0.,70.,70.],[0.,1.,-.4]])
        controls=np.float64([[.1,1],[.9,1],[.3,.7],[.7,.7]])
        points=cv2.perspectiveTransform(controls[None],projection)[0]
        pairs=[dict(court=c,pixel=p) for c,p in zip(controls,points)]
        result=detect_court(np.zeros((480,640,3),np.uint8),pairs)
        self.assertEqual(result["status"],"manual")
        self.assertTrue(result["local_only"])
        self.assertFalse(result["verified"])
        self.assertTrue(all(y>.4 for x,y in result["coverage"]))
        self.assertTrue(result["inferred_lines"])
        for segment in result["inferred_lines"]:
            for x,y in segment:
                self.assertTrue(0<=x<640 and 0<=y<480)
                self.assertGreaterEqual(y,230)

    def test_reject_unstructured_scene_and_bad_controls(self):
        image, controls = court_image()
        blank = np.full_like(image, 50)
        for x in range(60, 900, 80):
            cv2.line(blank, (x, 0), (x, 599), (255, 255, 255), 5)
        singular = [dict(court=[i*.2, 0], pixel=[i*45, 125]) for i in range(4)]
        for data in ([], controls[:2], [controls[0]]*4, singular, [{"court": [0, 1]}],
                     [{"court": [0, 1, .3], "pixel": [125, 125]}]):
            result = detect_court(blank, data)
            self.assertEqual(result["status"], "unavailable")
            self.assertIsNone(result["H"])
            self.assertTrue(result["reason"])
            self.assertEqual(result["inferred_lines"], [])

    def test_sparse_correction_constrains_candidate_instead_of_ignoring_it(self):
        image, controls = court_image()
        self.assertEqual(detect_court(image, controls[:1])["status"], "candidate")
        wrong_orientation = [dict(court=[1, 1], pixel=controls[0]["pixel"])]
        self.assertIsNone(detect_court(image, wrong_orientation)["H"])

    def test_rotation_sar_and_decode_limit(self):
        image, controls = court_image()
        frames = [dict(frame_index=i, pts=101+i*17, t_ms=round(i*17/3)) for i in range(4)]
        with patch("src.plugins.vision.court_lines.cv2.VideoCapture") as capture:
            stream = capture.return_value
            stream.read.return_value = True, cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
            rows = list(iter_courts("fixture", frames[:2], rotation=90, sar=1.25, corrections={0: controls}))
            self.assertEqual(stream.read.call_count, 2)
            stream.release.assert_called_once()
        self.assertEqual([(r["pts"], r["status"]) for r in rows], [(101, "manual"), (118, "manual")])
        np.testing.assert_allclose(pixels(rows[-1], [[0, 0], [1, 0]]), [[95, 550], [870, 545]], atol=.1)

    def test_motion_and_cut_drop_old_projection_keep_pts_and_explicit_recovery(self):
        image, controls = court_image()
        tracker = CourtTracker()

        def apply(i, im, pairs=()):
            return tracker.update(im, dict(frame_index=i, pts=130+i*13, t_ms=i*23), pairs)

        first = apply(0, image, controls)
        stable = apply(1, image)
        self.assertTrue(first["changed"])
        self.assertFalse(stable["changed"])
        self.assertEqual((stable["frame_index"], stable["pts"], stable["t_ms"]), (1, 143, 23))
        shifted = cv2.warpAffine(image, np.float32([[1, 0, 35], [0, 1, 17]]), (960, 600))
        moved = apply(2, shifted)
        self.assertTrue(moved["changed"])
        self.assertNotEqual(moved["H"], first["H"])
        cut = apply(3, np.zeros_like(image))
        self.assertIsNone(cut["H"])
        self.assertEqual(apply(4, image, controls)["status"], "manual")
        zoom = cv2.warpAffine(image, cv2.getRotationMatrix2D((480, 300), 0, 1.2), (960, 600))
        self.assertIsNone(apply(5, zoom)["H"])
        self.assertEqual(apply(11, image)["status"], "candidate")

    def test_local_oblique_adjacent_courts_require_manual_orientation(self):
        source = Path("local-data/shot-review/holdout/bern.webm")
        if not source.is_file():
            self.skipTest("requires authorized oblique development video")
        frame = dict(frame_index=0, pts=3, t_ms=0)
        result = next(iter_courts(source, [frame], sar=619/848))
        self.assertEqual(result["status"], "unavailable")
        self.assertIsNone(result["H"])

    def test_local_development_rear_video_slice_and_hidden_baseline(self):
        source = Path("src/tests/vision/local-data/drone-study/BD12-r19-alt.mp4")
        if not source.is_file():
            self.skipTest("requires authorized BD12 development video")
        frames = [dict(frame_index=i, pts=t, t_ms=round(t*1000/600)) for i, t in enumerate([0, 20, 40])]
        rows = list(iter_courts(source, frames))
        self.assertEqual([r["pts"] for r in rows], [0, 20, 40])
        self.assertEqual(rows[0]["status"], "candidate", rows[0]["reason"])
        cap = cv2.VideoCapture(str(source))
        try:
            ok, image = cap.read()
            self.assertTrue(ok)
        finally:
            cap.release()
        hidden = image[:1830].copy()
        hidden[820:1180, 1400:2120] = 0
        result = detect_court(hidden)
        self.assertEqual(result["status"], "candidate", result["reason"])
        actual = pixels(result, [[0, 0], [1, 0]])
        np.testing.assert_allclose(actual, [[432, 1983], [3378, 1956]], atol=80)


if __name__ == "__main__":
    unittest.main()
