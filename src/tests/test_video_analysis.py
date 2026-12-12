"""Authorization, cancellation, stale revisions and provenance on simulated frames."""
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from concurrent.futures import CancelledError
from fastapi.testclient import TestClient

from src.apps.server.app import create_app
from src.apps.server.video_analysis import LocalAnalysis
from src.packages.session_core.store import Store


class AnalysisTest(TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory(dir="local-data")))
        self.enterContext(patch.dict(os.environ,VISION_ENABLED="true",BALL_TRACK_ENABLED="true"))
        self.client=self.enterContext(TestClient(create_app(self.root)))
        host=self.client.post("/api/v1/matches",json=dict(name="synthetic",players=list("ABCD"))).json()
        self.base="/api/v1/rooms/"+host["room_id"]+"/analysis/"
        self.store=Store(self.root)
        self.creds={"host":host}
        with self.store.connection(write=True) as db:
            state=self.store.state(db,room_id=host["room_id"])
            for role in ("viewer","editor","hidden"):
                self.creds[role]=self.store.grant(db,state,"viewer" if role=="hidden" else role,role!="hidden")
            self.frames=[dict(media_id="m",frame_index=i,frame_id=f"m:{i}",pts=i,t_ms=i*40,time_base_num=1,time_base_den=25) for i in range(8)]
            state["media"]=dict(public=dict(id="m",duration_ms=320,width_px=320,height_px=240,license_state="synthetic"),
                original="x",rotation=0,frames=self.frames,frames_count=8,provenance=dict(sha256="0"*64))
            self.store.save(db,state)
        self.enterContext(patch("src.apps.server.shuttle_detection.available",return_value=True))

    def req(self,kind,body=None,role="host"):
        return self.client.request("GET" if body is None else "POST",self.base+kind,
            headers={"Authorization":"Bearer "+self.creds[role]["token"]},json=body)

    def wait(self,kind):
        for _ in range(80):
            data=self.req(kind).json()
            if data["job"]["status"] not in ("QUEUED","RUNNING"):
                return data
            time.sleep(.025)
        self.fail("job never completed")

    def test_no_success_without_committed_results(self):
        analysis=LocalAnalysis(self.store,{"vision":True,"ball_track":True})
        self.addCleanup(analysis.close)
        result=dict(id="new",status="SUCCEEDED")
        analysis.active["r","court"]=(result,None)
        old={"room_id":"r","media":{},"last_analysis":{"court":dict(id="old",status="SUCCEEDED")}}
        self.assertEqual(analysis.status(None,old,"court")["job"]["status"],"RUNNING")
        old["last_analysis"]["court"]=result
        self.assertEqual(analysis.status(None,old,"court")["job"]["status"],"SUCCEEDED")
        analysis.active.clear()

    def test_disabled_panels_return_empty_collections(self):
        analysis=LocalAnalysis(self.store,{"vision":False,"ball_track":True})
        self.addCleanup(analysis.close)
        self.assertEqual(analysis.status(None,{},"court")["ranges"],[])
        self.assertEqual(analysis.status(None,{},"shuttle")["candidates"],[])

    def test_flags_access_and_cancel(self):
        def cancel(*args,**kwargs):
            for i in range(100):
                if kwargs["cancelled"]():
                    raise CancelledError
                time.sleep(.02)
        for kind in ("shuttle","court"):
            self.assertEqual(403,self.req(kind,role="hidden").status_code)
            self.assertEqual(403,self.req(kind,dict(start_ms=0,end_ms=200),role="editor").status_code)
            self.assertEqual(422,self.req(kind,dict(start_ms=0,end_ms=999)).status_code)
        with patch("src.apps.server.shuttle_detection.detect",side_effect=cancel):
            job=self.req("shuttle",dict(start_ms=0,end_ms=200)).json()
            self.assertEqual(self.req("shuttle/cancel",dict(id=job["id"])).status_code,200)
            self.assertEqual(self.wait("shuttle")["job"]["status"],"CANCELED")
        with patch.dict(os.environ,VISION_ENABLED="false"),TestClient(create_app(self.root)) as c:
            self.client=c
            for kind in ("shuttle","court"):
                self.assertFalse(self.req(kind).json()["enabled"])
                self.assertEqual(self.req(kind,dict(start_ms=0,end_ms=200)).status_code,503)

    def test_court_ranges_invalidate_and_never_calibrate(self):
        def fake(path,frames,**kw):
            for f in frames:
                i=f["frame_index"]
                yield dict(**f,changed=i in [0,4],H=None if i>=4 else [[1,0,0],[0,1,0],[0,0,1]],verified=False,
                           status="candidate" if i<4 else "unavailable")
        body=dict(start_ms=40,end_ms=240,rev=0)
        with patch("src.plugins.vision.court_lines.iter_courts",side_effect=fake):
            self.assertEqual(self.req("court",body).status_code,202)
            data=self.wait("court")
            self.assertEqual([(r["frame_index"],r["end_index"]) for r in data["ranges"]],[(1,3),(4,6)])
            self.assertIsNone(data["ranges"][1]["H"])
            self.assertEqual(self.req("court",body).status_code,409)
            with self.store.connection() as db:
                self.assertEqual(self.store.state(db,room_id=self.creds["host"]["room_id"])["calibrations"],[])

    def test_model_review_preserves_raw_and_checks_version(self):
        result=dict(format="courtvision.wfbar-ball.v1",
            source=dict(sha256="0"*64,width_px=320,height_px=240,time_base_num=1,time_base_den=25,rotation=0,pts=list(range(8))),
            model=dict(name="WFBARNet",revision="synthetic",weight_name="fake",weight_sha256="0"*64,pipeline="simulation"),
            results=[dict(frame_id=i,track=dict(visible=1,score=.9,ball_xy=[x,90])) for i,x in enumerate([50,60,70,60,50])])
        with patch("src.apps.server.shuttle_detection.detect",return_value=result):
            self.assertEqual(self.req("shuttle",dict(start_ms=0,end_ms=160)).status_code,202)
            data=self.wait("shuttle")
            c,=data["candidates"]
            self.assertEqual(c["frame_id"],"m:2")
            action=dict(frame_id=c["frame_id"],track_id=data["track_id"],target_frame_id="m:3",state="accepted",rev=0,hitter_id=None)
            self.assertEqual(self.req("shuttle/review",action,"viewer").status_code,403)
            self.assertEqual(self.req("shuttle/review",action,"editor").status_code,200)
            self.assertEqual(self.req("shuttle/review",action).status_code,409)
            c,=self.req("shuttle").json()["candidates"]
            self.assertEqual((c["frame_id"],c["review"]["frame_id"]),("m:2","m:3"))
            self.assertEqual(self.req("shuttle/review",dict(action,rev=1,state="rejected")).status_code,200)
            self.assertEqual(self.req("shuttle").json()["candidates"][0]["review"]["state"],"rejected")
