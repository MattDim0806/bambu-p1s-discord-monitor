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
    PauseResult.OFFLINE: "目前無法確認印表機狀態，沒有送出暫停，請到印表機上處理",
}


class PauseController:
    """所有方法都必須在主迴圈中呼叫。"""

    def __init__(self, send: Callable[[], bool], timeout: float = 15) -> None:
        self._send, self._timeout = send, timeout
        self._state = ""
        self._job_id: str | None = None
        self._synced = False  # 狀態是否為這次連線取得，斷線前的狀態不可信
        self._changed = asyncio.Event()
        self._running: asyncio.Task[PauseResult] | None = None

    def on_status(self, status: PrinterStatus, job_id: str | None) -> None:
        self._state, self._job_id, self._synced = status.gcode_state, job_id, True
        self._changed.set()

    def lose_sync(self) -> None:
        self._synced = False

    async def pause(self, job_id: str | None) -> PauseResult:
        if self._synced:
            if job_id is not None and job_id != self._job_id:
                return PauseResult.EXPIRED
            if self._job_id is None:
                return PauseResult.NOT_PRINTING
            if self._state == "PAUSE":
                return PauseResult.ALREADY_PAUSED
        elif job_id is not None:
            return PauseResult.OFFLINE  # 無法確認按鈕對應的列印是否還在進行
        if self._running is None or self._running.done():
            self._running = asyncio.create_task(self._pause(self._job_id if self._synced else None))
        return await asyncio.shield(self._running)

    async def _pause(self, job_id: str | None) -> PauseResult:
        """job_id 為 None 表示送出時還不知道正在印哪一件。"""
        if not self._send():
            return PauseResult.OFFLINE
        try:
            async with asyncio.timeout(self._timeout):
                while True:
                    if self._synced:
                        if self._job_id is None or job_id not in (None, self._job_id):
                            return PauseResult.NOT_PRINTING
                        if self._state == "PAUSE":
                            return PauseResult.PAUSED
                    self._changed.clear()
                    await self._changed.wait()
        except TimeoutError:
            return PauseResult.UNCONFIRMED
