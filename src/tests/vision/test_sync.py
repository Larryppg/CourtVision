import unittest

from src.plugins.vision.sync import SyncEvent, fit_sync


class CameraSyncTest(unittest.TestCase):
    """Synthetic protocol cases; these do not measure camera alignment."""

    def fit(self, events, checks):
        return fit_sync(events, checks, reference_frame_interval_ms=1000 / 60,
                        camera_frame_interval_ms=1000 / 25)

    def test_offset_and_slower_camera_gate_includes_boundary(self):
        result = self.fit([SyncEvent("start", 0, 400), SyncEvent("end", 20_000, 20_400)],
                          [SyncEvent("check", 5_000, 5_320)])
        self.assertEqual(result.offset_ms, 400)
        self.assertAlmostEqual(result.limit_ms, 80)
        self.assertAlmostEqual(result.check_residuals_ms[0], 80)
        self.assertTrue(result.accepted)
        self.assertEqual(result.to_reference_ms(8_000), 8_400)

    def test_drift_uses_separate_check(self):
        result = self.fit([SyncEvent("start", 1_000, 1_210), SyncEvent("end", 21_000, 21_410),
                           SyncEvent("mid", 11_000, 11_310)], [SyncEvent("check", 5_000, 5_250)])
        self.assertAlmostEqual(result.scale, 1.01)
        self.assertAlmostEqual(result.offset_ms, 200)
        self.assertAlmostEqual(result.check_residuals_ms[0], 0)
        self.assertTrue(result.accepted)

    def test_rejects_one_bad_check_and_cannot_project(self):
        result = self.fit([SyncEvent("start", 0, 400), SyncEvent("end", 20_000, 20_400)],
                          [SyncEvent("pass", 5_000, 5_400), SyncEvent("fail", 7_000, 7_481)])
        self.assertFalse(result.accepted)
        self.assertEqual(result.check_residuals_ms, (0, -81))
        with self.assertRaisesRegex(ValueError, "synchronization check failed"):
            result.to_reference_ms(8_000)

    def test_rejects_missing_recycled_or_reversed_events(self):
        start, end = SyncEvent("start", 0, 40), SyncEvent("end", 20_000, 20_040)
        with self.assertRaisesRegex(ValueError, "independent check"):
            self.fit([start, end], [])
        with self.assertRaisesRegex(ValueError, "distinct"):
            self.fit([start, end], [SyncEvent("start", 2_000, 2_040)])
        with self.assertRaisesRegex(ValueError, "distinct frame"):
            self.fit([start, end], [SyncEvent("check", 2_000, 40)])
        with self.assertRaisesRegex(ValueError, "chronological"):
            self.fit([SyncEvent("start", 0, 20_040), SyncEvent("end", 20_000, 40)],
                     [SyncEvent("check", 2_000, 2_040)])
