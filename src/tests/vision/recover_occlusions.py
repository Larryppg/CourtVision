"""Replay an offline provider capture without regenerating its candidate IDs."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from time import perf_counter

from src.plugins.vision.tracklets import DoublesTracking


def replay(data):
    tracker = DoublesTracking([dict(id=p) for p in ("near-left", "near-right", "far-left", "far-right")])
    candidates = data["candidates"]
    by_frame = defaultdict(list)
    for item in candidates:
        by_frame[item["frame_id"]].append(item)
    start = perf_counter()
    for frame in data["frames"]:
        items = by_frame[frame["frame_id"]]
        selected_items = items
        if "association_ids" in data:
            selected = set(data["association_ids"][frame["frame_id"]])
            selected_items = [c for c in items if c["id"] in selected]
        tracker.advance_detections(frame, items, selected_items, {c["id"]: data["appearance"][c["id"]] for c in items})
    tracking = tracker.finish(candidates)
    seconds = perf_counter() - start
    return dict(candidates=candidates, tracking=tracking, association_seconds=seconds,
                elapsed_seconds=data["elapsed_seconds"] + seconds)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("capture", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = replay(json.loads(args.capture.read_text(encoding="utf-8")))
    args.output.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    frames = data["tracking"]["frames"]
    print(dict(states=Counter(p["state"] for f in frames for p in f["players"]),
               all_four=sum(all(p["state"] == "observed" for p in f["players"]) for f in frames),
               association=Counter(p.get("association") for f in frames for p in f["players"]),
               elapsed_seconds=data["elapsed_seconds"]))
