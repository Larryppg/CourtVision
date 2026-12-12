"""Run from the project root with python -m src.tests.vision.run_wfbar_ball.

Place the official v0.0.2 tracknetv3_int8.onnx in local-data/wfbar-ball.
ONNX Runtime may be installed in that directory's runtime/ subdirectory.
The output contains unreviewed per-frame image detections only.

Source: https://github.com/M-WhiteXFox/WFBARNet/releases/tag/v0.0.2
The release lists this individual weight under Apache-2.0. Its tag points
to 3a8d106617e5434c6fab7b7a56cb963b3e582c19. For image processing we
follow src/{utils/video,preprocess/track,postprocess/track}.py and the
default tracking threshold at the revision recorded in src.plugins.vision.shuttle.
"""
import argparse
import json
from pathlib import Path
import sys
import time

import cv2
import numpy as np

from src.apps.server.media import rotation_degrees, scan
from src.apps.server.ball_track import R10_SHA
from src.plugins.vision.shuttle import WEIGHT, infer, runtime, sha
from src.scripts.pack_wfbar_ball import write_json


PRIVATE = Path("local-data/wfbar-ball")
VIDEO = Path("src/tests/vision/local-data/drone-study/BD12-r10-alt.mp4")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, default=VIDEO)
    parser.add_argument("--weights", type=Path, default=PRIVATE / WEIGHT)
    parser.add_argument("--runtime-dir", type=Path, default=PRIVATE / "runtime")
    parser.add_argument("--output", type=Path, help="By default, use a private file named for this source")
    parser.add_argument("--save-raw", action="store_true", help="Also save raw WFBARNet frame rows and a paired source manifest")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--start-ms", type=int, default=0)
    parser.add_argument("--end-ms", type=int)
    args = parser.parse_args()
    ort = runtime(args.runtime_dir)
    start = time.perf_counter()
    source_hash = sha(args.video)
    if args.output is None:
        name = "r10-ball.json" if source_hash == R10_SHA else f"{args.video.stem}-{source_hash[:12]}-ball.json"
        args.output = PRIVATE / name
        if args.start_ms or args.end_ms is not None:
            end = args.end_ms if args.end_ms is not None else "end"
            args.output = args.output.with_stem(f"{args.output.stem}-{args.start_ms}-{end}")
    if args.output.resolve() in {args.video.resolve(), args.weights.resolve()}:
        raise ValueError("Choose an output path separate from the original video and model")
    stream, metadata, duration, width, height, _ = scan(args.video, source_hash)
    if rotation_degrees(stream) != 0:
        raise ValueError("This offline runner supports unrotated video only")
    end_ms = duration if args.end_ms is None else args.end_ms
    selected = [f["frame_index"] for f in metadata if args.start_ms <= f["t_ms"] <= end_ms]
    if not selected or not 0 <= args.start_ms <= end_ms <= duration:
        raise ValueError("Choose a valid interval containing presentation frames")
    source = dict(sha256=source_hash, width_px=width, height_px=height, rotation=0,
                  time_base_num=metadata[0]["time_base_num"], time_base_den=metadata[0]["time_base_den"],
                  pts=[f["pts"] for f in metadata])

    def progress(done, total):
        if done and done % 30 == 0:
            print(f"{done}/{total} frames", file=sys.stderr, flush=True)

    infer_start = time.perf_counter()
    bundle = infer(args.video, source, selected[0], selected[-1], weights=args.weights,
                   runtime_dir=args.runtime_dir, threads=args.threads, progress=progress)
    results = bundle["results"]
    write_json(args.output, bundle)
    if args.save_raw:
        raw = args.output.with_suffix(".raw.json")
        write_json(raw, results)
        write_json(args.output.with_suffix(".manifest.json"), dict(
            format="courtvision.wfbar-ball-manifest.v1", observations="direct_heatmap",
            source=bundle["source"], model=bundle["model"], results_sha256=sha(raw)))
    print(json.dumps(dict(runtime=ort.__version__, opencv=cv2.__version__, numpy=np.__version__,
                          threads=args.threads, frames=len(results), visible=sum(
                              r["track"]["visible"] for r in results),
                          decode_infer_seconds=round(time.perf_counter() - infer_start, 3),
                          elapsed_seconds=round(time.perf_counter() - start, 3),
                          bundle_sha256=sha(args.output))))


if __name__ == "__main__":
    main()
