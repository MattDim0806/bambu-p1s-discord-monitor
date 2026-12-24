import asyncio

from helpers import status

from p1s_monitor.control import (
    PAUSE_TEXT,
    RESUME_TEXT,
    PauseResult,
    PrintController,
    ResumeResult,
)


class Printer:
    def __init__(self, online=True):
        self.online, self.sent = online, 0

    def __call__(self):
        self.sent += self.online
        return self.online


def controller(state="RUNNING", job="job1", online=True, timeout=0.05):
    printer = Printer(online)
    control = PrintController(printer, lambda: False, timeout)
    control.on_status(status(state), job)
    return control, printer


async def test_pause_confirmed():
    control, printer = controller(timeout=5)
    task = asyncio.create_task(control.pause("job1"))
    await asyncio.sleep(0)
    control.on_status(status("RUNNING"), "job1")
    await asyncio.sleep(0.01)
    assert not task.done()
    control.on_status(status("PAUSE"), "job1")
    assert await task is PauseResult.PAUSED
    assert printer.sent == 1


async def test_pause_unconfirmed_after_timeout():
    control, printer = controller()
    assert await control.pause("job1") is PauseResult.UNCONFIRMED
    assert printer.sent == 1


async def test_old_job_expired():
    control, printer = controller()
    assert await control.pause("old") is PauseResult.EXPIRED
    control.on_status(status("FINISH"), None)
    assert await control.pause("job1") is PauseResult.EXPIRED
    assert printer.sent == 0


async def test_not_printing():
    control, printer = controller("IDLE", None)
    assert await control.pause(None) is PauseResult.NOT_PRINTING
    assert printer.sent == 0


async def test_offline():
    control, _ = controller(online=False)
    assert await control.pause(None) is PauseResult.OFFLINE


async def test_already_paused():
    control, printer = controller("PAUSE")
    assert await control.pause("job1") is PauseResult.ALREADY_PAUSED
    assert printer.sent == 0


async def test_concurrent_pause_sends_once():
    control, printer = controller(timeout=5)
    tasks = [asyncio.create_task(control.pause(job)) for job in ("job1", None)]
    await asyncio.sleep(0.01)
    control.on_status(status("PAUSE"), "job1")
    assert await asyncio.gather(*tasks) == [PauseResult.PAUSED] * 2
    assert printer.sent == 1


async def test_can_pause_again_after_resume():
    control, printer = controller()
    await control.pause("job1")
    await control.pause("job1")
    assert printer.sent == 2


async def test_finish_while_waiting():
    control, _ = controller(timeout=5)
    task = asyncio.create_task(control.pause("job1"))
    await asyncio.sleep(0.01)
    control.on_status(status("FINISH"), None)
    assert await task is PauseResult.NOT_PRINTING


def test_texts():
    assert set(PAUSE_TEXT) == set(PauseResult)
    assert PAUSE_TEXT[PauseResult.EXPIRED] == "此警報已過期"
    assert PAUSE_TEXT[PauseResult.UNCONFIRMED] == "暫停未確認，請到印表機上處理"
    assert PAUSE_TEXT[PauseResult.PAUSED] == "已暫停列印"


async def test_unverified_state_is_never_used_as_an_answer():
    control, printer = controller("PAUSE")
    control.lose_sync()
    assert await control.pause("job1") is PauseResult.OFFLINE
    assert printer.sent == 0
    # /pause 仍會送出，但舊的「已暫停」不能當成確認
    assert await control.pause(None) is PauseResult.UNCONFIRMED
    assert printer.sent == 1


async def test_never_synced():
    printer = Printer(online=False)
    control = PrintController(printer, printer, 0.05)
    assert await control.pause(None) is PauseResult.OFFLINE
    assert await control.pause("job1") is PauseResult.OFFLINE


async def test_unverified_pause_confirmed_by_new_state():
    control, _ = controller("RUNNING", timeout=5)
    control.lose_sync()
    task = asyncio.create_task(control.pause(None))
    await asyncio.sleep(0.01)
    control.on_status(status("PAUSE"), "job1")
    assert await task is PauseResult.PAUSED


def resumable(state="PAUSE", job="job1", online=True, timeout=0.05, pause_timeout=0.05):
    pauses, resumes = Printer(online), Printer(online)
    control = PrintController(pauses, resumes, pause_timeout, timeout)
    control.on_status(status(state), job)
    return control, pauses, resumes


async def test_resume_confirmed():
    control, _, resumes = resumable(timeout=5)
    tasks = [asyncio.create_task(control.resume()) for _ in range(2)]
    await asyncio.sleep(0.01)
    control.on_status(status("PAUSE"), "job1")
    await asyncio.sleep(0.01)
    assert not tasks[0].done()
    control.on_status(status("RUNNING"), "job1")
    assert await asyncio.gather(*tasks) == [ResumeResult.RESUMED] * 2
    assert resumes.sent == 1


async def test_resume_unconfirmed_after_timeout():
    control, _, resumes = resumable()
    assert await control.resume() is ResumeResult.UNCONFIRMED
    assert resumes.sent == 1


async def test_resume_only_when_paused():
    for state, job, expected in (
        ("RUNNING", "job1", ResumeResult.NOT_PAUSED),
        ("IDLE", None, ResumeResult.NOT_PRINTING),
    ):
        control, _, resumes = resumable(state, job)
        assert await control.resume() is expected
        assert resumes.sent == 0


async def test_resume_never_uses_unverified_state():
    control, _, resumes = resumable()
    control.lose_sync()
    assert await control.resume() is ResumeResult.OFFLINE
    assert resumes.sent == 0


async def test_resume_offline():
    control, _, _ = resumable(online=False)
    assert await control.resume() is ResumeResult.OFFLINE


async def test_print_cancelled_while_resuming():
    control, _, _ = resumable(timeout=5)
    task = asyncio.create_task(control.resume())
    await asyncio.sleep(0.01)
    control.on_status(status("FAILED"), None)
    assert await task is ResumeResult.NOT_PRINTING


async def test_pause_right_after_resume_is_really_sent():
    """送出繼續後手上的「已暫停」是舊狀態，不能拿來回答已經暫停。"""
    control, pauses, _ = resumable(timeout=5, pause_timeout=5)
    resume = asyncio.create_task(control.resume())
    await asyncio.sleep(0.01)
    pause = asyncio.create_task(control.pause("job1"))
    await asyncio.sleep(0.01)
    assert pauses.sent == 1
    control.on_status(status("PAUSE"), "job1")
    await asyncio.sleep(0.01)
    assert not pause.done()
    control.on_status(status("RUNNING"), "job1")
    control.on_status(status("PAUSE"), "job1")
    assert await pause is PauseResult.PAUSED
    assert await resume in (ResumeResult.RESUMED, ResumeResult.UNCONFIRMED)


async def test_paused_state_is_trusted_again_after_resume_fails():
    control, pauses, _ = resumable()
    await control.resume()
    assert await control.pause("job1") is PauseResult.ALREADY_PAUSED
    assert pauses.sent == 0


async def test_failed_send_keeps_paused_state_trusted():
    control, _, resumes = resumable(online=False)
    await control.resume()
    assert await control.pause("job1") is PauseResult.ALREADY_PAUSED


def test_resume_texts():
    assert set(RESUME_TEXT) == set(ResumeResult)
    assert RESUME_TEXT[ResumeResult.RESUMED] == "已繼續列印"


async def test_pause_in_the_same_moment_as_resume_is_sent():
    control, pauses, _ = resumable()
    resume = asyncio.create_task(control.resume())
    pause = asyncio.create_task(control.pause("job1"))
    await asyncio.gather(resume, pause)
    assert pauses.sent == 1
