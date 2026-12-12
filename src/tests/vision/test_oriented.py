import unittest
from src.plugins.vision.oriented import OrientedTracking, rear_camera


def run_frame(tracker, index, feet):
    f = dict(frame_id=str(index), frame_index=index, pts=index, t_ms=index*40,
             time_base_num=1, time_base_den=25)
    raw = [dict(id=f"{index}-{i}", foot_px=[x, y], bbox=[x-6, y-20, x+6, y])
           for i, (x, y) in enumerate(feet)]
    tracker.advance_detections(f, raw, raw, {})
    return [p["candidate_id"] for p in tracker.result["frames"][-1]["players"]]


players = [dict(id=p) for p in "abcd"]
side = [(79, 32), (25, 80), (31, 45), (75, 90)]
H = [[0, .01, 0], [.01, 0, 0], [0, 0, 1]]


class OrientationTest(unittest.TestCase):
    def make(self, direction, ranges=()):
        return OrientedTracking(players, direction, .5, 100, 100, ranges)

    def test_side_reverse_and_dropout(self):
        t = self.make("left")
        self.assertEqual(run_frame(t, 0, side), ["0-2", "0-1", "0-0", "0-3"])
        self.assertEqual(run_frame(t, 1, side[1:]), ["1-1", "1-0", None, "1-2"])
        self.assertEqual(run_frame(t, 2, side), ["2-2", "2-1", "2-0", "2-3"])
        self.assertEqual(run_frame(self.make("right"), 0, side), ["0-0", "0-3", "0-2", "0-1"])

    def test_bystander_and_net_do_not_force_four(self):
        self.assertEqual(run_frame(self.make("left"), 0, side+[(15, 51)]), [None,None,"0-0","0-3"])
        self.assertEqual(run_frame(self.make("left"), 0, side[:3]+[(50, 69)]), ["0-2","0-1",None,None])

    def test_projection_filters_offcourt_and_disables_stale_mapping(self):
        t = self.make("court", [dict(frame_index=0,end_index=0,H=H),dict(frame_index=2,end_index=2,H=H)])
        self.assertEqual(run_frame(t,0,side+[(115,75)]),["0-2","0-1","0-0","0-3"])
        self.assertEqual(run_frame(t,1,side),[None]*4)
        run_frame(t,2,side)
        self.assertNotEqual(t.result["candidate_tracks"]["0-1"],t.result["candidate_tracks"]["2-1"])
        self.assertEqual(run_frame(self.make("court"),0,side),[None]*4)

    def test_no_recovery_across_net(self):
        t = self.make("left")
        run_frame(t,0,[(48, 32), (25,80), (68,45), (75,90)])
        self.assertIsNone(run_frame(t,1,[(51,32), (25,80), (68,45), (75,90)])[0])

    def test_repositioned_same_camera_retains_tracks_but_cut_does_not(self):
        moved=[[0,.01,.001],[.01,0,0],[0,0,1]]
        t=self.make("court",[dict(frame_index=0,end_index=0,H=H),
            dict(frame_index=1,end_index=1,anchor_frame=0,registered=True,H=moved),
            dict(frame_index=2,end_index=2,H=H)])
        for i in range(3):
            run_frame(t,i,side)
        ids=t.result["candidate_tracks"]
        self.assertEqual(ids["0-1"],ids["1-1"])
        self.assertNotEqual(ids["1-1"],ids["2-1"])

    def test_low_rear_divider(self):
        self.assertEqual(run_frame(self.make("near"),0,side),["0-1","0-3","0-2","0-0"])

    def test_rear_recovery_only_with_known_rear_orientation(self):
        self.assertFalse(rear_camera([{"H":H}]))
        self.assertFalse(rear_camera([{"H":None}]))
        self.assertFalse(rear_camera([]))
        rear=[[.01,.0025,-.25],[0,-.005,.5],[0,.005,.5]]
        self.assertTrue(rear_camera([{"H":rear}]))
        self.assertFalse(rear_camera([{"H":rear,"local_only":True}]))
        self.assertFalse(rear_camera([{"H":rear},{"H":H}]))

    def test_diagonal_post_direction(self):
        net=[(.1,.4),(.9,.6)]
        feet=[(15,53),(48,77),(35,24),(88,55)]
        for points, expected in [(net,[0,1,2,3]),(net[::-1],[3,2,1,0])]:
            t=OrientedTracking(players,"net",.5,100,100,[],points)
            self.assertEqual(run_frame(t,0,feet),["0-"+str(i) for i in expected])
