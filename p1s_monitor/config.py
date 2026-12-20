"""讀取並檢查 .env 與 config.toml。"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

from dotenv import dotenv_values

PRINTER_KEYS = ("PRINTER_IP", "PRINTER_SERIAL", "PRINTER_ACCESS_CODE")
DISCORD_KEYS = ("DISCORD_TOKEN", "DISCORD_CHANNEL_ID", "DISCORD_ALLOWED_USER_IDS")


class ConfigError(Exception):
    """設定缺漏或格式錯誤；訊息可直接顯示給使用者。"""


@dataclass(frozen=True)
class Secrets:
    printer_ip: str
    printer_serial: str
    access_code: str = field(repr=False)
    discord_token: str = field(repr=False)
    channel_id: int
    allowed_user_ids: tuple[int, ...]


@dataclass(frozen=True)
class Settings:
    snapshot_interval_min: float = 15
    sensitivity: float = 1.0
    realert_min: float = 10
    ignore_min: float = 30
    retention_days: int = 14
    dark_threshold: float = 25


@dataclass(frozen=True)
class Config:
    secrets: Secrets
    settings: Settings
    data_dir: Path


def load_config(root: Path, require_discord: bool = True) -> Config:
    env = {k: (v or "").strip() for k, v in dotenv_values(root / ".env").items()}
    required = PRINTER_KEYS + (DISCORD_KEYS if require_discord else ())
    missing = [key for key in required if not env.get(key)]
    if missing:
        raise ConfigError(".env 缺少：" + "、".join(missing))
    secrets = Secrets(
        printer_ip=env["PRINTER_IP"],
        printer_serial=env["PRINTER_SERIAL"],
        access_code=env["PRINTER_ACCESS_CODE"],
        discord_token=env.get("DISCORD_TOKEN", ""),
        channel_id=(_ids(env, "DISCORD_CHANNEL_ID") or (0,))[0],
        allowed_user_ids=_ids(env, "DISCORD_ALLOWED_USER_IDS"),
    )
    return Config(secrets, _load_settings(root / "config.toml"), root / "data")


def _ids(env: dict[str, str], key: str) -> tuple[int, ...]:
    parts = [part.strip() for part in env.get(key, "").split(",") if part.strip()]
    try:
        return tuple(int(part) for part in parts)
    except ValueError:
        raise ConfigError(f"{key} 必須是數字 ID") from None


def _load_settings(path: Path) -> Settings:
    if not path.exists():
        return Settings()
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except tomllib.TOMLDecodeError as err:
        raise ConfigError(f"config.toml 格式錯誤：{err}") from None
    known = {f.name for f in fields(Settings)}
    for key, value in raw.items():
        if key not in known:
            raise ConfigError(f"config.toml 有不認得的設定：{key}")
        number_types = (int,) if key == "retention_days" else (int, float)
        if isinstance(value, bool) or not isinstance(value, number_types) or value <= 0:
            kind = "整數" if key == "retention_days" else "數字"
            raise ConfigError(f"config.toml 的 {key} 必須是大於 0 的{kind}")
    return Settings(**raw)
