from helpers import Clock

from p1s_monitor.alarm import AlarmEvaluator, AlertPolicy, Baseline


def feed(alarm, confidences, count):
    return [alarm.update(confidences)[1] for _ in range(count)]


def test_failure_from_first_frame_alarms():
    results = feed(AlarmEvaluator(1.0, Baseline()), [0.9, 0.9], 30)
    assert results == [False] * 29 + [True]


def test_clean_print_never_alarms():
    assert not any(feed(AlarmEvaluator(1.0, Baseline()), [], 1000))


def test_sustained_failure_alarms():
    alarm = AlarmEvaluator(1.0, Baseline())
    feed(alarm, [], 100)
    assert any(feed(alarm, [0.9, 0.9], 12))


def test_single_spike_is_ignored():
    alarm = AlarmEvaluator(1.0, Baseline())
    feed(alarm, [], 100)
    assert not any(feed(alarm, [0.9], 1) + feed(alarm, [], 20))


def test_sensitivity_scales_score():
    low, high = AlarmEvaluator(1.0, Baseline()), AlarmEvaluator(2.0, Baseline())
    assert high.update([0.5])[0] == 2 * low.update([0.5])[0]


def test_new_job_keeps_baseline():
    alarm = AlarmEvaluator(1.0, Baseline())
    feed(alarm, [0.9, 0.9], 40)
    learned = alarm.baseline
    assert learned.long_mean > 0.02 and learned.frames == 7240
    alarm.new_job()
    assert alarm.baseline == learned
    assert feed(alarm, [0.9, 0.9], 29) == [False] * 29


def test_alert_policy():
    clock = Clock()
    policy = AlertPolicy(600, 1800, clock)
    assert not policy.should_alert("a", False)
    assert policy.should_alert("a", True)
    clock.now += 599
    assert not policy.should_alert("a", True)
    clock.now += 1
    assert policy.should_alert("a", True)
    policy.ignore("a")
    clock.now += 1799
    assert not policy.should_alert("a", True)
    assert policy.should_alert("b", True)
    clock.now += 1
    policy.ignore("a")
    clock.now += 1800
    assert policy.should_alert("a", True)
