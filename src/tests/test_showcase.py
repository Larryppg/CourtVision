"""Check the read-only local gallery with and without the authorized media."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.apps.server import showcase


class Showcase(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, CLEAN_ANALYSIS="0", HOST="127.0.0.1"))
        self.root = Path(self.enterContext(TemporaryDirectory()))
        app = FastAPI()
        app.include_router(showcase.router, prefix="/api/v1/showcase")
        self.client = self.enterContext(TestClient(
            app, base_url="http://127.0.0.1/api/v1/showcase/", client=("127.0.0.1", 41001)))

    def test_no_files_and_no_lan_or_clean_access(self):
        with patch.object(showcase, "DATA", self.root):
            self.assertEqual(self.client.get("status").json(), {"ready": False, "clips": []})
            self.assertEqual(self.client.get("./").status_code, 404)
        with patch.object(showcase, "_assets", side_effect=AssertionError("opened local examples")):
            for headers in [{"Host": "192.168.1.50"}, {"X-Forwarded-For": "192.168.1.5"},
                            {"Sec-Fetch-Site": "cross-site"}]:
                self.assertEqual(self.client.get("media/D", headers=headers).status_code, 403)
            for config in [dict(CLEAN_ANALYSIS="true"), dict(HOST="0.0.0.0")]:
                with patch.dict(os.environ, config):
                    self.assertEqual(self.client.get("status").status_code, 403)

    def test_embedded_html_is_data_only_and_manifest_is_pinned(self):
        with patch.object(showcase, "DATA", self.root):
            source = self.root / "gen-2" / "replay.html"
            source.parent.mkdir()
            source.write_text('const clips=[{"key":"D","name":"<script>bad()</script>"}];',
                              encoding="utf-8")
            stat = source.stat()
            self.assertFalse(showcase._reviewed(source, stat.st_mtime_ns, stat.st_size))
            self.assertEqual(self.client.get("status").json()["clips"], [])
            source.write_text("const clips=alert('invalid');", encoding="utf-8")
            self.assertFalse(self.client.get("status").json()["ready"])

    @skipUnless((showcase.DATA / "gen-2/replay.html").is_file() or
                (showcase.DATA / "showcase/clips.json").is_file(), "requires local study files")
    def test_portable_bundle_includes_only_four_verified_sources(self):
        written = showcase.package_showcase(self.root)
        self.assertEqual(len(written), 5)
        self.assertEqual(written, showcase.package_showcase(self.root))
        with patch.object(showcase, "DATA", self.root / "local-data"):
            self.assertEqual(self.client.get("status").json(),
                             {"ready": True, "clips": ["B", "C3", "D", "A"]})
            manifest = showcase.DATA / "showcase/clips.json"
            clips = json.loads(manifest.read_text(encoding="utf-8"))
            self.assertEqual([c["key"] for c in clips], ["B", "C3", "D", "A"])
            portrait = clips[2]
            self.assertTrue(portrait["assist"][0]["visible_lines"])
            self.assertEqual(portrait["extra"][0]["frame_index"], 250)
            self.assertEqual(portrait["stats"]["assist"], 67)
            self.assertEqual(portrait["stats"]["extra"], 10)
            response = self.client.get("./?clip=D")
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("历史侧拍", response.text)
            self.assertNotIn("gen-1/sources", response.text)
            self.assertIn("回到首帧划线", response.text)
            self.assertEqual(self.client.get("media/C2").status_code, 404)
            self.assertEqual(self.client.get("media/clips.json").status_code, 404)
            for c in clips:
                movie = self.client.get("media/" + c["key"], headers={"Range": "bytes=0-31"})
                self.assertEqual(movie.status_code, 206)
                self.assertEqual(len(movie.content), 32)
            clips[2]["name"] = "altered"
            manifest.write_text(json.dumps(clips), encoding="utf-8")
            self.assertNotIn("D", self.client.get("status").json()["clips"])
            self.assertEqual(self.client.get("media/D").status_code, 404)
            movie = next(p for p in written if p.name == "A-BD40-17.mp4")
            movie.write_bytes(b"unexpected")
            self.assertEqual(self.client.get("media/A").status_code, 404)
        with self.assertRaises(FileExistsError):
            showcase.package_showcase(self.root)
        self.assertEqual(movie.read_bytes(), b"unexpected")
