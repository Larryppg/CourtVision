from copy import deepcopy
from unittest import TestCase

from src.apps.server.example import RECOVERED_FILE, ROSTER, TRACK_FILE, RALLY19_VIDEO, VIDEO_SHA, load_example
from src.apps.server.tracking_review import reviewed_job


class ReviewTest(TestCase):
    def test_rally19_review_keeps_raw_candidates_and_allows_a_room_correction(self):
        if not (TRACK_FILE.is_file() and RALLY19_VIDEO.is_file()):
            self.skipTest("requires the pinned local Rally 19 video and tracking result")
        run, _ = load_example()
        run["job"] = {"id": "example-job"}
        state = dict(media=dict(example_id="rally-19", provenance=dict(sha256=VIDEO_SHA)))
        before = deepcopy(run)
        projected = reviewed_job(run, state)
        rows = [f["players"][2] for f in projected["tracking"]["frames"]]
        rejected = [i for i, row in enumerate(rows) if row.get("sample_review")]
        self.assertEqual(rejected, [99, 100, 102, 103, *range(105, 116), 119, *range(138, 143)])
        for i in rejected:
            self.assertEqual(rows[i]["state"], "ambiguous")
            self.assertIsNone(rows[i]["candidate_id"])
            self.assertIsNone(rows[i]["foot_px"])
            self.assertEqual(rows[i]["sample_review"]["candidate_id"],
                             run["tracking"]["frames"][i]["players"][2]["candidate_id"])
        self.assertEqual(rows[162]["state"], "observed")
        self.assertEqual(projected["candidates"], before["candidates"])
        frame = run["tracking"]["frames"][139]
        state.update(review_batches=[["manual"]], observations=[
            dict(id="manual", player_id="far-left", frame_id=frame["frame_id"], state="observed",
                 foot_px=[1857, 721], source="manual")])
        edited = reviewed_job(run, state)["tracking"]["frames"][139]["players"][2]
        self.assertEqual((edited["source"], edited["state"], edited["foot_px"]),
                         ("manual", "observed", [1857, 721]))
        self.assertEqual(run, before)
        self.assertEqual(reviewed_job(run, {})["tracking"]["frames"], before["tracking"]["frames"])

    def test_existing_example_with_previous_model_bindings(self):
        if not all(p.is_file() for p in (RALLY19_VIDEO, TRACK_FILE, RECOVERED_FILE)):
            self.skipTest("requires both pinned local tracking versions")
        original, _ = load_example()
        original["job"] = {"id": "seed-job"}
        original["diagnostics"] = {}
        state = dict(match=dict(players=[dict(id=p) for p, _, _ in ROSTER]),
                     media=dict(example_id="rally-19", public=dict(id=VIDEO_SHA),
                                provenance=dict(sha256=VIDEO_SHA)))
        before = original["tracking"]["frames"][162]
        recovered = reviewed_job(original, state)
        after = recovered["tracking"]["frames"][162]
        self.assertIsNone(before["players"][3]["candidate_id"])
        self.assertTrue(all(r["candidate_id"] for r in after["players"]))
        self.assertTrue({c["id"] for c in original["candidates"]} <= {c["id"] for c in recovered["candidates"]})
        # Reproduce a pre-upgrade correction at frame 150 and its next-frame binding.
        frame = original["tracking"]["frames"][150]
        point = min((c for c in original["candidates"] if c["frame_id"] == frame["frame_id"] and c["foot_px"]),
                    key=lambda c: abs(c["foot_px"][0] - 1801))
        state.update(review_batches=[["old-edit"]], review_links={"old-edit": dict(
            job_id="seed-job", candidate_id=point["id"])}, observations=[dict(id="old-edit",
            frame_id=frame["frame_id"], player_id="far-right", state="observed",
            foot_px=point["foot_px"], source="model")])
        updated = reviewed_job(original, state)
        for i in (150, 151):
            gray = updated["tracking"]["frames"][i]["players"][3]
            self.assertEqual((gray["correction_id"], gray["state"]), ("old-edit", "observed"))
        self.assertEqual(reviewed_job(original, state, 0)["tracking"]["frames"][162], after)

    def test_rebinding_displaces_conflicting_owner_and_stops_at_segment_end(self):
        frames, candidates = [], []
        for index in range(4):
            fid = str(index)
            cid = "box" + fid
            candidates.append(dict(id=cid, frame_id=fid, foot_px=[index, 10], source="model"))
            frames.append(dict(frame_id=fid, players=[
                dict(player_id="A", candidate_id=cid, track_id=1 if index<3 else 2, state="observed"),
                dict(player_id="B", candidate_id=None, track_id=None, state="lost")]))
        raw = dict(job=dict(id="job"), candidates=candidates, tracking=dict(frames=frames,
                   candidate_tracks={c["id"]: (1 if i<3 else 2) for i,c in enumerate(candidates)}))
        original = deepcopy(raw)
        state = dict(observations=[dict(id="edit", frame_id="1", player_id="B", state="observed",
                     foot_px=[1,10], source="model")], review_batches=[["edit"]],
                     review_links={"edit": dict(job_id="job", candidate_id="box1")})
        result = reviewed_job(raw, state)["tracking"]["frames"]
        self.assertEqual(result[0], frames[0])
        for i in [1,2]:
            self.assertEqual(result[i]["players"][0]["state"], "ambiguous")
            self.assertIsNone(result[i]["players"][0]["candidate_id"])
            self.assertEqual(result[i]["players"][1]["foot_px"], [i,10])
            self.assertEqual(result[i]["players"][1]["correction_id"], "edit")
        self.assertEqual(result[3], frames[3])
        self.assertEqual(reviewed_job(raw,state,0)["tracking"]["frames"], frames)
        self.assertEqual(raw,original)
