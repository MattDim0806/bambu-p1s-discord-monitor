import pytest
from helpers import Clock

from p1s_monitor.health import HealthChange, HealthMonitor
from p1s_monitor.messages import health_notice


@pytest.fixture
def setup():
    clock = Clock()
    monitor = HealthMonitor(clock)
    monitor.set("鏡頭", True)
    return clock, monitor


def test_grace_period(setup):
    clock, monitor = setup
    monitor.set("鏡頭", False, "沒有畫面")
    clock.now += 119
    monitor.set("鏡頭", False, "沒有畫面")
    assert monitor.poll(True) == []
    clock.now += 1
    assert monitor.poll(True) == [HealthChange("鏡頭", False, "沒有畫面")]
    assert monitor.poll(True) == []
    monitor.set("鏡頭", True)
    assert [c.ok for c in monitor.poll(False)] == [True]
    assert monitor.poll(True) == []


def test_short_outage_is_silent(setup):
    clock, monitor = setup
    monitor.set("鏡頭", False, "沒有畫面")
    clock.now += 100
    monitor.set("鏡頭", True)
    clock.now += 100
    assert monitor.poll(True) == []


def test_idle_disconnect_is_silent(setup):
    clock, monitor = setup
    monitor.set("鏡頭", False, "沒有畫面")
    clock.now += 9999
    assert monitor.poll(False) == []
    assert len(monitor.poll(True)) == 1


def test_immediate_failures(setup):
    _, monitor = setup
    monitor.set("印表機連線", False, "存取碼錯誤", immediate=True)
    monitor.set("印表機連線", False, "連線中斷")
    assert monitor.poll(False) == [HealthChange("印表機連線", False, "存取碼錯誤")]
    assert monitor.poll(False) == []


def test_summary(setup):
    _, monitor = setup
    monitor.set("炒麵偵測", False, "模型未安裝")
    assert monitor.summary() == {"鏡頭": "正常", "炒麵偵測": "模型未安裝"}


def test_health_notice():
    bad = health_notice(HealthChange("鏡頭", False, "沒有畫面"), 1.0)
    good = health_notice(HealthChange("鏡頭", True, ""), 1.0)
    assert (bad.mention, bad.important, good.mention, good.important) == (True, True, False, True)
    assert "鏡頭" in bad.text and "沒有畫面" in bad.text and "鏡頭" in good.text


def test_rearm_repeats_ongoing_problems_only(setup):
    _, monitor = setup
    monitor.set("炒麵偵測", False, "模型未安裝", immediate=True)
    assert len(monitor.poll(True)) == 1
    monitor.rearm()
    assert [c.component for c in monitor.poll(True)] == ["炒麵偵測"]


def test_forget(setup):
    _, monitor = setup
    monitor.set("畫面亮度", False, "過暗", immediate=True)
    monitor.poll(True)
    monitor.forget("畫面亮度")
    assert monitor.poll(True) == [] and "畫面亮度" not in monitor.summary()
