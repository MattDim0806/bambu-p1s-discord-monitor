"""組裝各模組並執行。"""

from __future__ import annotations

import asyncio
import ctypes
import logging
import msvcrt
import sys
import time
import uuid
from collections.abc import Awaitable, Callable
from logging.handlers import RotatingFileHandler
from pathlib import Path

import aiohttp
import discord

from .alarm import AlarmEvaluator, AlertPolicy
from .bot import MonitorBot, Outbox
from .camera import CameraClient, Frame
from .config import Config, Secrets, Settings, update_language, update_setting
from .control import PauseResult, PrintController, ResumeResult
from .detector import Detector, draw, is_dark, model_path
from .events import Event, EventKind, JobTracker, is_printing, should_analyze
from .health import BRIGHTNESS, CAMERA, DETECTOR, PRINTER, HealthMonitor
from .i18n import set_language, tr
from .messages import (
    STALE_FRAME_S,
    Notice,
    alert_notice,
    event_notice,
    health_notice,
    periodic_notice,
    snapshot_notice,
    status_notice,
)
from .printer import Link, PrinterClient
from .state import PrinterStatus
from .store import Saved, Store
from .tls import make_context

log = logging.getLogger(__name__)

ANALYZE_EVERY_S = 10
SAVE_EVERY_S = 300
SILENT_AFTER_S = 60  # 列印中超過這段時間沒有任何回報，就不再相信手上的狀態
FIRST_FRAME_WAIT_S = 15  # 剛啟動時，通知最多等鏡頭的第一張畫面多久
PURGE_EVERY_S = 86400
DELIVER_TIMEOUT_S = 60
DRAW_MIN_CONF = 0.2
DARK_HYSTERESIS = 1.2


class AlreadyRunning(Exception):
    """另一份程式已在執行。"""


class InstanceLock:
    def __init__(self, path: Path) -> None:
        self._path = path

    def __enter__(self) -> InstanceLock:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._file = self._path.open("a+b")
        try:
            self._file.seek(0)
            msvcrt.locking(self._file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            self._file.close()
            raise AlreadyRunning("監控程式已在執行") from None
        return self

    def __exit__(self, *exc) -> None:
        self._file.seek(0)
        msvcrt.locking(self._file.fileno(), msvcrt.LK_UNLCK, 1)
        self._file.close()


class _RedactingFormatter(logging.Formatter):
    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)s %(name)s: %(message)s")
        self._hidden: list[str] = []

    def hide(self, secrets: Secrets) -> None:
        self._hidden = [value for value in (secrets.access_code, secrets.discord_token) if value]

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        for value in self._hidden:
            text = text.replace(value, "***")
        return text


def setup_logging(data_dir: Path) -> _RedactingFormatter:
    """在讀取設定之前呼叫，設定錯誤才留得下記錄；讀到設定後再以 hide() 登記機密。"""
    path = data_dir / "logs" / "monitor.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [
        RotatingFileHandler(path, maxBytes=5_000_000, backupCount=3, encoding="utf-8")
    ]
    if sys.stderr:  # 以 pythonw 執行時沒有主控台
        handlers.append(logging.StreamHandler())
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    formatter = _RedactingFormatter()
    for handler in handlers:
        handler.setFormatter(formatter)
        root.addHandler(handler)
    return formatter


async def retry_forever(
    start: Callable[[], Awaitable[None]],
    retryable: tuple[type[Exception], ...],
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> None:
    delay = 2
    while True:
        try:
            return await start()
        except retryable as err:
            log.warning("Discord 連線失敗，%s 秒後重試：%s", delay, err)
            await sleep(delay)
            delay = min(delay * 2, 60)


def _keep_awake(active: bool) -> None:
    """列印中阻止 Windows 自動睡眠；必須固定由同一條執行緒呼叫。"""
    es_continuous, es_system_required = 0x80000000, 0x00000001
    flags = es_continuous | (es_system_required if active else 0)
    ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(flags))


class Monitor:
    """把狀態、畫面與偵測結果轉成通知。所有方法都在主迴圈中呼叫。"""

    def __init__(
        self,
        cfg: Config,
        printer,
        camera,
        detector,
        store: Store,
        outbox,
        clock: Callable[[], float],
        keep_awake: Callable[[bool], None] = _keep_awake,
    ) -> None:
        settings = cfg.settings
        set_language(settings.language)
        saved = store.load()
        self._settings, self._store, self._outbox, self._clock = settings, store, outbox, clock
        self._settings_path = cfg.settings_path
        self._printer, self._camera, self._detector = printer, camera, detector
        self._keep_awake = keep_awake
        self.tracker = JobTracker(saved.job, clock, lambda: uuid.uuid4().hex[:12])
        self._alarm = AlarmEvaluator(settings.sensitivity, saved.baseline, settings.alarm_threshold)
        self._policy = AlertPolicy(settings.realert_min * 60, settings.ignore_min * 60, clock)
        self._control = PrintController(printer.send_pause, printer.send_resume)
        self._health = HealthMonitor(clock)
        self._status: PrinterStatus | None = None
        self._connected = self._synced = False
        self._reported_at = 0.0
        self._awake = self._dark = False
        self._analyzed_at: float | None = None
        self._next_snapshot = 0.0
        self._waiting: list[tuple[Event, float]] = []  # 等第一張畫面的通知與發生時間
        self._last_save = clock()
        self._last_purge = 0.0
        self._health.set(PRINTER, False, "尚未連線")
        self._health.set(CAMERA, False, "尚未收到畫面")
        self._health.set(
            DETECTOR,
            detector is not None,
            "" if detector else "炒麵偵測未啟用，請執行 python -m p1s_monitor install-model",
            immediate=detector is None,
        )

    # --- 印表機 ---

    def handle_link(self, link: Link) -> None:
        self._connected = link is Link.CONNECTED
        self._synced = False
        self._control.lose_sync()
        if link is Link.AUTH_FAILED:
            self._health.set(PRINTER, False, "存取碼錯誤，請更新 .env 後重新啟動", immediate=True)
        elif self._connected:
            self._health.set(PRINTER, False, "已連線，等待印表機回報狀態")
        else:
            self._health.set(PRINTER, False, "連線中斷")

    @property
    def _verified(self) -> bool:
        """手上的狀態是否仍可代表印表機現況。閒置時印表機可能不常回報，因此只在列印中檢查。"""
        silent = self.tracker.job and self._clock() - self._reported_at > SILENT_AFTER_S
        return self._connected and self._synced and not silent

    def handle_status(self, status: PrinterStatus) -> None:
        self._status, self._synced, self._reported_at = status, True, self._clock()
        self._health.set(PRINTER, True)
        before = self.tracker.job
        events = self.tracker.update(status)
        job = self.tracker.job
        self._control.on_status(status, job.id if job else None)
        now = self._clock()
        for event in events:
            log.info("列印事件：%s", event.kind.name)
            if event.kind in (EventKind.STARTED, EventKind.ADOPTED):
                self._alarm.new_job()
                self._next_snapshot = now + self._snapshot_every
                self._health.rearm()
                self._health.forget(BRIGHTNESS)  # 由這次列印的第一張畫面重新判斷
                self._dark = False
            self._waiting.append((event, now))
        self._send_events()
        if bool(job) != self._awake:
            self._awake = bool(job)
            self._keep_awake(self._awake)
        if job != before:
            self.save()

    def _send_events(self) -> None:
        """印表機狀態通常比鏡頭的第一張畫面先到，因此啟動後還沒有任何畫面時先等一下。"""
        if not self._waiting:
            return
        frame = self._camera.latest
        if frame is None and self._clock() - self._waiting[0][1] < FIRST_FRAME_WAIT_S:
            return
        for event, happened_at in self._waiting:
            self._outbox.put(event_notice(event, frame, happened_at))
        self._waiting.clear()

    @property
    def _snapshot_every(self) -> float:
        return self._settings.snapshot_interval_min * 60

    # --- 排程 ---

    def tick(self) -> None:
        now = self._clock()
        self._send_events()
        self._health.set(CAMERA, self._fresh_frame() is not None, "沒有收到畫面")
        if self._connected and not self._verified:
            self._health.set(PRINTER, False, "已連線，但沒有收到狀態")
            self._printer.refresh()
        if (
            self._verified
            and self.tracker.job
            and is_printing(self._status)
            and now >= self._next_snapshot
        ):
            self._next_snapshot = now + self._snapshot_every
            self._outbox.put(periodic_notice(self._status, self._camera.latest, now))
        for change in self._health.poll(self.tracker.job is not None):
            self._outbox.put(health_notice(change, now))
        if now - self._last_save >= SAVE_EVERY_S:
            self.save()
        if now - self._last_purge >= PURGE_EVERY_S:
            self._last_purge = now
            try:
                self._store.purge_alerts(self._settings.retention_days, now)
            except OSError as err:
                log.warning("無法清理警報圖片：%s", err)

    def save(self) -> None:
        self._last_save = self._clock()
        try:
            self._store.save(Saved(self.tracker.job, self._alarm.baseline))
        except OSError as err:
            log.error("無法保存狀態：%s", err)

    # --- 炒麵偵測 ---

    def _fresh_frame(self) -> Frame | None:
        frame = self._camera.latest
        return frame if frame and self._clock() - frame.taken_at <= STALE_FRAME_S else None

    async def analyze_once(self) -> None:
        job, frame = self.tracker.job, self._fresh_frame()
        if not (self._detector and job and frame and should_analyze(self._status)):
            return
        if frame.taken_at == self._analyzed_at:
            return
        self._analyzed_at = frame.taken_at
        try:
            threshold = self._settings.dark_threshold * (DARK_HYSTERESIS if self._dark else 1)
            self._dark = await asyncio.to_thread(is_dark, frame.jpeg, threshold)
            self._health.set(BRIGHTNESS, not self._dark, "畫面過暗，炒麵偵測暫停", immediate=self._dark)
            if self._dark:
                return
            found = await asyncio.to_thread(self._detector.detect, frame.jpeg)
        except ValueError as err:
            log.warning("略過無法分析的畫面：%s", err)
            return
        except Exception as err:  # 推論引擎的錯誤不可影響其他監控
            log.exception("炒麵偵測失敗")
            detail = tr("炒麵偵測已停止：{error}", error=type(err).__name__)
            self._health.set(DETECTOR, False, detail, immediate=True)
            return
        self._health.set(DETECTOR, True)
        if not self.tracker.job or self.tracker.job.id != job.id:
            return  # 分析期間列印已結束
        score, failing = self._alarm.update([item.confidence for item in found])
        if self._policy.should_alert(job.id, failing):
            log.warning("疑似炒麵，分數 %.2f", score)
            now = self._clock()
            strongest = max((item.confidence for item in found), default=DRAW_MIN_CONF)
            marked = draw(frame.jpeg, found, min(DRAW_MIN_CONF, strongest))
            self._outbox.put(alert_notice(job.id, self._status, marked, now, score, self._alarm.threshold))
            try:
                self._store.save_alert(job.id, frame.jpeg, score, now)
            except OSError as err:
                log.error("無法保存警報圖片：%s", err)

    # --- Discord 操作 ---

    async def pause(self, job_id: str | None) -> PauseResult:
        result = await self._control.pause(job_id)
        log.info("Discord 要求暫停：%s", result.name)
        return result

    async def resume(self) -> ResumeResult:
        result = await self._control.resume() if self._verified else ResumeResult.OFFLINE
        log.info("Discord 要求繼續：%s", result.name)
        return result

    def settings(self) -> Settings:
        return self._settings

    def change_setting(self, key: str, value: float) -> Settings:
        """寫回 config.toml 後立即套用；無法寫入時會丟出 ConfigError，且不變更任何設定。"""
        settings = update_setting(self._settings_path, key, value)
        self._apply(settings)
        log.info("Discord 調整設定：%s = %g", key, getattr(settings, key))
        return settings

    def change_language(self, code: str) -> Settings:
        settings = update_language(self._settings_path, code)
        self._apply(settings)
        log.info("Discord 調整語言：%s", code)
        return settings

    def _apply(self, settings: Settings) -> None:
        before, self._settings = self._settings, settings
        set_language(settings.language)
        self._alarm.sensitivity, self._alarm.threshold = settings.sensitivity, settings.alarm_threshold
        self._policy.configure(settings.realert_min * 60, settings.ignore_min * 60)
        self._outbox.snapshot_ttl_s = self._snapshot_every
        if settings.snapshot_interval_min != before.snapshot_interval_min:
            self._next_snapshot = self._clock() + self._snapshot_every

    def ignore(self, job_id: str) -> bool:
        if not self.tracker.job or self.tracker.job.id != job_id:
            return False
        self._policy.ignore(job_id)
        return True

    def status(self) -> Notice:
        return status_notice(
            self._status, self._health.summary(), self._camera.latest, self._clock(), self._verified
        )

    def snapshot(self) -> Notice:
        return snapshot_notice(self._camera.latest, self._clock())

    def close(self) -> None:
        self.save()
        if self._awake:
            self._keep_awake(False)


def _load_detector(cfg: Config) -> Detector | None:
    path = model_path(cfg.data_dir)
    if not path.exists():
        return None
    try:
        return Detector(path)
    except Exception:  # onnxruntime 的錯誤型別沒有共同的公開基底
        log.exception("無法載入炒麵偵測模型")
        return None


async def _every(seconds: float, action: Callable[[], Awaitable[None] | None]) -> None:
    while True:
        started = time.monotonic()
        try:
            result = action()
            if result is not None:
                await result
        except Exception:  # 單次失敗不可讓監控停止
            log.exception("排程工作失敗")
        await asyncio.sleep(max(0.1, seconds - (time.monotonic() - started)))


async def run(cfg: Config) -> None:
    loop = asyncio.get_running_loop()
    context = make_context(cfg.secrets.printer_serial)
    bot: MonitorBot | None = None

    async def deliver(notice: Notice) -> None:
        if bot is None:
            raise ConnectionError("Discord 尚未連線")
        async with asyncio.timeout(DELIVER_TIMEOUT_S):
            await bot.deliver(notice)

    async def start_bot() -> None:
        nonlocal bot
        async with MonitorBot(cfg.secrets, monitor) as bot:
            await bot.start(cfg.secrets.discord_token)

    printer = PrinterClient(
        cfg.secrets,
        context,
        lambda status: loop.call_soon_threadsafe(monitor.handle_status, status),
        lambda link: loop.call_soon_threadsafe(monitor.handle_link, link),
    )
    camera = CameraClient(cfg.secrets.printer_ip, cfg.secrets.access_code, context)
    outbox = Outbox(deliver, time.time, cfg.settings.snapshot_interval_min * 60)
    detector = await asyncio.to_thread(_load_detector, cfg)
    monitor = Monitor(cfg, printer, camera, detector, Store(cfg.data_dir), outbox, time.time)
    printer.start()
    camera.start()
    tasks = [
        asyncio.create_task(outbox.run()),
        asyncio.create_task(_every(1, monitor.tick)),
        asyncio.create_task(_every(ANALYZE_EVERY_S, monitor.analyze_once)),
    ]
    network_errors = (
        OSError,
        aiohttp.ClientError,
        discord.HTTPException,
        discord.GatewayNotFound,
        discord.ConnectionClosed,
    )
    log.info("監控已啟動")
    try:
        await retry_forever(start_bot, network_errors)
    finally:
        for task in tasks:
            task.cancel()
        monitor.close()
        await asyncio.to_thread(printer.stop)
        await asyncio.to_thread(camera.stop)
