"""將狀態與事件轉成 Discord 通知內容。"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from discord.utils import escape_markdown, escape_mentions

from .camera import Frame
from .config import LIMITS, Settings
from .events import ACTIVE, Event, EventKind
from .health import HealthChange
from .state import PrinterStatus

STALE_FRAME_S = 30
MAX_TEXT = 1900
MAX_NAME = 100

_STATES = {
    "IDLE": "閒置",
    "PREPARE": "準備中",
    "SLICING": "切片中",
    "RUNNING": "列印中",
    "PAUSE": "已暫停",
    "FINISH": "已完成",
    "FAILED": "失敗或已取消",
}
_EVENTS = {
    EventKind.STARTED: ("🟢 **開始列印**", False),
    EventKind.ADOPTED: ("👀 **已接手監控進行中的列印**", False),
    EventKind.PAUSED: ("⏸️ **列印已暫停**", True),
    EventKind.RESUMED: ("▶️ **列印已繼續**", False),
    EventKind.FINISHED: ("✅ **列印完成**", True),
    EventKind.FAILED: ("❌ **列印失敗或已取消**", True),
    EventKind.LOST: ("❔ **列印已結束，結果不明**", True),
}


@dataclass(frozen=True)
class Notice:
    text: str
    mention: bool
    important: bool
    created_at: float
    jpeg: bytes | None = field(default=None, repr=False)
    alert_job_id: str | None = None


def _name(raw: str) -> str:
    name = " ".join(raw.split())
    if not name:
        return "未命名"
    if len(name) > MAX_NAME:
        name = name[: MAX_NAME - 1] + "…"
    return escape_mentions(escape_markdown(name))


def _duration(minutes: float) -> str:
    hours, rest = divmod(max(0, int(minutes)), 60)
    return f"{hours} 小時 {rest} 分" if hours else f"{rest} 分"


def _progress(status: PrinterStatus) -> str:
    return f"{status.percent}% ・ 第 {status.layer}/{status.total_layers} 層"


def _temperatures(status: PrinterStatus) -> str:
    return (
        f"噴嘴 {status.nozzle:.0f}/{status.nozzle_target:.0f}°C ・ "
        f"熱床 {status.bed:.0f}/{status.bed_target:.0f}°C"
    )


def _frame_lines(frame: Frame | None, now: float) -> list[str]:
    if frame is None:
        return ["目前無法取得畫面"]
    if now - frame.taken_at > STALE_FRAME_S:
        return ["⚠️ 非即時畫面，拍攝於 " + time.strftime("%H:%M:%S", time.localtime(frame.taken_at))]
    return []


def _notice(lines: list[str], now: float, frame: Frame | None, mention: bool, important: bool) -> Notice:
    text = "\n".join(lines + _frame_lines(frame, now))[:MAX_TEXT]
    return Notice(text, mention, important, now, frame.jpeg if frame else None)


def event_notice(event: Event, frame: Frame | None, now: float) -> Notice:
    title, mention = _EVENTS[event.kind]
    status, job = event.status, event.job
    if event.kind is EventKind.ADOPTED and status.gcode_state == "PAUSE":
        title, mention = "👀 **已接手監控，列印目前已暫停**", True
    lines = [title, _name(job.name or status.job_name)]
    if event.kind in (EventKind.STARTED, EventKind.ADOPTED):
        lines.append(f"預估剩餘 {_duration(status.remaining_min)}")
    elif event.kind is EventKind.FINISHED:
        label = "監控時間" if job.adopted else "總耗時"
        lines.append(f"{label} {_duration((now - job.began_at) / 60)}")
    elif event.kind is not EventKind.LOST:  # 結果不明時，目前狀態已不屬於那次列印
        lines += [_progress(status), _temperatures(status)]
    if status.print_error and event.kind is not EventKind.LOST:
        lines.append(f"錯誤碼 {status.print_error & 0xFFFFFFFF:08X}")
    return _notice(lines, now, frame, mention, True)


def periodic_notice(status: PrinterStatus, frame: Frame | None, now: float) -> Notice:
    lines = [
        "🖨️ " + _name(status.job_name),
        f"{_progress(status)} ・ 剩餘 {_duration(status.remaining_min)}",
        _temperatures(status),
    ]
    return _notice(lines, now, frame, False, False)


def alert_notice(
    job_id: str, status: PrinterStatus, jpeg: bytes, now: float, score: float, threshold: float
) -> Notice:
    lines = [
        "⚠️ **疑似炒麵**",
        f"{_name(status.job_name)} ・ {_progress(status)}",
        _temperatures(status),
        f"分數 {score:.2f}（門檻 {threshold:g}）",
    ]
    return Notice("\n".join(lines), True, True, now, jpeg, job_id)


def snapshot_notice(frame: Frame | None, now: float) -> Notice:
    return _notice(["📷 目前畫面"], now, frame, False, False)


def status_text(
    status: PrinterStatus | None, health: dict[str, str], now: float, verified: bool = True
) -> str:
    if status is None:
        lines = ["尚未收到印表機狀態"]
    else:
        lines = [f"**{_STATES.get(status.gcode_state, status.gcode_state)}**"]
        if status.gcode_state in ACTIVE:
            lines += [
                _name(status.job_name),
                f"{_progress(status)} ・ 剩餘 {_duration(status.remaining_min)}",
            ]
        lines.append(_temperatures(status))
        if not verified:
            lines.append("⚠️ 以上是最後收到的狀態，可能已過時")
        if status.print_error:
            lines.append(f"錯誤碼 {status.print_error & 0xFFFFFFFF:08X}")
    lines += [f"{name}：{state}" for name, state in health.items()]
    return "\n".join(lines)[:MAX_TEXT]


def health_notice(change: HealthChange, now: float) -> Notice:
    if change.ok:
        return Notice(f"✅ **監控已恢復**：{change.component}", False, True, now)
    return Notice(f"🚨 **監控異常**：{change.component}\n{change.detail}", True, True, now)


def status_notice(
    status: PrinterStatus | None, health: dict[str, str], frame: Frame | None, now: float, verified: bool
) -> Notice:
    return _notice([status_text(status, health, now, verified)], now, frame, False, False)


def setting_value(key: str, value: float) -> str:
    return f"{value:g} {LIMITS[key].unit}".rstrip()


def settings_text(settings: Settings) -> str:
    lines = ["⚙️ **目前設定**"]
    for key, limit in LIMITS.items():
        value = setting_value(key, getattr(settings, key))
        lines.append(f"{limit.label}：**{value}**（{limit.low:g}～{limit.high:g}）")
    return "\n".join(lines + ["用 `/set` 修改，立即生效。"])
