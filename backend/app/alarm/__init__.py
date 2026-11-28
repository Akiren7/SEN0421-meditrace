"""Alarm Engine (ARC-003): thresholds, smart validation, artefact and data-loss alarms,
alarm life cycle and escalation."""
from .engine import CONFIRMATION_READINGS, DATA_LOSS_TIMEOUT, AlarmEngine
from .lifecycle import (
    ESCALATION_DELAY,
    Alarm,
    AlarmManager,
    AlarmNotActive,
    AlarmNotFound,
    ProcessOutcome,
    sort_alarms,
)
from .models import (
    AlarmEvent,
    AlarmKind,
    AlarmState,
    ArtefactLimits,
    Limit,
    Priority,
    Thresholds,
    Vital,
    VitalReading,
    VitalThresholds,
)

__all__ = [
    "CONFIRMATION_READINGS",
    "DATA_LOSS_TIMEOUT",
    "ESCALATION_DELAY",
    "Alarm",
    "AlarmEngine",
    "AlarmEvent",
    "AlarmKind",
    "AlarmManager",
    "AlarmNotActive",
    "AlarmNotFound",
    "AlarmState",
    "ArtefactLimits",
    "Limit",
    "Priority",
    "ProcessOutcome",
    "Thresholds",
    "Vital",
    "VitalReading",
    "VitalThresholds",
    "sort_alarms",
]
