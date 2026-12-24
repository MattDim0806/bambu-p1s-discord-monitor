from dataclasses import fields
from pathlib import Path

import pytest

from p1s_monitor.config import LIMITS, ConfigError, Settings, load_config, update_language, update_setting

EXAMPLE = Path(__file__).parents[1] / "config.example.toml"
FULL = {
    "PRINTER_IP": "192.0.2.10",
    "PRINTER_SERIAL": "01P00TEST",
    "PRINTER_ACCESS_CODE": "code-secret",
    "DISCORD_TOKEN": "token-secret",
    "DISCORD_CHANNEL_ID": "99",
    "DISCORD_ALLOWED_USER_IDS": "1, 2",
}


def write_env(root, values):
    (root / ".env").write_text("\n".join(f"{k}={v}" for k, v in values.items()), encoding="utf-8")


def test_loads_values(tmp_path):
    write_env(tmp_path, FULL)
    cfg = load_config(tmp_path)
    assert cfg.secrets.printer_ip == "192.0.2.10"
    assert cfg.secrets.channel_id == 99
    assert cfg.secrets.allowed_user_ids == (1, 2)
    assert cfg.settings == Settings()
    assert cfg.data_dir == tmp_path / "data"


def test_reads_settings_file(tmp_path):
    write_env(tmp_path, FULL)
    (tmp_path / "config.toml").write_text("snapshot_interval_min = 5\n", encoding="utf-8")
    assert load_config(tmp_path).settings.snapshot_interval_min == 5


def test_lists_every_missing_key(tmp_path):
    write_env(tmp_path, {"PRINTER_IP": "192.0.2.10"})
    with pytest.raises(ConfigError) as err:
        load_config(tmp_path)
    for key in FULL.keys() - {"PRINTER_IP"}:
        assert key in str(err.value)


def test_missing_env_file(tmp_path):
    with pytest.raises(ConfigError, match="PRINTER_IP"):
        load_config(tmp_path)


def test_check_without_discord(tmp_path):
    write_env(tmp_path, {k: v for k, v in FULL.items() if k.startswith("PRINTER")})
    cfg = load_config(tmp_path, require_discord=False)
    assert cfg.secrets.discord_token == ""
    assert cfg.secrets.allowed_user_ids == ()


@pytest.mark.parametrize("key", ["DISCORD_CHANNEL_ID", "DISCORD_ALLOWED_USER_IDS"])
def test_rejects_non_numeric_ids(tmp_path, key):
    write_env(tmp_path, FULL | {key: "abc"})
    with pytest.raises(ConfigError, match=key):
        load_config(tmp_path)


@pytest.mark.parametrize(
    "text,key",
    [
        ("sensitivity = 0", "sensitivity"),
        ("sensitivity = true", "sensitivity"),
        ('realert_min = "ten"', "realert_min"),
        ("retention_days = 1.5", "retention_days"),
        ("typo_key = 1", "typo_key"),
        ('language = "fr"', "language"),
        ("language = [1]", "language"),
        ("language = 1", "language"),
        ("not toml at all", "config.toml"),
    ],
)
def test_rejects_bad_settings(tmp_path, text, key):
    write_env(tmp_path, FULL)
    (tmp_path / "config.toml").write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match=key):
        load_config(tmp_path)


def test_repr_hides_secrets(tmp_path):
    write_env(tmp_path, FULL)
    text = repr(load_config(tmp_path))
    assert "code-secret" not in text
    assert "token-secret" not in text


def test_every_setting_can_be_changed():
    assert LIMITS.keys() == {f.name for f in fields(Settings)} - {"language"}
    for key, limit in LIMITS.items():
        assert limit.low <= getattr(Settings(), key) <= limit.high


def test_default_threshold_matches_previous_behaviour():
    assert Settings().alarm_threshold == 0.38


def test_update_keeps_comments_and_other_lines(tmp_path):
    path = tmp_path / "config.toml"
    path.write_bytes("# 說明\r\nsnapshot_interval_min = 15  # 分鐘\r\nsensitivity = 1.2\r\n".encode())
    settings = update_setting(path, "snapshot_interval_min", 5.0)
    assert settings == Settings(snapshot_interval_min=5, sensitivity=1.2)
    assert path.read_bytes().decode() == "# 說明\r\nsnapshot_interval_min = 5  # 分鐘\r\nsensitivity = 1.2\r\n"
    assert [p.name for p in tmp_path.iterdir()] == ["config.toml"]


@pytest.mark.parametrize("before", [None, "", "sensitivity = 1.2", "# alarm_threshold = 0.6\n"])
def test_update_adds_missing_setting(tmp_path, before):
    path = tmp_path / "config.toml"
    if before is not None:
        path.write_text(before, encoding="utf-8")
    assert update_setting(path, "alarm_threshold", 0.5).alarm_threshold == 0.5
    text = path.read_text(encoding="utf-8")
    assert text.endswith("alarm_threshold = 0.5\n") and text.startswith(before or "")


def test_shipped_config_can_be_updated(tmp_path):
    path = tmp_path / "config.toml"
    path.write_bytes(EXAMPLE.read_bytes())
    for key, limit in LIMITS.items():
        assert getattr(update_setting(path, key, limit.high), key) == limit.high
    assert isinstance(update_setting(path, "retention_days", 7.0).retention_days, int)


@pytest.mark.parametrize(
    "key,value",
    [("snapshot_interval_min", 0), ("snapshot_interval_min", 241), ("alarm_threshold", 0.1),
     ("alarm_threshold", float("nan")), ("retention_days", 1.5), ("printer_ip", 1)],
)
def test_update_rejects_bad_value(tmp_path, key, value):
    path = tmp_path / "config.toml"
    path.write_text("sensitivity = 1.2\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        update_setting(path, key, value)
    assert path.read_text(encoding="utf-8") == "sensitivity = 1.2\n"


@pytest.mark.parametrize("text", ["not toml at all", '"sensitivity" = 1.2\n', "typo_key = 1\n"])
def test_update_never_damages_a_file_it_cannot_edit(tmp_path, text):
    path = tmp_path / "config.toml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError):
        update_setting(path, "sensitivity", 0.8)
    assert path.read_text(encoding="utf-8") == text


def test_update_reports_unwritable_file(tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    path.write_text("sensitivity = 1.2\n", encoding="utf-8")

    def fail(*_):
        raise PermissionError("locked")

    monkeypatch.setattr("os.replace", fail)
    with pytest.raises(ConfigError, match="無法寫入"):
        update_setting(path, "sensitivity", 0.8)
    assert [p.name for p in tmp_path.iterdir()] == ["config.toml"]


def test_language_is_saved_and_loaded(tmp_path):
    write_env(tmp_path, FULL)
    path = tmp_path / "config.toml"
    path.write_text("sensitivity = 1.2  # 註解\n", encoding="utf-8")
    assert load_config(tmp_path).settings.language == "zh-TW"
    assert update_language(path, "en") == Settings(sensitivity=1.2, language="en")
    assert update_language(path, "zh-TW").language == "zh-TW"
    update_language(path, "en")
    assert path.read_text(encoding="utf-8") == 'sensitivity = 1.2  # 註解\nlanguage = "en"\n'
    assert load_config(tmp_path).settings.language == "en"


def test_unknown_language_is_rejected(tmp_path):
    with pytest.raises(ConfigError):
        update_language(tmp_path / "config.toml", "fr")
    assert not (tmp_path / "config.toml").exists()


def test_example_matches_defaults(tmp_path):
    """沒有 config.toml 時使用程式的預設值，必須與範例檔一致。"""
    write_env(tmp_path, FULL)
    text = EXAMPLE.read_text(encoding="utf-8")
    (tmp_path / "config.toml").write_text(text, encoding="utf-8")
    assert load_config(tmp_path).settings == Settings()
    assert all(f"\n{f.name} = " in "\n" + text for f in fields(Settings))


def test_first_change_starts_from_example(tmp_path):
    example = tmp_path / "config.example.toml"
    example.write_bytes(EXAMPLE.read_bytes())
    update_setting(tmp_path / "config.toml", "snapshot_interval_min", 20)
    text = (tmp_path / "config.toml").read_text(encoding="utf-8")
    assert text == EXAMPLE.read_text(encoding="utf-8").replace("snapshot_interval_min = 15", "snapshot_interval_min = 20")
    assert example.read_bytes() == EXAMPLE.read_bytes()
