"""Offline image-space tracklets with a separate, provisional doubles roster binding."""

from collections import defaultdict
from functools import lru_cache
from math import sqrt

MIN_IOU = .20
AMBIGUITY_COST = .10
MAX_GAP_MS = 500
MAX_BOXES = 12


def shirt_similarity(first, second):
    return sum(sqrt(a * b) for a, b in zip(first, second, strict=True))


def iou(first, second):
    left, top = max(first[0], second[0]), max(first[1], second[1])
    right, bottom = min(first[2], second[2]), min(first[3], second[3])
    if left >= right or top >= bottom:
        return 0.0
    overlap = (right - left) * (bottom - top)
    first_area = (first[2] - first[0]) * (first[3] - first[1])
    second_area = (second[2] - second[0]) * (second[3] - second[1])
    return overlap / (first_area + second_area - overlap)


def near_ties(edges):
    ordered = sorted(edges, key=lambda edge: -edge[1])
    if len(ordered) < 2:
        return []
    best = ordered[0][1]
    similar = [index for index, overlap in ordered if .5 * (best - overlap) <= AMBIGUITY_COST]
    return similar if len(similar) > 1 else []


def best_assignment(rows, number_of_boxes):
    """Maximize match count, then total overlap over the bounded visible group."""
    @lru_cache(maxsize=None)
    def match(track, used):
        if track == len(rows):
            return 0, 0.0, ()
        best = match(track + 1, used)
        for box, overlap in rows[track]:
            mask = 1 << box
            if used & mask:
                continue
            count, score, pairs = match(track + 1, used | mask)
            candidate = (count + 1, score + overlap, ((track, box),) + pairs)
            if candidate[:2] > best[:2]:
                best = candidate
        return best

    if len(rows) > MAX_BOXES or number_of_boxes > MAX_BOXES:
        return ()
    return match(0, 0)[2]


class ImageTracklets:
    def __init__(self):
        self.active = {}
        self.last_time = -1
        self.next_id = 0

    def advance(self, t_ms, boxes, compatible=None):
        if type(t_ms) is not int or t_ms < 0 or t_ms < self.last_time:
            raise ValueError("Tracklet frames require ordered integer timestamps")
        self.last_time = t_ms
        expired = [track for track, (last_seen, _) in self.active.items() if t_ms - last_seen > MAX_GAP_MS]
        for track in expired:
            self.active.pop(track)
        tracks = list(self.active)
        if len(tracks) > MAX_BOXES or len(boxes) > MAX_BOXES:
            return dict(detections=[{"track_id": None, "state": "ambiguous"} for _ in boxes],
                        missing=tracks, expired=expired, ambiguous_tracks=tracks)

        rows = []
        columns = [[] for _ in boxes]
        for row, track in enumerate(tracks):
            overlaps = [iou(self.active[track][1], box) for box in boxes]
            edges = [(c, overlap) for c, overlap in enumerate(overlaps)
                     if overlap >= MIN_IOU and (compatible is None or compatible(track, c))]
            for col, overlap in edges:
                columns[col].append((row, overlap))
            rows.append(edges)
        ambiguous_rows, ambiguous_cols = set(), set()
        for row, edges in enumerate(rows):
            tied = near_ties(edges)
            if tied:
                ambiguous_rows.add(row)
                ambiguous_cols.update(tied)
        for col, edges in enumerate(columns):
            tied = near_ties(edges)
            if tied:
                ambiguous_cols.add(col)
                ambiguous_rows.update(tied)
        eligible = [[(col, overlap) for col, overlap in edges if col not in ambiguous_cols]
                    if row not in ambiguous_rows else [] for row, edges in enumerate(rows)]
        assigned = {col: tracks[row] for row, col in best_assignment(eligible, len(boxes))}
        used_tracks = set(assigned.values())
        missing = [track for track in tracks if track not in used_tracks]
        detections = []
        for index, box in enumerate(boxes):
            track = assigned.get(index)
            if index in ambiguous_cols or track is None and columns[index]:
                detections.append(dict(track_id=None, state="ambiguous"))
                continue
            state = "associated" if track is not None else "new"
            if track is None:
                self.next_id += 1
                track = self.next_id
            self.active[track] = t_ms, box
            detections.append(dict(track_id=track, state=state))
        return dict(detections=detections, missing=missing, expired=expired,
                    ambiguous_tracks=[tracks[row] for row in sorted(ambiguous_rows)])


class DoublesTracking:
    """Bind four roster slots once in rear-view convention. Retain unresolved raw segments."""

    version = "rear-doubles-iou-shirt-v1"
    completed_version = "rear-doubles-iou-shirt-bidirectional-v2"

    def __init__(self, players):
        self.players = [player["id"] for player in players]
        if len(set(self.players)) != 4 or len(self.players) != 4:
            raise ValueError("Doubles tracking requires four distinct roster players")
        self.tracker = ImageTracklets()
        self.bound = {}
        self.last_seen = {}
        self.shirts = {}
        self.histograms = {}
        self.paired = {}
        self.result = dict(version=self.version, initial_frame_id=None,
                           binding_method="near_pair_then_far_pair_left_to_right",
                           frames=[], candidate_tracks={})

    def advance_detections(self, frame, raw, selected, appearance):
        """Keep independent paired crops out of the forward continuity graph."""
        baseline = [c for c in raw if not (c.get("model_version") or "").endswith(":paired-crop-v1")]
        self.advance(frame, baseline, appearance)
        if {c["id"] for c in selected} != {c["id"] for c in baseline} and 2 <= len(selected) <= 4:
            pair = sorted((c for c in selected if c["foot_px"]), key=lambda c: c["foot_px"][1])[:2]
            if len(pair) == 2 and all(appearance.get(c["id"]) for c in pair):
                self.paired[frame["frame_id"]] = [(c, appearance[c["id"]]) for c in pair]

    def finish(self, candidates):
        """Trace an identified segment back through its existing image detections."""
        if self.result["version"] == self.completed_version:
            return self.result
        frames = self.result["frames"]
        tracks = self.result["candidate_tracks"]
        by_frame = {}
        for item in candidates:
            track = tracks.get(item["id"])
            if track is not None and item["foot_px"]:
                by_frame.setdefault(item["frame_id"], {})[track] = item
        owners = {}
        for frame in frames:
            for row in frame["players"]:
                if row["state"] == "observed":
                    owners.setdefault(row["track_id"], set()).add(row["player_id"])
        future = {}
        for frame in reversed(frames):
            detections = by_frame.get(frame["frame_id"], {})
            time = frame["t_ms"]
            for row in frame["players"]:
                player = row["player_id"]
                if row["state"] == "observed":
                    track = row["track_id"]
                    if track in detections:
                        future[player] = time, track, detections[track]["bbox"]
                    continue
                if row["state"] == "uninitialized" or player not in future:
                    continue
                later, track, box = future[player]
                item = detections.get(track)
                if (not item or later - time > MAX_GAP_MS or owners[track] != {player}
                        or iou(box, item["bbox"]) < .50):
                    continue
                row.update(state="observed", track_id=track, candidate_id=item["id"],
                           association="backward_tracklet")
                future[player] = time, track, item["bbox"]
        self.recover_near_anchors(candidates, owners)
        self.flag_mixed_shirts(candidates)
        self.apply_independent_pairs()
        self.result["version"] = self.completed_version
        return self.result

    def apply_independent_pairs(self):
        """Replace only this frame when two distinct observed shirts agree on their owners."""
        far = self.players[2:]
        if not all(p in self.shirts for p in far):
            return
        tracks = self.result["candidate_tracks"]
        next_track = max(tracks.values(), default=0) + 1
        last = {}
        for frame in self.result["frames"]:
            pair = self.paired.get(frame["frame_id"])
            if not pair:
                continue
            rows = {r["player_id"]: r for r in frame["players"]}
            near = {rows[p]["candidate_id"] for p in self.players[:2]}
            choices = {}
            for item, shirt in pair:
                scores = sorted(((shirt_similarity(shirt, self.shirts[p]), p) for p in far), reverse=True)
                best, p = scores[0]
                if (item["id"] not in near and best >= .82 and best - scores[1][0] >= .18):
                    choices[p] = item
            if len(choices) != 2:
                continue
            for p, item in choices.items():
                row = rows[p]
                cid = item["id"]
                if row["candidate_id"] == cid:
                    continue
                track = tracks.get(cid)
                if track is None:
                    prior = last.get(p)
                    if prior and prior[0] == frame["frame_index"] - 1 and iou(prior[2], item["bbox"]) >= .5:
                        track = prior[1]
                    else:
                        track = next_track
                        next_track += 1
                    tracks[cid] = track
                    last[p] = frame["frame_index"], track, item["bbox"]
                row.update(state="observed", candidate_id=cid, track_id=track,
                           association="paired_crop_shirts")

    def recover_near_anchors(self, candidates, owners):
        """Use nearby observed shirts and boxes to identify previously unbound detections."""
        frames = self.result["frames"]
        tracks = self.result["candidate_tracks"]
        by_id = {c["id"]: c for c in candidates}
        by_frame = defaultdict(list)
        for c in candidates:
            if c["foot_px"] and self.histograms.get(c["id"]):
                by_frame[c["frame_id"]].append(c)
        anchors = defaultdict(dict)
        for order in (frames, reversed(frames)):
            nearest = {}
            for f in order:
                for r in f["players"]:
                    p = r["player_id"]
                    if r["state"] == "observed":
                        nearest[p] = f["t_ms"], by_id[r["candidate_id"]]
                    elif r["state"] != "uninitialized" and p in nearest:
                        t, anchor = nearest[p]
                        if abs(f["t_ms"] - t) <= MAX_GAP_MS and self.histograms.get(anchor["id"]):
                            anchors[f["frame_id"]].setdefault(p, []).append(anchor)
        next_track = max(tracks.values(), default=0) + 1
        recovered = {}
        for f in frames:
            refs = anchors[f["frame_id"]]
            if len(by_frame[f["frame_id"]]) > MAX_BOXES:
                continue
            occupied = [by_id[r["candidate_id"]] for r in f["players"] if r["state"] == "observed"]
            matches = defaultdict(list)
            for c in by_frame[f["frame_id"]]:
                if any(iou(c["bbox"], taken["bbox"]) >= .60 for taken in occupied):
                    continue
                track = tracks.get(c["id"])
                choices = []
                for p, samples in refs.items():
                    if track in owners and owners[track] != {p}:
                        continue
                    for anchor in samples:
                        height = anchor["bbox"][3] - anchor["bbox"][1]
                        if (iou(c["bbox"], anchor["bbox"]) < .45 or
                                abs(c["foot_px"][1] - anchor["foot_px"][1]) > .20 * height):
                            continue
                        shirt = self.histograms[c["id"]]
                        template = self.shirts.get(p)
                        if (template and shirt_similarity(shirt, template) >= .82
                                and shirt_similarity(shirt, self.histograms[anchor["id"]]) >= .90):
                            choices.append(p)
                            break
                if len(choices) == 1:
                    matches[choices[0]].append(c)
            for row in f["players"]:
                p = row["player_id"]
                if len(matches[p]) != 1:
                    continue
                item = matches[p][0]
                track = tracks.get(item["id"])
                if track is None:
                    prior = recovered.get(p)
                    if prior and prior[0] == f["frame_index"] - 1 and iou(prior[2], item["bbox"]) >= .5:
                        track = prior[1]
                    else:
                        track = next_track
                        next_track += 1
                    tracks[item["id"]] = track
                    recovered[p] = f["frame_index"], track, item["bbox"]
                owners.setdefault(track, set()).add(p)
                row.update(state="observed", track_id=track, candidate_id=item["id"], association="nearby_shirt")

    def flag_mixed_shirts(self, candidates):
        """A box containing two distinctive nearby shirts has an unreliable bottom midpoint."""
        if len(self.shirts) < 2:
            return
        by_id = {c["id"]: c for c in candidates}
        frames = self.result["frames"]
        nearby = defaultdict(list)
        clear_feet = defaultdict(lambda: defaultdict(list))
        for order in (frames, reversed(frames)):
            last = {}
            clear = {}
            for frame in order:
                observed = [r for r in frame["players"] if r["candidate_id"]]
                for row in frame["players"]:
                    player, cid = row["player_id"], row["candidate_id"]
                    if cid and player in self.shirts and self.histograms.get(cid):
                        if shirt_similarity(self.histograms[cid], self.shirts[player]) >= .88:
                            box = by_id[cid]["bbox"]
                            last[player] = frame["t_ms"], box
                            others = [r for r in observed if r["player_id"] != player]
                            # A clean anchor needs visible peers, separated footprints and a distinct shirt.
                            if len(others) == 3 and all(iou(box, by_id[r["candidate_id"]]["bbox"]) < .12 for r in others):
                                clear[player] = frame["t_ms"], box
                nearby[frame["frame_id"]].extend((p, box) for p, (time, box) in last.items()
                                                  if abs(frame["t_ms"] - time) <= MAX_GAP_MS)
                for p, (time, box) in clear.items():
                    if abs(frame["t_ms"] - time) <= 1200:
                        clear_feet[frame["frame_id"]][p].append(box)
        for frame in frames:
            for row in frame["players"]:
                player, cid = row["player_id"], row["candidate_id"]
                shirt = self.histograms.get(cid)
                if not shirt or player not in self.shirts or shirt_similarity(shirt, self.shirts[player]) >= .83:
                    continue
                clean = clear_feet[frame["frame_id"]][player]
                if not clean or any(by_id[cid]["foot_px"][1] - box[3] <= .14 * (box[3] - box[1]) for box in clean):
                    continue
                for rival, other_box in nearby[frame["frame_id"]]:
                    if (rival != player and shirt_similarity(self.shirts[rival], self.shirts[player]) < .65
                            and shirt_similarity(shirt, self.shirts[rival]) >= .45
                            and iou(by_id[cid]["bbox"], other_box) >= .12):
                        row.update(state="ambiguous", candidate_id=None, track_id=None,
                                   contested_candidate_id=cid, association="mixed_shirts")
                        break

    def appearance_scores(self, box, histogram):
        if not histogram:
            return {}
        scores = {}
        for player, shirt in self.shirts.items():
            _, previous = self.last_seen[player]
            height = previous[3] - previous[1]
            if (.55 <= (box[3] - box[1]) / height <= 1.8
                    and abs(box[3] - previous[3]) <= height):
                scores[player] = shirt_similarity(shirt, histogram)
        return scores

    def accepts(self, owner, item):
        return True

    def initialize(self, frame, candidates, visible, appearance):
        if not self.bound and len(candidates) == len(visible) == 4 and all(c["foot_px"] for c in candidates):
            by_depth = sorted(visible, key=lambda t: -visible[t]["foot_px"][1])
            near, far = by_depth[:2], by_depth[2:]
            near_back, far_front = visible[near[-1]], visible[far[0]]
            min_gap = .15 * (far_front["bbox"][3] - far_front["bbox"][1])
            if near_back["foot_px"][1] - far_front["foot_px"][1] > min_gap:
                order = sorted(near, key=lambda t: visible[t]["foot_px"][0])
                order += sorted(far, key=lambda t: visible[t]["foot_px"][0])
                self.bound = dict(zip(self.players, order, strict=True))
                self.shirts = {p: appearance[visible[t]["id"]] for p, t in self.bound.items()
                               if appearance.get(visible[t]["id"])}
                self.result["initial_frame_id"] = frame["frame_id"]

    def advance(self, frame, candidates, appearance=None):
        appearance = appearance or {}
        # Only selected boxes can be reassociated; rejected raw boxes remain available for review.
        self.histograms.update((item["id"], appearance[item["id"]]) for item in candidates
                               if appearance.get(item["id"]))
        boxes = [item["bbox"] for item in candidates]
        scores = [self.appearance_scores(item["bbox"], appearance.get(item["id"])) for item in candidates]
        owners = {track: player for player, track in self.bound.items()}

        def compatible(track, col):
            owner = owners.get(track)
            if owner and not self.accepts(owner, candidates[col]):
                return False
            if owner not in scores[col]:
                return True
            own = scores[col][owner]
            other = max((s for p, s in scores[col].items() if p != owner), default=0)
            return own >= .70 or other < .80 or other - own < .20

        analysis = self.tracker.advance(frame["t_ms"], boxes, compatible)
        detections = analysis["detections"]
        visible = {}
        for item, detection in zip(candidates, detections, strict=True):
            track = detection["track_id"]
            if track is not None:
                visible[track] = item
                self.result["candidate_tracks"][item["id"]] = track

        self.initialize(frame, candidates, visible, appearance)

        # Require a unique recovery in both directions. Short gaps may use isolated
        # overlapping endpoints. Longer gaps require distinctive shirt evidence.
        missing = [p for p, t in self.bound.items() if t not in visible and p in self.last_seen]
        free = [t for t in visible if t not in self.bound.values()]
        by_id = {item["id"]: index for index, item in enumerate(candidates)}
        recovery = {}
        for p in missing:
            when, box = self.last_seen[p]
            recovery[p] = []
            for t in free:
                col = by_id[visible[t]["id"]]
                if not self.accepts(p, visible[t]):
                    continue
                player_scores = scores[col]
                own = player_scores.get(p, 0)
                other = max((s for rival, s in player_scores.items() if rival != p), default=0)
                distinctive = own >= .88 and own - other >= .25
                close = (frame["t_ms"] - when <= 1200 and iou(box, visible[t]["bbox"]) >= .55
                         and compatible(self.bound[p], col) and
                         all(iou(visible[t]["bbox"], previous) < MIN_IOU
                             for rival, (_, previous) in self.last_seen.items() if rival != p))
                if distinctive or close:
                    recovery[p].append(t)
        for p, choices in recovery.items():
            if len(choices) == 1 and sum(choices[0] in others for others in recovery.values()) == 1:
                self.bound[p] = choices[0]

        rows = []
        for player in self.players:
            track = self.bound.get(player)
            candidate = visible.get(track)
            state = "uninitialized"
            if track is not None:
                state = "lost"
                if candidate and candidate["foot_px"]:
                    self.last_seen[player] = frame["t_ms"], candidate["bbox"]
                    state = "observed"
                elif (track in analysis["ambiguous_tracks"] or
                      track not in self.tracker.active and any(t not in self.bound.values() for t in visible)):
                    state = "ambiguous"
            rows.append(dict(player_id=player, state=state, candidate_id=candidate["id"]
                             if state == "observed" else None, track_id=track if state == "observed" else None))
        fields = ("frame_id", "frame_index", "pts", "t_ms", "time_base_num", "time_base_den")
        self.result["frames"].append({**{k: frame[k] for k in fields}, "players": rows})
