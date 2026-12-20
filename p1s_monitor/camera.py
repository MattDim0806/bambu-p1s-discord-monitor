"""P1 系列的鏡頭：在 6000 埠以 TLS 傳送一張張 JPEG。"""

from __future__ import annotations

import logging
import socket
import ssl
import struct
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

log = logging.getLogger(__name__)

PORT = 6000
MAX_FRAME_BYTES = 2 * 1024 * 1024
SOCKET_TIMEOUT_S = 30
FIRST_RETRY_S = 2
MAX_RETRY_S = 60


class FrameError(Exception):
    """收到的資料不是完整的 JPEG。"""


@dataclass(frozen=True)
class Frame:
    jpeg: bytes = field(repr=False)
    taken_at: float


def build_auth_packet(access_code: str) -> bytes:
    return struct.pack("<IIII32s32s", 0x40, 0x3000, 0, 0, b"bblp", access_code.encode("ascii"))


def _read_exact(recv: Callable[[int], bytes], size: int) -> bytes:
    data = bytearray()
    while len(data) < size:
        chunk = recv(size - len(data))
        if not chunk:
            raise ConnectionError("鏡頭連線已關閉")
        data += chunk
    return bytes(data)


def read_frame(recv: Callable[[int], bytes]) -> bytes:
    size = struct.unpack("<I", _read_exact(recv, 16)[:4])[0]
    if not 0 < size <= MAX_FRAME_BYTES:
        raise FrameError(f"畫面大小不合理：{size}")
    jpeg = _read_exact(recv, size)
    if not (jpeg.startswith(b"\xff\xd8") and jpeg.endswith(b"\xff\xd9")):
        raise FrameError("畫面不是完整的 JPEG")
    return jpeg


class CameraClient:
    """在背景執行緒持續接收，只保留最新一張。"""

    def __init__(self, ip: str, access_code: str, context: ssl.SSLContext, port: int = PORT) -> None:
        self._address = (ip, port)
        self._auth = build_auth_packet(access_code)
        self._context = context
        self._latest: Frame | None = None
        self._stopping = threading.Event()
        self._thread = threading.Thread(target=self._run, name="camera", daemon=True)

    @property
    def latest(self) -> Frame | None:
        return self._latest

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        if self._thread.is_alive():
            self._thread.join(2)  # 若正在等待資料，交由 daemon 執行緒隨程式結束

    def _run(self) -> None:
        retry = FIRST_RETRY_S
        while not self._stopping.is_set():
            before = self._latest
            try:
                self._receive()
            except (OSError, FrameError) as err:
                log.warning("鏡頭連線中斷：%s", err)
            if self._latest is not before:
                retry = FIRST_RETRY_S
            self._stopping.wait(retry)
            retry = min(retry * 2, MAX_RETRY_S)

    def _receive(self) -> None:
        with socket.create_connection(self._address, timeout=SOCKET_TIMEOUT_S) as raw:
            with self._context.wrap_socket(raw) as conn:
                conn.sendall(self._auth)
                while not self._stopping.is_set():
                    self._latest = Frame(read_frame(conn.recv), time.time())
