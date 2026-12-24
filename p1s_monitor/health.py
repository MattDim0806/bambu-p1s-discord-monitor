"""判斷哪些監控異常需要通知，避免短暫斷線洗版。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .i18n import tr

PRINTER = "印表機連線"
CAMERA = "鏡頭"
DETECTOR = "炒麵偵測"
BRIGHTNESS = "畫面亮度"


@dataclass(frozen=True)
class HealthChange:
    component: str
    ok: bool
    detail: str


@dataclass
class _Component:
    ok: bool
    detail: str
    since: float
    immediate: bool = False
    notified: bool = False


class HealthMonitor:
    def __init__(self, clock: Callable[[], float], grace_s: float = 120) -> None:
        self._clock, self._grace_s = clock, grace_s
        self._components: dict[str, _Component] = {}

    def set(self, component: str, ok: bool, detail: str = "", immediate: bool = False) -> None:
        item = self._components.setdefault(component, _Component(True, "", self._clock()))
        if ok != item.ok:
            item.ok, item.since, item.immediate, item.detail = ok, self._clock(), False, ""
        # 較明確的立即性原因（例如存取碼錯誤）不被後續的一般斷線蓋掉
        if immediate or not item.immediate:
            item.detail, item.immediate = detail, immediate

    def rearm(self) -> None:
        """新的列印開始時呼叫：仍未恢復的異常要再通知一次。"""
        for item in self._components.values():
            item.notified = item.notified and item.ok

    def forget(self, component: str) -> None:
        self._components.pop(component, None)

    def poll(self, job_active: bool) -> list[HealthChange]:
        changes = []
        for name, item in self._components.items():
            waited = job_active and self._clock() - item.since >= self._grace_s
            if not item.ok and not item.notified and (item.immediate or waited):
                item.notified = True
                changes.append(HealthChange(name, False, item.detail))
            elif item.ok and item.notified:
                item.notified = False
                changes.append(HealthChange(name, True, ""))
        return changes

    def summary(self) -> dict[str, str]:
        return {name: tr("正常") if item.ok else item.detail for name, item in self._components.items()}
