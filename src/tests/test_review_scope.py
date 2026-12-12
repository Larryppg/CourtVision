"""Simulated PTS and team fixtures. No real-video claims."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from src.packages.analytics.replay import reachability, tactics
from src.tests import test_shots
from src.packages.session_core.store import Store


class ReviewScopeTest(TestCase):
    setUp = test_shots.ShotReviewTest.setUp
    put = test_shots.ShotReviewTest.put

    def submit(self, kind, **payload):
        return self.client.post(self.room + "/commands", headers=self.auth, json=dict(
            op_id=payload["id"] + "-save", actor_id=self.session["actor_id"], room_id=self.session["room_id"],
            type=kind + ".upsert", resource_id=payload["id"], base_rev=0, payload=dict(rev=0, **payload)))

    def branch(self, key, index=2, **fields):
        data = dict(id=key, match_id=self.session["match_id"], reference_revision=None, t_ms=34,
                    positions=[dict(player_id=self.players[index], xy_m=[3.05, 3.35], source="hypothesis")],
                    speed_m_s=3, window_s=1, half="near", state="SAVED")
        response = self.submit("branch", **{**data, **fields})
        self.assertEqual(response.status_code, 200, response.text)

    def report(self, **params):
        return self.client.get(self.match + "/report", params=params, headers=self.auth)

    def test_side_and_anchor_follow_shot_even_in_full_report(self):
        self.assertEqual(self.client.put(self.room + "/rallies/opening/side", headers=self.auth,
                         json=dict(near_team="B", op_id="swap", base_rev=0)).status_code, 200)
        self.assertEqual(self.put("serve", hitter_id=self.players[2]).status_code, 200)
        self.branch("nearB", shot_ref="serve")
        for params in ({}, {"rally_id": "opening"}):
            data = self.report(branch_id="nearB", **params).json()
            self.assertEqual(data["tactics"]["assumption"], reachability([[3.05, 3.35]], 3, 1, "near"))
            self.assertEqual(data["tactics"]["team"], "B")
        self.assertEqual(self.put("serve", frame_id="clip:0", base_rev=1, op_id="move").status_code, 200)
        data = self.report(branch_id="nearB", rally_id="opening").json()
        self.assertEqual(data["branch"]["t_ms"], 34)
        self.assertEqual(data["shots"][0]["frame_id"], "clip:0")
        self.assertIsNone(data["tactics"]["difference"])

    def test_report_rejects_foreign_branches_and_uses_inclusive_boundaries(self):
        self.put("serve")
        self.branch("linked", 0, shot_ref="serve")
        self.branch("legacy", 0)
        self.assertEqual(self.client.post(self.room + "/rallies", headers=self.auth,
                         json=dict(id="overlap", start_ms=34, end_ms=100)).status_code, 200)
        for key in ("linked", "legacy"):
            self.assertEqual(self.report(branch_id=key, rally_id="return").status_code, 422)
        self.assertEqual(self.report(branch_id="linked", rally_id="overlap").status_code, 422)
        self.assertEqual(self.report(branch_id="legacy", rally_id="overlap").status_code, 200)
        self.branch("scoped", 0, rally_id="opening")
        self.assertEqual(self.report(branch_id="scoped", rally_id="overlap").status_code, 422)
        self.assertEqual(self.report(branch_id="scoped", rally_id="opening").status_code, 200)
        self.put("other", rally_id="overlap")
        self.assertNotIn("scoped", [b["id"] for b in self.report(rally_id="overlap").json()["shots"][0]["branches"]])

    def test_ordinary_annotations_only_with_permission_in_range(self):
        self.put("serve")
        for i in (0, 1, 2):
            result = self.submit("annotation", id="pin" + str(i), media_id="clip", actor_id=self.session["actor_id"],
                                 t_ms=self.frames[i]["t_ms"], text=f"<script>pin{i}</script>", pixel_norm=[.5, .4])
            self.assertEqual(result.status_code, 200, result.text)
        data = self.report(rally_id="opening").json()
        self.assertEqual([(a["text"], a["rev"], a["frame_id"], a["pts"]) for a in data["annotations"]],
                         [("<script>pin0</script>", 1, "clip:0", 117), ("<script>pin1</script>", 1, "clip:1", 151)])
        self.assertEqual(len(self.report().json()["annotations"]), 3)
        html = self.report(format="html", rally_id="opening").text
        self.assertIn("&lt;script&gt;pin1", html)
        self.assertNotIn("<script>pin", html)
        self.assertNotIn("pin2", html)
        for fmt in ("json", "html", "csv"):
            self.assertEqual(self.client.get(self.match + "/report", params=dict(format=fmt),
                             headers=self.no_media).status_code, 403)

    def test_explicit_pin_frame_must_match_media_and_time(self):
        for key, frame, expected in [("valid", "clip:1", 200), ("moved", "clip:0", 422), ("foreign", "wrong:1", 422)]:
            response = self.submit("annotation", id=key, media_id="clip", actor_id=self.session["actor_id"],
                                   frame_id=frame, t_ms=34, text="pin", pixel_norm=[.1, .4])
            self.assertEqual(response.status_code, expected, response.text)

    def test_explicit_card_checks_comparison(self):
        self.put("source", outcome="lost")
        self.put("peer", frame_id="clip:2", rally_id="return", outcome="saved")
        self.put("unrelated", frame_id="clip:4", rally_id="unknown", zones={}, note="UNRELATED-ITEM")
        self.submit("annotation", id="unrelated-note", media_id="clip", actor_id=self.session["actor_id"],
                    t_ms=0, text="UNRELATED-ITEM", pixel_norm=None)
        self.branch("variant", 0, shot_ref="source")
        params = dict(shot_id="source", compare_id="peer", criteria="team,hitter_depth")
        self.assertEqual(self.report(**params).json()["card"]["comparison"]["id"], "peer")
        self.assertEqual(self.report(**params, rally_id="opening").status_code, 422)
        self.assertEqual(self.report(shot_id="source", compare_id="unrelated").status_code, 422)
        self.assertIn("搭档复盘卡", self.report(format="html", **params).text)
        self.assertNotIn("UNRELATED-ITEM", self.report(format="html", **params).text)
        self.assertIn("UNRELATED-ITEM", self.report(format="html").text)
        self.assertEqual(self.report(**params).json()["branch"]["id"], "variant")

    def test_old_plan_stays_in_original_rally_after_shot_moves(self):
        self.client.post(self.room + "/rallies", headers=self.auth, json=dict(id="overlap", start_ms=34, end_ms=100))
        self.put("source")
        self.branch("linked", 0, shot_ref="source")
        self.assertEqual(self.put("source", base_rev=1, op_id="move", rally_id="overlap").status_code, 200)
        self.assertEqual(self.report(branch_id="linked", rally_id="overlap").status_code, 422)
        self.assertEqual(self.report(branch_id="linked", rally_id="opening").status_code, 200)
        self.assertEqual(self.report(rally_id="overlap").json()["shots"][0]["branches"], [])

    def test_duplicate_ms_never_borrows_other_frames_observations(self):
        store = Store(self.root)
        with store.connection(write=True) as db:
            state = store.state(db, room_id=self.session["room_id"])
            state["media"]["frames"][2]["t_ms"] = 34
            state["calibrations"] = [dict(id="cal", state="ACCEPTED", start_ms=0, end_ms=150, H=[[1,0,0],[0,1,0],[0,0,1]])]
            state["observations"] = [dict(id="foot", player_id=self.players[0], state="observed", frame_id="clip:2",
                                          foot_px=[1,2], source="manual")]
            state["revisions"] = [dict(id="pub", mode="simulated", samples=[dict(player_id=self.players[0],
                t_ms=34, state="observed", xy_m=[1,2], observation_ids=["foot"], calibration_id="cal")])]
            store.save(db,state)
        for i in (1,2):
            self.put("s"+str(i), frame_id=f"clip:{i}")
            self.branch("b"+str(i), 0, shot_ref="s"+str(i), reference_revision="pub")
        self.assertIsNone(self.report(branch_id="b1").json()["tactics"]["actual"])
        self.assertIsNotNone(self.report(branch_id="b2").json()["tactics"]["difference"])
        self.submit("annotation", id="legacy", media_id="clip", actor_id=self.session["actor_id"],
                    t_ms=34, text="old", pixel_norm=None)
        self.assertEqual(self.report().json()["annotations"][0]["frame_link"], "time_only")

    def test_missing_examples_do_not_prevent_match_creation(self):
        with (patch("src.apps.server.example.RALLY19_VIDEO", self.root / "missing-r19.mp4"),
              patch("src.apps.server.doubles_example.DOUBLES_VIDEO", self.root / "missing-4.mp4")):
            status = self.client.get("/api/v1/examples/status")
            self.assertEqual(status.status_code, 200)
            for name in ("doubles-review", "rally-19"):
                self.assertFalse(status.json()[name]["ready"])
                self.assertTrue(status.json()[name]["missing"])
                self.assertNotIn(str(self.root), status.text)
                self.assertEqual(self.client.post("/api/v1/examples/" + name).status_code, 503)
            self.assertEqual(self.client.post("/api/v1/matches",
                             json=dict(name="Manual", players=list("ABCD"))).status_code, 201)

    def test_area_deltas_same_players_only_no_source_changes(self):
        players = [dict(id=pid, team="AB"[i // 2]) for i, pid in enumerate(self.players)]
        for near, half, team in (("A", "near", "A"), ("B", "near", "B"), ("A", "far", "B"), ("B", "far", "A")):
            y = 2 if half == "near" else 9
            samples = [dict(player_id=p["id"], xy_m=[1+i, y], state="observed", t_ms=34)
                       for i, p in enumerate(players) if p["team"] == team]
            before = deepcopy(samples)
            branch = dict(speed_m_s=1, window_s=1, half=half, t_ms=34, reference_revision="rev",
                          positions=[dict(player_id=p["player_id"], xy_m=[3, y+2], source="hypothesis") for p in samples])
            result = tactics(branch, players, samples, near_team=near)
            delta = result["difference"]
            self.assertGreater(delta["gained"], 0)
            self.assertGreater(delta["lost"], 0)
            self.assertAlmostEqual(delta["overlap"], result["assumption"]["overlap"])
            self.assertAlmostEqual(result["actual"]["union"] + delta["gained"] - delta["lost"],
                                   result["assumption"]["union"])
            self.assertIsNone(tactics(branch, players, samples[:1], near_team=near)["difference"])
            self.assertEqual(samples, before)
