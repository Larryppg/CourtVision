"""Analyze previously saved real detector predictions without changing their source."""

import argparse
import json
from collections import Counter
from pathlib import Path
from time import perf_counter

from src.plugins.vision.tracklets import ImageTracklets


def diagnose(prediction):
    tracker = ImageTracklets()
    timings = []
    spans = Counter()
    states = Counter()
    simultaneous = []
    for value in prediction["records"].values():
        started = perf_counter()
        result = tracker.advance(value["frame"]["t_ms"], [d["bbox"] for d in value["detections"]])
        timings.append((perf_counter() - started) * 1000)
        states.update(d["state"] for d in result["detections"])
        spans.update(d["track_id"] for d in result["detections"] if d["track_id"] is not None)
        states.update({"unmatched_track_frames": len(result["missing"]), "expired_tracklets": len(result["expired"])})
        simultaneous.append(sum(d["track_id"] is not None for d in result["detections"]))
    return dict(media_sha256=prediction["summary"]["media_sha256"], sample_frames=len(timings),
                **states, tracklets=len(spans), singleton_tracklets=sum(count == 1 for count in spans.values()),
                longest_tracklet_sample_count=max(spans.values(), default=0),
                peak_simultaneous_tracklets=max(simultaneous, default=0),
                association_ms_total=round(sum(timings), 3))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("predictions", type=Path, nargs="+")
    args = parser.parse_args()
    for path in args.predictions:
        record = json.loads(path.read_text(encoding="utf-8"))
        print(json.dumps({"prediction": path.name, **diagnose(record)}, ensure_ascii=False))
