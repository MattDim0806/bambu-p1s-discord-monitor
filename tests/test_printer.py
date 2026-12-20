import json
from types import SimpleNamespace

import pytest
from paho.mqtt.enums import CallbackAPIVersion
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.reasoncodes import ReasonCode

from p1s_monitor import printer
from p1s_monitor.config import Secrets
from p1s_monitor.printer import Link, PrinterClient, PushallThrottle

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
    payload = json.dumps({"print": {"gcode_state": "RUNNING", "subtask_name": "a"}}).encode()
    fake.on_message(fake, None, SimpleNamespace(payload=payload))
    assert statuses[0].gcode_state == "RUNNING"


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
    assert (topic, qos) == ("device/SERIAL1/request", 1)
    assert payload["print"]["command"] == "pause"
    assert payload["print"]["param"] == ""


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
