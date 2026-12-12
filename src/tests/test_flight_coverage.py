"""The four-clip example and old-room compatibility use private temporary rooms."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from fastapi.testclient import TestClient

from src.apps.server import flight
from src.apps.server.app import create_app
from src.apps.server.media import DOUBLES_VIDEO
from src.packages.session_core.store import Store


@skipUnless(DOUBLES_VIDEO.is_file(), "Local four-rally research material required")
class FlightCoverageTest(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(dir="local-data")))
        self.client = self.enterContext(TestClient(create_app(self.root)))
        result = self.client.post("/api/v1/examples/doubles-review")
        self.assertEqual(result.status_code, 201)
        self.host = result.json()
        self.path = "/api/v1/rooms/" + self.host["room_id"]
        self.headers = {"Authorization": "Bearer " + self.host["token"]}

    def read(self, path="/flight"):
        response = self.client.get(self.path + path, headers=self.headers)
        self.assertEqual(200, response.status_code)
        return response.json()

    def test_real_frame_coverage(self):
        data = self.read()
        self.assertFalse(data["simulated"])
        rallies = self.read("/snapshot")["rallies"]
        self.assertEqual(len(rallies), 4)
        boundaries = [
            (0, 132, [61, 79, 89]),
            (132, 174, [53, 75, 109, 133, 142]),
            (306, 321, [40, 63, 87, 125, 164, 200, 218, 236, 250, 272]),
            (627, 380, [48, 70, 89, 112, 132, 160, 175, 203, 235, 259, 285, 324, 352]),
        ]
        for rally, (start, count, source_indices) in zip(rallies, boundaries, strict=True):
            segments = [s for s in data["segments"] if s["rally_id"] == rally["id"]]
            anchors = [a for a in data["anchors"] if a["rally_id"] == rally["id"]]
            self.assertEqual([a["frame_index"] - start for a in anchors], source_indices)
            self.assertTrue(all(a["source"] == "review_estimate" for a in anchors))
            self.assertEqual([(s["start_index"]-start, s["end_index"]-start) for s in segments],
                             list(zip(source_indices, source_indices[1:])))
            self.assertEqual([s["number"] for s in segments], list(range(1,len(segments)+1)))
            for s in segments:
                self.assertTrue(start <= s["start_index"] < s["end_index"] < start+count)
                self.assertTrue(rally["start_ms"] <= s["start_ms"] < s["end_ms"] <= rally["end_ms"])
                self.assertEqual(s["method"], "anchor_estimate")
                self.assertEqual(s["fit_status"], "no_calibration")
                self.assertEqual([p["frame_index"] for p in s["samples"]],
                                 list(range(s["start_index"],s["end_index"]+1)))
        for index, ms in [(210,7008), (235,7842), (441,14717)]:
            segment, = [s for s in data["segments"] if s["start_index"]<=index<s["end_index"]]
            sample = segment["samples"][index - segment["start_index"]]
            self.assertEqual(sample["t_ms"], ms)
            self.assertTrue(sample["point"])
            if index < 306:
                self.assertEqual((segment["number"],segment["start_ms"],segment["end_ms"]), (2,6908,8043))
            else:
                self.assertEqual((segment["number"],segment["start_ms"],segment["end_ms"]), (4,14383,15683))

    def test_old_room_retains_edits_without_reimport(self):
        store = Store(self.root)
        with store.connection(write=True) as db:
            state = store.state(db, room_id=self.host["room_id"])
            fid = state["media"]["frames"][210]["frame_id"]
            state["flight.anchor"] = {fid: dict(frame_id=fid, kind="hit", point=[.4,.7,.34], rev=1)}
            state["flight.color"] = {fid: dict(frame_id=fid, color="#ffaa00", rev=1)}
            for clip in state["media"]["provenance"]["segments"]:
                clip.pop("original_pts")
            store.save(db, state)
        with patch.object(flight, "R19_BUNDLE", Path("missing-optional-bundle")):
            plain = self.read()
        data = self.read()
        self.assertEqual(data["segments"], plain["segments"])
        self.assertTrue(any(s["frame_id"]==fid and s["color"]=="#ffaa00" for s in data["segments"]))
        self.assertTrue(any(a["frame_id"]==fid and a["source"]=="manual_estimate" for a in data["anchors"]))
        self.assertEqual(len({s["rally_id"] for s in data["segments"]}), 4)
        self.assertFalse(self.read("/ball-track").get("example_available"))

    def test_incomplete_source_provenance(self):
        store = Store(self.root)
        with store.connection(write=True) as db:
            state = store.state(db, room_id=self.host["room_id"])
            for clip in state["media"]["provenance"]["segments"]:
                clip.pop("sha256")
            store.save(db, state)
        self.assertTrue(self.read()["warnings"])
        self.assertFalse(self.read()["segments"])
        self.assertFalse(self.read("/ball-track").get("example_available"))
        self.assertEqual(len(self.read("/snapshot")["rallies"]), 4)

    def test_bad_segment_index_does_not_bridge_clips(self):
        store = Store(self.root)
        with store.connection(write=True) as db:
            state = store.state(db, room_id=self.host["room_id"])
            state["media"]["provenance"]["segments"][2]["start_index"] -= 1
            store.save(db, state)
        result = self.read()
        self.assertTrue(result["warnings"])
        self.assertFalse(result["segments"])
