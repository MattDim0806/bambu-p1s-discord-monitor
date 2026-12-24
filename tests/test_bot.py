import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord
import pytest
from helpers import Clock

from p1s_monitor import bot as bot_module
from p1s_monitor.bot import IgnoreButton, MonitorBot, Outbox, PauseButton
from p1s_monitor.config import LIMITS, ConfigError, Secrets, Settings
from p1s_monitor.control import PAUSE_TEXT, RESUME_TEXT, PauseResult, ResumeResult
from p1s_monitor.i18n import set_language
from p1s_monitor.messages import Notice

SECRETS = Secrets("192.0.2.10", "S", "code", "token", 99, (1, 2))


class Actions:
    def __init__(self):
        self.calls = []
        self.result, self.ignored = PauseResult.PAUSED, True
        self.resumed, self.error = ResumeResult.RESUMED, None

    async def pause(self, job_id):
        self.calls.append(("pause", job_id))
        return self.result

    async def resume(self):
        self.calls.append(("resume",))
        return self.resumed

    def settings(self):
        self.calls.append(("settings",))
        return Settings()

    def change_setting(self, key, value):
        self.calls.append(("change", key, value))
        if self.error:
            raise self.error
        return Settings(**{key: value})

    def change_language(self, code):
        self.calls.append(("language", code))
        if self.error:
            raise self.error
        set_language(code)
        return Settings(language=code)

    def ignore(self, job_id):
        self.calls.append(("ignore", job_id))
        return self.ignored

    def status(self):
        self.calls.append(("status",))
        return Notice("狀態", False, False, 0, b"jpeg")

    def snapshot(self):
        self.calls.append(("snapshot",))
        return Notice("截圖", False, False, 0, None)


def interaction(user=1):
    return SimpleNamespace(
        user=SimpleNamespace(id=user),
        response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock()),
        followup=SimpleNamespace(send=AsyncMock()),
    )


@pytest.fixture
async def bot():
    return MonitorBot(SECRETS, Actions())


def test_commands_registered():
    commands = {c.name for c in MonitorBot(SECRETS, Actions()).tree.get_commands()}
    assert commands == {"status", "snapshot", "pause", "resume", "interval", "settings", "set", "language"}


@pytest.mark.parametrize(
    "method,args",
    [("handle_pause", ("job1",)), ("handle_ignore", ("job1",)), ("handle_status", ()), ("handle_snapshot", ()),
     ("handle_resume", ()), ("handle_settings", ()), ("handle_set", ("sensitivity", 0.8)),
     ("handle_language", ("en",))],
)
async def test_unauthorised_user_rejected(bot, method, args):
    act = interaction(user=3)
    await getattr(bot, method)(act, *args)
    assert bot.actions.calls == []
    assert "權限" in act.response.send_message.await_args.args[0]
    assert act.response.send_message.await_args.kwargs["ephemeral"] is True


@pytest.mark.parametrize("result", list(PauseResult))
async def test_pause_button_defers_then_reports(bot, result):
    bot.actions.result = result
    act = interaction(user=2)
    act.response.defer.side_effect = lambda **_: bot.actions.calls.append("defer")
    await bot.handle_pause(act, "job1")
    assert bot.actions.calls == ["defer", ("pause", "job1")]
    text = act.followup.send.await_args.args[0]
    assert PAUSE_TEXT[result] in text
    assert ("✅" in text) == (result is PauseResult.PAUSED)


async def test_ignore(bot):
    act = interaction()
    await bot.handle_ignore(act, "job1")
    assert "忽略" in act.response.send_message.await_args.args[0]


async def test_expired_ignore(bot):
    bot.actions.ignored = False
    act = interaction()
    await bot.handle_ignore(act, "old")
    assert "此警報已過期" in act.response.send_message.await_args.args[0]


async def test_status_and_snapshot(bot):
    act = interaction()
    await bot.handle_status(act)
    assert act.followup.send.await_args.args[0] == "狀態"
    assert isinstance(act.followup.send.await_args.kwargs["file"], discord.File)
    await bot.handle_snapshot(act)
    assert "file" not in act.followup.send.await_args.kwargs


async def test_custom_ids(bot):
    for button, prefix in ((PauseButton, "p1s:pause:"), (IgnoreButton, "p1s:ignore:")):
        custom_id = button("job1").item.custom_id
        assert custom_id == prefix + "job1"
        match = button.__discord_ui_compiled_template__.fullmatch(custom_id)
        assert (await button.from_custom_id(None, None, match)).job_id == "job1"


async def test_delivery_mentions_first_user_only(bot):
    channel = SimpleNamespace(send=AsyncMock())
    bot.wait_until_ready = AsyncMock()
    bot.get_channel = Mock(return_value=channel)
    await bot.deliver(Notice("警報", True, True, time.time(), b"jpeg", "job1"))
    sent = channel.send.await_args
    assert sent.args[0] == "<@1>\n警報"
    mentions = sent.kwargs["allowed_mentions"]
    assert (mentions.everyone, mentions.roles, [u.id for u in mentions.users]) == (False, False, [1])
    assert len(sent.kwargs["view"].children) == 2
    await bot.deliver(Notice("一般", False, False, time.time()))
    sent = channel.send.await_args
    assert sent.args[0] == "一般"
    assert not sent.kwargs["allowed_mentions"].users
    assert "view" not in sent.kwargs and "file" not in sent.kwargs


async def test_late_delivery_is_labelled(bot):
    channel = SimpleNamespace(send=AsyncMock())
    bot.wait_until_ready = AsyncMock()
    bot.get_channel = Mock(return_value=channel)
    at = time.time() - 61
    await bot.deliver(Notice("已暫停", False, True, at))
    stamp = time.strftime("%H:%M:%S", time.localtime(at))
    assert stamp in channel.send.await_args.args[0]


def http_error(status):
    return discord.HTTPException(SimpleNamespace(status=status, reason="x"), "x")


class Delivery:
    def __init__(self, *errors):
        self.errors, self.sent, self.attempts = list(errors), [], 0

    async def __call__(self, notice):
        self.attempts += 1
        error = self.errors.pop(0) if self.errors else None
        if error:
            raise error
        self.sent.append(notice.text)


async def drain(delivery, notices, monkeypatch, clock=None):
    monkeypatch.setattr(bot_module, "FIRST_RETRY_S", 0)
    box = Outbox(delivery, clock or Clock(0), snapshot_ttl_s=100)
    for notice in notices:
        box.put(notice)
    task = asyncio.create_task(box.run())
    for _ in range(200):
        await asyncio.sleep(0)
    task.cancel()


def important(text):
    return Notice(text, False, True, 0)


@pytest.mark.parametrize("error", [OSError(), http_error(500), http_error(403), RuntimeError()])
async def test_outbox_retries_important(monkeypatch, error):
    delivery = Delivery(error, error)
    await drain(delivery, [important("a"), important("b")], monkeypatch)
    assert delivery.sent == ["a", "b"]


async def test_outbox_drops_stale_snapshot(monkeypatch):
    delivery = Delivery()
    notices = [Notice("舊截圖", False, False, 0), important("完成"), Notice("新截圖", False, False, 50)]
    await drain(delivery, notices, monkeypatch, Clock(101))
    assert delivery.sent == ["完成", "新截圖"]


async def test_outbox_survives_permanent_error(monkeypatch):
    delivery = Delivery(http_error(400))
    await drain(delivery, [important("壞的"), important("好的")], monkeypatch)
    assert delivery.sent == ["好的"]
    assert delivery.attempts == 2


@pytest.mark.parametrize("result", list(ResumeResult))
async def test_resume_reports_result(bot, result):
    bot.actions.resumed = result
    act = interaction()
    act.response.defer.side_effect = lambda **_: bot.actions.calls.append("defer")
    await bot.handle_resume(act)
    assert bot.actions.calls == ["defer", ("resume",)]
    text = act.followup.send.await_args.args[0]
    assert RESUME_TEXT[result] in text
    assert ("✅" in text) == (result is ResumeResult.RESUMED)


async def test_set_reports_new_value(bot):
    act = interaction()
    await bot.handle_set(act, "snapshot_interval_min", 5)
    assert bot.actions.calls == [("change", "snapshot_interval_min", 5)]
    assert act.response.send_message.await_args.args[0] == "✅ 截圖間隔已改為 **5 分鐘**"


async def test_set_reports_problem(bot):
    bot.actions.error = ConfigError("超出範圍")
    act = interaction()
    await bot.handle_set(act, "sensitivity", 99)
    assert act.response.send_message.await_args.args[0] == "⚠️ 沒有變更設定：超出範圍"


async def test_settings_list(bot):
    act = interaction()
    await bot.handle_settings(act)
    assert "截圖間隔" in act.response.send_message.await_args.args[0]


async def test_command_options(bot):
    """Discord 顯示的選項必須與可調整的設定一致。"""
    commands = {c.name: c.to_dict(bot.tree) for c in bot.tree.get_commands()}
    item, value = commands["set"]["options"]
    assert {c["value"] for c in item["choices"]} == set(LIMITS)
    assert (item["name"], value["name"]) == ("項目", "數值")
    minutes = commands["interval"]["options"][0]
    assert (minutes["min_value"], minutes["max_value"]) == (1, 240)


def options(bot):
    return {c.name: c.to_dict(bot.tree) for c in bot.tree.get_commands()}


async def test_language_updates_reply_and_command_descriptions(bot):
    bot.sync_commands = AsyncMock()
    chinese = options(bot)
    act = interaction()
    await bot.handle_language(act, "en")
    assert "**English**" in act.response.send_message.await_args.args[0]
    bot.sync_commands.assert_awaited_once()
    english = options(bot)
    assert english.keys() == chinese.keys()
    assert english["set"]["options"][0]["name"] == "setting"
    text = str({name: data for name, data in english.items() if name != "language"})
    assert not any("\u4e00" <= char <= "\u9fff" for char in text)
    assert PauseButton("a").item.label == "Pause print"


async def test_language_command_is_readable_in_both_languages(bot):
    command = options(bot)["language"]
    assert "語言" in command["description"] and "language" in command["description"].lower()
    assert {c["value"]: c["name"] for c in command["options"][0]["choices"]} == {
        "zh-TW": "繁體中文", "en": "English",
    }


async def test_failed_language_change_keeps_commands(bot):
    bot.sync_commands = AsyncMock()
    bot.actions.error = ConfigError("無法寫入")
    act = interaction()
    await bot.handle_language(act, "en")
    assert "無法寫入" in act.response.send_message.await_args.args[0]
    bot.sync_commands.assert_not_awaited()


async def test_replies_in_english(bot):
    set_language("en")
    act = interaction()
    await bot.handle_pause(act, None)
    assert act.followup.send.await_args.args[0] == "✅ Print paused"
    await bot.handle_set(act, "snapshot_interval_min", 5)
    assert act.response.send_message.await_args.args[0] == "✅ Snapshot interval changed to **5 min**"
