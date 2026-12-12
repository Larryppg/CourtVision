import unittest

from src.plugins.vision.tracklets import DoublesTracking, ImageTracklets, best_assignment


class TrackletTest(unittest.TestCase):
    def test_crossing_is_flagged_and_ids_are_not_forced(self):
        tracker = ImageTracklets()
        first = tracker.advance(0, [[0, 0, 10, 20], [10, 0, 20, 20]])
        self.assertEqual([d["track_id"] for d in first["detections"]], [1, 2])
        cross = tracker.advance(100, [[4, 0, 14, 20], [6, 0, 16, 20]])
        self.assertEqual(cross["detections"], [{"track_id": None, "state": "ambiguous"}] * 2)
        self.assertEqual(cross["missing"], [1, 2])

    def test_short_gap_can_associate_and_expired_track_is_not_revived(self):
        tracker = ImageTracklets()
        box = [0, 0, 9, 20]
        tracker.advance(0, [box])
        self.assertEqual(tracker.advance(100, [])["missing"], [1])
        self.assertEqual(tracker.advance(500, [box])["detections"][0]["track_id"], 1)
        expired = tracker.advance(1001, [box])
        self.assertEqual(expired["expired"], [1])
        self.assertEqual(expired["detections"], [{"track_id": 2, "state": "new"}])

    def test_association_maximizes_one_to_one_cardinality(self):
        self.assertEqual(best_assignment([[(0, .9), (1, .4)], [(0, .6)]], 2), ((0, 1), (1, 0)))


class DoublesTest(unittest.TestCase):
    boxes = [[10, 55, 20, 85], [50, 55, 60, 90], [12, 5, 22, 25], [47, 5, 57, 30]]

    def setUp(self):
        self.tracker = DoublesTracking([{"id": name} for name in ("a1", "a2", "b1", "b2")])

    def advance(self, time, order, boxes=None, shirts=None):
        coords = boxes or self.boxes
        raw = [{"id": f"{time}-{i}", "player_id": None, "bbox": coords[i],
                "foot_px": [(coords[i][0] + coords[i][2]) / 2, coords[i][3]]} for i in order]
        appearance = {f"{time}-{i}": shirts[i] for i in order} if shirts else None
        self.tracker.advance(dict(frame_id=f"v:{time}", frame_index=time, pts=time,
                                  t_ms=time, time_base_num=1, time_base_den=1000), raw, appearance)
        self.assertTrue(all(c["player_id"] is None for c in raw))
        return self.tracker.result["frames"][-1]["players"]

    def test_roster_is_bound_once_and_detection_order_cannot_renumber_it(self):
        early = self.advance(0, [3, 1, 0])
        self.assertTrue(all(p["state"] == "uninitialized" for p in early))
        self.advance(35, [2, 1, 3, 0])
        result = self.advance(67, [1, 0, 3, 2])
        self.assertEqual(self.tracker.result["initial_frame_id"], "v:35")
        self.assertEqual([p["candidate_id"] for p in result], [f"67-{i}" for i in range(4)])

    def test_missing_frames_have_no_ghost_points_and_recovery_reuses_roster(self):
        self.advance(0, range(4))
        missing = self.advance(650, [3, 2, 0])[1]
        self.assertEqual((missing["state"], missing["candidate_id"]), ("lost", None))
        recovered = self.advance(690, [2, 3, 1, 0])[1]
        self.assertEqual((recovered["player_id"], recovered["candidate_id"]), ("a2", "690-1"))
        self.advance(2100, [3, 2, 0])
        late = self.advance(2150, range(4))[1]
        self.assertEqual((late["state"], late["candidate_id"]), ("ambiguous", None))
        self.assertIn("2150-1", self.tracker.result["candidate_tracks"])

    def test_distinct_torsos_restore_ids_after_crossing_and_reject_duplicate_candidates(self):
        shirts = [[float(i == j) for i in range(4)] for j in range(4)]
        self.advance(0, range(4), shirts=shirts)
        self.advance(600, [0, 1], shirts=shirts)
        swapped = [*self.boxes[:2], self.boxes[3], self.boxes[2]]
        recovered = self.advance(1800, range(4), swapped, shirts)
        self.assertEqual([p["candidate_id"] for p in recovered], [f"1800-{i}" for i in range(4)])
        self.advance(2500, [0, 1], shirts=shirts)
        duplicates = [*swapped, [25, 5, 35, 25]]
        uncertain = self.advance(3500, range(5), duplicates, [*shirts, shirts[2]])
        self.assertEqual((uncertain[2]["state"], uncertain[2]["candidate_id"]), ("ambiguous", None))

    def test_backward_identity_uses_an_existing_candidate_and_stops_at_empty_frames(self):
        tracker = self.tracker
        tracker.result["frames"] = []
        raw = []
        for idx in range(4):
            cid = f"det-{idx}"
            if idx != 1:
                raw.append(dict(id=cid, frame_id=str(idx), bbox=self.boxes[0], foot_px=[15, 85]))
                tracker.result["candidate_tracks"][cid] = 4
            observed = idx == 3
            row = dict(player_id="a1", state="observed" if observed else "ambiguous",
                       track_id=4 if observed else None, candidate_id=cid if observed else None)
            tracker.result["frames"].append(dict(frame_id=str(idx), frame_index=idx, t_ms=idx * 300, players=[row]))
        result = tracker.finish(raw)
        rows = [f["players"][0] for f in result["frames"]]
        self.assertEqual([r["candidate_id"] for r in rows], [None, None, "det-2", "det-3"])
        self.assertEqual(rows[2]["association"], "backward_tracklet")

    def test_two_shirt_box_with_displaced_feet_is_ambiguous(self):
        # The rear player's green torso is merged with the front player's lower body.
        tracker = self.tracker
        shirts = [[float(i == j) for i in range(4)] for j in range(4)]
        coords = [[0, 0, 2, 10], [5, 0, 7, 10], [10, 0, 20, 20], [20, 8, 30, 28]]
        raw = []
        for idx in range(3):
            frame = dict(frame_id=str(idx), frame_index=idx, pts=idx, t_ms=idx * 100,
                         time_base_num=1, time_base_den=10)
            items = []
            for j, name in enumerate(tracker.players):
                if idx == 1 and j == 3:
                    continue
                cid = f"{idx}-{j}"
                box = [12, 0, 28, 28] if idx == 1 and j == 2 else coords[j]
                items.append(dict(id=cid, frame_id=str(idx), bbox=box, foot_px=[(box[0]+box[2])/2, box[3]]))
                tracker.result["candidate_tracks"][cid] = j + 1
                tracker.histograms[cid] = [0., 0., .5, .5] if idx == 1 and j == 2 else shirts[j]
            rows = [dict(player_id=p, state="observed", track_id=j+1, candidate_id=f"{idx}-{j}")
                    for j,p in enumerate(tracker.players)]
            if idx == 1:
                rows[3].update(state="lost", track_id=None, candidate_id=None)
            tracker.result["frames"].append(dict(**frame, players=rows))
            raw.extend(items)
        tracker.shirts = dict(zip(tracker.players, shirts))
        rows = tracker.finish(raw)["frames"][1]["players"]
        self.assertEqual((rows[2]["state"], rows[2]["candidate_id"]), ("ambiguous", None))
        self.assertEqual(rows[2]["contested_candidate_id"], "1-2")
        self.assertEqual(rows[3]["state"], "lost")

    def test_nearby_identity_recovery_uses_only_selected_detections(self):
        tracker = self.tracker
        tracker.shirts = dict(a1=[1., 0.])
        raw = []
        for idx in range(3):
            cid = str(idx)
            raw.append(dict(id=cid, frame_id=cid, foot_px=[15, 85], bbox=self.boxes[0]))
            tracker.histograms[cid] = [1., 0.]
            observed = idx != 1
            row = dict(player_id="a1", state="observed" if observed else "ambiguous",
                       candidate_id=cid if observed else None, track_id=2 if observed else None)
            if observed:
                tracker.result["candidate_tracks"][cid] = 2
            tracker.result["frames"].append(dict(frame_index=idx, frame_id=cid, t_ms=100*idx, players=[row]))
        # The provider retained the old mixed box for manual review, excluded it from association,
        # and supplied a separate real detection at the same location.
        raw.append(dict(raw[1], id="superseded-raw"))
        frames = tracker.finish(raw)["frames"]
        self.assertEqual(frames[1]["players"][0]["candidate_id"], "1")
        self.assertEqual(frames[1]["players"][0]["association"], "nearby_shirt")
        self.assertNotIn("superseded-raw", tracker.result["candidate_tracks"])
        self.assertEqual(tracker.finish(raw)["frames"], frames)

    def test_replacement_pair_is_local_and_cannot_take_over_the_forward_track(self):
        tracker = self.tracker
        shirts = [[float(i == j) for i in range(4)] for j in range(4)]
        raw = []
        for idx in range(3):
            frame = dict(frame_id=str(idx), frame_index=idx, t_ms=idx * 50, pts=idx,
                         time_base_num=1, time_base_den=20)
            candidates = [dict(id=f"{idx}-{j}", frame_id=str(idx), bbox=box,
                               foot_px=[(box[0] + box[2]) / 2, box[3]], model_version="base")
                          for j, box in enumerate(self.boxes)]
            appearance = {c["id"]: shirts[j] for j, c in enumerate(candidates)}
            selected = list(candidates)
            if idx == 1:
                crop = dict(candidates[2], id="new", model_version="base:paired-crop-v1")
                appearance[crop["id"]] = shirts[2]
                candidates.append(crop)
                selected[2] = crop
            tracker.advance_detections(frame, candidates, selected, appearance)
            raw.extend(candidates)
        frames = tracker.finish(raw)["frames"]
        self.assertEqual([f["players"][2]["candidate_id"] for f in frames], ["0-2", "new", "2-2"])
        self.assertEqual(frames[0]["players"][2]["track_id"], frames[2]["players"][2]["track_id"])
        self.assertEqual(frames[1]["players"][2]["association"], "paired_crop_shirts")
