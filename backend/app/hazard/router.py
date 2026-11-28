"""``GET /hazards`` - read access to the Hazard Log (ARC-004, REQ-012).

Doctor and Auditor only (A6.7); every read is audited (REQ-011). Hazard
``detail`` texts never contain vital values or patient names (A6.2).
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.audit.log import audit
from app.auth.deps import CurrentUser, require_roles
from app.schemas import HazardEventOut
from app.storage.repository import open_repository

router = APIRouter(tags=["hazards"])

HazardReader = Annotated[CurrentUser, Depends(require_roles("Doctor", "Auditor"))]
MAX_HAZARDS = 10_000


# Implements REQ-012
# Controls RISK-001, RISK-002, RISK-006, RISK-008
@router.get("/hazards", response_model=list[HazardEventOut])
def list_hazards(
    request: Request,
    user: HazardReader,
    limit: Annotated[int, Query(ge=1, le=MAX_HAZARDS)] = 100,
) -> list[HazardEventOut]:
    """Hazard events, newest first (time, patient, event type, RISK ID).

    "Newest" is the insertion order (ID): all writers stamp events with the
    server clock, and the ID never depends on a device clock.
    """
    state = request.app.state
    with open_repository(state.database, state.cipher, state.settings.index_key) as repo:
        events = repo.list_hazard_events()  # insertion order
    newest = list(reversed(events))[:limit]
    audit(request, user, "hazards.list", "hazards", detail=f"{len(newest)} events")
    return [
        HazardEventOut(
            id=e.id,
            timestamp=e.timestamp,
            patient_id=e.patient_id,
            device_id=e.device_id,
            event_type=e.event_type,
            risk_id=e.risk_id,
            detail=e.detail,
        )
        for e in newest
    ]
