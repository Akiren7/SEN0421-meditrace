"""Alarm life cycle and escalation on top of the Alarm Engine (ARC-003).

Pure Python and deterministic like the engine: every method that depends on
time takes ``now`` (server time, timezone-aware UTC).

Team decisions D-02 / D-03 (Sprint 3):

* An alarm is created ``ACTIVE``.
* **HIGH** alarms stay ``ACTIVE`` until a Nurse/Doctor acknowledges them,
  even if the value returns to normal (latching, REQ-007). After the
  acknowledgement they are ``ACKNOWLEDGED`` and become ``RESOLVED`` when the
  condition has cleared; if it has already cleared, the acknowledgement
  resolves them at once.
* **MEDIUM** and **LOW** alarms resolve by themselves when the condition
  clears. They may be acknowledged, but do not have to be.
* A MEDIUM alarm is resolved (superseded) when the same vital raises a HIGH
  alarm, so one vital never shows two open threshold alarms of one episode.
* Acknowledging never silences a new episode: the engine raises the next
  episode as a new alarm.
* **Escalation (RCM-005b, REQ-025):** a HIGH alarm that is still ``ACTIVE``
  60 s after it was raised gets ``escalated = True`` and ``escalated_at``,
  once per alarm.

Only open alarms (ACTIVE / ACKNOWLEDGED) are kept in memory; the history is in
the alarm store (``app.storage.alarm_store``).
"""
from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .engine import AlarmEngine
from .models import (
    AlarmEvent,
    AlarmKind,
    AlarmState,
    Number,
    Priority,
    Vital,
    VitalReading,
    require_utc_aware,
)

ESCALATION_DELAY = timedelta(seconds=60)
"""REQ-025: an unacknowledged HIGH alarm is escalated this long after it was raised."""

PRIORITY_ORDER = {Priority.HIGH: 0, Priority.MEDIUM: 1, Priority.LOW: 2}
OPEN_STATES = (AlarmState.ACTIVE, AlarmState.ACKNOWLEDGED)


class AlarmNotFound(LookupError):
    """No open alarm with this ID (the API answers 404, or 409 if it is resolved)."""


class AlarmNotActive(ValueError):
    """Only an ACTIVE alarm can be acknowledged (the API answers 409)."""


@dataclass
class Alarm:
    """One alarm record (shared ``Alarm`` contract plus two internal fields).

    Internal, not part of the API contract: ``raised_at`` (server time of
    creation, drives the escalation) and ``condition_active`` (False once the
    value or the data has returned to normal).
    """

    id: str
    patient_id: str
    kind: AlarmKind
    priority: Priority
    vital: Vital | None
    value: Number | None
    timestamp: datetime
    risk_id: str
    raised_at: datetime
    state: AlarmState = AlarmState.ACTIVE
    acknowledged_by: str | None = None
    acknowledged_at: datetime | None = None
    escalated: bool = False
    escalated_at: datetime | None = None
    condition_active: bool = True

    @property
    def is_open(self) -> bool:
        """True while ACTIVE or ACKNOWLEDGED."""
        return self.state in OPEN_STATES

    def to_dict(self) -> dict:
        """JSON-ready dict with exactly the contract fields (A6.2)."""
        return {
            "id": self.id,
            "patient_id": self.patient_id,
            "kind": self.kind.value,
            "priority": self.priority.value,
            "vital": self.vital.value if self.vital is not None else None,
            "value": self.value,
            "timestamp": _iso(self.timestamp),
            "state": self.state.value,
            "acknowledged_by": self.acknowledged_by,
            "acknowledged_at": _iso(self.acknowledged_at),
            "risk_id": self.risk_id,
            "escalated": self.escalated,
            "escalated_at": _iso(self.escalated_at),
        }


def _iso(value: datetime | None) -> str | None:
    return value.isoformat().replace("+00:00", "Z") if value is not None else None


# Implements REQ-005
def sort_alarms(alarms: Iterable[Alarm]) -> list[Alarm]:
    """HIGH -> MEDIUM -> LOW, newest first inside a priority (GET /alarms order)."""
    by_time = sorted(alarms, key=lambda a: (a.timestamp, a.raised_at), reverse=True)
    return sorted(by_time, key=lambda a: PRIORITY_ORDER[a.priority])


@dataclass(frozen=True)
class ProcessOutcome:
    """Result of :meth:`AlarmManager.process`.

    ``events`` are the raw engine events (the service writes a hazard event
    for every ARTEFACT_SUSPECTED event); ``changed`` are the alarms that were
    created or changed and must be stored and broadcast.
    """

    events: list[AlarmEvent] = field(default_factory=list)
    changed: list[Alarm] = field(default_factory=list)


class AlarmManager:
    """Turns engine events into alarm records with a life cycle."""

    def __init__(
        self,
        engine: AlarmEngine | None = None,
        escalation_delay: timedelta = ESCALATION_DELAY,
        id_factory: Callable[[], str] | None = None,
    ) -> None:
        if escalation_delay <= timedelta(0):
            raise ValueError("escalation_delay must be positive")
        self.engine = engine or AlarmEngine()
        self._escalation_delay = escalation_delay
        self._new_id = id_factory or (lambda: str(uuid.uuid4()))
        self._open: dict[str, Alarm] = {}

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def get(self, alarm_id: str) -> Alarm | None:
        """Return the open alarm with this ID, or ``None``."""
        return self._open.get(alarm_id)

    def open_alarms(self, patient_id: str | None = None) -> list[Alarm]:
        """Open alarms in display order (optionally of one patient)."""
        return sort_alarms(
            a for a in self._open.values() if patient_id is None or a.patient_id == patient_id
        )

    # ------------------------------------------------------------------
    # Inputs
    # ------------------------------------------------------------------

    def register_patient(self, patient_id: str, now: datetime) -> None:
        """Start data-loss monitoring before the first reading (REQ-003)."""
        self.engine.register_patient(patient_id, now)

    # Implements REQ-007, REQ-015
    # Controls RISK-005
    def process(self, reading: VitalReading, now: datetime) -> ProcessOutcome:
        """Feed one validated reading (received at server time ``now``)."""
        require_utc_aware(now, "now")
        patient_id = reading.patient_id
        before = {vital: self.engine.current_priority(patient_id, vital) for vital in Vital}
        had_data_loss = self.engine.data_loss_active(patient_id)

        events = self.engine.process(reading, received_at=now)
        changed: dict[str, Alarm] = {}

        if had_data_loss:  # any reading ends the silence (REQ-003)
            self._clear(self._matching(patient_id, AlarmKind.DATA_LOSS), changed)
        for vital in Vital:
            if before[vital] is not None and self.engine.current_priority(patient_id, vital) is None:
                self._clear(self._matching(patient_id, AlarmKind.THRESHOLD, vital), changed)

        flagged = {e.vital for e in events if e.kind is AlarmKind.ARTEFACT_SUSPECTED}
        for alarm in self._matching(patient_id, AlarmKind.ARTEFACT_SUSPECTED):
            if alarm.vital not in flagged:  # next reading of that vital looks plausible
                self._clear([alarm], changed)

        for event in events:
            if event.kind is AlarmKind.ARTEFACT_SUSPECTED:
                if self._matching(patient_id, AlarmKind.ARTEFACT_SUSPECTED, event.vital):
                    continue  # one open LOW alarm per vital; the hazard log still gets every event
            elif event.priority is Priority.HIGH:
                superseded = [
                    a
                    for a in self._matching(patient_id, AlarmKind.THRESHOLD, event.vital)
                    if a.priority is Priority.MEDIUM
                ]
                for medium in superseded:
                    medium.condition_active = False
                    self._resolve(medium, changed)
            alarm = self._create(event, now)
            changed[alarm.id] = alarm
        return ProcessOutcome(events=events, changed=list(changed.values()))

    # Implements REQ-003
    # Controls RISK-001
    def check_data_loss(self, now: datetime) -> list[Alarm]:
        """New DATA_LOSS HIGH alarms for patients silent for >= 10 s."""
        return [self._create(event, now) for event in self.engine.check_data_loss(now)]

    # Implements REQ-025
    # Controls RISK-005
    def check_escalation(self, now: datetime) -> list[Alarm]:
        """Escalate HIGH alarms still ACTIVE ``>= 60 s`` after they were raised (once each)."""
        require_utc_aware(now, "now")
        escalated = []
        for alarm in self._open.values():
            if (
                alarm.priority is Priority.HIGH
                and alarm.state is AlarmState.ACTIVE
                and not alarm.escalated
                and now - alarm.raised_at >= self._escalation_delay
            ):
                alarm.escalated = True
                alarm.escalated_at = now
                escalated.append(alarm)
        return escalated

    # Implements REQ-007
    # Controls RISK-005
    def acknowledge(self, alarm_id: str, user: str, now: datetime) -> Alarm:
        """Acknowledge an ACTIVE alarm; record who and when.

        Raises :class:`AlarmNotFound` for an unknown or resolved alarm and
        :class:`AlarmNotActive` for an alarm that is already acknowledged.
        """
        require_utc_aware(now, "now")
        alarm = self._open.get(alarm_id)
        if alarm is None:
            raise AlarmNotFound(alarm_id)
        if alarm.state is not AlarmState.ACTIVE:
            raise AlarmNotActive(f"alarm {alarm_id} is {alarm.state.value}")
        alarm.state = AlarmState.ACKNOWLEDGED
        alarm.acknowledged_by = user
        alarm.acknowledged_at = now
        if not alarm.condition_active:
            self._resolve(alarm, {})
        return alarm

    # Implements REQ-024
    # Controls RISK-001, RISK-005
    def restore(self, alarms: Iterable[Alarm], now: datetime) -> None:
        """Reload open alarms after a restart so none is lost or raised twice."""
        for alarm in alarms:
            if not alarm.is_open:
                continue
            self._open[alarm.id] = alarm
            if not alarm.condition_active:
                self.engine.register_patient(alarm.patient_id, now)
            elif alarm.kind is AlarmKind.DATA_LOSS:
                self.engine.restore_data_loss(alarm.patient_id, now)
            elif alarm.kind is AlarmKind.THRESHOLD and alarm.vital is not None:
                self.engine.restore_episode(alarm.patient_id, alarm.vital, alarm.priority, now)
            else:  # ARTEFACT_SUSPECTED: resolved by the next reading
                self.engine.register_patient(alarm.patient_id, now)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _create(self, event: AlarmEvent, now: datetime) -> Alarm:
        alarm = Alarm(
            id=self._new_id(),
            patient_id=event.patient_id,
            kind=event.kind,
            priority=event.priority,
            vital=event.vital,
            value=event.value,
            timestamp=event.timestamp,
            risk_id=event.risk_id,
            raised_at=now,
        )
        if alarm.id in self._open:  # never overwrite an open alarm (REQ-024: none may be lost)
            raise RuntimeError(f"duplicate alarm id {alarm.id}")
        self._open[alarm.id] = alarm
        return alarm

    def _matching(self, patient_id: str, kind: AlarmKind, vital: Vital | None = None) -> list[Alarm]:
        """Open alarms of one patient and kind whose condition is still active."""
        return [
            a
            for a in self._open.values()
            if a.patient_id == patient_id
            and a.kind is kind
            and a.condition_active
            and (vital is None or a.vital is vital)
        ]

    def _clear(self, alarms: Iterable[Alarm], changed: dict[str, Alarm]) -> None:
        """The condition has cleared: resolve, except an unacknowledged HIGH alarm."""
        for alarm in alarms:
            alarm.condition_active = False
            if alarm.priority is Priority.HIGH and alarm.state is AlarmState.ACTIVE:
                changed[alarm.id] = alarm  # latched until acknowledged (REQ-007)
            else:
                self._resolve(alarm, changed)

    def _resolve(self, alarm: Alarm, changed: dict[str, Alarm]) -> None:
        alarm.state = AlarmState.RESOLVED
        self._open.pop(alarm.id, None)
        changed[alarm.id] = alarm
