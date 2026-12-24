import time

import pytest
from helpers import status

from p1s_monitor.camera import Frame
from p1s_monitor.events import Event, EventKind, Job
from p1s_monitor.config import LIMITS, Settings
from p1s_monitor.messages import (
    alert_notice,
    event_notice,
    periodic_notice,
    settings_text,
    snapshot_notice,
    status_text,
)

NOW = 10_000.0
FRAME = Frame(b"jpeg", NOW - 5)


def event(kind, adopted=False, **changes):
    return Event(
        kind, Job("id", "benchy", "", NOW - 3900, "RUNNING", adopted), status(**({"name": "benchy"} | _state(changes)))
    )


def _state(changes):
    return {"state" if key == "gcode_state" else key: value for key, value in changes.items()}


@pytest.mark.parametrize(
    "kind,mention",
    [
        (EventKind.PAUSED, True), (EventKind.FINISHED, True), (EventKind.FAILED, True), (EventKind.LOST, True),
        (EventKind.STARTED, False), (EventKind.ADOPTED, False), (EventKind.RESUMED, False),
    ],
)
def test_event_mentions(kind, mention):
    notice = event_notice(event(kind), FRAME, NOW)
    assert (notice.mention, notice.important, notice.jpeg) == (mention, True, b"jpeg")
    assert "benchy" in notice.text


def test_event_contains_fields():
    assert "1 小時 3 分" in event_notice(event(EventKind.STARTED), FRAME, NOW).text
    assert "總耗時 1 小時 5 分" in event_notice(event(EventKind.FINISHED), FRAME, NOW).text
    adopted = event_notice(event(EventKind.FINISHED, adopted=True), FRAME, NOW).text
    assert "監控時間 1 小時 5 分" in adopted and "總耗時" not in adopted
    assert "結果不明" in event_notice(event(EventKind.LOST), FRAME, NOW).text


def test_periodic_contains_fields():
    notice = periodic_notice(status(name="benchy"), FRAME, NOW)
    for text in ("42%", "87/210", "噴嘴 220/220°C", "熱床 55/55°C", "1 小時 3 分"):
        assert text in notice.text
    assert "機箱" not in notice.text
    assert (notice.important, notice.mention) == (False, False)


def test_alert():
    notice = alert_notice("job1", status(name="benchy"), b"boxed", NOW, 0.4249, 0.385)
    assert "疑似炒麵" in notice.text and "87/210" in notice.text
    assert "分數 0.42（門檻 0.385）" in notice.text
    assert (notice.mention, notice.important) == (True, True)
    assert (notice.alert_job_id, notice.jpeg) == ("job1", b"boxed")


def test_error_code_shown():
    assert "0300800A" in event_notice(event(EventKind.PAUSED, print_error=0x0300800A), FRAME, NOW).text
    assert "錯誤碼" not in event_notice(event(EventKind.PAUSED), FRAME, NOW).text


def test_old_frame_is_labelled():
    taken = NOW - 31
    stamp = time.strftime("%H:%M:%S", time.localtime(taken))
    assert stamp in periodic_notice(status(), Frame(b"x", taken), NOW).text
    assert "拍攝於" not in periodic_notice(status(), FRAME, NOW).text
    missing = periodic_notice(status(), None, NOW)
    assert "目前無法取得畫面" in missing.text and missing.jpeg is None


def test_snapshot():
    notice = snapshot_notice(FRAME, NOW)
    assert notice.jpeg == b"jpeg" and not notice.mention


def test_hostile_names():
    assert "未命名" in periodic_notice(status(name="  "), FRAME, NOW).text
    assert len(periodic_notice(status(name="*" * 500), FRAME, NOW).text) <= 1900
    text = periodic_notice(status(name="**a**@everyone\n# title"), FRAME, NOW).text
    assert r"\*\*a\*\*" in text
    assert "@everyone" not in text
    assert "\n# title" not in text


def test_status_text():
    text = status_text(status(name="benchy"), {"鏡頭": "正常", "炒麵偵測": "模型未安裝"}, NOW)
    for part in ("列印中", "benchy", "42%", "鏡頭：正常", "炒麵偵測：模型未安裝"):
        assert part in text
    assert "尚未收到" in status_text(None, {}, NOW)
    idle = status_text(status("IDLE", ""), {}, NOW)
    assert "閒置" in idle and "噴嘴" in idle and "87/210" not in idle


def test_adopting_paused_print_says_so():
    paused = event_notice(event(EventKind.ADOPTED, gcode_state="PAUSE"), FRAME, NOW)
    assert paused.mention and "已暫停" in paused.text
    assert "已暫停" not in event_notice(event(EventKind.ADOPTED), FRAME, NOW).text


def test_unverified_status_is_labelled():
    assert "可能已過時" in status_text(status(), {}, NOW, verified=False)
    assert "可能已過時" not in status_text(status(), {}, NOW)


def test_settings_text_lists_everything():
    text = settings_text(Settings(snapshot_interval_min=5.0))
    assert "截圖間隔：**5 分鐘**（1～240）" in text
    assert "警報分數門檻：**0.38**（0.2～0.75）" in text
    assert all(limit.label in text for limit in LIMITS.values())
