import asyncio
import logging
from pathlib import Path

import cv2
import numpy as np
import pytest
from helpers import Clock, status

from p1s_monitor import app
from p1s_monitor.app import AlreadyRunning, InstanceLock, Monitor, retry_forever, setup_logging
from p1s_monitor.camera import Frame
from p1s_monitor.config import Config, ConfigError, Secrets, Settings
from p1s_monitor.control import PauseResult, ResumeResult
from p1s_monitor.detector import Detection
from p1s_monitor.printer import Link
from p1s_monitor.store import Store

SECRETS = Secrets("192.0.2.10", "SERIAL1", "code-secret", "token-secret", 99, (1,))


def image(value=128):
    return cv2.imencode(".jpg", np.full((72, 128, 3), value, np.uint8))[1].tobytes()


BRIGHT, DARK = image(), image(0)


class Printer:
    pauses = refreshes = resumes = 0

    def refresh(self):
        self.refreshes += 1

    def send_pause(self):
        self.pauses += 1
        return True

    def send_resume(self):
        self.resumes += 1
        return True


class Camera:
    latest = None


class FakeDetector:
    def __init__(self):
        self.calls, self.result, self.error = 0, [], None

    def detect(self, jpeg):
        self.calls += 1
        if self.error:
            raise self.error
        return self.result


class Box:
    def __init__(self):
        self.notices = []

    def put(self, notice):
        self.notices.append(notice)

    def titles(self):
        return [n.text.splitlines()[0] for n in self.notices]


class World:
    def __init__(self, root, detector="fake"):
        self.clock, self.box, self.awake = Clock(1_000_000.0), Box(), []
        self.printer, self.camera = Printer(), Camera()
        self.detector = FakeDetector() if detector == "fake" else detector
        self.store = Store(root / "data")
        self.config = Config(SECRETS, Settings(), root / "data")
        self.start()

    def start(self):
        self.monitor = Monitor(
            self.config, self.printer, self.camera, self.detector, self.store, self.box, self.clock,
            keep_awake=self.awake.append,
        )
        self.last = None
        self.monitor.handle_link(Link.CONNECTED)
        self.frame()

    def frame(self, jpeg=BRIGHT):
        self.camera.latest = Frame(jpeg, self.clock.now)

    def say(self, state, name="benchy", **changes):
        self.last = status(state, name, **changes)
        self.monitor.handle_status(self.last)

    def advance(self, seconds, step=1, reporting=True):
        for _ in range(int(seconds / step)):
            self.clock.now += step
            self.frame()
            if reporting and self.last:
                self.monitor.handle_status(self.last)  # 印表機列印中會持續回報
            self.monitor.tick()

    async def analyze(self, count, jpeg=BRIGHT):
        for _ in range(count):
            self.clock.now += 10
            self.frame(jpeg)
            await self.monitor.analyze_once()


@pytest.fixture
async def world(tmp_path):
    return World(tmp_path)


async def test_full_print_sequence(world):
    world.say("IDLE", "")
    world.say("RUNNING")
    world.advance(31 * 60)
    world.say("FINISH")
    world.say("FINISH")
    world.advance(31 * 60)
    assert world.box.titles() == ["🟢 **開始列印**", "🖨️ benchy", "🖨️ benchy", "✅ **列印完成**"]
    assert world.awake == [True, False]


async def test_no_snapshot_when_paused(world):
    world.say("IDLE", "")
    world.say("RUNNING")
    world.say("PAUSE")
    world.advance(40 * 60)
    assert world.box.titles() == ["🟢 **開始列印**", "⏸️ **列印已暫停**"]


async def test_clock_jump_sends_one_snapshot(world):
    world.say("RUNNING")
    world.advance(7200, step=7200)
    world.advance(5)
    assert world.box.titles().count("🖨️ benchy") == 1


async def test_no_stale_snapshot_while_disconnected(world):
    world.say("RUNNING")
    world.monitor.handle_link(Link.DISCONNECTED)
    world.advance(16 * 60, reporting=False)
    assert world.box.titles()[1:] == ["🚨 **監控異常**：印表機連線"]
    world.monitor.handle_link(Link.CONNECTED)
    world.advance(100, reporting=False)  # 已連線，但還沒拿到完整狀態
    assert len(world.box.notices) == 2
    assert "可能已過時" in world.monitor.status().text
    world.advance(1)
    assert world.box.titles()[2:] == ["🖨️ benchy", "✅ **監控已恢復**：印表機連線"]


async def test_camera_outage_is_reported(world):
    world.say("RUNNING")
    for _ in range(200):
        world.clock.now += 1
        world.say("RUNNING")
        world.monitor.tick()
    assert world.box.titles()[1:] == ["🚨 **監控異常**：鏡頭"]


async def test_bad_access_code_is_reported_while_idle(world):
    world.monitor.handle_link(Link.AUTH_FAILED)
    world.monitor.tick()
    assert "存取碼" in world.box.notices[0].text


async def test_no_analysis_outside_printing(world):
    for state, layer in (("IDLE", 0), ("PREPARE", 0), ("RUNNING", 0), ("PAUSE", 5)):
        world.say(state, layer=layer)
        await world.analyze(1)
    assert world.detector.calls == 0
    world.say("RUNNING", layer=5)
    await world.analyze(1)
    assert world.detector.calls == 1


async def test_stale_or_repeated_frame_not_analyzed(world):
    world.say("RUNNING")
    await world.analyze(1)
    await world.monitor.analyze_once()
    world.frame()
    world.clock.now += 31
    await world.monitor.analyze_once()
    world.camera.latest = None
    await world.monitor.analyze_once()
    assert world.detector.calls == 1


async def test_alert_flow(world, tmp_path):
    world.say("RUNNING")
    world.detector.result = [Detection(0.9, 10, 10, 60, 60), Detection(0.9, 70, 10, 120, 60)]
    await world.analyze(29)
    assert len(world.box.notices) == 1
    await world.analyze(1)
    alert = world.box.notices[1]
    assert "門檻 0.38" in alert.text
    assert "疑似炒麵" in alert.text and alert.jpeg != BRIGHT
    assert alert.alert_job_id == world.monitor.tracker.job.id
    assert [p.read_bytes() for p in (tmp_path / "data" / "alerts").iterdir()] == [BRIGHT]
    await world.analyze(59)
    assert len(world.box.notices) == 2
    await world.analyze(1)
    assert len(world.box.notices) == 3
    assert world.monitor.ignore(alert.alert_job_id)
    await world.analyze(179)
    assert len(world.box.notices) == 3
    await world.analyze(1)
    assert len(world.box.notices) == 4


async def test_alert_sent_even_if_image_cannot_be_saved(world, monkeypatch):
    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr(world.store, "save_alert", fail)
    world.say("RUNNING")
    world.detector.result = [Detection(0.9, 0, 0, 9, 9)] * 2
    await world.analyze(30)
    assert "疑似炒麵" in world.box.notices[-1].text


async def test_result_after_job_ended_is_dropped(world, monkeypatch):
    world.say("RUNNING")
    world.detector.result = [Detection(0.9, 0, 0, 9, 9)] * 2
    await world.analyze(29)
    original = world.detector.detect
    loop = asyncio.get_running_loop()

    def finish_during_detection(jpeg):
        asyncio.run_coroutine_threadsafe(async_say(world, "FINISH"), loop).result(5)
        return original(jpeg)

    monkeypatch.setattr(world.detector, "detect", finish_during_detection)
    await world.analyze(1)
    assert world.box.titles()[-1] == "✅ **列印完成**"


async def async_say(world, state):
    world.say(state)


async def test_ignore_old_job(world):
    world.say("RUNNING")
    assert world.monitor.ignore("old") is False


async def test_dark_frames_pause_detection(world):
    world.say("RUNNING")
    await world.analyze(3, DARK)
    world.monitor.tick()
    world.monitor.tick()
    assert world.detector.calls == 0
    assert world.box.titles()[1:] == ["🚨 **監控異常**：畫面亮度"]
    assert "偵測暫停" in world.monitor.status().text
    await world.analyze(1, image(28))  # 剛過門檻，仍視為過暗
    assert world.detector.calls == 0
    await world.analyze(1)
    world.monitor.tick()
    assert world.detector.calls == 1
    assert world.box.titles()[-1] == "✅ **監控已恢復**：畫面亮度"


async def test_detector_failure_keeps_monitoring(world):
    world.say("RUNNING")
    world.detector.error = RuntimeError("boom")
    await world.analyze(3)
    world.monitor.tick()
    world.say("FINISH")
    assert "炒麵偵測已停止" in world.box.notices[1].text
    assert world.box.titles()[2:] == ["✅ **列印完成**"]


async def test_one_broken_frame_is_not_an_outage(world):
    world.say("RUNNING")
    await world.analyze(1, b"\xff\xd8broken\xff\xd9")
    world.monitor.tick()
    assert len(world.box.notices) == 1


async def test_missing_model_is_reported(tmp_path):
    world = World(tmp_path, detector=None)
    world.say("RUNNING")
    await world.analyze(1)
    world.monitor.tick()
    assert "炒麵偵測" in world.box.titles()[1] and "install-model" in world.box.notices[1].text


async def test_restart_keeps_job_id(world):
    world.say("RUNNING")
    job_id = world.monitor.tracker.job.id
    world.start()
    world.say("RUNNING")
    assert world.monitor.tracker.job.id == job_id
    assert world.box.titles()[-1] == "👀 **已接手監控進行中的列印**"
    world.say("PAUSE")
    assert await world.monitor.pause(job_id) is PauseResult.ALREADY_PAUSED


async def test_silent_printer_is_reported(world):
    world.say("RUNNING")
    world.advance(3 * 3600, reporting=False)
    assert world.box.titles()[1:] == ["🚨 **監控異常**：印表機連線"]
    assert "沒有收到狀態" in world.box.notices[1].text
    assert world.printer.refreshes > 0
    world.advance(1)
    assert "✅ **監控已恢復**：印表機連線" in world.box.titles()


async def test_every_print_warns_when_detection_is_off(tmp_path):
    world = World(tmp_path, detector=None)
    for _ in range(2):
        world.say("IDLE", "")
        world.say("RUNNING")
        world.advance(5)
        world.say("FINISH")
    assert world.box.titles().count("🚨 **監控異常**：炒麵偵測") == 2


async def test_every_dark_print_warns(world):
    for _ in range(2):
        world.say("IDLE", "")
        world.say("RUNNING")
        world.advance(5)
        assert world.box.titles()[-1] == "🟢 **開始列印**"  # 先分析才知道這次是否過暗
        await world.analyze(2, DARK)
        world.monitor.tick()
        assert world.box.titles()[-1] == "🚨 **監控異常**：畫面亮度"
        world.say("FINISH")


async def test_pause_after_link_loss_does_not_use_old_state(world):
    world.say("RUNNING")
    world.say("PAUSE")
    world.monitor.handle_link(Link.DISCONNECTED)
    world.monitor.handle_link(Link.CONNECTED)
    assert await world.monitor.pause(world.monitor.tracker.job.id) is PauseResult.OFFLINE


async def test_unwritable_state_does_not_stop_notices(world, monkeypatch):
    def fail(saved):
        raise PermissionError("locked")

    monkeypatch.setattr(world.store, "save", fail)
    world.say("RUNNING")
    world.say("FINISH")
    assert len(world.box.notices) == 2


async def test_baseline_saved_periodically(world):
    world.say("RUNNING")
    await world.analyze(5)
    world.advance(301)
    assert world.store.load().baseline.frames == 7205


async def test_status_and_snapshot(world):
    world.say("RUNNING")
    notice = world.monitor.status()
    assert "列印中" in notice.text and "印表機連線：正常" in notice.text and notice.jpeg == BRIGHT
    assert world.monitor.snapshot().jpeg == BRIGHT


def test_second_instance_refused(tmp_path):
    with InstanceLock(tmp_path / "data" / "lock"):
        with pytest.raises(AlreadyRunning):
            with InstanceLock(tmp_path / "data" / "lock"):
                pass
    with InstanceLock(tmp_path / "data" / "lock"):
        pass


async def test_start_retries_when_offline():
    outcomes, delays = [OSError(), TimeoutError(), None], []

    async def start():
        if error := outcomes.pop(0):
            raise error

    async def sleep(seconds):
        delays.append(seconds)

    await retry_forever(start, (OSError,), sleep)
    assert outcomes == [] and delays == [2, 4]


async def test_bad_token_does_not_retry():
    calls = []

    async def start():
        calls.append(1)
        raise ValueError("bad token")

    with pytest.raises(ValueError):
        await retry_forever(start, (OSError,))
    assert calls == [1]


def test_logs_redact_secrets(tmp_path):
    root = logging.getLogger()
    before = root.handlers[:], root.level
    try:
        setup_logging(tmp_path).hide(SECRETS)
        try:
            raise RuntimeError("token-secret in traceback")
        except RuntimeError:
            logging.getLogger("x").exception("login %s", "code-secret")
        for handler in root.handlers:
            handler.flush()
        text = (tmp_path / "logs" / "monitor.log").read_text(encoding="utf-8")
    finally:
        for handler in set(root.handlers) - set(before[0]):
            root.removeHandler(handler)
            handler.close()
        root.setLevel(before[1])
    assert "RuntimeError" in text
    assert "token-secret" not in text and "code-secret" not in text


def test_only_pause_and_resume_commands_exist():
    source = "".join(p.read_text(encoding="utf-8") for p in Path(app.__file__).parent.glob("*.py"))
    for command in ("stop", "gcode_line", "project_file", "ledctrl"):
        assert f'"command": "{command}"' not in source


async def test_new_interval_applies_at_once_and_is_saved(world, tmp_path):
    world.say("RUNNING")
    world.advance(10 * 60)
    world.monitor.change_setting("snapshot_interval_min", 5)
    world.advance(5 * 60 - 1)
    assert world.box.titles().count("🖨️ benchy") == 0
    world.advance(1)
    assert world.box.titles().count("🖨️ benchy") == 1
    world.advance(5 * 60)
    assert world.box.titles().count("🖨️ benchy") == 2
    assert world.box.snapshot_ttl_s == 300
    assert world.monitor.settings().snapshot_interval_min == 5
    assert "snapshot_interval_min = 5" in (tmp_path / "config.toml").read_text(encoding="utf-8")


async def test_other_settings_do_not_delay_the_next_snapshot(world):
    world.say("RUNNING")
    world.advance(14 * 60)
    world.monitor.change_setting("sensitivity", 0.8)
    world.advance(60)
    assert world.box.titles().count("🖨️ benchy") == 1


async def test_changed_threshold_applies_to_running_print(world):
    world.say("RUNNING")
    await world.analyze(100)
    world.detector.result = [Detection(0.5, 10, 10, 60, 60)]
    world.monitor.change_setting("alarm_threshold", 0.6)
    await world.analyze(15)
    assert len(world.box.notices) == 1
    world.monitor.change_setting("alarm_threshold", 0.38)
    world.monitor.change_setting("realert_min", 1)
    await world.analyze(1)
    assert len(world.box.notices) == 2
    await world.analyze(6)
    assert len(world.box.notices) == 3


async def test_threshold_from_file_is_used_from_the_start(tmp_path):
    world = World(tmp_path)
    world.config = Config(SECRETS, Settings(alarm_threshold=0.7), tmp_path / "data")
    world.start()
    world.say("RUNNING")
    await world.analyze(100)
    world.detector.result = [Detection(0.5, 10, 10, 60, 60)]
    await world.analyze(15)
    assert len(world.box.notices) == 1


async def test_rejected_setting_changes_nothing(world, tmp_path):
    with pytest.raises(ConfigError):
        world.monitor.change_setting("alarm_threshold", 5)
    assert world.monitor.settings() == Settings()
    assert not (tmp_path / "config.toml").exists()


async def test_resume(world):
    world.say("RUNNING")
    assert await world.monitor.resume() is ResumeResult.NOT_PAUSED
    world.say("PAUSE")
    task = asyncio.create_task(world.monitor.resume())
    await asyncio.sleep(0.01)
    world.say("RUNNING")
    assert await task is ResumeResult.RESUMED
    assert world.printer.resumes == 1


async def test_resume_refused_when_printer_is_silent(world):
    world.say("RUNNING")
    world.say("PAUSE")
    world.advance(61, reporting=False)
    assert await world.monitor.resume() is ResumeResult.OFFLINE
    assert world.printer.resumes == 0


async def test_language_changes_at_once_and_survives_restart(world, tmp_path):
    world.say("RUNNING")
    world.monitor.change_language("en")
    world.say("PAUSE")
    assert world.box.titles()[-1] == "⏸️ **Print paused**"
    assert 'language = "en"' in (tmp_path / "config.toml").read_text(encoding="utf-8")
    world.monitor.change_language("zh-TW")
    world.say("RUNNING")
    assert world.box.titles()[-1] == "▶️ **列印已繼續**"
    world.config = Config(SECRETS, Settings(language="en"), tmp_path / "data")
    world.start()
    world.say("FINISH")
    assert world.box.titles()[-1] == "✅ **Print finished**"


async def test_changing_other_settings_applies_language_edited_in_file(world, tmp_path):
    (tmp_path / "config.toml").write_text('language = "en"\n', encoding="utf-8")
    world.monitor.change_setting("realert_min", 5)
    world.say("RUNNING")
    assert "Print" in world.box.titles()[-1] or "print" in world.box.titles()[-1]


async def test_startup_notice_waits_for_first_frame(world):
    """印表機狀態通常比鏡頭的第一張畫面先到，通知要等到有畫面才送出。"""
    world.camera.latest = None
    world.say("RUNNING")
    world.clock.now += 1
    world.monitor.tick()
    assert world.box.notices == []
    world.clock.now += 3
    world.frame()
    world.monitor.tick()
    [notice] = world.box.notices
    assert "已接手監控" in notice.text and "無法取得畫面" not in notice.text
    assert notice.jpeg == BRIGHT


async def test_startup_notice_is_sent_without_frame_after_waiting(world):
    world.camera.latest = None
    world.say("RUNNING")
    world.clock.now += 14
    world.monitor.tick()
    assert world.box.notices == []
    world.clock.now += 1
    world.monitor.tick()
    [notice] = world.box.notices
    assert "目前無法取得畫面" in notice.text and notice.jpeg is None


async def test_events_waiting_for_first_frame_keep_their_order(world):
    world.camera.latest = None
    world.say("RUNNING")
    world.clock.now += 1
    world.say("PAUSE")
    assert world.box.notices == []
    world.frame()
    world.say("RUNNING")
    assert [title.split("**")[1] for title in world.box.titles()] == [
        "已接手監控進行中的列印", "列印已暫停", "列印已繼續",
    ]
    assert all(notice.jpeg == BRIGHT for notice in world.box.notices)
