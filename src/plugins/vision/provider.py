"""Read immutable media/PTS and emit unassigned player detection candidates."""

from math import dist, isfinite
from pathlib import Path
from uuid import uuid4

import cv2
import numpy as np

from .detection import Detection, HOGPersonDetector
from .tracklets import iou


def decode_frames(path: Path, media, frames, *, interval_ms, cancelled):
    """Decode by presentation ordinal. MediaProvider owns source timestamps."""
    capture = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    try:
        if not capture.isOpened():
            raise ValueError("OpenCV could not open the authorized video with its FFmpeg backend")
        capture.set(cv2.CAP_PROP_ORIENTATION_AUTO, 1)
        previous_index, previous_time = -1, -1
        last_sampled_time = -interval_ms
        decoded_index = -1
        for frame in frames:
            if cancelled():
                return
            index, t_ms = frame["frame_index"], frame["t_ms"]
            if frame["media_id"] != media["id"] or index <= previous_index or t_ms < previous_time:
                raise ValueError("Invalid original PTS index order or media association")
            previous_index, previous_time = index, t_ms
            if t_ms - last_sampled_time < interval_ms:
                continue
            while decoded_index < index:
                if cancelled():
                    return
                if not capture.grab():
                    raise ValueError(f"Video decoding ended before source frame {index}")
                decoded_index += 1
            success, image = capture.retrieve()
            if not success or image.shape[:2] != (media["height_px"], media["width_px"]):
                raise ValueError(f"Video orientation/dimensions disagree with Media at source frame {index}")
            last_sampled_time = t_ms
            yield frame, image
    finally:
        capture.release()


def clipped_bbox(bbox, width, height):
    if not all(map(isfinite, bbox)):
        return None
    x, y, x2, y2 = bbox
    x, x2 = max(0.0, x), min(float(width), x2)
    y, y2 = max(0.0, y), min(float(height), y2)
    return [float(x), float(y), float(x2), float(y2)] if x < x2 and y < y2 else None


def torso_histogram(image, box):
    """Coarse hue bins plus neutral luminance bins from the center of the shirt."""
    x, y, x2, y2 = box
    width, height = x2 - x, y2 - y
    crop = image[int(y + .20 * height):int(y + .47 * height),
                 int(x + .30 * width):int(x + .70 * width)]
    if not crop.size:
        return None
    small = cv2.resize(crop, (16, 24), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV).astype(int)
    hue, saturation, value = hsv.transpose(2, 0, 1)
    bins = np.where((saturation > 55) & (value > 55), hue // 15, 12 + value // 52)
    counts = np.bincount(bins.ravel(), minlength=17)
    return (counts / counts.sum()).tolist()


class CropRecovery:
    """Re-detect at native scale around a recently unmatched box, on this frame only."""

    def __init__(self):
        self.reference = []
        self.time_ms = -1

    def detect(self, detector, image, detections, t_ms, cancelled):
        if len(detections) in (2, 3) and self.reference and t_ms - self.time_ms <= 1000:
            matched = set()
            used = set()
            edges = sorted(((iou(box, d.bbox), i, j) for i, box in enumerate(self.reference)
                            for j, d in enumerate(detections)), reverse=True)
            for overlap, i, j in edges:
                if overlap >= .15 and i not in matched and j not in used:
                    matched.add(i)
                    used.add(j)
            for i, box in enumerate(self.reference):
                if len(detections) >= 4 or cancelled():
                    break
                if i not in matched:
                    recovered = self.search(detector, image, box, detections)
                    if recovered:
                        detections.append(recovered)
        if len(detections) == 4:
            self.reference = [d.bbox for d in detections]
            self.time_ms = t_ms
        return detections

    @staticmethod
    def search(detector, image, box, existing):
        height, width = image.shape[:2]
        x, y, right, bottom = box
        h = bottom - y
        cx, cy = (x + right) / 2, (y + bottom) / 2
        left, top = max(0, int(cx - 1.55*h)), max(0, int(cy - 1.3*h))
        end_x, end_y = min(width, int(cx + 1.55*h)), min(height, int(cy + 1.3*h))
        if left >= end_x or top >= end_y:
            return None
        options = []
        for found in detector.detect(image[top:end_y, left:end_x]):
            a, b, c, d = found.bbox
            if a <= 1 or b <= 1 or c >= end_x-left-1 or d >= end_y-top-1:
                continue
            rect = (a+left, b+top, c+left, d+top)
            if not .60*h <= d-b <= 1.55*h or abs((a+c)/2+left-cx) > h or abs(d+top-bottom) > .65*h:
                continue
            if any(iou(rect, old.bbox) >= .32 for old in existing):
                continue
            options.append(Detection(rect, found.reading))
        # A crop containing two unmatched people gives no unique replacement.
        return options[0] if len(options) == 1 else None


def foot_of(detection):
    left, _, right, bottom = detection.bbox
    return (left + right) / 2, bottom


def far_crop(detector, image, seeds, union, scale, shift):
    left, top, right, bottom = union
    h = bottom - top
    height = scale * h
    width = max(1.2 * (right - left), 1.35 * height)
    x = max(0, round((left + right) / 2 + shift * h - width / 2))
    y = max(0, round((top + bottom - height) / 2))
    crop = image[y:y+round(height), x:x+round(width)]
    if not crop.size:
        return []
    found = []
    for candidate in detector.detect(crop):
        a, b, c, d = candidate.bbox
        # A crop edge can mimic the base of a person box.
        if candidate.reading < .5 or min(a, b, crop.shape[1]-c, crop.shape[0]-d) < 5:
            continue
        box = (a+x, b+y, c+x, d+y)
        if .5*h <= d-b <= 1.4*h and any(iou(box, s.bbox) >= .15 for s in seeds):
            found.append(Detection(box, candidate.reading))
    return found


def refine_far_pair(detector, image, detections, cancelled):
    """Keep full-frame evidence and propose a replacement only after two independent crops agree."""
    if len(detections) not in (3, 4) or cancelled():
        return detections, []
    ordered = sorted(detections, key=lambda d: d.bbox[3])
    first = ordered[0].bbox
    seeds = [d for d in ordered if d.bbox[3] - first[3] <= .65 * (first[3] - first[1])]
    if len(seeds) > 3:
        return detections, []
    union = (min(d.bbox[0] for d in seeds), min(d.bbox[1] for d in seeds),
             max(d.bbox[2] for d in seeds), max(d.bbox[3] for d in seeds))
    h = union[3] - union[1]
    if union[2] - union[0] > 1.35 * h:
        return detections, []
    primary = far_crop(detector, image, seeds, union, 1.5, .28)
    if len(primary) != 2 or cancelled():
        return detections, []
    a, b = primary
    if iou(a.bbox, b.bbox) >= .5 or dist(foot_of(a), foot_of(b)) < .24 * h:
        return detections, []
    secondary = far_crop(detector, image, seeds, union, 2, 0)
    matches = [[j for j, other in enumerate(secondary) if iou(d.bbox, other.bbox) >= .65
                and dist(foot_of(d), foot_of(other)) <= .09 * h] for d in primary]
    if any(len(m) != 1 for m in matches) or matches[0] == matches[1]:
        return detections, []

    # Reuse an original candidate when its shape and foot already agree. Omitted
    # seeds remain available for review in the caller's complete candidate list.
    selected = [d for d in detections if d not in seeds]
    if len(selected) + 2 > 4 or any(iou(d.bbox, p.bbox) >= .32 for d in selected for p in primary):
        return detections, []
    extra = []
    used = set()
    for proposal in primary:
        agreeing = [(iou(proposal.bbox, d.bbox), i) for i, d in enumerate(seeds)
                    if i not in used and dist(foot_of(d), foot_of(proposal)) <= .07*h]
        overlap, index = max(agreeing, default=(0, -1))
        if overlap >= .65:
            selected.append(seeds[index])
            used.add(index)
        else:
            selected.append(proposal)
            extra.append(proposal)
    return selected, extra


class OpenCVVisionProvider:
    def __init__(self, detector=None):
        self.detector = HOGPersonDetector() if detector is None else detector

    def analyze(self, *, path, media, frames, calibration, config, cancelled):
        for _, candidates, _ in self.analyze_frames(path=path, media=media, frames=frames,
                                                  config=config, cancelled=cancelled):
            yield from candidates

    def analyze_frames(self, *, path, media, frames, config, cancelled):
        for frame, candidates, appearance, _ in self.analyze_tracking_frames(
                path=path, media=media, frames=frames, config=config, cancelled=cancelled):
            yield frame, candidates, appearance

    def analyze_tracking_frames(self, *, path, media, frames, config, cancelled):
        """Yield frame, all reviewable candidates, appearance, and the association subset."""
        if media["state"] != "READY" or media["license_state"] not in ("authorized", "synthetic"):
            raise ValueError("Visual inference requires READY media with recorded rights")
        interval_ms = config.get("interval_ms", 100)
        if type(interval_ms) is not int or interval_ms < 0:
            raise ValueError("interval_ms must be a nonnegative integer")
        width, height = media["width_px"], media["height_px"]
        source = "simulated" if media["license_state"] == "synthetic" else "model"
        recovery = CropRecovery() if config.get("recover_detections") else None
        for frame, image in decode_frames(path, media, frames, interval_ms=interval_ms, cancelled=cancelled):
            candidates = []
            appearance = {}
            detections = self.detector.detect(image)
            if recovery is not None:
                detections = recovery.detect(self.detector, image, detections, frame["t_ms"], cancelled)
            selected, extra = (refine_far_pair(self.detector, image, detections, cancelled)
                               if recovery and self.detector.score_kind == "model_ranking_score"
                               else (detections, []))
            selected_ids = {id(d) for d in selected}
            for_tracking = []
            for index, detection in enumerate([*detections, *extra]):
                if cancelled():
                    return
                bbox = clipped_bbox(detection.bbox, width, height)
                if bbox is None:
                    continue
                x1, _, x2, y2 = bbox
                foot = [(x1 + x2) / 2, y2] if x1 > 0 and x2 < width and y2 < height else None
                candidates.append({
                    "id": str(uuid4()), "media_id": media["id"], "frame_id": frame["frame_id"],
                    "t_ms": frame["t_ms"], "player_id": None, "foot_px": foot, "bbox": bbox,
                    "score": detection.reading if self.detector.score_kind == "model_ranking_score" else None,
                    "source": source, "state": "observed", "calibration_id": None,
                    "model_version": self.detector.version + (":paired-crop-v1" if index >= len(detections) else ""),
                })
                if config.get("appearance"):
                    appearance[candidates[-1]["id"]] = torso_histogram(image, bbox)
                if id(detection) in selected_ids:
                    for_tracking.append(candidates[-1])
            yield frame, candidates, appearance, for_tracking
