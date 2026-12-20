"""命令列入口：python -m p1s_monitor <指令>"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from .check import run_checks
from .config import ConfigError, load_config
from .detector import Detector, InstallError, draw, install_model, model_path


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


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(prog="p1s_monitor")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="測試各項連線（只讀取）")
    commands.add_parser("install-model", help="下載炒麵偵測模型")
    detect = commands.add_parser("detect", help="用一張照片測試炒麵偵測")
    detect.add_argument("image", type=Path)
    args = parser.parse_args(argv)
    data_dir = Path.cwd() / "data"
    try:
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
