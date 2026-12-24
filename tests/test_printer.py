import json
import struct
import time
from types import SimpleNamespace

import pytest
from paho.mqtt.enums import CallbackAPIVersion
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.reasoncodes import ReasonCode
from test_state import FULL
from tls_helper import SERIAL, TlsServer, make_certs

from p1s_monitor import printer
from p1s_monitor.config import Secrets
from p1s_monitor.printer import Link, PrinterClient, PushallThrottle
from p1s_monitor.tls import make_context

SECRETS = Secrets("192.0.2.10", "SERIAL1", "code", "", 0, ())


class FakePaho:
    def __init__(self, api, *args, **kwargs):
        assert api is CallbackAPIVersion.VERSION2
        self.connected = False
        self.published, self.subscribed = [], []

    def username_pw_set(self, user, password):
        self.credentials = (user, password)

    def tls_set_context(self, context):
        self.context = context

    def reconnect_delay_set(self, low, high):
        self.delays = (low, high)

    def connect_async(self, host, port, keepalive):
        self.address = (host, port, keepalive)

    def loop_start(self): ...
    def loop_stop(self): ...
    def disconnect(self): ...

    def is_connected(self):
        return self.connected

    def subscribe(self, topic):
        self.subscribed.append(topic)

    def publish(self, topic, payload, qos=0):
        self.published.append((topic, json.loads(payload), qos))
        return SimpleNamespace(rc=0)


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setattr(printer.mqtt, "Client", FakePaho)
    statuses, links = [], []
    client = PrinterClient(SECRETS, object(), statuses.append, links.append)
    client.start()
    yield client, client._client, statuses, links
    client.stop()


def connect(fake, code="Success"):
    fake.connected = code == "Success"
    fake.on_connect(fake, None, None, ReasonCode(PacketTypes.CONNACK, code), None)


def test_connection_settings(setup):
    _, fake, _, _ = setup
    assert fake.credentials == ("bblp", "code")
    assert fake.address == ("192.0.2.10", 8883, 30)
    assert fake.delays == (2, 60)


def test_connect_subscribes_and_requests_full_state(setup):
    _, fake, _, links = setup
    connect(fake)
    assert links == [Link.CONNECTED]
    assert fake.subscribed == ["device/SERIAL1/report"]
    topic, payload, _ = fake.published[0]
    assert topic == "device/SERIAL1/request"
    assert payload["pushing"]["command"] == "pushall"
    assert (payload["pushing"]["version"], payload["pushing"]["push_target"]) == (1, 1)


def test_quick_reconnect_does_not_repeat_pushall(setup):
    _, fake, _, _ = setup
    connect(fake)
    connect(fake)
    assert len(fake.published) == 1


def test_auth_failure_reported(setup):
    _, fake, _, links = setup
    connect(fake, "Not authorized")
    assert links == [Link.AUTH_FAILED]
    assert fake.subscribed == []


def test_disconnect_reported(setup):
    _, fake, _, links = setup
    connect(fake)
    fake.on_disconnect(fake, None, None, None, None)
    assert links[-1] is Link.DISCONNECTED


def test_messages_become_status(setup):
    _, fake, statuses, _ = setup
    report(fake, FULL)
    assert statuses[0].gcode_state == "RUNNING"


def report(fake, content):
    fake.on_message(fake, None, SimpleNamespace(payload=json.dumps(content).encode()))


def test_changes_are_withheld_until_full_state_after_reconnect(setup):
    _, fake, statuses, _ = setup
    connect(fake)
    report(fake, FULL)
    fake.on_disconnect(fake, None, None, None, None)
    connect(fake)
    report(fake, {"print": {"mc_percent": 43}})
    assert len(statuses) == 1
    report(fake, FULL)
    assert len(statuses) == 2


def test_refresh_respects_throttle(setup, monkeypatch):
    client, fake, _, _ = setup
    client.refresh()
    assert fake.published == []
    connect(fake)
    client.refresh()
    assert len(fake.published) == 1
    client._throttle._last -= 301
    client.refresh()
    assert len(fake.published) == 2


def test_malformed_json_is_ignored(setup):
    _, fake, statuses, _ = setup
    for payload in (b"{", b"\xff\xfe", b"null"):
        fake.on_message(fake, None, SimpleNamespace(payload=payload))
    assert statuses == []


def test_pause_payload(setup):
    client, fake, _, _ = setup
    connect(fake)
    fake.published.clear()
    assert client.send_pause() is True
    topic, payload, qos = fake.published[0]
    assert (topic, qos) == ("device/SERIAL1/request", 0)
    assert payload["print"]["command"] == "pause"
    assert payload["print"]["param"] == ""


def test_resume_payload(setup):
    client, fake, _, _ = setup
    assert client.send_resume() is False
    connect(fake)
    fake.published.clear()
    assert client.send_resume() is True
    topic, payload, qos = fake.published[0]
    assert (topic, qos) == ("device/SERIAL1/request", 0)
    assert payload == {"print": {"sequence_id": "0", "command": "resume", "param": ""}}


def test_pause_while_offline_is_not_queued(setup):
    client, fake, _, _ = setup
    assert client.send_pause() is False
    assert fake.published == []


def test_pushall_throttle():
    now = [1000.0]
    throttle = PushallThrottle(lambda: now[0])
    assert throttle.delay() == 0
    throttle.mark()
    now[0] += 100
    assert throttle.delay() == 200
    now[0] += 201
    assert throttle.delay() == 0


class Broker:
    """極簡 MQTT 伺服器：接受登入與訂閱，但從不確認收到的訊息。"""

    def __init__(self):
        self.published = []

    def __call__(self, conn):
        self.published.append([])
        while True:
            kind = self._read(conn, 1)[0]
            size = shift = 0
            while True:
                byte = self._read(conn, 1)[0]
                size |= (byte & 127) << shift
                shift += 7
                if byte < 128:
                    break
            body = self._read(conn, size)
            if kind >> 4 == 1:
                conn.sendall(bytes([0x20, 2, 0, 0]))
            elif kind >> 4 == 8:
                conn.sendall(bytes([0x90, 3]) + body[:2] + b"\0")
            elif kind >> 4 == 3:
                topic = struct.unpack(">H", body[:2])[0]
                payload = body[2 + topic + (2 if kind & 6 else 0):]
                self.published[-1].append(next(iter(json.loads(payload).values()))["command"])
                if self.published[-1][-1] == "pause":
                    return  # 收到暫停後立刻斷線

    @staticmethod
    def _read(conn, size):
        data = b""
        while len(data) < size:
            chunk = conn.recv(size - len(data))
            if not chunk:
                raise ConnectionError
            data += chunk
        return data


def test_pause_is_never_resent_after_reconnect(tmp_path, monkeypatch):
    ca, server = make_certs(tmp_path)
    broker = Broker()
    with TlsServer(server, broker, broker) as srv:
        monkeypatch.setattr(printer, "PORT", srv.port)
        links = []
        secrets = Secrets("127.0.0.1", SERIAL, "code", "", 0, ())
        client = PrinterClient(secrets, make_context(SERIAL, ca), lambda s: None, links.append)
        client._client.reconnect_delay_set(0.05, 0.05)
        client.start()
        wait_for(lambda: links.count(Link.CONNECTED) == 1)
        assert client.send_pause()
        wait_for(lambda: links.count(Link.CONNECTED) == 2)
        time.sleep(0.3)
        client.stop()
    assert broker.published[0].count("pause") == 1
    assert "pause" not in broker.published[1]


def wait_for(condition):
    deadline = time.monotonic() + 10
    while not condition():
        assert time.monotonic() < deadline, "逾時"
        time.sleep(0.01)
