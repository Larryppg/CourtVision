"""Synthetic pipeline fixtures, separate from the local weight/footage smoke run."""
from concurrent.futures import CancelledError
from copy import deepcopy
from pathlib import Path
from threading import Event
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from src.apps.server import ball_track, shuttle_detection as service
from src.plugins.vision import shuttle


def frames(pts):
    return [dict(frame_index=i, frame_id=f"clip:{i}", media_id="clip", pts=p, t_ms=p-pts[0],
                 time_base_num=1, time_base_den=1000) for i, p in enumerate(pts)]


class WindowTest(TestCase):
    def setUp(self):
        self.frames = frames([110, 130, 145, 145, 214, 242])
        self.path = Path(__file__)
        self.record = dict(public=dict(id="clip", width_px=32, height_px=24, duration_ms=160,
                                       license_state="synthetic"), frames_count=6, rotation=0,
                           provenance=dict(sha256=shuttle.sha(self.path)))
        self.capture = self.enterContext(patch.object(shuttle.cv2, "VideoCapture")).return_value
        self.capture.grab.side_effect = [True]*6 + [False]
        self.capture.retrieve.side_effect = lambda: (
            True, np.full((24, 32, 3), self.capture.grab.call_count-1, np.uint8))
        self.model = self.enterContext(patch.object(shuttle, "session")).return_value
        heatmap = np.zeros((1, 3, 6, 8), dtype=np.float32)
        heatmap[0, 1, 3, 4] = .8
        self.model.run.return_value = [heatmap]

    def detect(self, **kw):
        return service.detect(self.path, self.record, self.frames, **kw)

    def test_vfr_window_uses_context_outside_range_and_preserves_every_pts(self):
        progress = []
        bundle = ball_track.Bundle.model_validate(
            self.detect(start_ms=35, end_ms=35, progress=lambda n, total: progress.append((n, total))))
        self.assertEqual(bundle.source.pts, [110, 130, 145, 145, 214, 242])
        self.assertEqual([r.frame_id for r in bundle.results], [2, 3])
        self.assertEqual(bundle.results[0].track.ball_xy, (16., 12.))
        self.assertEqual(progress, [(0, 2), (1, 2), (2, 2)])
        self.assertEqual(self.model.run.call_count, 2)
        self.assertEqual(self.capture.grab.call_count, 5)
        self.capture.release.assert_called_once()
        self.assertEqual(self.capture.retrieve.call_count, 4)
        for i, call in enumerate(self.model.run.call_args_list, start=1):
            rgb = call.args[1]["input"]
            self.assertEqual(rgb.shape, (1, 9, 288, 512))
            np.testing.assert_allclose(rgb[0, ::3, 0, 0] * 255, [i, i+1, i+2])

    def test_verified_display_rotation_decodes_in_upright_pixel_space(self):
        self.record.update(rotation=270, encoded_size=[32,24])
        self.record["public"].update(width_px=24,height_px=32)
        bundle = self.detect(start_ms=0,end_ms=10)
        self.assertEqual(bundle["source"]["rotation"],270)
        self.assertEqual(bundle["results"][0]["track"]["ball_xy"],[12,16])
        self.capture.set.assert_called_with(shuttle.cv2.CAP_PROP_ORIENTATION_AUTO,0)

    def test_gap_only_inference_uses_real_context_and_individual_duplicate_pts(self):
        seen=[]
        bundle=self.detect(selected=[1,3,5],progress=lambda n,m:seen.append((n,m)))
        self.assertEqual([item["frame_id"] for item in bundle["results"]],[1,3,5])
        self.assertEqual(seen,[(0,3),(1,3),(2,3),(3,3)])
        self.assertEqual(self.model.run.call_count,3)
        values=self.model.run.call_args_list[1].args[1]["input"]
        np.testing.assert_allclose(values[0,::3,0,0]*255,[2,3,4])

    def test_cancel_with_checkpoints_keeps_completed_frames_only(self):
        chunks=[]
        done=[]
        with self.assertRaises(CancelledError):
            self.detect(checkpoint=chunks.append,cancelled=lambda:2 in done,progress=lambda n,m:done.append(n))
        self.assertEqual([r["frame_id"] for c in chunks for r in c["results"]],[0,1])

    def test_full_source_repeats_outer_edges_only(self):
        result = self.detect()
        self.assertEqual(len(result["results"]), len(self.frames))
        for index, expected in [(0, [0, 0, 1]), (-1, [4, 5, 5])]:
            inputs = self.model.run.call_args_list[index].args[1]["input"]
            np.testing.assert_allclose(inputs[0, ::3, 0, 0] * 255, expected)
        self.assertEqual(shuttle.decode(np.zeros((3, 4)), 40, 30)["visible"], 0)
        self.assertEqual(shuttle.decode(np.full((3, 4), .35), 40, 30)["visible"], 0)

    def test_cancel_returns_no_partial_bundle_and_releases_decoder(self):
        progress = []
        with self.assertRaises(CancelledError):
            self.detect(progress=lambda n, total: progress.append(n), cancelled=lambda: 1 in progress)
        self.assertEqual(self.model.run.call_count, 1)
        self.capture.release.assert_called_once()
        with self.assertRaises(CancelledError):
            self.detect(cancelled=lambda: True)
        self.assertEqual(self.model.run.call_count, 1)

    def test_cancel_on_initial_progress_skips_loading_the_model(self):
        flag = Event()
        with self.assertRaises(CancelledError):
            self.detect(progress=lambda done, total: flag.set(), cancelled=flag.is_set)
        shuttle.session.assert_not_called()

    def test_bad_source_empty_window_and_unsupported_rotation_never_infer(self):
        for args in [dict(start_ms=37, end_ms=40), dict(start_ms=-1), dict(end_ms=200)]:
            with self.assertRaises(ValueError):
                self.detect(**args)
        for updates in [dict(rotation=90), dict(frames_count=2), dict(provenance={"sha256": "f"*64})]:
            with self.assertRaises(ValueError):
                service.detect(self.path, {**self.record, **updates}, self.frames)
        for change in [dict(pts=0), dict(t_ms=5), dict(frame_index=55), dict(media_id="alien"), dict(frame_id="alien:2"),
                       dict(time_base_den=30)]:
            invalid = deepcopy(self.frames)
            invalid[2].update(change)
            with self.assertRaises(ValueError):
                service.detect(self.path, self.record, invalid)
        self.model.run.assert_not_called()

    def test_unavailable_or_corrupt_weights_and_truncated_source(self):
        with patch.object(service, "WEIGHTS", self.path):
            self.assertFalse(service.available())
        self.capture.grab.side_effect = [True, True, False]
        with self.assertRaises(ValueError):
            self.detect()
        self.capture.release.assert_called_once()


class ContactTest(TestCase):
    def setUp(self):
        self.frames = frames([5, 35, 66, 98, 131, 164, 197])
        pixels = [[70, 200], [80, 200], [90, 200], [100, 200], [100, 210], [100, 220], [100, 230]]
        self.rows = [dict(**f, pixel=xy, raw_pixel=xy, source="model", state="observed", score=.91)
                     for f, xy in zip(self.frames, pixels)]
        self.player = dict(player_id="a", state="observed", bbox=[88, 180, 115, 240])

    def find(self, rallies=(), people=None):
        return service.contact_candidates(self.rows, self.frames, rallies, width=800, height=600, people=people)

    def test_vfr_turn_provenance_displacements_and_optional_player(self):
        self.rows[3].update(source="manual", raw_pixel=[109, 185], score=.1)
        old = deepcopy(self.rows)
        result, = self.find([dict(id="r", start_ms=0, end_ms=220)], {3: [self.player]})
        self.assertEqual((result["frame_id"], result["t_ms"], result["pts"]), ("clip:3", 93, 98))
        self.assertEqual((result["rally_id"], result["source"], result["hitter_id"]), ("r", "mixed", "a"))
        self.assertEqual(result["turn_deg"], 90)
        self.assertEqual(result["pixel"], [100, 200])
        self.assertEqual(result["raw_pixel"], [109, 185])
        self.assertEqual(result["steps_px"], [10, 10, 10, 10])
        self.assertTrue(result["evidence"])
        self.assertEqual(self.rows, old)
        self.assertIsNone(self.find()[0]["hitter_id"])
        competing = {**self.player, "player_id": "b"}
        self.assertIsNone(self.find(people={3: [self.player, competing]})[0]["hitter_id"])
        self.assertIsNone(self.find(people={3: [{**self.player, "state": "ambiguous"}]})[0]["hitter_id"])

    def test_no_bridging_gaps_foreign_shots_ambiguous_rallies_or_spikes(self):
        first = dict(id="a", start_ms=0, end_ms=93)
        self.assertFalse(self.find([first, dict(id="b", start_ms=94, end_ms=200)]))
        self.assertFalse(self.find([first, dict(id="b", start_ms=0, end_ms=200)]))
        valid = self.rows[3]
        for change in [dict(pixel=None), dict(state="invisible"), dict(frame_id="other:3"),
                       dict(pixel=[600, 100]), dict(score=.2), dict(pts=0), dict(pixel=[100, -1])]:
            self.rows[3] = {**valid, **change}
            self.assertFalse(self.find(), change)
        self.rows.pop(3)
        self.assertFalse(self.find())

    def test_no_long_gap_or_duplicate_pts(self):
        for gap in (0, 101):
            self.frames = frames([5, 35, 66, 66+gap, 96+gap, 126+gap, 156+gap])
            for row, frame in zip(self.rows, self.frames):
                row.update(frame)
            self.assertFalse(self.find())

    def test_no_straight_line_or_stationary_noise(self):
        for i, row in enumerate(self.rows):
            row.update(pixel=[100 + 20*i, 120])
        self.assertFalse(self.find())
        for i, row in enumerate(self.rows):
            row.update(pixel=[100 + i%2, 120 + i%3])
        self.assertFalse(self.find())

    def test_nearby_turns_suppressed_but_two_distinct_runs_remain(self):
        self.frames = frames([i*15 for i in range(15)])
        original = self.rows[:]
        self.rows = [dict(original[i % 7], **frame) for i, frame in enumerate(self.frames)]
        self.rows[7].update(state="invisible", pixel=None)
        for i, row in enumerate(self.rows[8:]):
            row["pixel"] = original[i]["pixel"]
        self.assertEqual([r["frame_index"] for r in self.find()], [3, 11])
