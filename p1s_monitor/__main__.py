"""命令列入口：python -m p1s_monitor <指令>"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .check import run_checks
from .config import ConfigError, load_config


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(prog="p1s_monitor")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="測試印表機與鏡頭連線（只讀取）")
    parser.parse_args(argv)
    try:
        return run_checks(load_config(Path.cwd(), require_discord=False))
    except ConfigError as err:
        print(err, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
