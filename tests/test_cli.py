import discord
import pytest

from p1s_monitor import __main__ as cli
from p1s_monitor.app import InstanceLock

ENV = (
    "PRINTER_IP=192.0.2.10\nPRINTER_SERIAL=S\nPRINTER_ACCESS_CODE=c\n"
    "DISCORD_TOKEN=token-secret\nDISCORD_CHANNEL_ID=9\nDISCORD_ALLOWED_USER_IDS=1\n"
)


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text(ENV, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "setup_logging", lambda *a: None)
    return tmp_path


def fake_run(error=None):
    async def run(cfg):
        if error:
            raise error

    return run


def test_run_starts(project, monkeypatch):
    monkeypatch.setattr(cli, "run", fake_run())
    assert cli.main(["run"]) == 0


def test_second_run_explains(project, monkeypatch, capsys):
    monkeypatch.setattr(cli, "run", fake_run(AssertionError("不應啟動")))
    with InstanceLock(project / "data" / "monitor.lock"):
        assert cli.main(["run"]) == 3
    assert "已在執行" in capsys.readouterr().err


def test_bad_token_explained(project, monkeypatch, capsys):
    monkeypatch.setattr(cli, "run", fake_run(discord.LoginFailure("token-secret")))
    assert cli.main(["run"]) == 2
    err = capsys.readouterr().err
    assert "token" in err and "token-secret" not in err


def test_run_requires_discord_settings(project, capsys):
    (project / ".env").write_text(ENV.split("DISCORD")[0], encoding="utf-8")
    assert cli.main(["run"]) == 2
    assert "DISCORD_TOKEN" in capsys.readouterr().err
