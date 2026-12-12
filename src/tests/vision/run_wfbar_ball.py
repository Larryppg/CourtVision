"""Run from the project root with python -m src.tests.vision.run_wfbar_ball.

Place the official v0.0.2 tracknetv3_int8.onnx in local-data/wfbar-ball.
ONNX Runtime may be installed in that directory's runtime/ subdirectory.
The output contains unreviewed per-frame image detections only.

Source: https://github.com/M-WhiteXFox/WFBARNet/releases/tag/v0.0.2
The release lists this individual weight under Apache-2.0. Its tag points
to 3a8d106617e5434c6fab7b7a56cb963b3e582c19. For image processing we
follow src/{utils/video,preprocess/track,postprocess/track}.py and the
default tracking threshold at REVISION.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

import cv2
import numpy as np

from src.apps.server.media import rotation_degrees, scan
from src.apps.server.ball_track import R10_SHA
from src.scripts.pack_wfbar_ball import write_json


PRIVATE = Path("local-data/wfbar-ball")
VIDEO = Path("src/tests/vision/local-data/drone-study/BD12-r10-alt.mp4")
REVISION = "eafcb45fd60c4c8515352879edc62076de9476e1"
WEIGHT = "tracknetv3_int8.onnx"
WEIGHT_SHA = "7071d3e9caab10f0efc01cd93cb62e1c2a29986842848126dcabfa5cf237bf9b"
PIPELINE = ("WFBARNet v0.0.2 direct center heatmap; prev/current/next RGB, "
            "edge-repeat, bilinear 512x288, float32 /255; peak-ranked connected "
            "component above 0.35, weighted centroid; no trajectory postprocessing")


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def frames(path, width, height):
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError(f"Cannot open {path}")
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                return
            if frame.shape[:2] != (height, width):
                raise ValueError("Decoder dimensions disagree with ffprobe")
            frame = cv2.resize(frame, (512, 288), interpolation=cv2.INTER_LINEAR)
            yield cv2.cvtColor(frame, cv2.COLOR_BGR2RGB).transpose(2, 0, 1)
    finally:
        cap.release()


def windows(images):
    current = next(images)
    previous = current
    for following in images:
        yield previous, current, following
        previous, current = current, following
    yield previous, current, current


def decode(plane, width, height):
    mask = (plane > 0.35).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if count == 1:
        return dict(visible=0, score=float(plane.max()), ball_xy=[-1.0, -1.0])

    best_rank = ()
    for index in range(1, count):
        x, y, w, h, area = map(int, stats[index])
        ys, xs = np.nonzero(labels[y:y+h, x:x+w] == index)
        xs, ys = xs + x, ys + y
        values = plane[ys, xs].astype(np.float64)
        score = float(values.max())
        rank = (score, values.mean(), min(area, 24), area / (w * h))
        if rank > best_rank:
            best_rank = rank
            weights = values / values.sum()
            point = [float(np.sum(xs * weights) * width / plane.shape[1]),
                     float(np.sum(ys * weights) * height / plane.shape[0])]
    return dict(visible=1, score=best_rank[0], ball_xy=point)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, default=VIDEO)
    parser.add_argument("--weights", type=Path, default=PRIVATE / WEIGHT)
    parser.add_argument("--runtime-dir", type=Path, default=PRIVATE / "runtime")
    parser.add_argument("--output", type=Path, help="By default, use a private file named for this source")
    parser.add_argument("--save-raw", action="store_true", help="Also save raw WFBARNet frame rows and a paired source manifest")
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    if args.runtime_dir.is_dir():
        sys.path.insert(0, str(args.runtime_dir.resolve()))
    import onnxruntime as ort

    start = time.perf_counter()
    if sha(args.weights) != WEIGHT_SHA:
        raise ValueError("Weights differ from the v0.0.2 release digest")
    source_hash = sha(args.video)
    if args.output is None:
        name = "r10-ball.json" if source_hash == R10_SHA else f"{args.video.stem}-{source_hash[:12]}-ball.json"
        args.output = PRIVATE / name
    if args.output.resolve() in {args.video.resolve(), args.weights.resolve()}:
        raise ValueError("Choose an output path separate from the original video and model")
    stream, metadata, _, width, height, _ = scan(args.video, source_hash)
    if rotation_degrees(stream) != 0:
        raise ValueError("This offline runner supports unrotated video only")
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = args.threads
    opts.inter_op_num_threads = 1
    model = ort.InferenceSession(str(args.weights), opts, providers=["CPUExecutionProvider"])
    results = []
    infer_start = time.perf_counter()
    for index, window in enumerate(windows(frames(args.video, width, height))):
        tensor = np.concatenate(window).astype(np.float32)[None]
        tensor *= np.float32(1 / 255)
        heatmap, = model.run(["heatmap"], {"input": tensor})
        results.append(dict(frame_id=index, track=decode(heatmap[0, 1], width, height)))
        if len(results) % 30 == 0:
            print(f"{len(results)}/{len(metadata)} frames", file=sys.stderr, flush=True)
    if len(results) != len(metadata):
        raise ValueError("Decoded frames do not match probed presentation timestamps")
    bundle = dict(format="courtvision.wfbar-ball.v1",
                  source=dict(sha256=source_hash, width_px=width, height_px=height,
                              rotation=0, time_base_num=metadata[0]["time_base_num"],
                              time_base_den=metadata[0]["time_base_den"],
                              pts=[f["pts"] for f in metadata]),
                  model=dict(name="WFBARNet", revision=REVISION, weight_sha256=WEIGHT_SHA,
                             weight_name=WEIGHT, pipeline=PIPELINE), results=results)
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
