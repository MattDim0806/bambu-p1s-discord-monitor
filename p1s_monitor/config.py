"""讀取並檢查 .env 與 config.toml，以及修改 config.toml。"""

from __future__ import annotations

import os
import re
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
    alarm_threshold: float = 0.38
    sensitivity: float = 1.0
    realert_min: float = 10
    ignore_min: float = 30
    retention_days: int = 14
    dark_threshold: float = 25


@dataclass(frozen=True)
class Limit:
    label: str
    unit: str
    low: float
    high: float


# 從 Discord 修改時的範圍，避免誤設；手動編輯檔案只要求大於 0
LIMITS = {
    "snapshot_interval_min": Limit("截圖間隔", "分鐘", 1, 240),
    "alarm_threshold": Limit("警報分數門檻", "", 0.2, 0.75),
    "sensitivity": Limit("偵測靈敏度", "", 0.1, 3),
    "realert_min": Limit("警報再提醒間隔", "分鐘", 1, 240),
    "ignore_min": Limit("忽略後安靜時間", "分鐘", 1, 1440),
    "retention_days": Limit("警報圖片保留", "天", 1, 365),
    "dark_threshold": Limit("畫面過暗門檻", "", 1, 100),
}


@dataclass(frozen=True)
class Config:
    secrets: Secrets
    settings: Settings
    data_dir: Path

    @property
    def settings_path(self) -> Path:
        return self.data_dir.parent / "config.toml"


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
    return _parse_settings(path.read_text(encoding="utf-8-sig")) if path.exists() else Settings()


def _parse_settings(text: str) -> Settings:
    try:
        raw = tomllib.loads(text)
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


def update_setting(path: Path, key: str, value: float) -> Settings:
    """修改 config.toml 的一項設定並保留其他內容；失敗時檔案不變。回傳檔案中的所有設定。"""
    limit = LIMITS.get(key)
    if limit is None:
        raise ConfigError(f"不認得的設定：{key}")
    if not limit.low <= value <= limit.high:
        raise ConfigError(f"{limit.label}必須介於 {limit.low:g}～{limit.high:g}")
    if key == "retention_days" and value != int(value):
        raise ConfigError(f"{limit.label}必須是整數")
    value = round(value, 3)
    line = f"{value:g}"
    try:
        text = path.read_bytes().decode("utf-8-sig") if path.exists() else ""
        pattern = rf"^([ \t]*{key}[ \t]*=[ \t]*)[^#\r\n]*?([ \t]*(?:#[^\r\n]*)?\r?)$"
        text, found = re.subn(pattern, rf"\g<1>{line}\g<2>", text, flags=re.MULTILINE)
        if not found:
            newline = "\r\n" if "\r\n" in text else "\n"
            text += (newline if text and not text.endswith("\n") else "") + f"{key} = {line}{newline}"
        settings = _parse_settings(text)
        if getattr(settings, key) != value:
            raise ConfigError("無法修改 config.toml，請直接編輯檔案")
        _replace(path, text)
    except UnicodeDecodeError:
        raise ConfigError("config.toml 不是 UTF-8 編碼") from None
    except OSError as err:
        raise ConfigError(f"無法寫入 config.toml：{err.strerror or type(err).__name__}") from err
    return settings


def _replace(path: Path, text: str) -> None:
    """先寫到暫存檔再取代，避免寫到一半中斷時留下不完整的設定。"""
    partial = path.with_name(path.name + ".tmp")
    try:
        partial.write_bytes(text.encode("utf-8"))
        os.replace(partial, path)
    finally:
        partial.unlink(missing_ok=True)
