"""讀取並檢查 .env 與 config.toml，以及修改 config.toml。"""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

from dotenv import dotenv_values

from .i18n import DEFAULT_LANGUAGE, LANGUAGES, tr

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
    language: str = DEFAULT_LANGUAGE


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
        raise ConfigError(tr("config.toml 格式錯誤：{reason}", reason=err)) from None
    known = {f.name for f in fields(Settings)}
    for key, value in raw.items():
        if key not in known:
            raise ConfigError(tr("config.toml 有不認得的設定：{key}", key=key))
        if key == "language":
            if value not in list(LANGUAGES):
                codes = " / ".join(LANGUAGES)
                raise ConfigError(tr("config.toml 的 language 必須是 {codes}", codes=codes))
            continue
        whole = key == "retention_days"
        if isinstance(value, bool) or not isinstance(value, int if whole else (int, float)) or value <= 0:
            if whole:
                raise ConfigError(tr("config.toml 的 {key} 必須是大於 0 的整數", key=key))
            raise ConfigError(tr("config.toml 的 {key} 必須是大於 0 的數字", key=key))
    return Settings(**raw)


def update_setting(path: Path, key: str, value: float) -> Settings:
    """修改 config.toml 的一項設定並保留其他內容；失敗時檔案不變。回傳檔案中的所有設定。"""
    limit = LIMITS.get(key)
    if limit is None:
        raise ConfigError(tr("不認得的設定：{key}", key=key))
    if not limit.low <= value <= limit.high:
        label = tr(limit.label)
        raise ConfigError(tr("{label}必須介於 {low:g}～{high:g}", label=label, low=limit.low, high=limit.high))
    if key == "retention_days" and value != int(value):
        raise ConfigError(tr("{label}必須是整數", label=tr(limit.label)))
    value = round(value, 3)
    return _update(path, key, value, f"{value:g}")


def update_language(path: Path, code: str) -> Settings:
    if code not in LANGUAGES:
        raise ConfigError(tr("不支援的語言：{code}", code=code))
    return _update(path, "language", code, f'"{code}"')


def _update(path: Path, key: str, value: object, line: str) -> Settings:
    example = path.with_name("config.example.toml")
    source = path if path.exists() else example  # 第一次修改時由範例檔建立，保留說明
    try:
        text = source.read_bytes().decode("utf-8-sig") if source.exists() else ""
        pattern = rf"^([ \t]*{key}[ \t]*=[ \t]*)[^#\r\n]*?([ \t]*(?:#[^\r\n]*)?\r?)$"
        text, found = re.subn(pattern, rf"\g<1>{line}\g<2>", text, flags=re.MULTILINE)
        if not found:
            newline = "\r\n" if "\r\n" in text else "\n"
            text += (newline if text and not text.endswith("\n") else "") + f"{key} = {line}{newline}"
        settings = _parse_settings(text)
        if getattr(settings, key) != value:
            raise ConfigError(tr("無法修改 config.toml，請直接編輯檔案"))
        _replace(path, text)
    except UnicodeDecodeError:
        raise ConfigError(tr("config.toml 不是 UTF-8 編碼")) from None
    except OSError as err:
        reason = err.strerror or type(err).__name__
        raise ConfigError(tr("無法寫入 config.toml：{reason}", reason=reason)) from err
    return settings


def _replace(path: Path, text: str) -> None:
    """先寫到暫存檔再取代，避免寫到一半中斷時留下不完整的設定。"""
    partial = path.with_name(path.name + ".tmp")
    try:
        partial.write_bytes(text.encode("utf-8"))
        os.replace(partial, path)
    finally:
        partial.unlink(missing_ok=True)
