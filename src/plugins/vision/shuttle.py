"""WFBARNet v0.0.2 direct 2D observations. No smoothing, model downloads or fill."""
import hashlib
import importlib
import sys
from concurrent.futures import CancelledError
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from threading import Lock

import cv2
import numpy as np


REVISION = "eafcb45fd60c4c8515352879edc62076de9476e1"
WEIGHT = "tracknetv3_int8.onnx"
WEIGHT_SHA = "7071d3e9caab10f0efc01cd93cb62e1c2a29986842848126dcabfa5cf237bf9b"
PIPELINE = ("WFBARNet v0.0.2 direct center heatmap; prev/current/next RGB, "
            "edge-repeat, bilinear 512x288, float32 /255; peak-ranked connected "
            "component above 0.35, weighted centroid; no trajectory postprocessing")
_IMPORT_LOCK = Lock()


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@lru_cache(maxsize=2)
def runtime(directory):
    # Optional project-local installation shared with the offline runner.
    with _IMPORT_LOCK:
        private = str(directory.resolve()) if directory.is_dir() else None
        if private:
            sys.path.insert(0, private)
        try:
            ort = importlib.import_module("onnxruntime")
            ort.disable_telemetry_events()
            return ort
        finally:
            if private:
                sys.path.remove(private)


def session(weights, runtime_dir, threads):
    if not weights.is_file() or sha(weights) != WEIGHT_SHA:
        raise ValueError("缺少本地 WFBARNet v0.0.2 权重或文件校验失败")
    if type(threads) is not int or threads < 1:
        raise ValueError("推理线程数须为正整数")
    ort = runtime(runtime_dir)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = threads
    opts.inter_op_num_threads = 1
    return ort.InferenceSession(str(weights), opts, providers=["CPUExecutionProvider"])


def check_cancel(cancelled):
    if cancelled and cancelled():
        raise CancelledError()


def _frames(path, width, height, start, stop, total, cancelled, rotation=0):
    """Decode source display ordinals, including one context frame either side."""
    capture = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    try:
        if not capture.isOpened():
            raise ValueError("无法解码本地原片")
        capture.set(cv2.CAP_PROP_ORIENTATION_AUTO, 0)
        for index in range(stop):
            check_cancel(cancelled)
            if not capture.grab():
                raise ValueError("视频解码提前结束，无法对齐展示帧")
            if index < start:
                continue
            ok, frame = capture.retrieve()
            if ok and rotation:
                frame = np.ascontiguousarray(np.rot90(frame, rotation//90))
            if not ok or frame.shape[:2] != (height, width):
                raise ValueError("解码画面与原片尺寸不符")
            frame = cv2.resize(frame, (512, 288), interpolation=cv2.INTER_LINEAR)
            yield cv2.cvtColor(frame, cv2.COLOR_BGR2RGB).transpose(2, 0, 1)
        if stop == total and capture.grab():
            raise ValueError("解码帧数多于原片时间表")
    finally:
        capture.release()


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


def infer(path, source, first, last, *, weights, runtime_dir, threads, progress=None, cancelled=None,
          selected=None, checkpoint=None):
    """Inclusive source indices. Unselected frames have no output row, even at the edges."""
    width, height = source["width_px"], source["height_px"]
    total = len(source["pts"])
    if not 0 <= first <= last < total:
        raise ValueError("无效的原片展示帧区间")
    count = last - first + 1 if selected is None else len(selected)
    check_cancel(cancelled)
    if progress:
        progress(0, count)
    check_cancel(cancelled)
    model = session(weights, runtime_dir, threads)
    start, stop = max(0, first-1), min(total, last+2)
    header = dict(format="courtvision.wfbar-ball.v1", source=source,
                  model=dict(name="WFBARNet", revision=REVISION, weight_sha256=WEIGHT_SHA,
                             weight_name=WEIGHT, pipeline=PIPELINE))
    # One sequential decode, even when earlier jobs already covered the middle.
    # Existing observations are never used as inference inputs.
    done, results = 0, []
    try:
        with closing(_frames(path, width, height, start, stop, total, cancelled, source["rotation"])) as images:
            for index, window in enumerate(windows(images), start):
                if index < first or index > last or (selected is not None and index != selected[done]):
                    continue
                check_cancel(cancelled)
                if checkpoint and results:
                    begin = results[0]["frame_id"]
                    dt = (source["pts"][index]-source["pts"][begin])*source["time_base_num"]
                    if len(results)>=30 or dt>60*source["time_base_den"] or index!=results[-1]["frame_id"]+1:
                        checkpoint(dict(header, results=results))
                        results = []
                tensor = np.concatenate(window).astype(np.float32)[None]
                tensor *= np.float32(1 / 255)
                heatmap, = model.run(["heatmap"], {"input": tensor})
                check_cancel(cancelled)
                results.append(dict(frame_id=index, track=decode(heatmap[0, 1], width, height)))
                done += 1
                if progress:
                    progress(done, count)
                check_cancel(cancelled)
    except CancelledError:
        if checkpoint and results:
            checkpoint(dict(header, results=results))
        raise
    return dict(header, results=results)
