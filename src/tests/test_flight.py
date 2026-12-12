"""Simulated timing and command tests, plus an optional authorized real clip."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from fastapi.testclient import TestClient

from src.apps.server.app import create_app
from src.apps.server.media import RALLY19_VIDEO
from src.packages.session_core.store import Store


class FlightTest(TestCase):
    def setUp(self):
        Path("local-data").mkdir(exist_ok=True)
        self.root = Path(self.enterContext(TemporaryDirectory(dir="local-data")))
        self.client = self.enterContext(TestClient(create_app(self.root)))
        self.host = self.client.post("/api/v1/matches", json=dict(name="Simulated VFR", players=list("ABCD"))).json()
        self.room = "/api/v1/rooms/" + self.host["room_id"]
        store = Store(self.root)
        with store.connection(write=True) as db:
            s = store.state(db, room_id=self.host["room_id"])
            self.players = s["match"]["players"]
            frames = [dict(media_id="clip", frame_id=f"clip:{i}", frame_index=i, pts=t+240,
                           time_base_num=1, time_base_den=1000, t_ms=t)
                      for i, t in enumerate([0, 31, 103, 103, 303, 590, 652, 801, 1040, 1169, 1520])]
            public = dict(id="clip", match_id=self.host["match_id"], camera_id="reference", duration_ms=1550,
                          width_px=300, height_px=400, pts_file="fixture", state="READY", license_state="synthetic")
            s["media"] = dict(public=public, frames=frames, frames_count=len(frames), offset=0,
                              provenance=dict(source="simulated", synthetic=True))
            self.editor = store.grant(db, s, "editor", True)
            self.viewer = store.grant(db, s, "viewer", True)
            self.no_media = store.grant(db, s, "editor", False)
            store.save(db, s)

    def auth(self, member=None):
        return {"Authorization": "Bearer " + (member or self.host)["token"]}

    def read(self, member=None):
        r = self.client.get(self.room + "/flight", headers=self.auth(member))
        self.assertEqual(r.status_code, 200, r.text[:200])
        return r.json()

    def edit(self, i, *, rev=0, member=None, color=None, kind="hit", point=(.4, .2, .29), op=None):
        m = member or self.host
        fid = f"clip:{i}"
        payload = dict(frame_id=fid, rev=rev)
        if color is None:
            payload.update(kind=kind, point=point)
        else:
            payload.update(color=color)
        data = dict(type="flight.anchor" if color is None else "flight.color", base_rev=rev,
                    op_id=op or f"{i}:{rev}:{color}", room_id=m["room_id"], actor_id=m["actor_id"],
                    resource_id=fid, payload=payload)
        return self.client.post(self.room + "/commands", json=data, headers=self.auth(m))

    def test_vfr_duplicate_pts_color_only_revisions_and_restart(self):
        self.assertEqual(self.read()["segments"], [])
        for i, p in [(0, [.2, .2, .23]), (5, [.45, .65, .36]), (10, [.8, .05, 0])]:
            self.assertEqual(self.edit(i, point=p, kind="landing" if i == 10 else "hit").status_code, 200)
        before = self.read()
        first, second = before["segments"]
        self.assertEqual([p["t_ms"] for p in first["samples"]], [0, 31, 103, 103, 303, 590])
        self.assertEqual(first["samples"][2]["point"], first["samples"][3]["point"])
        self.assertEqual(first["samples"][-1]["point"], second["samples"][0]["point"])
        self.assertEqual(second["samples"][-1]["point"], [.8, .05, 0])
        self.assertEqual(first["method"], "anchor_estimate")
        self.assertTrue(before["simulated"])
        ack = self.edit(5, color="#ff4321", member=self.editor)
        self.assertEqual(ack.status_code, 200)
        self.assertEqual(ack.json(), self.edit(5, color="#ff4321", member=self.editor).json())
        self.assertEqual(self.edit(5, color="#112233", member=self.editor, op="5:0:#ff4321").status_code, 409)
        self.assertEqual(self.edit(5, color="#112233").status_code, 409)
        after = self.read(self.viewer)
        self.assertEqual(after["anchors"], before["anchors"])
        self.assertEqual(after["segments"], [first, dict(second, color="#ff4321", color_rev=1)])
        with TestClient(create_app(self.root)) as restarted:
            self.assertEqual(restarted.get(self.room + "/flight", headers=self.auth()).json(), after)
        self.assertEqual(self.edit(5, rev=1, kind="reset", point=None).status_code, 200)
        self.assertEqual(len(self.read()["segments"]), 1)

    def test_access_disabled_flag_invalid_inputs_and_no_extrapolation(self):
        self.assertEqual(self.client.get(self.room + "/flight", headers=self.auth(self.no_media)).status_code, 403)
        for member in (self.no_media, self.viewer):
            self.assertEqual(self.edit(0, member=member).status_code, 403)
        for i, options in [(1, dict(point=[.5,-1,.1])), (1, dict(kind="landing")), (50, {}),
                           (1, dict(color="red")), (1, dict(kind="hit", point=None))]:
            self.assertEqual(self.edit(i, **options).status_code, 422)
        self.assertEqual(self.edit(2).status_code, 200)
        self.assertEqual(self.edit(3).status_code, 200)
        self.assertFalse(self.read()["segments"])
        with patch.dict(os.environ, FLIGHT_ENABLED="false"), TestClient(create_app(self.root)) as client:
            self.client = client
            self.assertFalse(self.read()["enabled"])
            self.assertEqual(self.edit(4).status_code, 503)

    def test_local_track_missing_evidence_is_not_bridged(self):
        self.edit(0)
        self.edit(5,kind="landing",point=(.5,.75,0))
        self.assertTrue(self.read()["segments"])
        store = Store(self.root)
        with store.connection(write=True) as db:
            state=store.state(db,room_id=self.host["room_id"])
            state["ball_track"]={"local":True}
            store.save(db,state)
        for reason in ("manual_hidden","invisible","missing","filtered"):
            ranges=[[0,1,"model"],[2,4,reason],[5,5,"model"]]
            with patch("src.apps.server.flight._evidence",return_value=({},ranges)):
                result=self.read()
                self.assertEqual(result["segments"],[])
                self.assertTrue(result["warnings"])

    def test_local_model_repeated_pts_does_not_make_continuous_evidence(self):
        self.edit(0)
        self.edit(4,kind="landing",point=(.5,.75,0))
        store=Store(self.root)
        with store.connection(write=True) as db:
            state=store.state(db,room_id=self.host["room_id"])
            state["media"]["frames"][4].update(pts=410,t_ms=170)
            state["ball_track"]={"local":True}
            store.save(db,state)
        with patch("src.apps.server.flight._evidence",return_value=({},[[0,4,"model"]])):
            self.assertEqual(self.read()["segments"],[])

    def test_no_bridge_across_rally_or_overlapping_range(self):
        self.assertEqual(self.edit(0).status_code, 200)
        self.assertEqual(self.edit(10, point=[.7,.85,.18]).status_code, 200)
        self.assertEqual(len(self.read()["segments"]), 1)
        for start, end in [(300, 900), (0, 1540)]:
            r = self.client.post(self.room+"/rallies", headers=self.auth(), json=dict(start_ms=start,end_ms=end))
            self.assertTrue(r.is_success, r.text)
            self.assertEqual(self.read()["segments"], [])

    def test_legacy_shots_beyond_edited_rally_are_not_connected(self):
        store = Store(self.root)
        with store.connection(write=True) as db:
            state = store.state(db, room_id=self.host["room_id"])
            state["rallies"] = [dict(id="r", start_ms=0, end_ms=500)]
            for i, player in [(0,0), (10,2)]:
                hitter = self.players[player]["id"]
                state["annotations"][str(i)] = dict(shot=dict(frame_id=f"clip:{i}", rally_id="r",
                    hitter_id=hitter, hitter_confirmed=True, hitting_team=self.players[player]["team"],
                    zones={hitter:"front-left"}))
            store.save(db, state)
        self.assertFalse(self.read()["segments"])

    def test_editor_change_notifies_viewer_and_filters_members_without_media(self):
        with (self.client.websocket_connect(self.room+"/ws") as watch,
              self.client.websocket_connect(self.room+"/ws") as hidden):
            for channel, actor in [(watch, self.viewer), (hidden, self.no_media)]:
                channel.send_json({"token":actor["token"]})
                self.assertEqual(channel.receive_json()["data"]["flight_revision"], 0)
            self.assertEqual(self.edit(1, member=self.editor).status_code, 200)
            self.assertEqual(watch.receive_json()["data"]["type"], "flight.anchor")
            self.assertEqual(hidden.receive_json(), {"type":"refresh"})
            self.assertEqual(self.edit(1, rev=1, kind="reset", point=None, member=self.editor).status_code, 200)
        for member, expected in [(self.no_media, 0), (self.viewer, 2)]:
            response = self.client.get(self.room+"/snapshot", headers=self.auth(member))
            self.assertEqual(response.json()["flight_revision"], expected)

    def test_stance_estimate_requires_exact_contact_frame_even_with_repeated_pts(self):
        store = Store(self.root)
        with store.connection(write=True) as db:
            s = store.state(db, room_id=self.host["room_id"])
            hitter = self.players[0]["id"]
            s["calibrations"] = [dict(id="c", start_ms=0, end_ms=1500, state="ACCEPTED")]
            s["observations"] = [dict(id="foot", player_id=hitter, frame_id="clip:3")]
            s["revisions"] = [dict(samples=[dict(player_id=hitter, t_ms=103, xy_m=[1,2], calibration_id="c",
                                               state="observed", observation_ids=["foot"])])]
            for i in (2, 3):
                s["annotations"][str(i)] = dict(t_ms=103, shot=dict(frame_id=f"clip:{i}", rally_id="r",
                    hitter_id=hitter, hitter_confirmed=True, zones={}))
            store.save(db,s)
        self.assertEqual([a["source"] for a in self.read()["anchors"]], ["missing","stance_estimate"])

    def test_existing_shot_zones_are_estimates_missing_contacts_interrupt_them(self):
        rally = self.client.post(self.room+"/rallies", headers=self.auth(), json=dict(start_ms=0,end_ms=1540)).json()
        for i, player, zone in [(0,0,"front-left"), (10,2,"back-right"), (5,2,None)]:
            hitter = self.players[player]["id"]
            r = self.client.put(self.room+"/shots/shot"+str(i), headers=self.auth(),
                                json=dict(frame_id=f"clip:{i}", rally_id=rally["id"], hitter_id=hitter,
                                          hitting_team=self.players[player]["team"], hitter_confirmed=True,
                                          zones={hitter:zone} if zone else {}, op_id="hit"+str(i), base_rev=0))
            self.assertEqual(r.status_code, 200, r.text)
            if i == 10:
                record = self.read()
                self.assertEqual(len(record["segments"]), 1)
                self.assertEqual([a["source"] for a in record["anchors"]], ["zone_estimate"]*2)
                self.assertAlmostEqual(record["anchors"][1]["point"][0], 1/6)
        self.assertEqual(self.read()["segments"], [])

    @skipUnless(RALLY19_VIDEO.exists(), "Local research clip not installed")
    def test_research_example_seventh_stroke(self):
        self.host = self.client.post("/api/v1/examples/rally-19").json()
        self.room = "/api/v1/rooms/" + self.host["room_id"]
        result = self.read()
        self.assertFalse(result["simulated"])
        self.assertGreaterEqual(len(result["segments"]), 7)
        shot = result["segments"][6]
        self.assertEqual(shot["number"], 7)
        self.assertLess(shot["start_ms"], shot["end_ms"])
        self.assertTrue(all(s["samples"] for s in result["segments"]))
