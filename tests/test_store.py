import os

import pytest

from p1s_monitor.alarm import Baseline
from p1s_monitor.events import Job
from p1s_monitor.store import Saved, Store

DAY = 86400


def test_store_round_trip(tmp_path):
    saved = Saved(Job("id", "檔名", "1", 5.0, "PAUSE", True), Baseline(0.1, 8000))
    Store(tmp_path / "data").save(saved)
    assert Store(tmp_path / "data").load() == saved
    Store(tmp_path / "data").save(Saved())
    assert Store(tmp_path / "data").load() == Saved()


def test_first_run(tmp_path):
    assert Store(tmp_path / "data").load() == Saved()


@pytest.mark.parametrize(
    "text",
    ['{"job": {"id"', "[]", "null", '{"job": {"id": "x"}}', '{"baseline": {"long_mean": "x", "frames": 1}}',
     '{"job": null, "baseline": {"long_mean": NaN, "frames": 1}}', "\x00\x00\x00"],
)
def test_corrupt_state_recovers(tmp_path, text):
    (tmp_path / "state.json").write_text(text, encoding="utf-8")
    store = Store(tmp_path)
    assert store.load() == Saved()
    assert (tmp_path / "state.corrupt.json").read_text(encoding="utf-8") == text
    store.save(Saved())


def test_save_and_purge_alerts(tmp_path):
    store = Store(tmp_path)
    now = 1_800_000_000
    old = store.save_alert("job", b"old", 0.5, now - 15 * DAY)
    new = store.save_alert("job", b"new", 0.812, now - 13 * DAY)
    os.utime(old, (now - 15 * DAY,) * 2)
    os.utime(new, (now - 13 * DAY,) * 2)
    other = tmp_path / "keep.jpg"
    other.write_bytes(b"x")
    os.utime(other, (0, 0))
    assert "0.81" in new.name
    assert store.purge_alerts(14, now) == 1
    assert new.read_bytes() == b"new" and not old.exists() and other.exists()


def test_purge_without_folder(tmp_path):
    assert Store(tmp_path / "none").purge_alerts(14, 0) == 0
