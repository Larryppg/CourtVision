"""Controlled observations, independent of clips, model outputs or annotated pixels."""
from copy import deepcopy
from unittest import TestCase

from src.plugins.vision.shuttle_quality import flag_kind, quality_flags


def sequence(xs, step=40):
    # 800 by 600 has a 1000 px diagonal. Time base is intentionally not ms.
    frames = []
    rows = []
    for i, x in enumerate(xs):
        meta = dict(frame_index=i, frame_id=f"test:{i}", pts=9000 + 90 * i * step)
        frames.append(dict(**meta, media_id="test", time_base_num=1,
                           time_base_den=90000, t_ms=step * i))
        rows.append(dict(**meta, pixel=[x, 200], raw_pixel=[x, 200], state="observed",
                         raw_state="observed", source="model", score=.9, source_index=i))
    return rows, frames


def flags(rows, frames):
    return quality_flags(rows, frames, width=800, height=600)


class ShuttleQualityTest(TestCase):
    def test_short_evidence_is_a_warning_and_never_spans_invisible_or_filtered_frames(self):
        from src.plugins.vision.shuttle_quality import short_observations
        rows,frames=sequence([20,35,50,62,80,385,392,410,425,450,470,485,499])
        def check():
            return short_observations(rows,frames,width=800,height=600)
        self.assertEqual(check(),set())
        for change in [dict(state="invisible",pixel=None),dict(state="filtered",pixel=None),
                       dict(state="missing",pixel=None),dict(source="manual")]:
            rows[8].update(change)
            self.assertEqual(check(),{5,6,7,9,10,11,12})
        self.assertEqual(rows[5]["pixel"],[385,200])
        self.assertEqual(rows[5]["state"],"observed")

    def test_flag_kind_is_stable_for_known_reasons_only(self):
        xs = [100]*36
        xs[12], xs[23] = 550, 630
        found = flags(*sequence(xs))
        self.assertEqual(flag_kind(found[12]), "jump")
        self.assertEqual(flag_kind(found[18]), "cluster")
        for other in ("", "跳离", "聚集", "unknown", found[12] + "？"):
            self.assertEqual(flag_kind(other), "unknown")

    def test_jump_and_immediate_return_only(self):
        for xs, expected in [([10, 20, 500, 60, 74], {2}),
                             ([10, 20, 500, 505, 60, 75], {2, 3}),
                             ([10, 20, 500, 505, 510, 60, 75], set()),
                             ([10, 20, 140, 20, 30], set()),
                             ([10, 20, 500, 61, 75], set()),
                             ([20, 500, 20, 500, 20], set())]:
            with self.subTest(xs=xs):
                found = flags(*sequence(xs))
                self.assertEqual(set(found), expected)
                for reason in found.values():
                    self.assertIn("跳", reason)

    def test_contiguous_motion_and_stationary_hold_are_not_a_background(self):
        self.assertEqual(flags(*sequence([210]*80)), {})
        self.assertEqual(flags(*sequence([210]*36 + list(range(210, 700, 20)))), {})
        self.assertEqual(flags(*sequence([210]*36 + [500]*36)), {})
        self.assertEqual(set(flags(*sequence([210]*36 + [500] + [210]*36))), {36})

    def test_dense_cluster_requires_repeated_jumps_and_releases_new_motion(self):
        xs = [100 + i % 3 for i in range(36)]
        xs[12], xs[23] = 550, 630
        found = flags(*sequence(xs + [350, 365, 385, 410, 430]))
        self.assertIn("跳", found[12])
        self.assertIn("跳", found[23])
        self.assertIn("聚集", found[18])
        self.assertFalse(set(found).intersection(range(36, 41)))
        self.assertNotIn(0, found)
        self.assertNotIn(35, found)

    def test_cluster_requires_real_elapsed_time(self):
        xs = [100]*36
        xs[12], xs[23] = 550, 630
        self.assertEqual(set(flags(*sequence(xs, step=5))), {12, 23})
        self.assertEqual(set(flags(*sequence(xs, step=100))), {12, 23})
        self.assertEqual(flags(*sequence(xs, step=101)), {})

    def test_no_cluster_continuation_across_manual_or_absent_points(self):
        xs = [100]*36
        xs[12], xs[23] = 550, 630
        for change in [dict(source="manual"), dict(state="missing", pixel=None),
                       dict(state="invisible", pixel=None)]:
            with self.subTest(change=change):
                rows, frames = sequence(xs)
                rows[17].update(change)
                self.assertEqual(set(flags(rows, frames)), {12, 23})

    def test_ambiguous_or_invalid_support_breaks_a_jump(self):
        for change in [dict(source="manual"), dict(source="estimated"),
                       dict(state="missing"), dict(state="invisible"), dict(score=.35),
                       dict(pixel=None), dict(pixel=[800, 200]), dict(pixel=[float("nan"), 1]),
                       dict(pixel=[1]), dict(pts=0), dict(frame_index=-1), dict(frame_id="bad")]:
            with self.subTest(change=change):
                rows, frames = sequence([20, 500, 20])
                rows[1].update(change)
                self.assertEqual(flags(rows, frames), {})
        rows, frames = sequence([20, 110, 500, 20])
        self.assertEqual(flags(rows[:1] + rows[2:], frames), {})

    def test_time_base_and_media_boundaries_use_verified_pts(self):
        for change in [dict(pts=9000), dict(pts=8999), dict(pts=9000+9001),
                       dict(media_id="other"), dict(time_base_den=1000),
                       dict(time_base_num=0), dict(time_base_den=0)]:
            with self.subTest(change=change):
                rows, frames = sequence([20, 520, 20])
                frames[1].update(change)
                rows[1]["pts"] = frames[1]["pts"]
                self.assertEqual(flags(rows, frames), {})
        rows, frames = sequence([20, 520, 20], step=100)
        for f in frames:
            f["t_ms"] = 0
        self.assertEqual(set(flags(rows, frames)), {1})

    def test_uses_presentation_index_not_clip_index_and_does_not_mutate(self):
        rows, frames = sequence([0]*10 + [20, 500, 20])
        rows = rows[10:]
        for i, row in enumerate(rows):
            row["source_index"] = i
            row["source_pts"] = i
        original = deepcopy((rows, frames))
        self.assertEqual(set(flags(rows, frames)), {11})
        self.assertEqual((rows, frames), original)
        self.assertEqual(flags([], []), {})

    def test_translation_and_uniform_resize_do_not_change_findings(self):
        xs = [100]*36
        xs[12], xs[23] = 550, 630
        rows, frames = sequence(xs)
        result = flags(rows, frames)
        for row in rows:
            x, y = row["pixel"]
            row["pixel"] = row["raw_pixel"] = [(x+50)*3, (y+100)*3]
        self.assertEqual(quality_flags(rows, frames, width=2400, height=1800), result)
