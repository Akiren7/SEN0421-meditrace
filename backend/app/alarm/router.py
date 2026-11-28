"""HTTP and WebSocket API of the Alarm Engine (ARC-003), A6.3.

* ``GET  /alarms?state=&patient_id=&limit=``  Doctor, Nurse
* ``POST /alarms/{alarm_id}/ack``             Doctor, Nurse (REQ-007)
* ``GET  /patients/{patient_id}/thresholds``  Doctor, Nurse
* ``PUT  /patients/{patient_id}/thresholds``  Doctor only (REQ-006)
* ``WS   /ws/alarms?token=<jwt>``             Doctor, Nurse: first a snapshot, then events

Role checks use ``require_roles`` (ARC-005); every access to patient data is
audited (ARC-006, REQ-011). Audit details name rules, vitals and IDs, never
vital values (A6.2, KVKK).
"""
from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, status
from starlette.websockets import WebSocketDisconnect

from app.alarm.lifecycle import AlarmNotActive, AlarmNotFound
from app.alarm.models import AlarmState, Vital
from app.alarm.schemas import AlarmOut, ThresholdsIn
from app.alarm.service import AlarmService
from app.audit.log import audit
from app.auth.deps import DENIED_ACTION, CurrentUser, InvalidToken, decode_token, require_roles
from app.storage.repository import open_repository

router = APIRouter(tags=["alarms"])

ClinicalUser = Annotated[CurrentUser, Depends(require_roles("Doctor", "Nurse"))]
DoctorUser = Annotated[CurrentUser, Depends(require_roles("Doctor"))]
CLINICAL_ROLES = frozenset({"Doctor", "Nurse"})
WS_UNAUTHORIZED = 4401
WS_FORBIDDEN = 4403
MAX_ALARMS = 1000


def _service(request: Request) -> AlarmService:
    return request.app.state.alarm_service


def _require_patient(request: Request, patient_id: str) -> None:
    state = request.app.state
    with open_repository(state.database, state.cipher, state.settings.index_key) as repo:
        if not repo.patient_exists(patient_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="unknown patient")


# ---------------------------------------------------------------------------
# Alarms
# ---------------------------------------------------------------------------


# Implements REQ-005, REQ-007
# Controls RISK-005
@router.get("/alarms", response_model=list[AlarmOut])
def list_alarms(
    request: Request,
    user: ClinicalUser,
    state: AlarmState | None = None,
    patient_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_ALARMS)] = 200,
) -> list[AlarmOut]:
    """Alarms HIGH -> MEDIUM -> LOW, newest first inside a priority."""
    alarms = _service(request).list_alarms(state=state, patient_id=patient_id, limit=limit)
    filters = ", ".join(f"{k}={v}" for k, v in (("state", state), ("patient", patient_id)) if v)
    audit(request, user, "alarms.list", "alarms", detail=f"{len(alarms)} alarms {filters}".strip())
    return [AlarmOut.from_alarm(alarm) for alarm in alarms]


# Implements REQ-007
# Controls RISK-005
@router.post("/alarms/{alarm_id}/ack", response_model=AlarmOut)
def acknowledge_alarm(alarm_id: str, request: Request, user: ClinicalUser) -> AlarmOut:
    """Acknowledge an ACTIVE alarm: 200 / 404 unknown / 409 not ACTIVE; audited ``alarm.ack``."""
    resource = f"alarm/{alarm_id}"[:200]
    try:
        alarm = _service(request).acknowledge(alarm_id, user.username)
    except AlarmNotFound:
        audit(request, user, "alarm.ack", resource, "FAILED", "unknown alarm")
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="unknown alarm") from None
    except AlarmNotActive as exc:
        audit(request, user, "alarm.ack", resource, "FAILED", "alarm is not ACTIVE")
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from None
    audit(
        request,
        user,
        "alarm.ack",
        resource,
        detail=f"patient {alarm.patient_id}: {alarm.priority.value} {alarm.kind.value} -> {alarm.state.value}",
    )
    return AlarmOut.from_alarm(alarm)


# ---------------------------------------------------------------------------
# Thresholds
# ---------------------------------------------------------------------------


@router.get(
    "/patients/{patient_id}/thresholds",
    response_model=ThresholdsIn,
    response_model_exclude_none=True,
)
def get_thresholds(patient_id: str, request: Request, user: ClinicalUser) -> ThresholdsIn:
    """Effective thresholds of a patient (override or educational defaults, A6.6)."""
    _require_patient(request, patient_id)
    thresholds = _service(request).thresholds_for(patient_id)
    audit(request, user, "thresholds.read", f"patient/{patient_id}/thresholds")
    return ThresholdsIn.from_thresholds(thresholds)


# Implements REQ-006
# Controls RISK-004
@router.put(
    "/patients/{patient_id}/thresholds",
    response_model=ThresholdsIn,
    response_model_exclude_none=True,
)
def put_thresholds(
    patient_id: str, body: ThresholdsIn, request: Request, user: DoctorUser
) -> ThresholdsIn:
    """Replace a patient's thresholds (Doctor only, REQ-006); 422 if inconsistent.

    Audited as ``thresholds.update`` with the names of the changed vitals,
    never the values (A6.2).
    """
    resource = f"patient/{patient_id}/thresholds"
    _require_patient(request, patient_id)
    try:
        new = body.to_thresholds()
    except ValueError as exc:
        audit(request, user, "thresholds.update", resource, "FAILED", "inconsistent thresholds rejected")
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from None
    service = _service(request)
    old = service.thresholds_for(patient_id)
    changed = [v.value for v in Vital if old.for_vital(v) != new.for_vital(v)]
    service.set_thresholds(patient_id, new)
    audit(
        request,
        user,
        "thresholds.update",
        resource,
        detail="changed: " + (", ".join(changed) if changed else "none"),
    )
    return ThresholdsIn.from_thresholds(new)


# ---------------------------------------------------------------------------
# WebSocket
# ---------------------------------------------------------------------------


def _ws_audit(websocket: WebSocket, user: CurrentUser | None, action: str, outcome: str, detail: str) -> None:
    websocket.app.state.audit_log.write(
        actor=user.username if user else "anonymous",
        role=user.role if user else None,
        action=action,
        resource="WS /ws/alarms",
        outcome=outcome,
        detail=detail,
    )


# Implements REQ-004, REQ-005, REQ-007, REQ-025
# Controls RISK-003, RISK-013
@router.websocket("/ws/alarms")
async def alarm_stream(websocket: WebSocket, token: str | None = None) -> None:
    """Live alarms: ``{"type":"snapshot","alarms":[...]}`` first, then ``{"type":"alarm",...}``.

    The connection is accepted and then closed with **4401** (no or invalid
    token) or **4403** (role is not Doctor/Nurse), so a browser sees the code.
    The queue is subscribed *before* the snapshot is taken, so no event can be
    lost in between (an event may appear twice; clients update alarms by
    ``id``). Every (re)connect gets a full snapshot (RCM-013).
    """
    await websocket.accept()
    try:
        user = decode_token(token or "", websocket.app.state.settings)
    except InvalidToken:
        _ws_audit(websocket, None, DENIED_ACTION, "DENIED", "missing or invalid token")
        await websocket.close(code=WS_UNAUTHORIZED)
        return
    if user.role not in CLINICAL_ROLES:
        _ws_audit(websocket, user, DENIED_ACTION, "DENIED", f"role {user.role} not in {sorted(CLINICAL_ROLES)}")
        await websocket.close(code=WS_FORBIDDEN)
        return

    service: AlarmService = websocket.app.state.alarm_service
    queue = service.broadcaster.subscribe()
    try:
        snapshot = await asyncio.to_thread(service.snapshot)
        await websocket.send_json({"type": "snapshot", "alarms": snapshot})
        _ws_audit(websocket, user, "alarms.subscribe", "OK", f"{len(snapshot)} open alarms in snapshot")

        async def forward() -> None:
            while True:
                await websocket.send_json(await queue.get())

        async def watch() -> None:
            while (await websocket.receive())["type"] != "websocket.disconnect":
                pass  # client messages are ignored

        tasks = {asyncio.create_task(forward()), asyncio.create_task(watch())}
        _done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        for task in tasks:
            with suppress(asyncio.CancelledError, WebSocketDisconnect, RuntimeError):
                await task
    finally:
        service.broadcaster.unsubscribe(queue)
