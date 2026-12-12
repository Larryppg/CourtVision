"""Direction-aware provisional association. Never emits calibrated positions."""
from bisect import bisect_right

from .tracklets import DoublesTracking


def rear_camera(ranges):
    """Run legacy far-end crop recovery only on a consistent rear view."""
    import numpy as np
    if not ranges:
        return False
    for item in ranges:
        if not item.get("H") or item.get("local_only"):
            return False
        try:
            p = np.linalg.inv(item["H"]) @ np.array([[0,1,0,1],[0,0,1,1],[1,1,1,1]])
        except np.linalg.LinAlgError:
            return False
        if np.any(np.abs(p[2]) < 1e-8):
            return False
        x,y = p[:2]/p[2]
        if not (min(y[:2])>max(y[2:]) and x[0]<x[2]<x[3]<x[1]):
            return False
    return True


class OrientedTracking(DoublesTracking):
    version = "doubles-oriented-iou-shirt-v1"

    def __init__(self, players, direction, divider, width, height, ranges, net=None):
        super().__init__(players)
        self.direction, self.divider, self.net = direction, divider, net
        self.width, self.height = width, height
        self.ranges = ranges
        self.starts = [r["frame_index"] for r in ranges]
        self.result.update(binding_method=direction, divider=divider, net=net)
        self.mapping = None
        self.anchor = None

    def classify(self, point):
        if not point:
            return None
        x, y = point
        if self.direction == "court":
            if not self.mapping:
                return None
            a, b, w = (u*x+v*y+k for u,v,k in self.mapping)
            if abs(w) < 1e-8 or not (0 <= a/w <= 1 and 0 <= b/w <= 1):
                return None
            side, order = b/w - .5, a/w
        else:
            x, y = x/self.width, y/self.height
            if self.net:
                (u, v), (s, t) = self.net
                # A is on the left of the directed line in image coordinates (y increases down).
                side, order = ((t-v)*(x-u)-(s-u)*(y-v)), ((s-u)*(x-u)+(t-v)*(y-v))
            elif self.direction in ("left", "right"):
                side, order = x-self.divider, y
                if self.direction == "right":
                    side *= -1
            else:
                side, order = self.divider-y, x
        return (int(side > 0), order) if abs(side) > 1e-8 else None

    def advance_detections(self, frame, raw, selected, appearance):
        if self.direction == "court":
            index = frame["frame_index"]
            i = bisect_right(self.starts, index)-1
            current = self.ranges[i] if i >= 0 and self.ranges[i]["end_index"] >= index else {}
            if current.get("local_only"):
                current = {}
            anchor = current.get("anchor_frame",current.get("reference_frame",current.get("frame_index")))
            if anchor != self.anchor or bool(self.mapping) != bool(current.get("H")):
                # Reacquire separately after a cut. Never reuse a previous camera's identity evidence.
                self.tracker.active.clear()
                self.bound.clear()
                self.last_seen.clear()
                self.shirts.clear()
            self.mapping = current.get("H")
            self.anchor = anchor
        self.placement = {c["id"]: self.classify(c["foot_px"]) for c in selected}
        self.advance(frame, [c for c in selected if self.placement[c["id"]] is not None], appearance)

    def accepts(self, owner, item):
        return self.players.index(owner)//2 == self.placement[item["id"]][0]

    def initialize(self, frame, candidates, visible, appearance):
        for team in (0,1):
            players = self.players[2*team:2*team+2]
            if any(p in self.bound for p in players):
                continue
            group = [c for c in candidates if self.placement[c["id"]][0] == team]
            if len(group) != 2:
                continue
            group.sort(key=lambda c:self.placement[c["id"]][1])
            if self.placement[group[0]["id"]] == self.placement[group[1]["id"]]:
                continue
            tracks = [self.result["candidate_tracks"].get(c["id"]) for c in group]
            if not all(t in visible for t in tracks):
                continue
            for player, track, item in zip(players, tracks, group, strict=True):
                self.bound[player] = track
                if appearance.get(item["id"]):
                    self.shirts[player] = appearance[item["id"]]
            if not self.result["initial_frame_id"]:
                self.result["initial_frame_id"] = frame["frame_id"]

    def finish(self, candidates):
        # Rear-camera paired crops and backward filling are not evidence of side-view identity.
        return self.result
