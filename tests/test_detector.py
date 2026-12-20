import hashlib

import cv2
import numpy as np
import pytest

from p1s_monitor import detector
from p1s_monitor.detector import Detection, decode_outputs, draw, install_model, is_dark


def jpeg(value, size=(720, 1280)):
    return cv2.imencode(".jpg", np.full((*size, 3), value, np.uint8))[1].tobytes()


def outputs(*rows):
    boxes = np.array([[[row[:4]] for row in rows]], np.float32).reshape(1, len(rows), 1, 4)
    confs = np.array([[[row[4]] for row in rows]], np.float32).reshape(1, len(rows), 1)
    return boxes, confs


def test_decode_scales_and_filters():
    found = decode_outputs(*outputs((0.1, 0.25, 0.5, 0.5, 0.9), (0.6, 0.6, 0.9, 0.9, 0.07)), 1280, 720)
    assert len(found) == 1
    box = found[0]
    assert (box.x1, box.y1, box.x2, box.y2) == (128, 180, 640, 360)
    assert box.confidence == pytest.approx(0.9)


def test_decode_merges_overlaps():
    rows = (0.1, 0.1, 0.5, 0.5, 0.6), (0.11, 0.1, 0.5, 0.5, 0.8), (0.7, 0.7, 0.9, 0.9, 0.5)
    found = decode_outputs(*outputs(*rows), 1000, 1000)
    assert [round(d.confidence, 1) for d in found] == [0.8, 0.5]


def test_decode_clips_to_image():
    box = decode_outputs(*outputs((-0.1, -0.2, 1.3, 1.1, 0.9)), 1280, 720)[0]
    assert (box.x1, box.y1, box.x2, box.y2) == (0, 0, 1280, 720)


def test_decode_empty():
    assert decode_outputs(*outputs((0, 0, 1, 1, 0.01)), 1280, 720) == []


def test_is_dark():
    assert is_dark(jpeg(0), 25)
    assert not is_dark(jpeg(128), 25)


def test_broken_image_raises():
    with pytest.raises(ValueError):
        is_dark(b"\xff\xd8broken\xff\xd9", 25)


def test_draw_marks_only_confident_boxes():
    source = jpeg(128)
    plain = draw(source, [Detection(0.1, 100, 100, 400, 400)])
    marked = draw(source, [Detection(0.9, 100, 100, 400, 400)])
    decode = lambda data: cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    assert decode(marked).shape == (720, 1280, 3)
    assert np.ptp(decode(plain)) < 10
    assert np.ptp(decode(marked)) > 50


class FakeDownload:
    def __init__(self, data):
        self.data, self.calls = data, 0

    def __call__(self, url, target):
        self.calls += 1
        assert url == detector.MODEL_URL
        target.write_bytes(self.data)


@pytest.fixture
def download(monkeypatch):
    fake = FakeDownload(b"model")
    monkeypatch.setattr(detector, "_download", fake)
    monkeypatch.setattr(detector, "MODEL_SHA256", hashlib.sha256(b"model").hexdigest())
    return fake


def test_install_requires_consent(tmp_path, download):
    prompts = []
    with pytest.raises(detector.InstallError):
        install_model(tmp_path, lambda text: prompts.append(text) or False)
    assert download.calls == 0
    assert detector.MODEL_URL in prompts[0] and "202 MB" in prompts[0]


def test_install_once(tmp_path, download):
    path = install_model(tmp_path, lambda _: True)
    assert path == detector.model_path(tmp_path) and path.read_bytes() == b"model"
    install_model(tmp_path, lambda _: pytest.fail("已安裝時不應再詢問"))
    assert download.calls == 1


def test_install_rejects_bad_hash(tmp_path, download):
    download.data = b"tampered"
    with pytest.raises(detector.InstallError):
        install_model(tmp_path, lambda _: True)
    assert list(detector.model_path(tmp_path).parent.iterdir()) == []
