"""Offline pretrained person detectors for CourtVision candidate extraction."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import cv2
import numpy as np


@dataclass(frozen=True)
class Detection:
    bbox: tuple[float, float, float, float]
    reading: float


class HOGPersonDetector:
    """OpenCV's bundled people detector; the SVM margin is unbounded."""

    name = "opencv-hog-default-people"
    score_kind = "raw_svm_margin"

    def __init__(self, threshold=0.5, max_edge=960):
        self.threshold = threshold
        self.max_edge = max_edge
        self.version = f"{self.name}-{cv2.__version__}"
        self.hog = cv2.HOGDescriptor()
        self.hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())

    def detect(self, image):
        height, width = image.shape[:2]
        scale = min(1.0, self.max_edge / max(height, width))
        resized_width = max(1, round(width * scale))
        resized_height = max(1, round(height * scale))
        if resized_width < 64 or resized_height < 128:
            return []
        scaled = cv2.resize(image, (resized_width, resized_height), interpolation=cv2.INTER_AREA)
        rectangles, margins = self.hog.detectMultiScale(
            scaled, hitThreshold=self.threshold, winStride=(8, 8), padding=(8, 8), scale=1.05,
        )
        sx, sy = width / resized_width, height / resized_height
        return [
            Detection((x * sx, y * sy, (x + w) * sx, (y + h) * sy), float(margin))
            for (x, y, w, h), margin in zip(rectangles, margins, strict=True)
        ]


class NanoDetPersonDetector:
    """OpenCV Zoo NanoDet-m-plus-1.5x_416 via CPU OpenCV DNN.

    Model normalization and distribution decoding follow the published Apache-2.0
    model interface. Only the COCO person class is retained before NMS.
    """

    name = "opencv-zoo-nanodet-2022nov"
    score_kind = "model_ranking_score"
    weight_sha256 = "4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186"
    side = 416
    strides = (8, 16, 32)

    def __init__(self, weights: Path, threshold=0.5):
        data = weights.read_bytes()
        if sha256(data).hexdigest() != self.weight_sha256:
            raise ValueError("NanoDet weights do not match the recorded OpenCV Zoo model SHA-256")
        self.threshold = threshold
        self.version = f"{self.name}-sha256:{self.weight_sha256}"
        self.net = cv2.dnn.readNetFromONNX(np.frombuffer(data, dtype=np.uint8))
        self.net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        self.net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
        self.output_names = self.net.getUnconnectedOutLayersNames()
        self.anchors = []
        for stride in self.strides:
            axis = np.arange(self.side // stride) * stride + (stride - 1) / 2
            self.anchors.append(np.stack(np.meshgrid(axis, axis), axis=-1).reshape(-1, 2))
        self.mean = np.array([103.53, 116.28, 123.675], dtype=np.float32)
        self.std = np.array([57.375, 57.12, 58.395], dtype=np.float32)

    def detect(self, image):
        height, width = image.shape[:2]
        scale = self.side / max(height, width)
        w, h = max(1, round(width * scale)), max(1, round(height * scale))
        left, top = (self.side - w) // 2, (self.side - h) // 2
        resized = cv2.resize(image, (w, h), interpolation=cv2.INTER_AREA)
        canvas = np.zeros((self.side, self.side, 3), dtype=np.uint8)
        canvas[top:top + h, left:left + w] = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
        normalized = (canvas.astype(np.float32) - self.mean) / self.std
        self.net.setInput(cv2.dnn.blobFromImage(normalized))
        outputs = self.net.forward(self.output_names)
        boxes, scores = [], []
        for stride, anchors, classes, distances in zip(
            self.strides, self.anchors, outputs[::2], outputs[1::2], strict=True,
        ):
            confidence = classes.reshape(-1, 80)[:, 0]
            keep = confidence >= self.threshold
            distributions = distances.reshape(-1, 4, 8)[keep]
            weights = np.exp(distributions - distributions.max(axis=-1, keepdims=True))
            offsets = (weights @ np.arange(8)) / weights.sum(axis=-1) * stride
            centers = anchors[keep]
            corners = np.column_stack((centers - offsets[:, :2], centers + offsets[:, 2:]))
            boxes.extend(corners)
            scores.extend(confidence[keep].tolist())
        xywh = [(x, y, x2 - x, y2 - y) for x, y, x2, y2 in boxes]
        indices = cv2.dnn.NMSBoxes(xywh, scores, 0.0, 0.6)
        detections = []
        for index in indices:
            x, y, x2, y2 = boxes[index]
            bbox = ((x - left) * width / w, (y - top) * height / h,
                    (x2 - left) * width / w, (y2 - top) * height / h)
            detections.append(Detection(bbox, scores[index]))
        return detections
