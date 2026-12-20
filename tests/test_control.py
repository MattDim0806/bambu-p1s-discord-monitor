import asyncio

from helpers import status

from p1s_monitor.control import PAUSE_TEXT, PauseController, PauseResult


class Printer:
    def __init__(self, online=True):
        self.online, self.sent = online, 0

    def __call__(self):
        self.sent += self.online
        return self.online


def controller(state="RUNNING", job="job1", online=True, timeout=0.05):
    printer = Printer(online)
    control = PauseController(printer, timeout)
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
    control = PauseController(printer, 0.05)
    assert await control.pause(None) is PauseResult.OFFLINE
    assert await control.pause("job1") is PauseResult.OFFLINE


async def test_unverified_pause_confirmed_by_new_state():
    control, _ = controller("RUNNING", timeout=5)
    control.lose_sync()
    task = asyncio.create_task(control.pause(None))
    await asyncio.sleep(0.01)
    control.on_status(status("PAUSE"), "job1")
    assert await task is PauseResult.PAUSED
