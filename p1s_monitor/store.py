"""把列印紀錄、偵測基準與警報圖片存在本機。"""

from __future__ import annotations

import json
import logging
import math
import os
import time
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .alarm import Baseline
from .events import Job

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Saved:
    job: Job | None = None
    baseline: Baseline = field(default_factory=Baseline)


_TYPES = {"str": str, "float": (int, float), "int": int, "bool": bool}


def _build(cls, data):
    """依欄位型別嚴格重建；不符就視為檔案損壞。"""
    result = cls(**data)
    for item in fields(cls):
        value = getattr(result, item.name)
        if not isinstance(value, _TYPES[item.type]) or (item.type != "bool" and isinstance(value, bool)):
            raise TypeError(item.name)
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(item.name)
    return result


class Store:
    def __init__(self, data_dir: Path) -> None:
        self._path = data_dir / "state.json"
        self._alerts = data_dir / "alerts"

    def load(self) -> Saved:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            job = raw["job"]
            return Saved(_build(Job, job) if job is not None else None, _build(Baseline, raw["baseline"]))
        except FileNotFoundError:
            return Saved()
        except (ValueError, TypeError, KeyError) as err:
            log.warning("狀態檔損壞，改用預設狀態：%s", err)
            os.replace(self._path, self._path.with_name("state.corrupt.json"))
            return Saved()

    def save(self, saved: Saved) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8") as file:
            json.dump(asdict(saved), file, ensure_ascii=False)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, self._path)

    def save_alert(self, job_id: str, jpeg: bytes, score: float, at: float) -> Path:
        self._alerts.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(at))
        path = self._alerts / f"{stamp}_{job_id}_{score:.2f}.jpg"
        path.write_bytes(jpeg)
        return path

    def purge_alerts(self, retention_days: int, now: float) -> int:
        removed = 0
        for path in self._alerts.glob("*.jpg"):
            if path.stat().st_mtime < now - retention_days * 86400:
                path.unlink()
                removed += 1
        return removed
