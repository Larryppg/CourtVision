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

    def test_correction_retains_prefix_and_does_not_reuse_stale_projection(self):
        def fake(path,frames,**kw):
            for f in frames:
                i=f["frame_index"]
                yield dict(**f,changed=i in [0,4],H=[[1,0,0],[0,1,0],[0,0,1]],verified=False,
                           status="manual" if kw["corrections"] and i>=4 else "candidate")
        with patch("src.plugins.vision.court_lines.iter_courts",side_effect=fake):
            self.assertEqual(self.req("court",dict(start_ms=0,end_ms=280)).status_code,202)
            self.assertEqual(self.wait("court")["rev"],1)
            marks=[dict(pixel=[x*300,y*200],court=[x,y]) for x in (0,1) for y in (0,1)]
            body=dict(start_ms=160,end_ms=240,rev=1,correction=dict(frame_id="m:4",points=marks))
            self.assertEqual(self.req("court",body).status_code,202)
            after=self.wait("court")
            self.assertEqual([(r["frame_index"],r["end_index"],r["status"]) for r in after["ranges"]],
                             [(0,3,"candidate"),(4,6,"manual")])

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

    def synthetic_bundle(self, indices):
        return dict(format="courtvision.wfbar-ball.v1",
            source=dict(sha256="0"*64,width_px=320,height_px=240,time_base_num=1,time_base_den=25,rotation=0,pts=list(range(8))),
            model=dict(name="WFBARNet",revision="fake",weight_name="fixture",weight_sha256="0"*64,pipeline="simulated"),
            results=[dict(frame_id=i,track=dict(visible=int(i!=5),score=.9,ball_xy=[10+20*i,90])) for i in indices])

    def track(self):
        return self.client.get(self.base.replace("/analysis/","/ball-track"),
            headers={"Authorization":"Bearer "+self.creds["host"]["token"]}).json()["track"]

    def test_fill_only_gaps_keep_review_and_distinguish_undetected_after_restart(self):
        def compute(*args,**kw):
            seen.append(kw["selected"])
            return self.synthetic_bundle(kw["selected"])
        seen=[]
        with patch("src.apps.server.shuttle_detection.detect",side_effect=compute):
            self.assertEqual(self.req("shuttle",dict(start_ms=80,end_ms=160)).status_code,202)
            first=self.wait("shuttle")
            self.assertEqual(first["coverage"]["processed"],3)
            self.assertEqual(first["coverage"]["gap"]["frame_index"],0)
            track=self.track()
            corrected=self.client.put(self.base.replace("/analysis/","/ball-track/frames/3"),
                headers={"Authorization":"Bearer "+self.creds["host"]["token"]},
                json=dict(track_id=track["id"],base_rev=0,mode="point",pixel=[20,12]))
            self.assertEqual(corrected.status_code,200)
            with TestClient(create_app(self.root)) as reopened:
                self.client=reopened
                self.assertEqual(self.req("shuttle",dict(start_ms=0,end_ms=320)).status_code,202)
                updated=self.wait("shuttle")
                self.assertEqual(updated["coverage"]["processed"],8)
                self.assertEqual(updated["coverage"]["undetected"],1)
                self.assertEqual(updated["coverage"]["manual"],1)
                self.assertIsNone(updated["coverage"]["gap"])
                self.assertEqual(seen,[[2,3,4],[0,1,5,6,7]])
                self.assertTrue(self.track()["rows"][2]["short_run"])
                self.assertNotIn("short_run",self.track()["rows"][3])
                row=self.track()["rows"][3]
                self.assertEqual((row["raw_pixel"],row["pixel"],row["correction_rev"]),([70,90],[20,12],1))
                self.assertEqual(self.track()["id"],track["id"])
                self.assertEqual(self.req("shuttle",dict(start_ms=0,end_ms=320)).status_code,409)

    def test_interrupted_chunk_survives_and_mixed_pipeline_never_merges(self):
        def stop(*args,**kw):
            kw["checkpoint"](self.synthetic_bundle([0,1,2]))
            raise CancelledError
        window=dict(start_ms=0,end_ms=320)
        with patch("src.apps.server.shuttle_detection.detect",side_effect=stop):
            self.req("shuttle",window)
            first=self.wait("shuttle")
            self.assertEqual(first["job"]["status"],"CANCELED")
            self.assertEqual(first["coverage"]["processed"],3)
        for bad in ("pipeline","order","pts"):
            result=self.synthetic_bundle(range(3,8))
            if bad=="pipeline":
                result["model"]["pipeline"]="different"
            elif bad=="order":
                result["results"][0]["frame_id"]=0
            else:
                result["source"]["pts"][5]=99
            with patch("src.apps.server.shuttle_detection.detect",return_value=result):
                self.assertEqual(self.req("shuttle",window).status_code,202)
                data=self.wait("shuttle")
                self.assertEqual(data["job"]["status"],"FAILED")
                self.assertEqual(data["coverage"]["processed"],3)
                self.assertEqual(self.track()["rows"][3]["state"],"missing")

    def test_long_shuttle_request_is_split_and_court_limit_remains(self):
        with self.store.connection(write=True) as db:
            s=self.store.state(db,room_id=self.creds["host"]["room_id"])
            s["media"]["public"]["duration_ms"]=92000
            self.store.save(db,s)
        body=dict(start_ms=0,end_ms=92000)
        self.assertEqual(self.req("court",body).status_code,422)
        with patch("src.apps.server.shuttle_detection.detect",return_value=self.synthetic_bundle(range(8))):
            self.assertEqual(self.req("shuttle",body).status_code,202)
            self.assertEqual(self.wait("shuttle")["coverage"]["processed"],8)

    def test_new_turn_does_not_hide_or_inherit_review_of_suppressed_turn(self):
        points=[[20,20],[30,20],[40,20],[45,29],[40,38],[30,38]]
        def run_chunk(*args,**kw):
            data=self.synthetic_bundle(kw["selected"])
            for r in data["results"]:
                r["track"].update(visible=1,ball_xy=points[r["frame_id"]])
            return data
        with patch("src.apps.server.shuttle_detection.detect",side_effect=run_chunk):
            self.req("shuttle",dict(start_ms=0,end_ms=160))
            first=self.wait("shuttle")
            self.assertEqual([c["frame_index"] for c in first["candidates"]],[2])
            action=dict(track_id=first["track_id"],frame_id="m:2",target_frame_id="m:2",
                        hitter_id=None,rev=0,state="accepted")
            self.assertEqual(self.req("shuttle/review",action).status_code,200)
            self.req("shuttle",dict(start_ms=0,end_ms=200))
            new=self.wait("shuttle")
            current,=new["candidates"]
            self.assertEqual(current["frame_index"],3)
            self.assertNotIn("review",current)
            saved,=new["prior_reviews"]
            self.assertEqual((saved["frame_index"],saved["review"]["state"]),(2,"accepted"))
            self.assertEqual(self.req("shuttle/review",dict(action,state="rejected",rev=1)).status_code,200)
            self.assertEqual(self.req("shuttle").json()["prior_reviews"][0]["review"]["rev"],2)
            self.assertEqual(self.req("shuttle/review",action).status_code,409)

    def test_damage_to_saved_chunk_aborts_before_new_inference(self):
        def run_chunk(*args,**kw):
            return self.synthetic_bundle(kw["selected"])
        with patch("src.apps.server.shuttle_detection.detect",side_effect=run_chunk) as detect:
            for begin,end in ((0,80),(120,200)):
                self.assertEqual(self.req("shuttle",dict(start_ms=begin,end_ms=end)).status_code,202)
                self.assertEqual(self.wait("shuttle")["job"]["status"],"SUCCEEDED")
            with self.store.connection(write=True) as db:
                db.execute("UPDATE ball_segments SET payload='[]' WHERE first_index=3")
            self.assertEqual(self.req("shuttle",dict(start_ms=240,end_ms=280)).status_code,422)
            self.assertEqual(detect.call_count,2)
