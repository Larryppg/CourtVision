from unittest import TestCase

from src.apps.server.tracking_review import reviewed_job
from src.packages.analytics.tracking import tracking_analytics


class TrackingAnalyticsTest(TestCase):
    def setUp(self):
        self.players = [dict(id="p", team="A")]
        self.calibration = dict(id="c", state="ACCEPTED", start_ms=0, end_ms=300,
                                H=[[1, 0, 0], [0, 1, 0], [0, 0, 1]])
        pts = [0, 33, 71, 105, 132, 173, 208]
        # The last two jumps exceed 8 m/s. The earlier lost frames break the path.
        positions = [(0, 0), (.2, 0), None, None, (1.5, 1), (2, 2), (6.1, 13.4)]
        self.frames = [dict(frame_id=str(i), t_ms=t) for i, t in enumerate(pts)]
        candidates, tracking = [], []
        for i, (frame, point) in enumerate(zip(self.frames, positions)):
            cid = f"box{i}" if point else None
            if point:
                candidates.append(dict(id=cid, frame_id=frame["frame_id"], foot_px=list(point), source="model"))
            row = dict(player_id="p", state="observed" if point else "lost", candidate_id=cid, track_id=1)
            tracking.append(dict(**frame, players=[row]))
        self.raw = dict(job=dict(id="job"), candidates=candidates, tracking=dict(frames=tracking))

    def metrics(self, state=None, calibrations=None, start=0, end=251):
        run = reviewed_job(self.raw, state or {})
        return tracking_analytics(run, self.frames, 251,
                                  [self.calibration] if calibrations is None else calibrations,
                                  self.players, start, end)["players"][0]

    def test_real_frame_intervals_missing_jumps_and_partial_boundaries(self):
        result = self.metrics()
        self.assertEqual(result["gaps"], [dict(start_ms=71, end_ms=132, state="lost")])
        self.assertAlmostEqual(result["distance_m"], .2)
        self.assertEqual(result["observed_ms"], 190)
        self.assertAlmostEqual(result["coverage"], 190 / 251)
        self.assertEqual(result["source_counts"]["model"], 5)
        self.assertEqual(sum(result["dwell_bins"].values()), 190)
        self.assertEqual(sum(result["point_bins"].values()), 5)
        self.assertAlmostEqual(result["covered_area_m2"], .25 * .25 * 3 + .1 * .15)
        self.assertAlmostEqual(result["spatial_coverage"], result["covered_area_m2"] / (6.1 * 13.4))
        clipped = self.metrics(start=11, end=22)
        self.assertIsNone(clipped["distance_m"])  # No two observed timestamps in this slice.
        self.assertEqual(clipped["observed_ms"], 11)

    def test_manual_correction_uncalibrated_and_original_isolation(self):
        state = dict(observations=[dict(id="edit", player_id="p", frame_id="1", state="missing",
                                        source="manual", foot_px=None)], review_batches=[["edit"]])
        corrected = self.metrics(state)
        self.assertEqual(corrected["gaps"], [dict(start_ms=33, end_ms=132, state="lost")])
        self.assertIsNone(corrected["distance_m"])
        self.assertEqual(corrected["observed_ms"], 152)
        self.assertEqual(self.metrics()["measured"], 5)
        unavailable = self.metrics(calibrations=[])
        self.assertIsNone(unavailable["distance_m"])
        self.assertIsNone(unavailable["spatial_coverage"])
        self.assertEqual(unavailable["gaps"][0], dict(start_ms=0, end_ms=71, state="uncalibrated"))
        state["observations"][0].update(state="observed", foot_px=[.1, 0])
        self.assertEqual(self.metrics(state)["source_counts"], dict(model=4, reviewed_model=0, manual=1))
        self.assertAlmostEqual(self.metrics(state)["distance_m"], .1)

    def test_calibration_segment_transition_breaks_distance(self):
        later = dict(self.calibration, id="next", start_ms=33)
        self.assertIsNone(self.metrics(calibrations=[self.calibration, later])["distance_m"])
        later["state"] = "INVALID"
        self.assertAlmostEqual(self.metrics(calibrations=[self.calibration, later])["distance_m"], .2)
