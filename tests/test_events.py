import itertools

import pytest
from helpers import Clock, status

from p1s_monitor.events import Job, JobTracker, is_printing, should_analyze

SAVED = Job("saved", "A", "", 500.0, "RUNNING")


def tracker(saved=None):
    ids = itertools.count(1)
    return JobTracker(saved, Clock(), lambda: f"job{next(ids)}")


def run(saved, *steps):
    track = tracker(saved)
    events = []
    for step in steps:
        state, name = step if isinstance(step, tuple) else (step, "A")
        events += track.update(status(state, name))
    return track, events


@pytest.mark.parametrize(
    "saved,steps,kinds,ids",
    [
        (None, ["IDLE", "PREPARE", "RUNNING", "RUNNING", "FINISH", "FINISH"], "STARTED FINISHED", "job1 job1"),
        (None, ["IDLE", "RUNNING", "PAUSE", "PAUSE", "RUNNING"], "STARTED PAUSED RESUMED", "job1 job1 job1"),
        (None, ["IDLE", "RUNNING", "PAUSE", "FAILED"], "STARTED PAUSED FAILED", "job1 job1 job1"),
        (None, ["IDLE", "PREPARE", "FAILED", "FAILED"], "FAILED", "job1"),
        (None, ["RUNNING"], "ADOPTED", "job1"),
        (None, ["PAUSE", "RUNNING"], "ADOPTED RESUMED", "job1 job1"),
        (SAVED, ["RUNNING"], "ADOPTED", "saved"),
        (SAVED, ["FINISH"], "FINISHED", "saved"),
        (SAVED, ["FAILED"], "FAILED", "saved"),
        (SAVED, ["IDLE"], "LOST", "saved"),
        (SAVED, [("FINISH", "B")], "LOST", "saved"),
        (SAVED, [("RUNNING", "B")], "LOST ADOPTED", "saved job1"),
        (SAVED, [("RUNNING", "")], "LOST ADOPTED", "saved job1"),
        (None, ["IDLE", "RUNNING", ("RUNNING", "B")], "STARTED LOST STARTED", "job1 job1 job2"),
        (None, ["IDLE", "RUNNING", "IDLE"], "STARTED LOST", "job1 job1"),
        (None, ["IDLE", "RUNNING", "PREPARE", "RUNNING"], "STARTED LOST STARTED", "job1 job1 job2"),
        (None, ["IDLE", "RUNNING", "FINISH", "RUNNING"], "STARTED FINISHED STARTED", "job1 job1 job2"),
        (None, ["FINISH", "FINISH"], "", ""),
        (None, ["FAILED"], "", ""),
        (None, ["IDLE", "RUNNING", "SOMETHING_NEW", "RUNNING"], "STARTED", "job1"),
    ],
)
def test_event_sequences(saved, steps, kinds, ids):
    _, events = run(saved, *steps)
    assert " ".join(e.kind.name for e in events) == kinds
    assert " ".join(e.job.id for e in events) == ids


def test_start_time_distinguishes_same_name():
    track = tracker(Job("saved", "A", "111", 500.0, "RUNNING"))
    events = track.update(status("RUNNING", "A", "222"))
    assert [e.kind.name for e in events] == ["LOST", "ADOPTED"]


def test_late_name_fills_in():
    track = tracker()
    track.update(status("IDLE", ""))
    track.update(status("RUNNING", ""))
    assert track.update(status("RUNNING", "A", "111")) == []
    assert (track.job.id, track.job.name, track.job.start_time) == ("job1", "A", "111")


def test_job_tracking():
    track, _ = run(SAVED, "RUNNING", "PAUSE")
    assert (track.job.last_state, track.job.began_at, track.job.adopted) == ("PAUSE", 500.0, False)
    track, _ = run(None, "RUNNING")
    assert track.job.adopted and track.job.began_at == 1000.0
    track, _ = run(None, "RUNNING", "FINISH")
    assert track.job is None


def test_activity_helpers():
    assert is_printing(status("RUNNING")) and not is_printing(status("PAUSE"))
    assert should_analyze(status("RUNNING", layer=1))
    assert not should_analyze(status("RUNNING", layer=0))
    assert not should_analyze(status("PAUSE"))
