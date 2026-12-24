"""暫停與繼續列印，並等印表機回報確認。"""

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


class ResumeResult(Enum):
    RESUMED = auto()
    NOT_PAUSED = auto()
    UNCONFIRMED = auto()
    NOT_PRINTING = auto()
    OFFLINE = auto()


RESUME_TEXT = {
    ResumeResult.RESUMED: "已繼續列印",
    ResumeResult.NOT_PAUSED: "列印目前沒有暫停",
    ResumeResult.UNCONFIRMED: "已送出繼續，但印表機沒有確認，請到印表機上查看",
    ResumeResult.NOT_PRINTING: "目前沒有進行中的列印",
    ResumeResult.OFFLINE: "目前無法確認印表機狀態，沒有送出繼續，請到印表機上處理",
}


class PrintController:
    """所有方法都必須在主迴圈中呼叫。"""

    def __init__(
        self,
        send_pause: Callable[[], bool],
        send_resume: Callable[[], bool],
        pause_timeout: float = 15,
        resume_timeout: float = 30,
    ) -> None:
        self._send_pause, self._send_resume = send_pause, send_resume
        self._pause_timeout, self._resume_timeout = pause_timeout, resume_timeout
        self._state = ""
        self._job_id: str | None = None
        self._synced = False  # 狀態是否為這次連線取得，斷線前的狀態不可信
        self._changed = asyncio.Event()
        self._resume_pending = False  # 已送出繼續，手上的「已暫停」是送出前的舊狀態
        self._pausing: asyncio.Task[PauseResult] | None = None
        self._resuming: asyncio.Task[ResumeResult] | None = None

    def on_status(self, status: PrinterStatus, job_id: str | None) -> None:
        self._state, self._job_id, self._synced = status.gcode_state, job_id, True
        if self._state != "PAUSE":
            self._resume_pending = False
        self._changed.set()

    def lose_sync(self) -> None:
        self._synced = False

    async def pause(self, job_id: str | None) -> PauseResult:
        if self._synced:
            if job_id is not None and job_id != self._job_id:
                return PauseResult.EXPIRED
            if self._job_id is None:
                return PauseResult.NOT_PRINTING
            if self._state == "PAUSE" and not self._resume_pending:
                return PauseResult.ALREADY_PAUSED
        elif job_id is not None:
            return PauseResult.OFFLINE  # 無法確認按鈕對應的列印是否還在進行
        if self._pausing is None or self._pausing.done():
            self._pausing = asyncio.create_task(self._pause(self._job_id if self._synced else None))
        return await asyncio.shield(self._pausing)

    async def _pause(self, job_id: str | None) -> PauseResult:
        """job_id 為 None 表示送出時還不知道正在印哪一件。"""
        if not self._send_pause():
            return PauseResult.OFFLINE
        try:
            async with asyncio.timeout(self._pause_timeout):
                while True:
                    if self._synced:
                        if self._job_id is None or job_id not in (None, self._job_id):
                            return PauseResult.NOT_PRINTING
                        if self._state == "PAUSE" and not self._resume_pending:
                            return PauseResult.PAUSED
                    self._changed.clear()
                    await self._changed.wait()
        except TimeoutError:
            return PauseResult.UNCONFIRMED

    async def resume(self) -> ResumeResult:
        if self._resuming is None or self._resuming.done():
            if not self._synced:
                return ResumeResult.OFFLINE
            if self._job_id is None:
                return ResumeResult.NOT_PRINTING
            if self._state != "PAUSE":
                return ResumeResult.NOT_PAUSED
            self._resume_pending = True
            self._resuming = asyncio.create_task(self._resume(self._job_id))
        return await asyncio.shield(self._resuming)

    async def _resume(self, job_id: str) -> ResumeResult:
        try:
            if not self._send_resume():
                return ResumeResult.OFFLINE
            async with asyncio.timeout(self._resume_timeout):
                while True:
                    if self._synced:
                        if self._job_id != job_id:
                            return ResumeResult.NOT_PRINTING
                        if not self._resume_pending:
                            return ResumeResult.RESUMED
                    self._changed.clear()
                    await self._changed.wait()
        except TimeoutError:
            return ResumeResult.UNCONFIRMED
        finally:
            self._resume_pending = False
            self._changed.set()
