"""命令列入口：python -m p1s_monitor <指令>"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time
from pathlib import Path

import discord

from .app import AlreadyRunning, InstanceLock, run, setup_logging
from .check import run_checks
from .config import ConfigError, load_config
from .detector import Detector, InstallError, draw, install_model, model_path

log = logging.getLogger(__name__)


def _confirm(text: str) -> bool:
    print(text)
    return input("要下載嗎？輸入 y 繼續：").strip().lower() == "y"


def _detect(image: Path, data_dir: Path) -> int:
    path = model_path(data_dir)
    if not path.exists():
        raise InstallError("尚未安裝模型，請先執行 install-model")
    detector = Detector(path)
    jpeg = image.read_bytes()
    started = time.perf_counter()
    found = detector.detect(jpeg)
    print(f"耗時 {time.perf_counter() - started:.2f} 秒，找到 {len(found)} 個可疑位置")
    for item in found:
        print(f"  信心值 {item.confidence:.2f}，位置 ({item.x1}, {item.y1})–({item.x2}, {item.y2})")
    output = data_dir / f"detect_{image.stem}.jpg"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(draw(jpeg, found))
    print(f"已存到 {output}")
    return 0


def _run() -> int:
    """自動啟動時沒有主控台，因此所有失敗原因都要寫進記錄檔。"""
    root = Path.cwd()
    formatter = setup_logging(root / "data")
    try:
        cfg = load_config(root)
        formatter.hide(cfg.secrets)
        with InstanceLock(cfg.data_dir / "monitor.lock"):
            asyncio.run(run(cfg))
    except KeyboardInterrupt:
        log.info("已停止監控")
    except ConfigError as err:
        log.error("設定錯誤：%s", err)
        return 2
    except discord.LoginFailure:
        log.error("Discord 登入失敗，請確認 .env 的 DISCORD_TOKEN")
        return 2
    except AlreadyRunning as err:
        log.error("%s", err)
        return 3
    except Exception:
        log.exception("監控程式意外停止")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(prog="p1s_monitor")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run", help="開始監控")
    commands.add_parser("check", help="測試各項連線（只讀取）")
    commands.add_parser("install-model", help="下載炒麵偵測模型")
    detect = commands.add_parser("detect", help="用一張照片測試炒麵偵測")
    detect.add_argument("image", type=Path)
    args = parser.parse_args(argv)
    data_dir = Path.cwd() / "data"
    try:
        if args.command == "run":
            return _run()
        if args.command == "check":
            return run_checks(load_config(Path.cwd(), require_discord=False))
        if args.command == "install-model":
            print(f"模型已就緒：{install_model(data_dir, _confirm)}")
            return 0
        return _detect(args.image, data_dir)
    except (ConfigError, InstallError, ValueError, OSError) as err:
        print(err, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
