"""累積多張畫面的偵測結果，決定是否發出炒麵警報。

分數公式與參數參考 Obico 伺服器的 backend/lib/prediction.py（AGPL-3.0）：
https://github.com/TheSpaghettiDetective/obico-server
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

EWM_ALPHA = 2 / (12 + 1)
SHORT_WINDOW = 310
LONG_WINDOW = 7200
SAFE_FRAMES = 30
THRESHOLD_LOW = 0.38
THRESHOLD_HIGH = 0.78
SHORT_MULTIPLE = 3.8


@dataclass(frozen=True)
class Baseline:
    """這台鏡頭平時的誤判程度，跨列印保留。

    預設值不可為 0：從零累積時，一開始就持續失敗會被當成正常。
    """

    long_mean: float = 0.02
    frames: int = LONG_WINDOW


def _rolling(value: float, mean: float, count: int, window: int) -> float:
    return mean + (value - mean) / (window if window <= count else count + 1)


class AlarmEvaluator:
    def __init__(
        self, sensitivity: float, baseline: Baseline, threshold: float = THRESHOLD_LOW
    ) -> None:
        self.sensitivity, self.threshold = sensitivity, threshold  # 列印中可以修改
        self.baseline = baseline
        self.new_job()

    def new_job(self) -> None:
        self._frames, self._ewm, self._short = 0, 0.0, 0.0

    def update(self, confidences: list[float]) -> tuple[float, bool]:
        value = sum(confidences)
        self._frames += 1
        self._ewm = value * EWM_ALPHA + self._ewm * (1 - EWM_ALPHA)
        self._short = _rolling(value, self._short, self._frames, SHORT_WINDOW)
        frames = self.baseline.frames + 1
        long = _rolling(value, self.baseline.long_mean, frames, LONG_WINDOW)
        self.baseline = Baseline(long, frames)
        score = (self._ewm - long) * self.sensitivity
        failing = (
            self._frames >= SAFE_FRAMES
            and score >= self.threshold
            and (score > THRESHOLD_HIGH or score > (self._short - long) * SHORT_MULTIPLE)
        )
        return score, failing


class AlertPolicy:
    """控制同一次列印多久提醒一次。"""

    def __init__(self, realert_s: float, ignore_s: float, clock: Callable[[], float]) -> None:
        self._clock = clock
        self.configure(realert_s, ignore_s)
        self._quiet_until: dict[str, float] = {}

    def configure(self, realert_s: float, ignore_s: float) -> None:
        """從下一次提醒或忽略起生效，已經開始的安靜時間不變。"""
        self._realert_s, self._ignore_s = realert_s, ignore_s

    def should_alert(self, job_id: str, failing: bool) -> bool:
        now = self._clock()
        if not failing or now < self._quiet_until.get(job_id, now):
            return False
        self._quiet_until[job_id] = now + self._realert_s
        return True

    def ignore(self, job_id: str) -> None:
        self._quiet_until[job_id] = self._clock() + self._ignore_s
