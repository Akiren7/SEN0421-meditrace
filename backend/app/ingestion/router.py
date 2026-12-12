"""HTTP API of Ingestion & Validation (ARC-002) and the patient read API.

Endpoints: ``POST /devices/pair`` (Admin), ``POST /readings`` (device endpoint,
no user token - trusted ward network, D-05), ``GET /patients`` and
``GET /patients/{patient_id}/readings`` (Doctor, Nurse).

Role checks come from the auth gateway ARC-005 (REQ-009); every pairing and
every read of patient data writes an audit entry through ARC-006 (REQ-011).
Valid readings are forwarded to the Alarm Engine through
``app.state.alarm_sink`` (ARC-003, set by the alarm service).
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from app.audit.log import audit
from app.auth.deps import CurrentUser, require_roles
from app.hazard.log import HazardEventType, HazardLog
from app.ingestion.validation import check_pairing, check_plausibility
from app.schemas import (
    IngestResponse,
    PairRequest,
    PairResponse,
    PatientSummaryOut,
    ReadingIn,
    ReadingOut,
)
from app.storage.repository import (
    PairingConflict,
    PairOutcome,
    Repository,
    StoredReading,
    open_repository,
)

router = APIRouter(tags=["ingestion"])

MAX_READINGS_LIMIT = 86_400  # 24 h at 1 reading/s (REQ-014)

AlarmSink = Callable[[StoredReading], None]
DevicePairedHook = Callable[[str, str], None]  # (patient_id, device_id)


def get_repository(request: Request) -> Iterator[Repository]:
    """One session (unit of work) per request; uncommitted work is rolled back on close."""
    state = request.app.state
    with open_repository(state.database, state.cipher, state.settings.index_key) as repo:
        yield repo


RepositoryDep = Annotated[Repository, Depends(get_repository)]
AdminUser = Annotated[CurrentUser, Depends(require_roles("Admin"))]
ClinicalUser = Annotated[CurrentUser, Depends(require_roles("Doctor", "Nurse"))]


def to_reading_out(reading: StoredReading) -> ReadingOut:
    """Reading (out) of the shared data contract."""
    return ReadingOut(
        patient_id=reading.patient_id,
        device_id=reading.device_id,
        timestamp=reading.timestamp,
        hr=reading.hr,
        sys_bp=reading.sys_bp,
        dia_bp=reading.dia_bp,
        spo2=reading.spo2,
        valid=reading.valid,
    )


# Implements REQ-013, REQ-009, REQ-011
# Controls RISK-008, RISK-006
@router.post("/devices/pair", response_model=PairResponse)
def pair_device(
    body: PairRequest, repo: RepositoryDep, response: Response, request: Request, user: AdminUser
) -> PairResponse:
    """Pair one device with exactly one patient (creates the patient if needed). Admin only.

    201 new pairing · 200 same pairing again (idempotent) · 409 conflict with
    an existing pairing (the existing pairing is left unchanged). After a
    successful pairing the Alarm Engine is told about the patient
    (``app.state.on_device_paired``) so that data loss is detected even before
    the first reading (REQ-003).
    """
    resource = f"device/{body.device_id}"
    try:
        outcome = repo.pair_device(body.device_id, body.patient_id, body.patient_name)
    except PairingConflict as exc:
        audit(request, user, "device.pair", resource, "FAILED", f"patient {body.patient_id}: conflict")
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    repo.commit()
    audit(request, user, "device.pair", resource, detail=f"patient {body.patient_id}: {outcome.value}")
    on_device_paired: DevicePairedHook = request.app.state.on_device_paired
    on_device_paired(body.patient_id, body.device_id)
    response.status_code = (
        status.HTTP_201_CREATED if outcome is PairOutcome.PAIRED else status.HTTP_200_OK
    )
    return PairResponse(device_id=body.device_id, patient_id=body.patient_id, status=outcome.value)


# Implements REQ-001, REQ-002, REQ-010, REQ-013, REQ-018, REQ-019
# Controls RISK-002, RISK-008
@router.post("/readings", response_model=IngestResponse, status_code=status.HTTP_201_CREATED)
def ingest_reading(body: ReadingIn, repo: RepositoryDep, request: Request) -> IngestResponse:
    """Validate and store one reading (device endpoint without user token, D-05).

    1. Unpaired device -> 422, reading not stored, hazard UNPAIRED_DEVICE (RISK-008).
    2. Implausible values -> stored with ``valid = false``, ``{"status": "invalid"}``,
       hazard IMPLAUSIBLE_VALUE (RISK-002), never forwarded to the Alarm Engine.
    3. Otherwise -> stored encrypted, ``{"status": "accepted"}``, forwarded to the Alarm Engine.

    Readings are not audited one by one (20 patients x 1 Hz): the ``readings``
    row itself records device, patient and receive time (ADR-002).
    """
    hazard_log = HazardLog(repo)

    patient_id = check_pairing(repo, body.device_id)
    if patient_id is None:
        hazard_log.record(
            HazardEventType.UNPAIRED_DEVICE,
            device_id=body.device_id,
            detail="reading rejected: device is not paired with a patient",
        )
        repo.commit()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"device {body.device_id} is not paired with a patient",
        )

    vitals = body.vitals()
    plausibility = check_plausibility(vitals)
    reading_id = repo.add_reading(
        patient_id=patient_id,
        device_id=body.device_id,
        timestamp=body.timestamp,
        vitals=vitals,
        valid=plausibility.valid,
    )

    if not plausibility.valid:
        hazard_log.record(
            HazardEventType.IMPLAUSIBLE_VALUE,
            patient_id=patient_id,
            device_id=body.device_id,
            detail=f"reading {reading_id} marked invalid: " + "; ".join(plausibility.reasons),
        )
        repo.commit()
        return IngestResponse(status="invalid")  # invalid readings never reach the Alarm Engine

    repo.commit()
    stored = StoredReading(
        id=reading_id,
        patient_id=patient_id,
        device_id=body.device_id,
        timestamp=body.timestamp,
        valid=True,
        **vitals,
    )
    alarm_sink: AlarmSink = request.app.state.alarm_sink
    alarm_sink(stored)
    return IngestResponse(status="accepted")


# Implements REQ-009, REQ-010, REQ-011
# Controls RISK-006, RISK-007
@router.get("/patients", response_model=list[PatientSummaryOut])
def list_patients(repo: RepositoryDep, request: Request, user: ClinicalUser) -> list[PatientSummaryOut]:
    """All patients (decrypted name, paired device, newest reading or null), sorted by ID."""
    summaries = repo.list_patient_summaries()
    audit(request, user, "patients.list", "patients", detail=f"{len(summaries)} patients")
    return [
        PatientSummaryOut(
            patient_id=s.patient_id,
            name=s.name,
            device_id=s.device_id,
            last_reading=None if s.last_reading is None else to_reading_out(s.last_reading),
        )
        for s in summaries
    ]


# Implements REQ-009, REQ-011, REQ-014
# Controls RISK-006, RISK-007
@router.get("/patients/{patient_id}/readings", response_model=list[ReadingOut])
def list_readings(
    patient_id: str,
    repo: RepositoryDep,
    request: Request,
    user: ClinicalUser,
    limit: Annotated[int, Query(ge=1, le=MAX_READINGS_LIMIT)] = 100,
) -> list[ReadingOut]:
    """Decrypted readings of one patient, newest first (dashboard, REQ-014)."""
    resource = f"patient/{patient_id}/readings"
    if not repo.patient_exists(patient_id):
        audit(request, user, "readings.read", resource, "FAILED", "unknown patient")
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="unknown patient")
    readings = repo.list_readings(patient_id, limit)
    audit(request, user, "readings.read", resource, detail=f"{len(readings)} readings")
    return [to_reading_out(r) for r in readings]
