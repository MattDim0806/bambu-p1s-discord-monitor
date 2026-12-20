import struct
import time

import pytest
from tls_helper import SERIAL, TlsServer, make_certs

from p1s_monitor.camera import CameraClient, FrameError, build_auth_packet, read_frame
from p1s_monitor.tls import make_context

JPEG = b"\xff\xd8" + b"a" * 50 + b"\xff\xd9"


def packet(body, size=None):
    return struct.pack("<IIII", len(body) if size is None else size, 0, 1, 0) + body


def reader(data, chunk=7):
    buffer = bytearray(data)

    def recv(count):
        part = bytes(buffer[: min(count, chunk)])
        del buffer[: len(part)]
        return part

    return recv


def test_auth_packet_layout():
    data = build_auth_packet("12345678")
    assert len(data) == 80
    assert struct.unpack("<IIII", data[:16]) == (0x40, 0x3000, 0, 0)
    assert data[16:48] == b"bblp".ljust(32, b"\0")
    assert data[48:] == b"12345678".ljust(32, b"\0")


def test_reads_chunked_frame():
    recv = reader(packet(JPEG) + packet(JPEG + b"x" + b"\xff\xd9"))
    assert read_frame(recv) == JPEG
    assert read_frame(recv) == JPEG + b"x" + b"\xff\xd9"


@pytest.mark.parametrize(
    "data",
    [
        packet(b"xx" + JPEG[2:]),
        packet(JPEG[:-2] + b"xx"),
        packet(b"", size=0),
        packet(JPEG, size=2 * 1024 * 1024 + 1),
    ],
    ids=["no-start", "no-end", "empty", "huge"],
)
def test_rejects_bad_frames(data):
    with pytest.raises(FrameError):
        read_frame(reader(data))


def test_closed_connection():
    with pytest.raises(ConnectionError):
        read_frame(reader(packet(JPEG)[:30]))


def test_reconnects(tmp_path, monkeypatch):
    monkeypatch.setattr("p1s_monitor.camera.FIRST_RETRY_S", 0.05)
    second = JPEG[:-2] + b"second" + b"\xff\xd9"
    received = []

    def serve(frame):
        def handler(conn):
            received.append(conn.recv(80))
            conn.sendall(packet(frame))

        return handler

    ca, server = make_certs(tmp_path)
    with TlsServer(server, serve(JPEG), serve(second)) as srv:
        camera = CameraClient("127.0.0.1", "code", make_context(SERIAL, ca), port=srv.port)
        assert camera.latest is None
        camera.start()
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not (camera.latest and camera.latest.jpeg == second):
            time.sleep(0.01)
        camera.stop()
    assert camera.latest.jpeg == second
    assert abs(camera.latest.taken_at - time.time()) < 10
    assert received == [build_auth_packet("code")] * 2
