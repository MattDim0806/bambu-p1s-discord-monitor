"""逐項測試連線。只讀取資料，不會送出任何控制指令。"""

from __future__ import annotations

import asyncio
import socket
import ssl
import threading
import time
from dataclasses import dataclass

import discord

from . import camera, printer
from .camera import CameraClient
from .config import Config, Secrets
from .detector import Detector, model_path
from .printer import Link, PrinterClient
from .state import PrinterStatus
from .tls import make_context

TIMEOUT_S = 20


@dataclass(frozen=True)
class CheckResult:
    name: str
    ok: bool | None  # None 表示尚未設定
    detail: str


def probe_tls(ip: str, port: int, context: ssl.SSLContext) -> str | None:
    """先單獨測試連線與憑證，才能說明失敗原因。正常時回傳 None。"""
    try:
        with socket.create_connection((ip, port), timeout=10) as raw, context.wrap_socket(raw):
            return None
    except ssl.SSLCertVerificationError as err:
        return f"憑證驗證失敗：{err.verify_message}（請確認序號是否正確）"
    except OSError as err:
        return f"無法連線到 {port} 埠：{err}"


def check_printer(cfg: Config) -> CheckResult:
    name = "印表機狀態"
    context = make_context(cfg.secrets.printer_serial)
    if problem := probe_tls(cfg.secrets.printer_ip, printer.PORT, context):
        return CheckResult(name, False, problem)
    done = threading.Event()
    seen: dict[str, object] = {}

    def on_status(status: PrinterStatus) -> None:
        seen["status"] = status
        done.set()

    def on_link(link: Link) -> None:
        seen["link"] = link
        if link is Link.AUTH_FAILED:
            done.set()

    client = PrinterClient(cfg.secrets, context, on_status, on_link)
    client.start()
    try:
        done.wait(TIMEOUT_S)
    finally:
        client.stop()
    status = seen.get("status")
    if isinstance(status, PrinterStatus):
        return CheckResult(
            name,
            True,
            f"{status.gcode_state}，進度 {status.percent}%，"
            f"噴嘴 {status.nozzle:.0f}/{status.nozzle_target:.0f}°C，熱床 {status.bed:.0f}/{status.bed_target:.0f}°C",
        )
    if seen.get("link") is Link.AUTH_FAILED:
        return CheckResult(name, False, "登入遭拒，請確認存取碼")
    if seen.get("link") is Link.CONNECTED:
        return CheckResult(name, False, "已登入，但沒有收到狀態")
    return CheckResult(name, False, "連線逾時")


def check_camera(cfg: Config) -> CheckResult:
    name = "鏡頭"
    context = make_context(cfg.secrets.printer_serial)
    if problem := probe_tls(cfg.secrets.printer_ip, camera.PORT, context):
        return CheckResult(name, False, problem)
    client = CameraClient(cfg.secrets.printer_ip, cfg.secrets.access_code, context)
    client.start()
    try:
        deadline = time.monotonic() + TIMEOUT_S
        while client.latest is None and time.monotonic() < deadline:
            time.sleep(0.02)
        frame = client.latest
    finally:
        client.stop()
    if frame is None:
        return CheckResult(name, False, "沒有收到畫面，請確認存取碼與區域網路即時影像設定")
    path = cfg.data_dir / "check.jpg"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(frame.jpeg)
    return CheckResult(name, True, f"已存到 {path}（{len(frame.jpeg) // 1024} KB）")


def check_model(cfg: Config) -> CheckResult:
    name = "炒麵偵測模型"
    if not model_path(cfg.data_dir).exists():
        return CheckResult(name, None, "請執行 python -m p1s_monitor install-model")
    try:
        Detector(model_path(cfg.data_dir))
    except Exception as err:  # onnxruntime 的錯誤型別沒有共同的公開基底
        return CheckResult(name, False, f"無法載入：{err}")
    return CheckResult(name, True, "可以載入")


async def _lookup_channel(secrets: Secrets) -> str:
    async with discord.Client(intents=discord.Intents.none()) as client:
        await client.login(secrets.discord_token)
        return (await client.fetch_channel(secrets.channel_id)).name


def check_discord(cfg: Config) -> CheckResult:
    name, secrets = "Discord", cfg.secrets
    if not (secrets.discord_token and secrets.channel_id and secrets.allowed_user_ids):
        keys = "DISCORD_TOKEN、DISCORD_CHANNEL_ID、DISCORD_ALLOWED_USER_IDS"
        return CheckResult(name, None, f"請在 .env 填入 {keys}")
    try:
        channel = asyncio.run(asyncio.wait_for(_lookup_channel(secrets), TIMEOUT_S + 10))
    except discord.LoginFailure:
        return CheckResult(name, False, "登入失敗，請確認 token")
    except (discord.HTTPException, discord.InvalidData, AttributeError):
        return CheckResult(name, False, "看不到頻道，請確認頻道 ID，以及機器人已加入伺服器")
    except (OSError, TimeoutError) as err:
        return CheckResult(name, False, f"無法連線：{type(err).__name__}")
    return CheckResult(name, True, f"已登入，可看到頻道 #{channel}")


def run_checks(cfg: Config) -> int:
    results = []
    for check in (check_printer, check_camera, check_model, check_discord):
        result = check(cfg)
        results.append(result)
        label = {True: "通過", False: "失敗", None: "尚未設定"}[result.ok]
        print(f"[{label}] {result.name}：{result.detail}", flush=True)
    return 1 if any(result.ok is False for result in results) else 0
