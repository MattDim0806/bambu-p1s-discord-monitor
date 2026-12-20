"""將印表機的 MQTT 回報合併成目前狀態。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class PrinterStatus:
    gcode_state: str
    job_name: str
    start_time: str
    percent: int
    layer: int
    total_layers: int
    remaining_min: int
    nozzle: float
    nozzle_target: float
    bed: float
    bed_target: float
    print_error: int


_FIELDS: dict[str, Callable[[Any], Any]] = {
    "gcode_state": str,
    "subtask_name": str,
    "gcode_file": str,
    "gcode_start_time": str,
    "mc_percent": int,
    "layer_num": int,
    "total_layer_num": int,
    "mc_remaining_time": int,
    "nozzle_temper": float,
    "nozzle_target_temper": float,
    "bed_temper": float,
    "bed_target_temper": float,
    "print_error": int,
}
# 並非每個韌體都會回報這兩項
_REQUIRED = _FIELDS.keys() - {"gcode_start_time", "gcode_file"}


class StateMerger:
    """P1 系列只回報有變動的欄位，所以要逐筆累積；收到過完整狀態後才會輸出。"""

    def __init__(self) -> None:
        self._values: dict[str, Any] = {}

    def reset(self) -> None:
        """斷線期間的變動不會補送，重連後必須重新取得完整狀態。"""
        self._values.clear()

    def apply(self, report: Any) -> PrinterStatus | None:
        data = report.get("print") if isinstance(report, dict) else None
        if not isinstance(data, dict) or data.get("command", "push_status") != "push_status":
            return None
        for key, convert in _FIELDS.items():
            if data.get(key) is not None:
                try:
                    self._values[key] = convert(data[key])
                except (TypeError, ValueError, OverflowError):
                    pass  # 保留前一個有效值
        if not _REQUIRED <= self._values.keys():
            return None
        value = self._values.get
        return PrinterStatus(
            gcode_state=value("gcode_state"),
            job_name=value("subtask_name") or value("gcode_file", ""),
            start_time=value("gcode_start_time", ""),
            percent=value("mc_percent"),
            layer=value("layer_num"),
            total_layers=value("total_layer_num"),
            remaining_min=value("mc_remaining_time"),
            nozzle=value("nozzle_temper"),
            nozzle_target=value("nozzle_target_temper"),
            bed=value("bed_temper"),
            bed_target=value("bed_target_temper"),
            print_error=value("print_error"),
        )
