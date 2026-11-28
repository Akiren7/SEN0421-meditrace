"""Pydantic models of the alarm and threshold API (A6.2, A6.6)."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.alarm.lifecycle import Alarm
from app.alarm.models import (
    AlarmKind,
    AlarmState,
    Number,
    Priority,
    Thresholds,
    Vital,
    thresholds_from_dict,
    thresholds_to_dict,
)


class AlarmOut(BaseModel):
    """Alarm contract (A6.2), including ``escalated`` / ``escalated_at`` (REQ-025)."""

    id: str
    patient_id: str
    kind: AlarmKind
    priority: Priority
    vital: Vital | None
    value: Number | None
    timestamp: datetime
    state: AlarmState
    acknowledged_by: str | None
    acknowledged_at: datetime | None
    risk_id: str
    escalated: bool
    escalated_at: datetime | None

    @classmethod
    def from_alarm(cls, alarm: Alarm) -> AlarmOut:
        """Contract view of an alarm record (internal fields are left out)."""
        return cls(**{name: getattr(alarm, name) for name in cls.model_fields})


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LimitIn(_Strict):
    """A low/high pair; a missing value means "no limit". Vitals are integers."""

    low: StrictInt | None = None
    high: StrictInt | None = None


class VitalThresholdsIn(_Strict):
    """Non-critical (MEDIUM after 5 readings) and critical (immediate HIGH) limits."""

    non_critical: LimitIn = Field(default_factory=LimitIn)
    critical: LimitIn = Field(default_factory=LimitIn)


class ThresholdsIn(_Strict):
    """Thresholds JSON of A6.6 (all four vitals are required in ``PUT``)."""

    hr: VitalThresholdsIn
    sys_bp: VitalThresholdsIn
    dia_bp: VitalThresholdsIn
    spo2: VitalThresholdsIn

    @classmethod
    def from_thresholds(cls, thresholds: Thresholds) -> ThresholdsIn:
        """API view of engine thresholds."""
        return cls.model_validate(thresholds_to_dict(thresholds))

    def to_thresholds(self) -> Thresholds:
        """Engine thresholds; raises ``ValueError`` for inconsistent limits."""
        return thresholds_from_dict(self.model_dump(exclude_none=True))
