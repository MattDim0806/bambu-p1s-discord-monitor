from types import SimpleNamespace

import discord
import pytest

from p1s_monitor import __main__ as cli
from p1s_monitor import check
from p1s_monitor.camera import Frame
from p1s_monitor.printer import Link
from p1s_monitor.state import PrinterStatus

STATUS = PrinterStatus("RUNNING", "benchy", "0", 42, 87, 210, 63, 220.0, 220.0, 55.0, 55.0, 0)


class FakePrinter:
    link, status, pauses = Link.CONNECTED, STATUS, 0

    def __init__(self, secrets, context, on_status, on_link):
        self._on_status, self._on_link = on_status, on_link

    def start(self):
        self._on_link(self.link)
        if self.status:
            self._on_status(self.status)

    def stop(self): ...

    def send_pause(self):
        type(self).pauses += 1


class FakeCamera:
    latest = Frame(b"\xff\xd8image\xff\xd9", 0.0)

    def __init__(self, ip, code, context): ...
    def start(self): ...
    def stop(self): ...


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text(
        "PRINTER_IP=192.0.2.10\nPRINTER_SERIAL=SERIAL1\nPRINTER_ACCESS_CODE=code-secret\n", encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(check, "PrinterClient", FakePrinter)
    monkeypatch.setattr(check, "CameraClient", FakeCamera)
    monkeypatch.setattr(check, "probe_tls", lambda *a: None)
    monkeypatch.setattr(check, "TIMEOUT_S", 0.05)
    return tmp_path


def test_check_passes(project, capsys):
    assert cli.main(["check"]) == 0
    out = capsys.readouterr().out
    assert "RUNNING" in out and "220" in out
    assert (project / "data" / "check.jpg").read_bytes() == FakeCamera.latest.jpeg


def test_check_reports_each_item(project, capsys, monkeypatch):
    monkeypatch.setattr(FakePrinter, "link", Link.AUTH_FAILED)
    monkeypatch.setattr(FakePrinter, "status", None)
    assert cli.main(["check"]) == 1
    out = capsys.readouterr().out
    assert "存取碼" in out
    assert (project / "data" / "check.jpg").exists()


def test_silent_printer_and_camera_fail(project, monkeypatch):
    monkeypatch.setattr(FakePrinter, "status", None)
    monkeypatch.setattr(FakeCamera, "latest", None)
    assert cli.main(["check"]) == 1


def test_tls_error_is_explained(project, capsys, monkeypatch):
    monkeypatch.setattr(check, "probe_tls", lambda *a: "憑證驗證失敗：測試")
    assert cli.main(["check"]) == 1
    assert capsys.readouterr().out.count("憑證驗證失敗：測試") == 2


def test_check_never_pauses(project):
    cli.main(["check"])
    assert FakePrinter.pauses == 0


def test_output_hides_secrets(project, capsys):
    cli.main(["check"])
    captured = capsys.readouterr()
    assert "code-secret" not in captured.out + captured.err


def test_config_error_is_friendly(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["check"]) == 2
    assert "PRINTER_IP" in capsys.readouterr().err


def test_unset_parts_are_not_failures(project, capsys):
    assert cli.main(["check"]) == 0
    out = capsys.readouterr().out
    assert out.count("[尚未設定]") == 2
    assert "install-model" in out and "DISCORD_TOKEN" in out


DISCORD_ENV = "DISCORD_TOKEN=token-secret\nDISCORD_CHANNEL_ID=99\nDISCORD_ALLOWED_USER_IDS=1\n"


@pytest.mark.parametrize(
    "error,code,text",
    [
        (None, 0, "#prints"),
        (discord.LoginFailure("token-secret"), 1, "token"),
        (discord.NotFound(SimpleNamespace(status=404, reason="x"), "x"), 1, "頻道"),
        (OSError("offline"), 1, "連線"),
    ],
)
def test_discord_check(project, capsys, monkeypatch, error, code, text):
    with (project / ".env").open("a", encoding="utf-8") as file:
        file.write(DISCORD_ENV)

    async def lookup(secrets):
        if error:
            raise error
        return "prints"

    monkeypatch.setattr(check, "_lookup_channel", lookup)
    assert cli.main(["check"]) == code
    out = capsys.readouterr().out
    assert text in out and "token-secret" not in out
