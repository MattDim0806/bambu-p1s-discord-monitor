"""暫停列印，並等印表機回報確認。"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from enum import Enum, auto

from .state import PrinterStatus


class PauseResult(Enum):
    PAUSED = auto()
    ALREADY_PAUSED = auto()
    UNCONFIRMED = auto()
    EXPIRED = auto()
    NOT_PRINTING = auto()
    OFFLINE = auto()


PAUSE_TEXT = {
    PauseResult.PAUSED: "已暫停列印",
    PauseResult.ALREADY_PAUSED: "列印原本就已暫停",
    PauseResult.UNCONFIRMED: "暫停未確認，請到印表機上處理",
    PauseResult.EXPIRED: "此警報已過期",
    PauseResult.NOT_PRINTING: "目前沒有進行中的列印",
    PauseResult.OFFLINE: "無法連線到印表機，沒有送出暫停，請到印表機上處理",
}


class PauseController:
    """所有方法都必須在主迴圈中呼叫。"""

    def __init__(self, send: Callable[[], bool], timeout: float = 15) -> None:
        self._send, self._timeout = send, timeout
        self._state = ""
        self._job_id: str | None = None
        self._changed = asyncio.Event()
        self._running: asyncio.Task[PauseResult] | None = None

    def on_status(self, status: PrinterStatus, job_id: str | None) -> None:
        self._state, self._job_id = status.gcode_state, job_id
        self._changed.set()

    async def pause(self, job_id: str | None) -> PauseResult:
        if job_id is not None and job_id != self._job_id:
            return PauseResult.EXPIRED
        if self._job_id is None:
            return PauseResult.NOT_PRINTING
        if self._state == "PAUSE":
            return PauseResult.ALREADY_PAUSED
        if self._running is None or self._running.done():
            self._running = asyncio.create_task(self._pause(self._job_id))
        return await asyncio.shield(self._running)

    async def _pause(self, job_id: str) -> PauseResult:
        if not self._send():
            return PauseResult.OFFLINE
        try:
            async with asyncio.timeout(self._timeout):
                while True:
                    if self._job_id != job_id:
                        return PauseResult.NOT_PRINTING
                    if self._state == "PAUSE":
                        return PauseResult.PAUSED
                    self._changed.clear()
                    await self._changed.wait()
        except TimeoutError:
            return PauseResult.UNCONFIRMED
