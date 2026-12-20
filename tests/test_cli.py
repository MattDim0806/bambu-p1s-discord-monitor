import logging

import discord
import pytest

from p1s_monitor import __main__ as cli
from p1s_monitor.app import InstanceLock

ENV = (
    "PRINTER_IP=192.0.2.10\nPRINTER_SERIAL=S\nPRINTER_ACCESS_CODE=code-secret\n"
    "DISCORD_TOKEN=token-secret\nDISCORD_CHANNEL_ID=9\nDISCORD_ALLOWED_USER_IDS=1\n"
)


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text(ENV, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.stderr", None)  # 與 pythonw 相同：只能靠記錄檔
    root = logging.getLogger()
    before, level = root.handlers[:], root.level
    yield tmp_path
    for handler in set(root.handlers) - set(before):
        root.removeHandler(handler)
        handler.close()
    root.setLevel(level)


def use_run(monkeypatch, error=None):
    async def run(cfg):
        if error:
            raise error

    monkeypatch.setattr(cli, "run", run)


def log_text(project):
    return (project / "data" / "logs" / "monitor.log").read_text(encoding="utf-8")


def test_run_starts(project, monkeypatch):
    use_run(monkeypatch)
    assert cli.main(["run"]) == 0


def test_second_run_explains(project, monkeypatch):
    use_run(monkeypatch, AssertionError("不應啟動"))
    with InstanceLock(project / "data" / "monitor.lock"):
        assert cli.main(["run"]) == 3
    assert "已在執行" in log_text(project)


def test_bad_token_explained(project, monkeypatch):
    use_run(monkeypatch, discord.LoginFailure("token-secret"))
    assert cli.main(["run"]) == 2
    assert "DISCORD_TOKEN" in log_text(project) and "token-secret" not in log_text(project)


def test_crash_is_logged_without_secrets(project, monkeypatch):
    use_run(monkeypatch, RuntimeError("boom code-secret"))
    assert cli.main(["run"]) == 1
    assert "boom ***" in log_text(project) and "code-secret" not in log_text(project)


def test_config_errors_are_logged(project):
    (project / "config.toml").write_text("typo_key = 1", encoding="utf-8")
    assert cli.main(["run"]) == 2
    assert "typo_key" in log_text(project)


def test_run_requires_discord_settings(project):
    (project / ".env").write_text(ENV.split("DISCORD")[0], encoding="utf-8")
    assert cli.main(["run"]) == 2
    assert "DISCORD_TOKEN" in log_text(project)
