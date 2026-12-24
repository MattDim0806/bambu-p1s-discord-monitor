import ast
import re
import string
from pathlib import Path

import pytest
from helpers import status

from p1s_monitor import app, health, messages
from p1s_monitor.camera import Frame
from p1s_monitor.config import LIMITS, Settings
from p1s_monitor.control import PAUSE_TEXT, RESUME_TEXT
from p1s_monitor.events import Event, EventKind, Job
from p1s_monitor.health import HealthChange
from p1s_monitor.i18n import ENGLISH, LANGUAGES, set_language, tr

CJK = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")
NOW = 1_000_000.0


def literals():
    """程式中所有交給 tr() 翻譯，或存成監控異常說明的文字。"""
    for path in Path(app.__file__).parent.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            called = ast.unparse(node.func)
            if called == "tr" or called.endswith("_health.set"):
                for part in ast.walk(node):
                    if isinstance(part, ast.Constant) and isinstance(part.value, str) and CJK.search(part.value):
                        yield part.value


def tables():
    yield from messages._STATES.values()
    yield from (title for title, _ in messages._EVENTS.values())
    yield from [*PAUSE_TEXT.values(), *RESUME_TEXT.values()]
    yield from [text for limit in LIMITS.values() for text in (limit.label, limit.unit) if text]
    yield from [health.PRINTER, health.CAMERA, health.DETECTOR, health.BRIGHTNESS]


def names(template):
    return sorted(name for _, name, _, _ in string.Formatter().parse(template) if name)


def test_everything_is_translated():
    used = {*literals(), *tables()}
    assert len(used) > 60
    assert used - ENGLISH.keys() == set()


def test_no_leftover_translations():
    assert ENGLISH.keys() - {*literals(), *tables()} == set()


def test_translations_keep_values_and_have_no_chinese():
    for source, english in ENGLISH.items():
        assert names(source) == names(english), source
        assert not CJK.search(english), english


def test_switching():
    assert tr("分數 {score:.2f}（門檻 {threshold:g}）", score=0.42, threshold=0.38) == "分數 0.42（門檻 0.38）"
    set_language("en")
    assert tr("分數 {score:.2f}（門檻 {threshold:g}）", score=0.42, threshold=0.38) == "Score 0.42 (threshold 0.38)"
    assert tr("沒有翻譯的文字") == "沒有翻譯的文字"
    with pytest.raises(ValueError):
        set_language("fr")
    assert set(LANGUAGES) == {"zh-TW", "en"}


def every_message():
    job = Job("job1", "benchy", "", NOW - 4000, "RUNNING")
    frames = [None, Frame(b"x", NOW), Frame(b"x", NOW - 999)]
    for kind in EventKind:
        for state in ("RUNNING", "PAUSE"):
            for frame in frames:
                event = Event(kind, job, status(state, "benchy", print_error=5))
                yield messages.event_notice(event, frame, NOW).text
    for state in [*messages._STATES, "UNKNOWN"]:
        summary = {health.PRINTER: "連線中斷", health.CAMERA: "正常"}
        yield messages.status_text(status(state, ""), summary, NOW, False)
    yield messages.status_text(None, {}, NOW)
    yield messages.periodic_notice(status(name="benchy"), None, NOW).text
    yield messages.snapshot_notice(None, NOW).text
    yield messages.alert_notice("job1", status(name="benchy"), b"x", NOW, 0.42, 0.38).text
    yield messages.health_notice(HealthChange(health.DETECTOR, True, ""), NOW).text
    yield messages.health_notice(HealthChange(health.CAMERA, False, "沒有收到畫面"), NOW).text


def test_english_messages_contain_no_chinese():
    set_language("en")
    texts = list(every_message())
    assert [text for text in texts if CJK.search(text)] == []
    assert any("Print finished" in text for text in texts)
    listing = messages.settings_text(Settings(language="en"))
    assert not CJK.search(listing)
    assert "Snapshot interval: **15 min** (1–240)" in listing and "English" in listing
