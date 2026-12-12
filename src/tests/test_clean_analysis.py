"""Isolation tests against a known hash; no precomputed result may participate."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from fastapi.testclient import TestClient
from src.apps.server.app import create_app
from src.apps.server.media import RALLY19_VIDEO


class CleanUpload(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(dir="local-data")))
        self.enterContext(patch.dict(os.environ, CLEAN_ANALYSIS="1", VISION_ENABLED="true"))
        self.client = self.enterContext(TestClient(create_app(self.root)))

    def test_no_example_entry(self):
        self.assertTrue(self.client.get("/api/v1/health").json()["features"].get("clean_analysis"))
        with patch("src.apps.server.app.example_status", side_effect=AssertionError("read example metadata")):
            self.assertFalse(any(x["ready"] for x in self.client.get("/api/v1/examples/status").json().values()))
        for example in ("doubles-review","rally-19"):
            self.assertEqual(self.client.post("/api/v1/examples/"+example).status_code,403)
        for path in ("status", "", "media/D"):
            self.assertEqual(self.client.get("/api/v1/showcase/"+path).status_code,404)

    @skipUnless(RALLY19_VIDEO.is_file(), "requires the authorized reference clip")
    def test_matching_hash_no_flight_or_annotations(self):
        creds=self.client.post("/api/v1/matches",json=dict(name="clean",players=list("ABCD"))).json()
        headers={"Authorization":"Bearer "+creds["token"]}
        room="/api/v1/rooms/"+creds["room_id"]
        with RALLY19_VIDEO.open("rb") as stream:
            response=self.client.post("/api/v1/matches/"+creds["match_id"]+"/media",headers=headers,
                files={"file":("known.mp4",stream,"video/mp4")},
                data=dict(confirm=True,source="Ding et al, BD12 R19",rights="local research"))
        self.assertEqual(response.status_code,201)
        with patch("src.apps.server.flight._load_seeds",side_effect=AssertionError("read seed")), \
                patch("src.apps.server.flight.R19_BUNDLE") as bundle:
            bundle.is_file.side_effect=AssertionError("read R19 preview")
            flight=self.client.get(room+"/flight",headers=headers).json()
            self.assertEqual(flight["anchors"],[])
            self.assertEqual(flight["segments"],[])
        self.assertFalse(self.client.get(room+"/ball-track",headers=headers).json()["example_available"])
        self.assertEqual(self.client.post(room+"/ball-track",headers=headers,json={}).status_code,403)
        snapshot=self.client.get(room+"/snapshot",headers=headers).json()
        self.assertEqual(snapshot["room"]["annotations"],[])
        self.assertEqual(snapshot["observations"],[])
        self.assertFalse(snapshot["calibrations"])
        self.assertEqual(snapshot["rallies"],[])
