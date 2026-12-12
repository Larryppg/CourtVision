import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event, Lock
from time import perf_counter

from src.apps.server.media import read_frames, video_path
from src.packages.contracts import check
from src.packages.session_core.store import Fault, absent, encode, new_id

DEFAULT_MODEL_PATH = (Path(__file__).resolve().parents[2] / "tests" / "vision" / "local-data"
                      / "object_detection_nanodet_2022nov.onnx")


class InferenceJobs:
    def __init__(self, store, enabled, model_path):
        self.store = store
        self.enabled = enabled
        self.model_path = Path(model_path) if model_path else DEFAULT_MODEL_PATH
        self.model_signature = None
        self.model_status = None
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="courtvision")
        self.lock = Lock()
        self.cancel_flags = {}

    def readiness(self):
        info = dict(enabled=self.enabled, ready=False, model_version="OpenCV Zoo NanoDet 2022nov")
        if not self.enabled:
            return dict(info, message="离线视觉增强已关闭")
        try:
            stat = self.model_path.stat()
        except OSError:
            return dict(info, message="缺少本地 NanoDet ONNX 权重，请检查 MODEL_PATH")
        signature = (stat.st_size, stat.st_mtime_ns)
        with self.lock:
            if signature != self.model_signature:
                try:
                    from src.plugins.vision.detection import NanoDetPersonDetector
                    model = NanoDetPersonDetector(self.model_path)
                    self.model_status = dict(info, ready=True, model_version=model.version, message="NanoDet CPU 模型就绪")
                except (ImportError, OSError, ValueError, RuntimeError):
                    self.model_status = dict(info, message="NanoDet 校验或载入失败，请检查权重与 OpenCV")
                except Exception:
                    logging.exception("OpenCV could not load NanoDet")
                    self.model_status = dict(info, message="OpenCV 无法载入 NanoDet 网络")
                self.model_signature = signature
            return self.model_status

    def close(self):
        with self.lock:
            for flag in self.cancel_flags.values():
                flag.set()
        self.pool.shutdown(wait=True)

    @staticmethod
    def get(db, job_id):
        row = db.execute("SELECT room_id, result FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not row:
            raise absent()
        return row["room_id"], json.loads(row["result"])

    @staticmethod
    def calibration(state, settings):
        return next((c for c in reversed(state["calibrations"])
                     if c["state"] == "ACCEPTED" and c["start_ms"] <= settings["start_ms"]
                     and settings["end_ms"] <= c["end_ms"]), None)

    def queue(self, state, settings):
        readiness = self.readiness()
        if not readiness["ready"]:
            raise Fault(503, "PROVIDER_UNAVAILABLE", readiness["message"])
        media = state["media"]["public"]
        room_id = state["room_id"]
        selected = self.calibration(state, settings)
        job = check("Job", dict(
            id=new_id(), media_id=media["id"], calibration_id=selected["id"] if selected else None,
            model_version=readiness["model_version"],
            status="QUEUED", progress=None, error=None,
        ))
        output = dict(job=job, candidates=[], diagnostics=None, tracking=None)
        flag = Event()
        with self.lock, self.store.connection(write=True) as db:
            if len(self.cancel_flags) >= 3:
                raise Fault(503, "PROVIDER_UNAVAILABLE", "离线队列已满，请稍后重试")
            db.execute("INSERT INTO jobs VALUES (?, ?, ?)", (job["id"], room_id, encode(output)))
            self.cancel_flags[job["id"]] = flag
        self.pool.submit(self.run, job["id"], room_id, state["media"], settings, selected, flag, state["match"]["players"])
        return job

    def cancel(self, job_id):
        with self.lock:
            flag = self.cancel_flags.get(job_id)
            if flag:
                flag.set()
        with self.store.connection(write=True) as db:
            _, output = self.get(db, job_id)
            if output["job"]["status"] in {"QUEUED", "RUNNING"}:
                output["job"].update(status="CANCELED", progress=None)
                db.execute("UPDATE jobs SET result=? WHERE id=?", (encode(output), job_id))
            return output["job"]

    def run(self, job_id, room_id, record, settings, calibration, flag, players):
        def change(status, *, candidates=None, diagnostics=None, tracking=None, error=None, progress=None):
            with self.store.connection(write=True) as db:
                _, output = self.get(db, job_id)
                job = output["job"]
                if job["status"] == "CANCELED":
                    return False
                if flag.is_set():
                    status = "CANCELED"
                if status == "SUCCEEDED":
                    current = self.calibration(self.store.state(db, room_id=room_id), settings)
                    if (current["id"] if current else None) != job["calibration_id"]:
                        status, error = "STALE", "标定版本已变更，请重新推理"
                job.update(status=status, progress=1 if status == "SUCCEEDED" else progress, error=error)
                if status == "SUCCEEDED":
                    output.update(candidates=candidates, diagnostics=diagnostics, tracking=tracking)
                db.execute("UPDATE jobs SET result=? WHERE id=?", (encode(output), job_id))
                return status == "RUNNING"

        try:
            started = perf_counter()
            if not change("RUNNING", progress=0):
                return
            import cv2
            from src.plugins.vision.detection import NanoDetPersonDetector
            from src.plugins.vision.provider import OpenCVVisionProvider
            from src.plugins.vision.tracklets import DoublesTracking

            cv2.setNumThreads(min(4, os.cpu_count() or 1))
            provider = OpenCVVisionProvider(NanoDetPersonDetector(self.model_path))
            media = record["public"]
            path = video_path(self.store, record, "original")
            frames = read_frames(self.store, record)
            selected = [f for f in frames if settings["start_ms"] <= f["t_ms"] <= settings["end_ms"]]
            if not selected:
                change("FAILED", error="所选区间没有展示帧")
                return
            direction = settings.get("orientation", "rear")
            recovery = direction == "rear"
            if direction == "rear":
                tracker = DoublesTracking(players)
            else:
                from src.plugins.vision.oriented import OrientedTracking, rear_camera
                recovery = direction == "court" and rear_camera(settings["lines"].get("ranges", []))
                tracker = OrientedTracking(players, direction, settings["divider"], media["width_px"],
                    media["height_px"], settings["lines"].get("ranges", []), settings["net"])
                tracker.result["line_revision"] = settings["lines"].get("rev")
            candidates = []
            last_update = started
            for frame, raw, appearance, selected_boxes in provider.analyze_tracking_frames(
                    path=path, media=media, frames=selected,
                    config={**settings, "appearance": True, "recover_detections": recovery},
                    cancelled=flag.is_set):
                candidates.extend(check("Observation", item) for item in raw)
                tracker.advance_detections(frame, raw, selected_boxes, appearance)
                if perf_counter() - last_update >= .5:
                    progress = (frame["frame_index"] - selected[0]["frame_index"] + 1) / len(selected)
                    if not change("RUNNING", progress=progress):
                        return
                    last_update = perf_counter()
            change("SUCCEEDED", candidates=candidates, tracking=tracker.finish(candidates), diagnostics={
                "elapsed_ms": round((perf_counter() - started) * 1000),
                "candidate_count": len(candidates), "interval_ms": settings["interval_ms"],
                "processed_frames": len(tracker.result["frames"]),
                "source": "simulated" if media["license_state"] == "synthetic" else "model",
            })
        except Exception:
            logging.exception("Offline tracking job failed: %s", job_id)
            change("FAILED", error="无法完成检测，请核对模型文件、视频帧与解码环境")
        finally:
            with self.lock:
                self.cancel_flags.pop(job_id, None)
