"""以 Obico 的 ONNX 模型找出疑似炒麵的位置。

模型與輸出格式來自 Obico 伺服器的 ml_api（AGPL-3.0）：
https://github.com/TheSpaghettiDetective/obico-server
"""

from __future__ import annotations

import hashlib
import os
import shutil
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import onnxruntime

MODEL_URL = (
    "https://github.com/TheSpaghettiDetective/obico-server/releases/download/"
    "ml-models-2026-11-23/model-weights-5a6b1be1fa.onnx"
)
MODEL_BYTES = 202_223_918
MODEL_SHA256 = "0a6ebd8e30dbf6a450c50f9c0a5406f04ba7eb1c99fd5996e888c78bb383b9aa"


class InstallError(Exception):
    """模型未安裝；訊息可直接顯示給使用者。"""


@dataclass(frozen=True)
class Detection:
    confidence: float
    x1: int
    y1: int
    x2: int
    y2: int


def model_path(data_dir: Path) -> Path:
    return data_dir / "models" / "failure.onnx"


def _decode(jpeg: bytes, flags: int = cv2.IMREAD_COLOR) -> np.ndarray:
    image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), flags)
    if image is None:
        raise ValueError("無法解讀圖片")
    return image


def decode_outputs(
    boxes: np.ndarray,
    confs: np.ndarray,
    width: int,
    height: int,
    min_conf: float = 0.08,
    nms: float = 0.45,
) -> list[Detection]:
    """boxes 為 [1, N, 1, 4] 的 0–1 座標，confs 為 [1, N, 類別數]。"""
    corners = boxes[0, :, 0, :]
    scores = confs[0].max(axis=1)
    keep = scores > min_conf
    corners, scores = corners[keep], scores[keep]
    if not len(scores):
        return []
    corners = np.clip(corners, 0, 1) * [width, height, width, height]
    sizes = corners[:, 2:] - corners[:, :2]
    chosen = cv2.dnn.NMSBoxes(np.hstack([corners[:, :2], sizes]).tolist(), scores.tolist(), min_conf, nms)
    return [Detection(float(scores[i]), *(round(v) for v in corners[i].tolist())) for i in chosen]


class Detector:
    def __init__(self, path: Path) -> None:
        self._session = onnxruntime.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        model_input = self._session.get_inputs()[0]
        self._name = model_input.name
        self._height, self._width = model_input.shape[2:4]

    def detect(self, jpeg: bytes) -> list[Detection]:
        image = _decode(jpeg)
        resized = cv2.resize(image, (self._width, self._height), interpolation=cv2.INTER_LINEAR)
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
        tensor = (rgb.transpose(2, 0, 1)[np.newaxis].astype(np.float32)) / 255
        boxes, confs = self._session.run(None, {self._name: tensor})[:2]
        return decode_outputs(boxes, confs, image.shape[1], image.shape[0])


def is_dark(jpeg: bytes, threshold: float) -> bool:
    return float(_decode(jpeg, cv2.IMREAD_GRAYSCALE).mean()) < threshold


def draw(jpeg: bytes, detections: list[Detection], min_conf: float = 0.2) -> bytes:
    image = _decode(jpeg)
    for item in detections:
        if item.confidence >= min_conf:
            cv2.rectangle(image, (item.x1, item.y1), (item.x2, item.y2), (0, 0, 255), 3)
            label = (item.x1 + 4, max(item.y1 - 8, 20))
            cv2.putText(image, f"{item.confidence:.0%}", label, cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
    return cv2.imencode(".jpg", image)[1].tobytes()


def _download(url: str, target: Path) -> None:
    with urllib.request.urlopen(url, timeout=60) as response, target.open("wb") as file:
        shutil.copyfileobj(response, file, 1024 * 1024)


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def install_model(data_dir: Path, confirm: Callable[[str], bool]) -> Path:
    path = model_path(data_dir)
    if path.exists() and _sha256(path) == MODEL_SHA256:
        return path
    if not confirm(f"將下載 Obico 炒麵偵測模型（{MODEL_BYTES // 1_000_000} MB）\n來源：{MODEL_URL}"):
        raise InstallError("已取消下載")
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    try:
        _download(MODEL_URL, partial)
        if _sha256(partial) != MODEL_SHA256:
            raise InstallError("下載的模型與預期不符，已刪除")
        os.replace(partial, path)
    except OSError as err:
        raise InstallError(f"下載失敗：{err}") from err
    finally:
        partial.unlink(missing_ok=True)
    return path
