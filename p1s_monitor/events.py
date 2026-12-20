"""比較前後狀態，判斷列印的開始、暫停與結束。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import Enum, auto

from .state import PrinterStatus

ACTIVE = {"RUNNING", "PAUSE"}
PREPARING = {"PREPARE", "SLICING"}


class EventKind(Enum):
    STARTED = auto()
    ADOPTED = auto()  # 程式啟動時已在列印
    PAUSED = auto()
    RESUMED = auto()
    FINISHED = auto()
    FAILED = auto()
    LOST = auto()  # 斷線或關閉期間結束，結果不明


@dataclass(frozen=True)
class Job:
    id: str
    name: str
    start_time: str
    began_at: float
    last_state: str
    adopted: bool = False


@dataclass(frozen=True)
class Event:
    kind: EventKind
    job: Job
    status: PrinterStatus


def is_printing(status: PrinterStatus) -> bool:
    return status.gcode_state == "RUNNING"


def should_analyze(status: PrinterStatus) -> bool:
    return is_printing(status) and status.layer >= 1


def _start(value: str) -> str:
    return "" if value == "0" else value


def _differs(job: Job, status: PrinterStatus) -> bool:
    """兩邊都有值且不同，才算確定是另一件。"""
    pairs = ((job.name, status.job_name), (_start(job.start_time), _start(status.start_time)))
    return any(old and new and old != new for old, new in pairs)


def _matches(job: Job, status: PrinterStatus) -> bool:
    return bool(job.name and status.job_name) and not _differs(job, status)


class JobTracker:
    def __init__(self, job: Job | None, clock: Callable[[], float], new_id: Callable[[], str]) -> None:
        self.job = job
        self._clock, self._new_id = clock, new_id
        self._first = True
        self._preparing = False

    def update(self, status: PrinterStatus) -> list[Event]:
        first, self._first = self._first, False
        state = status.gcode_state
        events: list[Event] = []

        def emit(kind: EventKind) -> None:
            events.append(Event(kind, self.job, status))

        if state in ACTIVE:
            self._preparing = False
            if self.job and (not _matches(self.job, status) if first else _differs(self.job, status)):
                emit(EventKind.LOST)
                self.job = None
            if first:
                self.job = self.job or self._new_job(status, adopted=True)
                emit(EventKind.ADOPTED)
            else:
                if not self.job:
                    self.job = self._new_job(status)
                    emit(EventKind.STARTED)
                if state != self.job.last_state:
                    emit(EventKind.PAUSED if state == "PAUSE" else EventKind.RESUMED)
            self.job = replace(
                self.job,
                name=status.job_name or self.job.name,
                start_time=_start(status.start_time) or self.job.start_time,
                last_state=state,
            )
        elif state in ("FINISH", "FAILED"):
            if self.job:
                known = not first or _matches(self.job, status)
                ended = EventKind.FINISHED if state == "FINISH" else EventKind.FAILED
                emit(ended if known else EventKind.LOST)
            elif state == "FAILED" and self._preparing:
                self.job = self._new_job(status)
                emit(EventKind.FAILED)
            self.job = None
            self._preparing = False
        elif state == "IDLE" or state in PREPARING:
            if self.job:
                emit(EventKind.LOST)
                self.job = None
            self._preparing = state in PREPARING
        return events

    def _new_job(self, status: PrinterStatus, adopted: bool = False) -> Job:
        return Job(
            self._new_id(), status.job_name, _start(status.start_time), self._clock(), "RUNNING", adopted
        )
