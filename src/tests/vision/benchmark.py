"""Replay a licensed original and optionally score against local manual boxes."""

import argparse
from collections import Counter
from functools import lru_cache
from hashlib import file_digest
import json
import math
from pathlib import Path
import platform
import time

import cv2
import numpy as np

from src.apps.server.media import scan
from src.plugins.vision.detection import HOGPersonDetector, NanoDetPersonDetector
from src.plugins.vision.provider import clipped_bbox, decode_frames


def iou(a, b):
    w = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    shared = w * h
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    return shared / (area_a + area_b - shared)


def assign(labels, candidates):
    """Maximize matches with IoU >= .5, then their sum. Each box can match once."""
    matrix = [[iou(label["bbox"], candidate["bbox"]) for candidate in candidates] for label in labels]

    @lru_cache(maxsize=None)
    def best(index, used):
        if index == len(labels):
            return 0, 0.0, ()
        result = best(index + 1, used)
        for j, overlap in enumerate(matrix[index]):
            mask = 1 << j
            if overlap >= 0.5 and not used & mask:
                count, total, pairs = best(index + 1, used | mask)
                choice = count + 1, total + overlap, ((index, j),) + pairs
                if choice[:2] > result[:2]:
                    result = choice
        return result

    return best(0, 0)[2]


def evaluate(reference, records, width, height):
    sw, sh = reference["display_dimensions"]
    scale = [width / sw, height / sh, width / sw, height / sh]
    reference_count = prediction_count = matched_count = no_box_count = 0
    expected_by_depth, hits_by_depth = Counter(), Counter()
    unmatched_by_depth, errors = Counter(), []
    per_frame = []
    for index, players in reference["frames"].items():
        labels = []
        for tag, observation in players.items():
            if observation["bbox"] is None:
                no_box_count += 1
                continue
            scaled_box = [a * b for a, b in zip(observation["bbox"], scale, strict=True)]
            foot = observation["foot"]
            scaled_foot = [foot[0] * scale[0], foot[1] * scale[1]] if foot else None
            labels.append({"tag": tag, "bbox": scaled_box, "foot": scaled_foot})
        candidates = records[int(index)]["detections"]
        matches = assign(labels, candidates)
        matched_indices = {i for i, _ in matches}
        reference_count += len(labels)
        prediction_count += len(candidates)
        matched_count += len(matches)
        frame_misses = []
        for i, label in enumerate(labels):
            depth = label["tag"].split("_")[0]
            expected_by_depth[depth] += 1
            if i in matched_indices:
                hits_by_depth[depth] += 1
            else:
                unmatched_by_depth[depth] += 1
                frame_misses.append(label["tag"])
        for i, j in matches:
            x, _, x2, y2 = candidates[j]["bbox"]
            if labels[i]["foot"] and candidates[j]["foot_proxy_available"]:
                errors.append(math.dist(labels[i]["foot"], [(x + x2) / 2, y2]))
        per_frame.append({"index": int(index), "hits": len(matches), "candidates": len(candidates),
                          "misses": frame_misses})
    return {
        "kind": reference["kind"], "frames": len(per_frame), "assessable_boxes": reference_count,
        "heavy_occlusion_or_crop_without_box": no_box_count, "predictions": prediction_count,
        "tp": matched_count, "fn": reference_count - matched_count, "fp": prediction_count - matched_count,
        "recall": matched_count / reference_count if reference_count else None,
        "precision": matched_count / prediction_count if prediction_count else None,
        "expected_by_depth": expected_by_depth, "hits_by_depth": hits_by_depth,
        "misses_by_depth": unmatched_by_depth, "foot_comparisons": len(errors),
        "foot_mean_error_px": float(np.mean(errors)) if errors else None,
        "foot_p95_error_px": float(np.quantile(errors, 0.95)) if errors else None,
        "per_frame": per_frame,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--source", required=True, help="Source URL or recorded local fixture identity")
    parser.add_argument("--license", required=True, help="License URL or recorded permission")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--weights", type=Path, help="Use the pinned NanoDet ONNX in place of HOG")
    parser.add_argument("--labels", type=Path, help="Optional manual diagnostic reference")
    parser.add_argument("--output", type=Path, required=True, help="Use an ignored directory for raw results")
    parser.add_argument("--sample-every", type=int, default=5, help="One source presentation frame per N")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--roi", type=int, nargs=4, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
                        help="Experimental crop in original oriented pixels")
    args = parser.parse_args()
    if args.sample_every < 1 or args.threads < 1:
        parser.error("sample interval and thread count must be positive")
    with args.path.open("rb") as data:
        digest = file_digest(data, "sha256").hexdigest()
    labels = json.loads(args.labels.read_text(encoding="utf-8")) if args.labels else None
    if labels and labels["media_sha256"] != digest:
        parser.error("Manual labels do not match this original file SHA-256")
    stream, frames, duration, width, height, _ = scan(args.path, digest)
    left, top, right, bottom = args.roi or (0, 0, width, height)
    if not (0 <= left < right <= width and 0 <= top < bottom <= height):
        parser.error("Experimental crop falls outside the oriented source frame")
    selected = frames[::args.sample_every]
    if labels and not set(map(int, labels["frames"])) <= {f["frame_index"] for f in selected}:
        parser.error("Sampled source frames must include all labelled indices")
    cv2.setNumThreads(args.threads)
    cv2.ocl.setUseOpenCL(False)
    detector = NanoDetPersonDetector(args.weights) if args.weights else HOGPersonDetector()
    media = {"id": digest, "width_px": width, "height_px": height}
    records, times = {}, []
    start = time.perf_counter()
    for frame, image in decode_frames(args.path, media, selected, interval_ms=0, cancelled=lambda: False):
        crop = image[top:bottom, left:right]
        if not records:
            detector.detect(crop)  # warm-up; wall clock still includes this cost
        infer_start = time.perf_counter()
        detections = detector.detect(crop)
        times.append((time.perf_counter() - infer_start) * 1000)
        candidates = []
        for detection in detections:
            local = clipped_bbox(detection.bbox, right - left, bottom - top)
            if local is None:
                continue
            x1, y1, x2, y2 = local
            bbox = [x1 + left, y1 + top, x2 + left, y2 + top]
            candidates.append({"bbox": bbox, "reading": detection.reading, "foot_proxy_available":
                               x1 > 0 and x2 < right - left and y2 < bottom - top})
        records[frame["frame_index"]] = {"frame": frame, "detections": candidates}
    wall = time.perf_counter() - start
    summary = {
        "source": args.source, "license": args.license, "media_sha256": digest,
        "source_kind": "synthetic" if args.synthetic else "authorized_recording",
        "result_kind": "model_prediction", "model": detector.version, "reading_kind": detector.score_kind,
        "size_px": [width, height], "media_duration_ms": duration, "video_codec": stream["codec_name"],
        "source_frame_count": len(frames), "inferred_frame_count": len(times), "sample_every": args.sample_every,
        "experimental_roi_xyxy": args.roi,
        "cv2_version": cv2.__version__, "backend": "OpenCV CPU", "opencv_threads": args.threads,
        "platform": platform.platform(), "wall_seconds": wall, "effective_sample_fps": len(times) / wall,
        "detector_mean_ms": float(np.mean(times)), "detector_p95_ms": float(np.quantile(times, 0.95)),
        "detections": sum(len(row["detections"]) for row in records.values()),
        "zero_detection_frames": sum(not row["detections"] for row in records.values()),
    }
    if labels:
        summary["evaluation"] = evaluate(labels, records, width, height)
    args.output.write_text(json.dumps({"summary": summary, "records": records}, allow_nan=False), encoding="utf-8")
    print(json.dumps(summary, allow_nan=False))


if __name__ == "__main__":
    main()
