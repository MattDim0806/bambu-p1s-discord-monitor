"""逐項測試連線。只讀取資料，不會送出任何控制指令。"""

from __future__ import annotations

import socket
import ssl
import threading
import time
from dataclasses import dataclass

from . import camera, printer
from .camera import CameraClient
from .config import Config
from .printer import Link, PrinterClient
from .state import PrinterStatus
from .tls import make_context

TIMEOUT_S = 20


@dataclass(frozen=True)
class CheckResult:
    name: str
    ok: bool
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


def run_checks(cfg: Config) -> int:
    results = []
    for check in (check_printer, check_camera):
        result = check(cfg)
        results.append(result)
        print(f"[{'通過' if result.ok else '失敗'}] {result.name}：{result.detail}", flush=True)
    return 0 if all(result.ok for result in results) else 1
