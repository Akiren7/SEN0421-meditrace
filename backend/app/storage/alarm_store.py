"""Alarm store: extension of the Encrypted Data Layer (ARC-007) for ARC-003.

Design decision 2 (A6) holds: this module and ``repository.py`` are the only
code that writes to the database. Two tables are added on the shared ``Base``:

* ``alarms``: one row per alarm record. The measured ``value`` is health data
  and is stored AES-256-GCM encrypted (REQ-010), bound to the alarm and
  patient through associated data. IDs, kind, priority, vital, state and
  timestamps stay in clear so that open alarms can be queried.
* ``patient_thresholds``: per-patient threshold overrides (REQ-006), stored
  as one encrypted JSON blob so they survive a restart.

Every public method uses its own session and commits, because the alarm
service also runs outside HTTP requests (1 Hz scheduler, start-up).
"""
from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Index, LargeBinary, String, select
from sqlalchemy.orm import Mapped, mapped_column

from app.alarm.lifecycle import OPEN_STATES, Alarm, sort_alarms
from app.alarm.models import (
    AlarmKind,
    AlarmState,
    Priority,
    Thresholds,
    Vital,
    thresholds_from_dict,
    thresholds_to_dict,
)
from app.db import Database
from app.models import ID_LENGTH, Base, Device, UTCDateTime, utc_now
from app.storage.crypto import FieldCipher

ALARM_ID_LENGTH = 36  # UUID string


class AlarmRow(Base):
    """``alarms`` table (Alarm contract, A6.2, plus ``raised_at`` / ``condition_active``)."""

    __tablename__ = "alarms"
    __table_args__ = (Index("ix_alarms_state_patient", "state", "patient_id"),)

    id: Mapped[str] = mapped_column(String(ALARM_ID_LENGTH), primary_key=True)
    patient_id: Mapped[str] = mapped_column(
        String(ID_LENGTH), ForeignKey("patients.id"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    priority: Mapped[str] = mapped_column(String(8), nullable=False)
    vital: Mapped[str | None] = mapped_column(String(8), nullable=True)
    value_enc: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    raised_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    acknowledged_by: Mapped[str | None] = mapped_column(String(ID_LENGTH), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    risk_id: Mapped[str] = mapped_column(String(16), nullable=False)
    escalated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    escalated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    condition_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class ThresholdRow(Base):
    """``patient_thresholds`` table: encrypted per-patient overrides."""

    __tablename__ = "patient_thresholds"

    patient_id: Mapped[str] = mapped_column(
        String(ID_LENGTH), ForeignKey("patients.id"), primary_key=True
    )
    thresholds_enc: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)


def _value_aad(alarm_id: str, patient_id: str) -> bytes:
    """Associated data binding an encrypted alarm value to its alarm and patient."""
    return f"alarms.value|{alarm_id}|{patient_id}".encode()


def _thresholds_aad(patient_id: str) -> bytes:
    return f"patient_thresholds|{patient_id}".encode()


# Implements REQ-007, REQ-010, REQ-024
# Controls RISK-005, RISK-007
class AlarmStore:
    """Persists alarm records and threshold overrides, encrypting health data."""

    def __init__(self, database: Database, cipher: FieldCipher) -> None:
        self._database = database
        self._cipher = cipher

    # -- alarms -------------------------------------------------------------
    def save(self, alarms: Iterable[Alarm]) -> None:
        """Insert new alarms and update changed ones (one transaction)."""
        alarms = list(alarms)
        if not alarms:
            return
        with self._database.session() as session:
            for alarm in alarms:
                row = session.get(AlarmRow, alarm.id)
                if row is None:
                    row = AlarmRow(
                        id=alarm.id,
                        patient_id=alarm.patient_id,
                        kind=alarm.kind.value,
                        priority=alarm.priority.value,
                        vital=alarm.vital.value if alarm.vital is not None else None,
                        value_enc=self._cipher.encrypt_json(
                            alarm.value, _value_aad(alarm.id, alarm.patient_id)
                        ),
                        timestamp=alarm.timestamp,
                        raised_at=alarm.raised_at,
                        risk_id=alarm.risk_id,
                    )
                    session.add(row)
                row.state = alarm.state.value
                row.acknowledged_by = alarm.acknowledged_by
                row.acknowledged_at = alarm.acknowledged_at
                row.escalated = alarm.escalated
                row.escalated_at = alarm.escalated_at
                row.condition_active = alarm.condition_active
            session.commit()

    def get(self, alarm_id: str) -> Alarm | None:
        """Return one alarm (any state) or ``None``."""
        with self._database.session() as session:
            row = session.get(AlarmRow, alarm_id)
            return None if row is None else self._to_alarm(row)

    def list(
        self,
        state: AlarmState | None = None,
        patient_id: str | None = None,
        limit: int | None = None,
    ) -> list[Alarm]:
        """Alarms in display order (HIGH -> MEDIUM -> LOW, newest first)."""
        query = select(AlarmRow)
        if state is not None:
            query = query.where(AlarmRow.state == state.value)
        if patient_id is not None:
            query = query.where(AlarmRow.patient_id == patient_id)
        with self._database.session() as session:
            alarms = sort_alarms(self._to_alarm(row) for row in session.scalars(query))
        return alarms if limit is None else alarms[:limit]

    def load_open(self) -> list[Alarm]:
        """ACTIVE and ACKNOWLEDGED alarms, reloaded at start-up (REQ-024)."""
        query = select(AlarmRow).where(AlarmRow.state.in_([s.value for s in OPEN_STATES]))
        with self._database.session() as session:
            return [self._to_alarm(row) for row in session.scalars(query)]

    def _to_alarm(self, row: AlarmRow) -> Alarm:
        return Alarm(
            id=row.id,
            patient_id=row.patient_id,
            kind=AlarmKind(row.kind),
            priority=Priority(row.priority),
            vital=Vital(row.vital) if row.vital is not None else None,
            value=self._cipher.decrypt_json(row.value_enc, _value_aad(row.id, row.patient_id)),
            timestamp=row.timestamp,
            raised_at=row.raised_at,
            state=AlarmState(row.state),
            acknowledged_by=row.acknowledged_by,
            acknowledged_at=row.acknowledged_at,
            risk_id=row.risk_id,
            escalated=row.escalated,
            escalated_at=row.escalated_at,
            condition_active=row.condition_active,
        )

    # -- pairing (read only) ------------------------------------------------
    def paired_patients(self) -> list[tuple[str, str]]:
        """``(patient_id, device_id)`` of every pairing, for data-loss registration at start-up."""
        with self._database.session() as session:
            rows = session.execute(select(Device.patient_id, Device.id).order_by(Device.patient_id))
            return [(patient_id, device_id) for patient_id, device_id in rows]

    # -- thresholds ---------------------------------------------------------
    def save_thresholds(self, patient_id: str, thresholds: Thresholds) -> None:
        """Store (or replace) the encrypted threshold override of a patient."""
        blob = self._cipher.encrypt_json(thresholds_to_dict(thresholds), _thresholds_aad(patient_id))
        with self._database.session() as session:
            row = session.get(ThresholdRow, patient_id)
            if row is None:
                session.add(ThresholdRow(patient_id=patient_id, thresholds_enc=blob))
            else:
                row.thresholds_enc = blob
                row.updated_at = utc_now()
            session.commit()

    def load_thresholds(self) -> dict[str, Thresholds]:
        """All stored overrides, by patient."""
        with self._database.session() as session:
            return {
                row.patient_id: thresholds_from_dict(
                    self._cipher.decrypt_json(row.thresholds_enc, _thresholds_aad(row.patient_id))
                )
                for row in session.scalars(select(ThresholdRow))
            }
