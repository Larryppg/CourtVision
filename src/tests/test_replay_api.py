import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from src.apps.server.app import create_app
from src.apps.server.media import binary
from src.packages.session_core.store import Fault, Store, encode


def token(session):
    return {"Authorization": "Bearer " + session["token"]}


class ReplayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            ffmpeg = binary("ffmpeg")
            binary("ffprobe")
        except Fault as exc:
            if os.getenv("COURTVISION_REQUIRE_MEDIA") == "1":
                raise
            raise unittest.SkipTest(str(exc)) from exc
        Path("local-data").mkdir(exist_ok=True)
        cls.temp = tempfile.TemporaryDirectory(dir=Path.cwd() / "local-data")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.video = cls.root / "synthetic.mp4"
        subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-f", "lavfi", "-i",
                        "testsrc=size=720x540:rate=25", "-t", "1.2", "-vf",
                        "select=not(eq(mod(n\\,5)\\,2))", "-vsync", "vfr",
                        "-pix_fmt", "yuv420p", "-c:v", "libx264", str(cls.video)], check=True)

    @patch.dict(os.environ, {"VISION_ENABLED": "false"})
    def test_vfr_collaboration_geometry_reports_and_restart(self):
        directory = self.root / "main"
        with TestClient(create_app(directory)) as client:
            self.assertEqual(client.get("/api/v1/health").json()["features"]["vision"], False)
            session = self.create(client)
            auth = token(session)
            room = "/api/v1/rooms/" + session["room_id"]
            match = "/api/v1/matches/" + session["match_id"]
            self.assertEqual(client.get(room + "/snapshot").status_code, 401)
            player_ids = [p["id"] for p in client.get(room + "/snapshot", headers=auth).json()["match"]["players"]]
            independent = dict(id="pure-tactics", match_id=session["match_id"], reference_revision=None, t_ms=0,
                               positions=[dict(player_id=player_ids[0], xy_m=[1, 2], source="hypothesis")],
                               speed_m_s=3, window_s=1, half="near", rev=0, state="SAVED")
            standalone = client.post(room + "/commands", headers=auth,
                                     json=self.command(session, "branch.upsert", independent))
            self.assertEqual(standalone.status_code, 200, standalone.text)
            rejected = client.post(match + "/media", headers=auth, files={"file": ("bad.mp4", b"invalid")},
                                   data=dict(source="synthetic", rights="fixture", confirm="true", synthetic="true"))
            self.assertEqual(rejected.status_code, 422)
            with self.video.open("rb") as source:
                upload = client.post(match + "/media", headers=auth, files={"file": source},
                                     data=dict(source="synthetic", rights="fixture", confirm="true", synthetic="true"))
            self.assertEqual(upload.status_code, 201, upload.text)
            media = upload.json()
            self.assertEqual(media["license_state"], "synthetic")
            self.assertEqual(client.post(match + "/jobs", headers=auth, json={}).status_code, 503)
            media_url = "/api/v1/media/" + media["id"]
            frames = client.get(media_url + "/pts", headers=auth).json()["frames"]
            times = [f["t_ms"] for f in frames]
            self.assertEqual(times[0], 0)
            self.assertEqual(set(b - a for a, b in zip(times, times[1:])), {40, 80})
            self.assertEqual(client.get(media_url + "/stream").status_code, 401)
            ticket = client.post(media_url + "/ticket", headers=auth).json()["ticket"]
            streamed = client.get(media_url + "/stream", params={"ticket": ticket}, headers={"Range": "bytes=4-7"})
            self.assertEqual((streamed.status_code, streamed.content), (206, b"ftyp"))
            no_media = client.post(room + "/invites", json=dict(role="viewer"), headers=auth).json()
            self.assertEqual(client.get(media_url + "/pts", headers=token(no_media)).status_code, 403)
            self.assertIsNone(client.get(room + "/snapshot", headers=token(no_media)).json()["media"])
            editor = client.post(room + "/invites", json=dict(role="editor", media_access=True), headers=auth).json()
            self.assertEqual(client.post(room + "/join", json={"token": editor["token"]}).json(), editor)
            rally = client.post(room + "/rallies", headers=auth, json={"start_ms": 0, "end_ms": 900}).json()
            self.assertEqual(client.post(room + "/rallies", headers=auth,
                                        json={"start_ms": 900, "end_ms": 800}).status_code, 422)
            with client.websocket_connect(room + "/ws") as ws:
                ws.send_json({"token": editor["token"], "last_seq": 0})
                self.assertEqual(ws.receive_json()["type"], "snapshot")
                note = dict(id="annotation", media_id=media["id"], t_ms=frames[2]["t_ms"],
                            actor_id=editor["actor_id"], text="fixture note", pixel_norm=[.25, .75], rev=0)
                cmd = self.command(editor, "annotation.upsert", note)
                first = client.post(room + "/commands", headers=token(editor), json=cmd)
                self.assertEqual(first.status_code, 200, first.text)
                event = ws.receive_json()
                self.assertEqual(event["data"]["payload"]["text"], note["text"])
                self.assertEqual(client.post(room + "/commands", headers=token(editor), json=cmd).json(), first.json())
                note["text"] = "different"
                self.assertEqual(client.post(room + "/commands", headers=token(editor), json=cmd).json()["code"],
                                 "OP_CONFLICT")
                cmd["op_id"] = "a new operation"
                self.assertEqual(client.post(room + "/commands", headers=token(editor), json=cmd).json()["code"],
                                 "STALE_REV")
                out_of_bounds = {**note, "id": "outside", "t_ms": media["duration_ms"] + 1}
                invalid_command = {**self.command(editor, "annotation.upsert", out_of_bounds), "op_id": "outside-op"}
                self.assertEqual(client.post(room + "/commands", headers=token(editor),
                                             json=invalid_command).status_code, 422)
            fit = [(0, 0), (6.1, 0), (0, 13.4), (6.1, 13.4), (1, 2), (5, 11)]
            independent = [(1, 1), (2, 3), (3, 5), (3.5, 7), (4, 9), (5, 10)]
            pair = lambda points: [dict(court_m=[x, y], pixel=[x * 60 + 20, y * 30 + 20]) for x, y in points]
            calibration = client.post(room + "/calibration", headers=auth,
                                      json=dict(start_ms=0, end_ms=1100, fit_points=pair(fit),
                                                check_points=pair(independent)))
            self.assertEqual(calibration.status_code, 200, calibration.text)
            self.assertEqual(calibration.json()["state"], "ACCEPTED")
            self.assertLess(calibration.json()["p95_m"], .001)
            for frame in frames[:5]:
                points = [dict(player_id=pid, foot_px=[120 + i * 30 + frame["frame_index"], 140 + 40 * i],
                               state="observed") for i, pid in enumerate(player_ids)]
                saved = client.post(room + "/observations", headers=auth,
                                    json=dict(frame_id=frame["frame_id"], points=points))
                self.assertEqual(saved.status_code, 200, saved.text)
            model_source_frame = frames[0]
            with Store(directory).connection(write=True) as db:
                mock_candidate = dict(
                    id="simulated-box", frame_id=model_source_frame["frame_id"], foot_px=[116, 138],
                    source="simulated", bbox=[100, 80, 130, 138], score=.82, model_version="synthetic fixture",
                )
                job = dict(status="SUCCEEDED", media_id=media["id"], calibration_id=calibration.json()["id"])
                db.execute("INSERT INTO jobs VALUES (?,?,?)", ("simulated-job", session["room_id"],
                           encode(dict(job=job, candidates=[mock_candidate], diagnostics=None))))
            binding = dict(player_id=player_ids[0], state="observed", candidate_job_id="simulated-job",
                           candidate_id="simulated-box")
            review_url = room + "/observations"
            self.assertEqual(client.post(review_url, headers=auth,
                                         json=dict(frame_id=frames[1]["frame_id"], points=[binding])).status_code, 422)
            accepted = client.post(review_url, headers=auth, json=dict(frame_id=model_source_frame["frame_id"], points=[binding]))
            self.assertEqual(accepted.status_code, 200, accepted.text)
            self.assertEqual(accepted.json()[0]["source"], "simulated")
            self.assertEqual(accepted.json()[0]["model_version"], "synthetic fixture")
            self.assertEqual(client.post(review_url, headers=auth, json=dict(frame_id=model_source_frame["frame_id"],
                             points=[{**binding, "player_id": player_ids[1]}])).status_code, 422)
            created = client.post(room + "/revisions", headers=auth, json={"base_rev": 0, "op_id": "publish"})
            self.assertEqual(created.status_code, 200, created.text)
            revision = created.json()
            self.assertEqual(revision["mode"], "simulated")
            self.assertEqual(client.post(room + "/revisions", headers=auth,
                                         json={"base_rev": 0, "op_id": "publish"}).json(), revision)
            points = [dict(player_id=s["player_id"], xy_m=s["xy_m"], source="actual_reference")
                      for s in revision["samples"] if s["t_ms"] == 0]
            branch = dict(id="branch", match_id=session["match_id"], reference_revision=revision["id"], t_ms=0,
                          positions=points, speed_m_s=3, window_s=.75, half="near", rev=0, state="SAVED")
            result = client.post(room + "/commands", headers=token(editor),
                                 json=self.command(editor, "branch.upsert", branch))
            self.assertEqual(result.status_code, 200, result.text)
            second_editor = client.post(room + "/invites", json=dict(role="editor", media_access=True), headers=auth).json()
            edit = {**branch, "rev": 1, "window_s": 1}
            first_editor = {**self.command(editor, "branch.upsert", edit), "op_id": "first-edit"}
            self.assertEqual(client.post(room + "/commands", headers=token(editor), json=first_editor).status_code, 200)
            second_edit = self.command(second_editor, "branch.upsert", {**edit, "window_s": 2})
            self.assertEqual(client.post(room + "/commands", headers=token(second_editor),
                                         json=second_edit).json()["code"], "STALE_REV")
            report = client.get(match + "/report", headers=auth,
                                params=dict(rally_id=rally["id"], branch_id=branch["id"])).json()
            self.assertGreater(report["coverage"]["measured"], 0)
            self.assertGreater(len(report["partner_spacing"]), 0)
            self.assertGreater(report["tactics"]["actual"]["union"], 0)
            self.assertEqual(report["mode"], "simulated")
            for fmt in ("csv", "html"):
                self.assertEqual(client.get(match + "/report", headers=auth, params=dict(format=fmt)).status_code, 200)
            raw = client.get(match + "/tracks", headers=auth).json()["revision"]
            self.assertEqual(raw, revision)
            playback = dict(position_ms=40, playing=True, rate=1, rev=0)
            command = self.command(session, "playback.set", playback, "playback")
            self.assertEqual(client.post(room + "/commands", headers=auth, json=command).status_code, 200)
            self.assertEqual(client.delete(room + "/members/" + editor["actor_id"], headers=auth).status_code, 204)
            self.assertEqual(client.get(room + "/snapshot", headers=token(editor)).status_code, 401)
        with TestClient(create_app(directory)) as reopened:
            persisted = reopened.get(room + "/snapshot", headers=auth).json()
            self.assertFalse(persisted["room"]["playback"]["playing"])
            self.assertEqual(persisted["room"]["playback"]["position_ms"], 40)
            self.assertEqual(persisted["room"]["revision"], revision)
            self.assertEqual(reopened.delete(room + "/calibration", headers=auth).status_code, 204)
            masked = reopened.get(match + "/report", headers=auth).json()
            self.assertIsNone(masked["players"][0]["distance_m"])

    @staticmethod
    def create(client):
        return client.post("/api/v1/matches", json=dict(name="Synthetic VFR smoke", players=["A1", "A2", "B1", "B2"])).json()

    @staticmethod
    def command(session, kind, payload, resource=None):
        return dict(room_id=session["room_id"], actor_id=session["actor_id"], resource_id=resource or payload["id"],
                    op_id="test-" + kind, type=kind, base_rev=payload["rev"], payload=payload)


class RealClipTest(unittest.TestCase):
    @unittest.skipUnless(os.getenv("COURTVISION_REAL_CLIP"), "set COURTVISION_REAL_CLIP to a permitted real video")
    def test_real_media_g1_api_input(self):
        path = Path(os.environ["COURTVISION_REAL_CLIP"])
        Path("local-data").mkdir(exist_ok=True)
        model = os.getenv("COURTVISION_MODEL_PATH")
        with (tempfile.TemporaryDirectory(dir="local-data") as directory,
              patch.dict(os.environ, {"VISION_ENABLED": "1" if model else "0", "MODEL_PATH": model or ""}),
              TestClient(create_app(directory)) as client):
            session = ReplayTest.create(client)
            auth = token(session)
            with path.open("rb") as source:
                response = client.post("/api/v1/matches/" + session["match_id"] + "/media",
                                       files={"file": source}, headers=auth, data={
                                           "source": os.environ["COURTVISION_REAL_SOURCE"],
                                           "rights": os.environ["COURTVISION_REAL_RIGHTS"], "confirm": "true"})
            self.assertEqual(response.status_code, 201, response.text)
            media = response.json()
            self.assertEqual(media["license_state"], "authorized")
            media_url = "/api/v1/media/" + media["id"]
            result = client.get(media_url + "/pts", headers=auth).json()
            self.assertGreater(len(result["frames"]), 100)
            self.assertEqual(result["frames"][0]["t_ms"], 0)
            self.assertEqual(client.get(media_url + "/stream", headers={**auth, "Range": "bytes=4-7"}).status_code, 206)
            if model:
                jobs = "/api/v1/matches/" + session["match_id"] + "/jobs"
                result = client.post(jobs, headers=auth, json={"end_ms": 1500, "interval_ms": 250})
                self.assertEqual(result.status_code, 202, result.text)
                record = "/api/v1/jobs/" + result.json()["id"]
                for _ in range(60):
                    output = client.get(record, headers=auth).json()
                    if output["job"]["status"] not in {"QUEUED", "RUNNING"}:
                        break
                    time.sleep(.25)
                self.assertEqual(output["job"]["status"], "SUCCEEDED", output)
                self.assertGreater(output["diagnostics"]["candidate_count"], 0)
                self.assertTrue(all(c["source"] == "model" and c["player_id"] is None for c in output["candidates"]))
                result = client.post(jobs, headers=auth, json={"end_ms": 9000})
                record = "/api/v1/jobs/" + result.json()["id"]
                self.assertEqual(client.post(record + "/cancel", headers=auth).json()["status"], "CANCELED")
                self.assertEqual(client.get(record, headers=auth).json()["candidates"], [])
