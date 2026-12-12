from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from fastapi.testclient import TestClient

from src.apps.server.app import create_app
from src.apps.server.shots import court_zone, source_reference
from src.packages.session_core.store import Store, encode


class ShotReviewTest(TestCase):
    def setUp(self):
        Path("local-data").mkdir(exist_ok=True)
        directory = TemporaryDirectory(dir="local-data")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.client = self.enterContext(TestClient(create_app(self.root)))
        session = self.client.post("/api/v1/matches", json=dict(name="Shot fixture", players=list("ABCD"))).json()
        self.room = "/api/v1/rooms/" + session["room_id"]
        self.auth = {"Authorization": "Bearer " + session["token"]}
        self.match = "/api/v1/matches/" + session["match_id"]
        store = Store(self.root)
        with store.connection(write=True) as db:
            state = store.state(db, room_id=session["room_id"])
            self.players = [p["id"] for p in state["match"]["players"]]
            self.frames = [dict(media_id="clip", frame_id=f"clip:{i}", frame_index=i, pts=t + 117,
                                t_ms=t, time_base_num=1, time_base_den=1000) for i,t in enumerate([0, 34, 79, 123, 153])]
            media = dict(id="clip", match_id=session["match_id"], camera_id="reference", duration_ms=190,
                         width_px=300, height_px=400, pts_file="fixture", state="READY", license_state="synthetic")
            state["media"] = dict(public=media, frames=self.frames, frames_count=5, offset=0,
                                  provenance=dict(source="simulated fixture", synthetic=True))
            state["rallies"] = [dict(id=key, start_ms=a, end_ms=b, media_id="clip") for key,a,b in
                                [("opening", 0, 60), ("return", 61, 150), ("unknown", 151, 190)]]
            self.viewer = {"Authorization": "Bearer " + store.grant(db, state, "viewer", True)["token"]}
            self.editor_session = store.grant(db, state, "editor", True)
            self.editor = {"Authorization": "Bearer " + self.editor_session["token"]}
            self.no_media = {"Authorization": "Bearer " + store.grant(db, state, "viewer", False)["token"]}
            self.session = session
            store.save(db, state)

    def put(self, key, **changes):
        base = dict(frame_id="clip:1", rally_id="opening", hitter_id=self.players[0], hitter_confirmed=True,
                    zones={self.players[0]: "front-left", self.players[1]: "back-right"},
                    base_rev=0, op_id="create-" + key)
        return self.client.put(self.room + "/shots/" + key, headers=self.auth, json={**base, **changes})

    def test_cross_rally_rules_pending_ownership_concurrency_and_export(self):
        source = self.put("first", outcome="saved", outcome_team="B", note="close the middle", adjustment="step left",
                          ball_marks=[dict(frame_id="clip:0", pixel=[99.5, 34])])
        self.assertEqual(source.status_code, 200, source.text)
        self.assertEqual(source.json()["pts"], 151)
        self.assertTrue(all(p["xy_m"] is None for p in source.json()["positions"]))
        self.assertEqual(self.put("same").status_code, 200)
        other = dict(frame_id="clip:2", rally_id="return")
        for key in ("second", "third"):
            self.assertEqual(self.put(key, **other).status_code, 200)
        self.assertEqual(self.put("incomplete", frame_id="clip:4", rally_id="unknown", zones={}).status_code, 200)
        pending = self.put("pending", **other, hitter_confirmed=False).json()
        self.assertIsNone(pending["hitting_team"])
        url = self.room + "/shots/first/similar"
        result = self.client.get(url, headers=self.auth).json()
        self.assertEqual([m["shot"]["id"] for m in result["matches"]], ["second", "third"])
        self.assertEqual({m["shot"]["id"] for m in result["insufficient"]}, {"incomplete", "pending"})
        self.assertEqual(len(self.client.get(url, params=dict(criteria="team"), headers=self.auth).json()["matches"]), 3)
        self.assertEqual(self.put("second", **other).json()["rev"], 1)
        self.assertEqual(self.put("second", **other, op_id="conflict").status_code, 409)
        self.assertEqual(self.put("second", **other, op_id="create-second", note="different").status_code, 409)
        self.assertEqual(self.put("second", **other, op_id="edit", base_rev=1, zones={}).json()["rev"], 2)
        self.assertEqual(len(self.client.get(url, headers=self.auth).json()["matches"]), 1)
        self.assertEqual(self.put("bad", frame_id="clip:4").status_code, 422)
        for marks in ([dict(frame_id="clip:1", pixel=[300, 2])],
                      [dict(frame_id="clip:4", pixel=[2, 3])],
                      [dict(frame_id="clip:0", pixel=[2, 3])] * 2):
            self.assertEqual(self.put("bad-ball", ball_marks=marks).status_code, 422)
        self.assertEqual(self.client.get(url, headers=self.no_media).status_code, 403)
        self.assertEqual(self.client.get(url, headers=self.viewer).status_code, 200)
        self.assertEqual(self.client.put(self.room + "/rallies/return/side", headers=self.viewer,
                         json=dict(op_id="viewer", near_team="B", base_rev=0)).status_code, 403)
        self.assertEqual(self.client.delete(self.room + "/rallies/opening", headers=self.auth).status_code, 422)
        exported = self.client.get(self.room + "/shots/first/export", headers=self.auth).json()
        self.assertEqual(exported["shot"]["source_ref"]["frame_id"], "clip:1")
        self.assertEqual(exported["shot"]["outcome"], "saved")
        self.assertEqual(exported["shot"]["outcome_team"], "B")
        self.assertEqual([(m["pts"], m["source"]) for m in exported["shot"]["ball_evidence"]], [(117,"manual")])
        self.assertIn("shots", self.client.get(self.match + "/report", headers=self.auth).json())
        with TestClient(create_app(self.root)) as reopened:
            self.assertEqual(len(reopened.get(url, headers=self.auth).json()["matches"]), 1)

    def test_live_model_manual_points_calibration_and_side_normalization(self):
        store = Store(self.root)
        with store.connection(write=True) as db:
            state = store.state(db, room_id=self.session["room_id"])
            state["calibrations"].append(dict(id="cal", state="ACCEPTED", H=[[1,0,0],[0,1,0],[0,0,1]],
                                              start_ms=0, end_ms=190))
            rows, candidates = [], []
            for frame in self.frames:
                players = []
                for j, pid in enumerate(self.players):
                    cid = frame["frame_id"] + str(j)
                    foot = [[1,6], [5.5,1], [5.1,7.4], [.6,12.4]][j]
                    candidates.append(dict(id=cid, frame_id=frame["frame_id"], foot_px=foot, source="simulated"))
                    players.append(dict(player_id=pid, state="observed", candidate_id=cid, track_id=j))
                rows.append(dict(**frame, players=players))
            result = dict(job=dict(id="job", status="SUCCEEDED", media_id="clip"), candidates=candidates,
                          tracking=dict(frames=rows))
            db.execute("INSERT INTO jobs VALUES (?,?,?)", ("job", state["room_id"], encode(result)))
            store.save(db, state)
        first = self.put("first", zones={}).json()
        self.assertEqual([p["zone"] for p in first["positions"]], ["front-left","back-right","front-left","back-right"])
        self.assertEqual(self.put("second", zones={}, rally_id="return", frame_id="clip:2").status_code, 200)
        url = self.room + "/shots/first/similar"
        self.assertEqual(len(self.client.get(url, headers=self.auth).json()["matches"]), 1)
        response = self.client.post(self.room + "/observations", headers=self.auth,
                    json=dict(frame_id="clip:2", points=[dict(player_id=self.players[0], state="missing")]))
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(self.client.get(url, headers=self.auth).json()["insufficient"]), 1)
        side = self.client.put(self.room + "/rallies/opening/side", headers=self.auth,
                               json=dict(op_id="switch", base_rev=0, near_team="B"))
        self.assertEqual(side.json()["rev"], 1, side.text)
        self.assertEqual(self.client.get(self.room + "/snapshot", headers=self.no_media).json()["rally_sides"], {})
        self.assertTrue(self.client.get(url, headers=self.auth).json()["source_missing"])
        self.assertEqual(court_zone([1., 6.], True), court_zone([5.1,7.4], False))
        self.assertEqual(self.client.delete(self.room + "/calibration", headers=self.auth).status_code, 204)
        shot = self.client.get(self.room + "/shots/first/export", headers=self.auth).json()["shot"]
        self.assertTrue(all(p["xy_m"] is None for p in shot["positions"]))

    def test_original_clip_reference_keeps_time_base_and_nonzero_first_pts(self):
        segment = dict(start_index=1, count=4, file="rally.mp4", sha256="fixture-hash",
                       original_first_pts=12, time_base=[1, 2000])
        record = dict(public=dict(id="clip"), provenance=dict(segments=[segment]))
        # On the assembled recording the second frame of this segment is 45 ms after its first.
        original = source_reference(record, self.frames, self.frames[2])["original"]
        self.assertEqual((original["frame_index"], original["relative_ms"], original["pts"]), (1, 45, 102))
        del segment["original_first_pts"]
        self.assertNotIn("pts", source_reference(record, self.frames, self.frames[2])["original"])
        segment["original_pts"] = [12, 106, 195, 256]
        original = source_reference(record, self.frames, self.frames[2])["original"]
        self.assertEqual((original["pts"], original["relative_ms"]), (106, 47))

    def test_teammates_keep_independent_actions_and_jump_to_same_shot(self):
        self.assertEqual(self.put("tip", outcome="lost", note="original").status_code, 200)
        path = self.room + "/shots/tip"
        for auth, text in [(self.auth, "take a step back"), (self.editor, "cover the net")]:
            saved = self.client.put(path + "/action", headers=auth, json=dict(base_rev=0, op_id="tip", text=text))
            self.assertEqual(saved.status_code, 200, saved.text)
        response = self.client.put(path, headers=self.editor, json=dict(base_rev=1, op_id="overwrite",
                                frame_id="clip:1", rally_id="opening", outcome="won"))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.put(path + "/action", headers=self.viewer,
                         json=dict(base_rev=0, op_id="viewer", text="no")).status_code, 403)
        self.assertEqual(self.client.put(path + "/action", headers=self.editor,
                         json=dict(base_rev=0, op_id="stale", text="stale")).status_code, 409)
        self.assertEqual(self.client.put(path + "/action", headers=self.editor,
                         json=dict(base_rev=1, op_id="revise", text="cover the tramline")).status_code, 200)
        with TestClient(create_app(self.root)) as reopened:
            shot = reopened.get(path + "/export", headers=self.editor).json()["shot"]
            self.assertEqual((shot["rev"], shot["outcome"], shot["note"]), (1, "lost", "original"))
            self.assertEqual({(a["actor_id"], a["text"], a["rev"]) for a in shot["actions"]},
                             {(self.session["actor_id"], "take a step back", 1),
                              (self.editor_session["actor_id"], "cover the tramline", 2)})
            self.assertEqual({a["shot_id"] for a in shot["actions"]}, {shot["id"]})
            self.assertEqual(shot["source_ref"]["frame_id"], "clip:1")

    def test_branch_links_distinguish_same_frame_shots_and_keep_original_anchor(self):
        for key in ("first", "second"):
            self.assertEqual(self.put(key).status_code, 200)
        def save(key, op, base=0, **fields):
            payload = dict(id=key, match_id=self.session["match_id"], reference_revision=None, t_ms=34,
                           rev=base, state="SAVED", speed_m_s=3, window_s=1, half="near", positions=[])
            return self.client.post(self.room + "/commands", headers=self.auth, json=dict(
                op_id=op, actor_id=self.session["actor_id"], room_id=self.session["room_id"],
                type="branch.upsert", resource_id=key, base_rev=base, payload={**payload, **fields}))
        self.assertEqual(save("tactic", "create", shot_ref="first", shot_frame_id="clip:1").status_code, 200)
        self.assertEqual(save("legacy", "old").status_code, 200)
        self.assertEqual(save("bad", "wrong", shot_ref="another-room-shot").status_code, 422)
        self.assertEqual(save("bad", "stale", shot_ref="first", shot_frame_id="clip:0").status_code, 422)
        export = lambda key: self.client.get(self.room + "/shots/" + key + "/export", headers=self.auth).json()["shot"]
        self.assertEqual({b["id"] for b in export("first")["branches"]}, {"tactic", "legacy"})
        self.assertEqual([b["link_method"] for b in export("second")["branches"]], ["legacy_time"])
        moved = self.put("first", frame_id="clip:0", op_id="move", base_rev=1)
        self.assertEqual(moved.status_code, 200, moved.text)
        linked = export("first")["branches"]
        self.assertEqual([(b["id"], b["anchor"]["frame_id"], b["t_ms"]) for b in linked], [("tactic","clip:1",34)])
        self.assertEqual(export("first")["frame_id"], "clip:0")
        self.assertEqual(save("tactic", "reanchor", 1, shot_ref="first", t_ms=0).status_code, 422)
        self.assertEqual(save("tactic", "relink", 1, shot_ref="second").status_code, 422)
        private = self.client.get(self.room + "/snapshot", headers=self.no_media).json()["room"]["branches"]
        self.assertEqual([b["id"] for b in private], ["legacy"])
        store = Store(self.root)
        with store.connection(write=True) as db:
            restricted = store.grant(db, store.state(db, room_id=self.session["room_id"]), "editor", False)
        body = dict(actor_id=restricted["actor_id"], room_id=self.session["room_id"], op_id="declassify",
                    resource_id="tactic", type="branch.upsert", base_rev=1, payload=dict(
                    id="tactic", match_id=self.session["match_id"], reference_revision=None, t_ms=0, rev=1,
                    state="SAVED", positions=[], speed_m_s=3, window_s=1, half="near"))
        denied = self.client.post(self.room + "/commands", json=body,
                                  headers={"Authorization":"Bearer " + restricted["token"]})
        self.assertEqual(denied.status_code, 403)
