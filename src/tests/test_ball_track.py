import copy
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from src.apps.server.app import create_app
from src.apps.server.ball_track import Bundle
from src.packages.session_core.store import Store
from src.scripts.pack_wfbar_ball import pack


class BallImportTest(TestCase):
    def setUp(self):
        Path("local-data").mkdir(exist_ok=True)
        tmp = self.enterContext(TemporaryDirectory(dir="local-data"))
        self.root = Path(tmp)
        self.client = self.enterContext(TestClient(create_app(self.root)))
        self.session = self.client.post("/api/v1/matches", json=dict(name="球路契约 fixture", players=list("ABCD"))).json()
        self.url = "/api/v1/rooms/" + self.session["room_id"] + "/ball-track"
        self.host = self.headers(self.session)
        original = "a"*64
        self.pts = [103, 133, 189, 189, 245]
        self.bundle = dict(format="courtvision.wfbar-ball.v1", source=dict(sha256=original,
            width_px=120, height_px=80, rotation=0, time_base_num=1, time_base_den=1000, pts=self.pts),
            model=dict(name="WFBARNet", revision="simulated-contract-fixture", weight_sha256="b"*64,
                       weight_name="fixture-only", pipeline="test fixture"), results=[
                dict(frame_id=i, track=dict(visible=v, ball_xy=xy, score=.8 if v else .15))
                for i,v,xy in [(4,1,[11,31]), (0,1,[0,0]), (1,0,[-1,-1]), (3,1,[20,30])]])
        self.store = Store(self.root)
        with self.store.connection(write=True) as db:
            s = self.store.state(db, room_id=self.session["room_id"])
            self.frames = [dict(frame_index=i, pts=p, t_ms=p-103, media_id="video", frame_id=f"video:{i}",
                                time_base_num=1,time_base_den=1000) for i,p in enumerate(self.pts)]
            s["media"] = dict(public=dict(id="video",width_px=120,height_px=80, duration_ms=180),
                              frames=self.frames, rotation=0, frames_count=len(self.frames),
                              provenance=dict(sha256=original, synthetic=True))
            self.editor = self.headers(self.store.grant(db,s,"editor",True))
            self.viewer = self.headers(self.store.grant(db,s,"viewer",True))
            self.no_media = self.headers(self.store.grant(db,s,"viewer",False))
            self.store.save(db,s)

    @staticmethod
    def headers(session):
        return {"Authorization":"Bearer "+session["token"]}

    def upload(self, bundle=None, rev=0, headers=None):
        return self.client.post(self.url,headers=headers or self.host,
                                json={"base_rev":rev,"bundle":self.bundle if bundle is None else bundle})

    def edit(self, track, mode, revision, pixel=None, index=1, headers=None):
        return self.client.put(f"{self.url}/frames/{index}",headers=headers or self.editor,
                               json=dict(track_id=track,mode=mode,base_rev=revision,pixel=pixel))

    def test_original_pts_gaps_authorization_versions_and_restoration(self):
        self.assertEqual(self.client.get(self.url,headers=self.no_media).status_code,403)
        self.assertEqual(self.upload(headers=self.editor).status_code,403)
        response=self.upload()
        self.assertEqual(response.status_code,200,response.text)
        t=response.json()["track"]
        self.assertEqual([r["pts"] for r in t["rows"]], self.pts)
        self.assertEqual([r["state"] for r in t["rows"]], ["observed","invisible","missing","observed","observed"])
        self.assertEqual(t["rows"][0]["pixel"],[0,0])
        tid=t["id"]
        self.assertEqual(self.edit(tid,"point",0,[1,2],headers=self.viewer).status_code,403)
        changed=self.edit(tid,"point",0,[1,2]).json()["track"]
        self.assertEqual(changed["rows"][1]["source"],"manual")
        self.assertIsNone(changed["rows"][1]["raw_pixel"])
        self.assertEqual(self.edit(tid,"invisible",0).status_code,409)
        self.assertEqual(self.edit(tid,"point",1,[120,3]).status_code,422)
        self.assertEqual(self.upload().json()["track"]["rows"][1]["pixel"],[1,2])
        self.assertEqual(self.edit(tid,"invisible",0,index=3).json()["track"]["rows"][3]["raw_pixel"],[20,30])
        self.assertIsNone(self.client.get(self.url,headers=self.host).json()["track"]["rows"][3]["pixel"])
        with TestClient(create_app(self.root)) as restarted:
            self.assertEqual(restarted.get(self.url,headers=self.viewer).json()["track"]["rows"][1]["pixel"],[1,2])
        other=copy.deepcopy(self.bundle)
        other["model"]["revision"]="second-fixture"
        self.assertEqual(self.upload(other,1).status_code,409)
        current=self.upload(other,3).json()["track"]
        self.assertEqual(current["rows"][1]["pixel"],[1,2])
        self.assertEqual(self.edit(tid,"restore",1).status_code,409)
        restored=self.edit(current["id"],"restore",1).json()["track"]["rows"][1]
        self.assertEqual((restored["source"],restored["state"],restored["correction_rev"]),("model","invisible",2))
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM ball_imports").fetchone()[0],2)
            self.assertEqual(db.execute("SELECT count(*) FROM ball_reviews").fetchone()[0],3)
        with patch.dict(os.environ, BALL_TRACK_ENABLED="false"), TestClient(create_app(self.root)) as disabled:
            self.assertFalse(disabled.get(self.url,headers=self.host).json()["enabled"])
            self.assertEqual(disabled.post(self.url,headers=self.host,json=dict(bundle=self.bundle,base_rev=4)).status_code,503)

    def test_refuse_mismatched_source_and_map_an_original_segment(self):
        for key,value in [("pts",[0,30,86,86,142]),("sha256","c"*64),("time_base_den",90000),
                          ("width_px",300),("rotation",180)]:
            bundle=copy.deepcopy(self.bundle)
            bundle["source"][key]=value
            self.assertEqual(self.upload(bundle).status_code,422,key)
        for change in [dict(frame_id=0),dict(frame_id=5),dict(track=dict(ball_xy=[120,5],visible=1,score=.8))]:
            bundle=copy.deepcopy(self.bundle)
            bundle["results"][0].update(change)
            self.assertEqual(self.upload(bundle).status_code,422,change)
        self.assertIsNone(self.client.get(self.url,headers=self.host).json()["track"])
        with self.store.connection(write=True) as db:
            state=self.store.state(db,room_id=self.session["room_id"])
            state["media"]["provenance"]=dict(sha256="c"*64,segments=[dict(sha256="a"*64,
                start_index=2,count=3,time_base=[1,600],original_pts=[44,64,88])])
            self.store.save(db,state)
        self.bundle["source"].update(time_base_den=600,pts=[44,64,88])
        self.bundle["results"]=[self.bundle["results"][1]]
        rows=self.upload().json()["track"]["rows"]
        self.assertEqual([(r["frame_index"],r["pts"],r["source_pts"]) for r in rows],
                         [(2,189,44),(3,189,64),(4,245,88)])

    def test_pair_raw_export_with_original_manifest(self):
        raw, manifest, output = [self.root / f for f in ("raw.json", "manifest.json", "bundle.json")]
        raw.write_bytes(json.dumps([{**r, "pose": []} for r in self.bundle["results"]]).encode())
        meta = dict(format="courtvision.wfbar-ball-manifest.v1", observations="direct_heatmap",
                    results_sha256=hashlib.sha256(raw.read_bytes()).hexdigest(),
                    source=self.bundle["source"], model=self.bundle["model"])
        manifest.write_text(json.dumps(meta), encoding="utf-8")
        pack(raw, manifest, output)
        paired = json.loads(output.read_bytes())
        self.assertEqual(self.bundle, paired)
        schema = json.loads((Path(__file__).resolve().parents[1] /
                             "packages/contracts/wfbar-ball.v1.schema.json").read_bytes())
        self.assertEqual(schema, Bundle.model_json_schema())
        Draft202012Validator(schema).validate(paired)
        self.assertEqual(self.upload(paired).status_code, 200)
        paired["results"][0]["track"]["interpolated"] = True
        self.assertEqual(self.upload(paired).status_code, 422)
        manifest.write_text(json.dumps({**meta, "observations":"postprocessed"}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "direct observations"):
            pack(raw, manifest, output)
        manifest.write_text(json.dumps(meta), encoding="utf-8")
        raw.write_bytes(b"[]")
        with self.assertRaisesRegex(ValueError, "digest"):
            pack(raw, manifest, output)
