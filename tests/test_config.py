import pytest

from p1s_monitor.config import ConfigError, Settings, load_config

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
