from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np

from src.packages.contracts import check
from src.plugins.vision.detection import Detection, HOGPersonDetector
from src.plugins.vision.provider import CropRecovery, OpenCVVisionProvider, clipped_bbox, refine_far_pair


class StubDetector:
    version = "test-stub-v1"
    score_kind = "model_ranking_score"

    def detect(self, _):
        return [Detection((1, 2, 8, 15), 0.6), Detection((-3, 4, 10, 18), 0.7),
                Detection((22, 5, 30, 15), 0.8)]


class ProviderTest(unittest.TestCase):
    def setUp(self):
        self.media = {"id": "video", "width_px": 20, "height_px": 20,
                      "license_state": "authorized", "state": "READY"}
        self.frame = {"frame_id": "frame11", "media_id": "video", "frame_index": 11,
                      "pts": 346, "time_base_num": 1, "time_base_den": 1000, "t_ms": 334}

    def analyze(self, detector, **changes):
        args = {"path": Path("unused.mp4"), "media": self.media, "frames": [self.frame],
                "calibration": None, "config": {}, "cancelled": lambda: False}
        args.update(changes)
        return list(OpenCVVisionProvider(detector).analyze(**args))

    def test_observation_references_source_frame_and_never_claims_permanent_identity(self):
        image = np.zeros((20, 20, 3), dtype=np.uint8)
        with patch("src.plugins.vision.provider.decode_frames", return_value=[(self.frame, image)]):
            results = self.analyze(StubDetector())
        for candidate in results:
            check("Observation", candidate)
            self.assertEqual((candidate["frame_id"], candidate["t_ms"]), ("frame11", 334))
            self.assertEqual(candidate["source"], "model")
            self.assertIsNone(candidate["player_id"])
        complete, clipped = results
        self.assertEqual(complete["foot_px"], [4.5, 15.0])
        self.assertEqual(complete["score"], 0.6)
        self.assertEqual(clipped["bbox"], [0.0, 4.0, 10.0, 18.0])
        self.assertIsNone(clipped["foot_px"])

    def test_keeps_simulated_source_and_raw_margins_out_of_score(self):
        image = np.zeros((20, 20, 3), dtype=np.uint8)
        detector = StubDetector()
        detector.score_kind = "raw_svm_margin"
        self.media["license_state"] = "synthetic"
        with patch("src.plugins.vision.provider.decode_frames", return_value=[(self.frame, image)]):
            results = self.analyze(detector)
        self.assertTrue(all(row["source"] == "simulated" and row["score"] is None for row in results))

    def test_unready_media_and_invalid_intervals_are_rejected(self):
        with self.assertRaises(ValueError):
            self.analyze(StubDetector(), config={"interval_ms": -1})
        self.media["state"] = "PROBING"
        with self.assertRaises(ValueError):
            self.analyze(StubDetector())

    def test_crop_requires_current_pixels_and_rejects_duplicate_or_multiple_matches(self):
        image = np.zeros((500, 500, 3), dtype=np.uint8)
        box = (100, 100, 150, 200)
        detection = Detection((100, 80, 150, 180), .72)
        detector = StubDetector()
        for replies in ([], [detection, detection], [Detection((1, 80, 150, 180), .85)]):
            detector.detect = lambda _, replies=replies: replies
            self.assertIsNone(CropRecovery.search(detector, image, box, []))
        detector.detect = lambda _: [detection]
        new = CropRecovery.search(detector, image, box, [])
        self.assertEqual(new.bbox, box)
        self.assertIsNone(CropRecovery.search(detector, image, box, [new]))

    def test_far_pair_requires_two_crops_and_retains_original_box_for_review(self):
        blank = np.zeros((500, 500, 3), dtype=np.uint8)
        merged = Detection((120, 50, 200, 200), .72)
        existing = [merged, Detection((70, 160, 140, 340), .7), Detection((240, 160, 320, 350), .8)]
        first = [Detection((117, 54, 151, 167), .85), Detection((158, 60, 199, 200), .72)]
        with patch("src.plugins.vision.provider.far_crop", side_effect=[first, first[:1]]):
            selected, extra = refine_far_pair(StubDetector(), blank, existing, lambda: False)
            self.assertEqual((selected, extra), (existing, []))
        with patch("src.plugins.vision.provider.far_crop", side_effect=[first, first]):
            selected, extra = refine_far_pair(StubDetector(), blank, existing, lambda: False)
            self.assertEqual(extra, first)
            self.assertNotIn(merged, selected)
            self.assertIn(merged, existing)

    def test_cancels_before_yield_and_can_construct_real_hog(self):
        blank = np.zeros((144, 80, 3), dtype=np.uint8)
        self.assertEqual(HOGPersonDetector().detect(blank), [])
        with patch("src.plugins.vision.provider.decode_frames", return_value=[(self.frame, blank)]):
            self.assertEqual(self.analyze(StubDetector(), cancelled=lambda: True), [])
        self.assertIsNone(clipped_bbox((30, 0, 40, 10), 20, 20))
        self.assertIsNone(clipped_bbox((float("nan"), 0, 5, 10), 20, 20))
