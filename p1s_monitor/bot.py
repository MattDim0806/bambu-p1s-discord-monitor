"""Discord 收發：通知、按鈕與指令。"""

from __future__ import annotations

import asyncio
import io
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Protocol

import discord
from discord import app_commands

from .config import LIMITS, ConfigError, Secrets, Settings
from .control import PAUSE_TEXT, RESUME_TEXT, PauseResult, ResumeResult
from .i18n import LANGUAGES, tr
from .messages import Notice, late_text, setting_value, settings_text

log = logging.getLogger(__name__)

FIRST_RETRY_S = 2
MAX_RETRY_S = 60
LATE_S = 60


class BotActions(Protocol):
    async def pause(self, job_id: str | None) -> PauseResult: ...
    async def resume(self) -> ResumeResult: ...
    def settings(self) -> Settings: ...
    def change_setting(self, key: str, value: float) -> Settings: ...
    def change_language(self, code: str) -> Settings: ...
    def ignore(self, job_id: str) -> bool: ...
    def status(self) -> Notice: ...
    def snapshot(self) -> Notice: ...


class Outbox:
    """依序送出通知。重要通知會重試到成功，過期的定時截圖直接捨棄。"""

    def __init__(
        self,
        deliver: Callable[[Notice], Awaitable[None]],
        clock: Callable[[], float],
        snapshot_ttl_s: float,
    ) -> None:
        self._deliver, self._clock, self.snapshot_ttl_s = deliver, clock, snapshot_ttl_s
        self._queue: deque[Notice] = deque()
        self._added = asyncio.Event()

    def put(self, notice: Notice) -> None:
        self._queue.append(notice)
        self._added.set()

    async def run(self) -> None:
        retry = FIRST_RETRY_S
        while True:
            if not self._queue:
                self._added.clear()
                await self._added.wait()
                continue
            notice = self._queue[0]
            if not notice.important and self._clock() - notice.created_at > self.snapshot_ttl_s:
                self._queue.popleft()
                continue
            try:
                await self._deliver(notice)
            except Exception as err:  # 任何送出失敗都不能讓通知停擺
                if isinstance(err, discord.HTTPException) and err.status in (400, 413):
                    log.error("Discord 不接受這則通知，已略過：%s", err)
                else:
                    log.warning("通知送出失敗，%s 秒後重試：%s", retry, err)
                    await asyncio.sleep(retry)
                    retry = min(retry * 2, MAX_RETRY_S)
                    continue
            self._queue.popleft()
            retry = FIRST_RETRY_S


class PauseButton(discord.ui.DynamicItem[discord.ui.Button], template=r"p1s:pause:(?P<job>[\w-]+)"):
    """編號寫在 custom_id，因此程式重啟後舊訊息的按鈕仍可使用。"""

    def __init__(self, job_id: str) -> None:
        self.job_id = job_id
        style = discord.ButtonStyle.danger
        super().__init__(discord.ui.Button(label=tr("暫停列印"), style=style, custom_id=f"p1s:pause:{job_id}"))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["job"])

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.client.handle_pause(interaction, self.job_id)


class IgnoreButton(discord.ui.DynamicItem[discord.ui.Button], template=r"p1s:ignore:(?P<job>[\w-]+)"):
    def __init__(self, job_id: str) -> None:
        self.job_id = job_id
        style = discord.ButtonStyle.secondary
        super().__init__(discord.ui.Button(label=tr("忽略"), style=style, custom_id=f"p1s:ignore:{job_id}"))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["job"])

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.client.handle_ignore(interaction, self.job_id)


def _attachment(notice: Notice) -> dict:
    return {"file": discord.File(io.BytesIO(notice.jpeg), "p1s.jpg")} if notice.jpeg else {}


class MonitorBot(discord.Client):
    def __init__(self, secrets: Secrets, actions: BotActions) -> None:
        super().__init__(intents=discord.Intents.default(), allowed_mentions=discord.AllowedMentions.none())
        self._channel_id = secrets.channel_id
        self._users = secrets.allowed_user_ids
        self.actions = actions
        self.tree = app_commands.CommandTree(self)
        self.add_dynamic_items(PauseButton, IgnoreButton)

        self._add_commands()

    def _add_commands(self) -> None:
        """以目前的語言建立所有指令；切換語言後會再呼叫一次。"""
        self.tree.clear_commands(guild=None)

        @self.tree.command(name="status", description=tr("查看列印狀態、溫度與監控是否正常"))
        async def status(interaction: discord.Interaction) -> None:
            await self.handle_status(interaction)

        @self.tree.command(name="snapshot", description=tr("立即傳送鏡頭畫面"))
        async def snapshot(interaction: discord.Interaction) -> None:
            await self.handle_snapshot(interaction)

        @self.tree.command(name="pause", description=tr("暫停目前的列印"))
        async def pause(interaction: discord.Interaction) -> None:
            await self.handle_pause(interaction, None)

        @self.tree.command(name="resume", description=tr("繼續已暫停的列印"))
        async def resume(interaction: discord.Interaction) -> None:
            await self.handle_resume(interaction)

        @self.tree.command(name="interval", description=tr("調整列印中傳送截圖的間隔"))
        @app_commands.rename(minutes=tr("分鐘"))
        @app_commands.describe(minutes=tr("每隔幾分鐘傳送一次（1～240）"))
        async def interval(interaction: discord.Interaction, minutes: app_commands.Range[int, 1, 240]) -> None:
            await self.handle_set(interaction, "snapshot_interval_min", minutes)

        @self.tree.command(name="settings", description=tr("查看所有設定的目前值"))
        async def settings(interaction: discord.Interaction) -> None:
            await self.handle_settings(interaction)

        @self.tree.command(name="set", description=tr("修改一項設定，立即生效"))
        @app_commands.rename(item=tr("項目"), value=tr("數值"))
        @app_commands.describe(item=tr("要修改的設定"), value=tr("新的數值，可用範圍請看 /settings"))
        @app_commands.choices(
            item=[app_commands.Choice(name=tr(limit.label), value=key) for key, limit in LIMITS.items()]
        )
        async def set_(interaction: discord.Interaction, item: str, value: float) -> None:
            await self.handle_set(interaction, item, value)

        # 不翻譯，讓看不懂目前語言的人也能找到
        @self.tree.command(name="language", description="切換機器人的語言 / Change the bot's language")
        @app_commands.describe(language="語言 / Language")
        @app_commands.choices(
            language=[app_commands.Choice(name=name, value=code) for code, name in LANGUAGES.items()]
        )
        async def language_(interaction: discord.Interaction, language: str) -> None:
            await self.handle_language(interaction, language)

    async def setup_hook(self) -> None:
        await self.sync_commands()

    async def sync_commands(self) -> None:
        try:
            channel = await self.fetch_channel(self._channel_id)
            self.tree.copy_global_to(guild=channel.guild)
            await self.tree.sync(guild=channel.guild)
        except (discord.HTTPException, discord.InvalidData, AttributeError) as err:
            log.error("無法註冊指令，請確認頻道 ID 與機器人權限：%s", err)

    async def deliver(self, notice: Notice) -> None:
        await self.wait_until_ready()
        channel = self.get_channel(self._channel_id) or await self.fetch_channel(self._channel_id)
        text, options = notice.text, _attachment(notice)
        if time.time() - notice.created_at > LATE_S:
            text += "\n" + late_text(notice.created_at)
        mentions = discord.AllowedMentions.none()
        if notice.mention:
            text = f"<@{self._users[0]}>\n{text}"
            mentions = discord.AllowedMentions(
                everyone=False, roles=False, users=[discord.Object(self._users[0])]
            )
        if notice.alert_job_id:
            view = discord.ui.View(timeout=None)
            view.add_item(PauseButton(notice.alert_job_id))
            view.add_item(IgnoreButton(notice.alert_job_id))
            options["view"] = view
        await channel.send(text, allowed_mentions=mentions, **options)

    async def _allowed(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id in self._users:
            return True
        await interaction.response.send_message(tr("你沒有使用這個機器人的權限"), ephemeral=True)
        return False

    async def handle_pause(self, interaction: discord.Interaction, job_id: str | None) -> None:
        if not await self._allowed(interaction):
            return
        await interaction.response.defer(thinking=True)  # 等印表機確認會超過 Discord 的 3 秒限制
        result = await self.actions.pause(job_id)
        icon = "✅" if result is PauseResult.PAUSED else "ℹ️" if result is PauseResult.ALREADY_PAUSED else "⚠️"
        await interaction.followup.send(f"{icon} {tr(PAUSE_TEXT[result])}")

    async def handle_resume(self, interaction: discord.Interaction) -> None:
        if not await self._allowed(interaction):
            return
        await interaction.response.defer(thinking=True)
        result = await self.actions.resume()
        icon = "✅" if result is ResumeResult.RESUMED else "ℹ️" if result is ResumeResult.NOT_PAUSED else "⚠️"
        await interaction.followup.send(f"{icon} {tr(RESUME_TEXT[result])}")

    async def handle_settings(self, interaction: discord.Interaction) -> None:
        if await self._allowed(interaction):
            await interaction.response.send_message(settings_text(self.actions.settings()))

    async def handle_set(self, interaction: discord.Interaction, key: str, value: float) -> None:
        if not await self._allowed(interaction):
            return
        try:
            changed = getattr(self.actions.change_setting(key, value), key)
            text = tr(
                "✅ {label}已改為 **{value}**", label=tr(LIMITS[key].label), value=setting_value(key, changed)
            )
        except ConfigError as err:
            text = tr("⚠️ 沒有變更設定：{reason}", reason=err)
        await interaction.response.send_message(text)

    async def handle_language(self, interaction: discord.Interaction, code: str) -> None:
        if not await self._allowed(interaction):
            return
        try:
            self.actions.change_language(code)
        except ConfigError as err:
            await interaction.response.send_message(tr("⚠️ 沒有變更設定：{reason}", reason=err))
            return
        text = tr(
            "✅ 語言已改為 **{language}**。指令說明若沒有更新，請按 Ctrl+R 重新整理 Discord。",
            language=LANGUAGES[code],
        )
        await interaction.response.send_message(text)
        self._add_commands()
        await self.sync_commands()

    async def handle_ignore(self, interaction: discord.Interaction, job_id: str) -> None:
        if not await self._allowed(interaction):
            return
        done = self.actions.ignore(job_id)
        text = tr("🔕 已忽略，暫時不再提醒這次列印的炒麵警報") if done else tr(PAUSE_TEXT[PauseResult.EXPIRED])
        await interaction.response.send_message(text)

    async def handle_status(self, interaction: discord.Interaction) -> None:
        await self._reply(interaction, self.actions.status)

    async def handle_snapshot(self, interaction: discord.Interaction) -> None:
        await self._reply(interaction, self.actions.snapshot)

    async def _reply(self, interaction: discord.Interaction, build: Callable[[], Notice]) -> None:
        if not await self._allowed(interaction):
            return
        await interaction.response.defer(thinking=True)
        notice = build()
        await interaction.followup.send(notice.text, **_attachment(notice))
