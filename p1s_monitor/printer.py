"""印表機的 MQTT 連線。唯一會改變印表機動作的指令是暫停。"""

from __future__ import annotations

import json
import logging
import ssl
import threading
import time
from collections.abc import Callable
from enum import Enum, auto

import paho.mqtt.client as mqtt

from .config import Secrets
from .state import PrinterStatus, StateMerger

log = logging.getLogger(__name__)

PORT = 8883
_PUSHALL = {"pushing": {"sequence_id": "0", "command": "pushall", "version": 1, "push_target": 1}}
_PAUSE = {"print": {"sequence_id": "0", "command": "pause", "param": ""}}
_RESUME = {"print": {"sequence_id": "0", "command": "resume", "param": ""}}
_AUTH_ERRORS = {"Bad user name or password", "Not authorized"}


class Link(Enum):
    CONNECTED = auto()
    DISCONNECTED = auto()
    AUTH_FAILED = auto()


class PushallThrottle:
    """完整狀態要求過於頻繁會拖慢 P1 系列。"""

    def __init__(self, clock: Callable[[], float], min_interval: float = 300) -> None:
        self._clock, self._min_interval = clock, min_interval
        self._last: float | None = None

    def delay(self) -> float:
        if self._last is None:
            return 0
        return max(0, self._last + self._min_interval - self._clock())

    def mark(self) -> None:
        self._last = self._clock()


class PrinterClient:
    """回呼函式會在 MQTT 的背景執行緒中執行。

    每次連線後，要等收到完整狀態才會開始呼叫 on_status。
    """

    def __init__(
        self,
        secrets: Secrets,
        context: ssl.SSLContext,
        on_status: Callable[[PrinterStatus], None],
        on_link: Callable[[Link], None],
    ) -> None:
        self._ip = secrets.printer_ip
        self._report = f"device/{secrets.printer_serial}/report"
        self._request = f"device/{secrets.printer_serial}/request"
        self._on_status, self._on_link = on_status, on_link
        self._merger = StateMerger()
        self._throttle = PushallThrottle(time.monotonic)
        self._timer: threading.Timer | None = None
        self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self._client.username_pw_set("bblp", secrets.access_code)
        self._client.tls_set_context(context)
        self._client.reconnect_delay_set(2, 60)
        self._client.on_connect = self._connected
        self._client.on_connect_fail = lambda *_: self._on_link(Link.DISCONNECTED)
        self._client.on_disconnect = self._disconnected
        self._client.on_message = self._message

    def start(self) -> None:
        self._client.connect_async(self._ip, PORT, 30)
        self._client.loop_start()

    def stop(self) -> None:
        self._cancel_timer()
        self._client.disconnect()
        self._client.loop_stop()

    def send_pause(self) -> bool:
        # 使用 QoS 0：QoS 1 未獲確認時，paho 每次重連都會重送，可能暫停到之後的列印。
        # 是否成功一律以印表機回報的狀態為準。
        return self._client.is_connected() and self._publish(_PAUSE)

    def send_resume(self) -> bool:
        """與暫停相同，只送一次。"""
        return self._client.is_connected() and self._publish(_RESUME)

    def refresh(self) -> None:
        """在頻率限制內重新要求完整狀態。"""
        if self._client.is_connected() and self._throttle.delay() <= 0:
            self._request_full_state()

    def _publish(self, payload: dict) -> bool:
        result = self._client.publish(self._request, json.dumps(payload), qos=0)
        return result.rc == mqtt.MQTT_ERR_SUCCESS

    def _connected(self, client, userdata, flags, reason, properties) -> None:
        if reason.is_failure:
            auth = reason.getName() in _AUTH_ERRORS
            log.warning("印表機拒絕連線：%s", reason)
            self._on_link(Link.AUTH_FAILED if auth else Link.DISCONNECTED)
            return
        self._merger.reset()
        client.subscribe(self._report)
        self._on_link(Link.CONNECTED)
        self._cancel_timer()
        delay = self._throttle.delay()
        if delay <= 0:
            self._request_full_state()
        else:
            self._timer = threading.Timer(delay, self._request_full_state)
            self._timer.daemon = True
            self._timer.start()

    def _request_full_state(self) -> None:
        if self._publish(_PUSHALL):
            self._throttle.mark()

    def _disconnected(self, client, userdata, flags, reason, properties) -> None:
        self._cancel_timer()
        self._on_link(Link.DISCONNECTED)

    def _cancel_timer(self) -> None:
        if self._timer:
            self._timer.cancel()
            self._timer = None

    def _message(self, client, userdata, message) -> None:
        try:
            report = json.loads(message.payload)
        except ValueError:  # 含 JSONDecodeError 與 UnicodeDecodeError
            log.warning("略過無法解析的 MQTT 訊息")
            return
        status = self._merger.apply(report)
        if status:
            self._on_status(status)
