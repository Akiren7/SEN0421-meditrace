"""API tests of ``GET /hazards`` (ARC-004, REQ-012), using the shared fixtures (A6.4)."""
from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

import pytest

T0 = datetime(2026, 11, 28, 10, 0, 0, tzinfo=UTC)
NORMAL = {"hr": 75, "sys_bp": 120, "dia_bp": 80, "spo2": 97}


@pytest.fixture
def service(app):
    """Alarm service with a fixed clock and no background ticker (set before start-up)."""
    alarm_service = app.state.alarm_service
    alarm_service.clock = lambda: T0
    alarm_service.tick_interval = None
    return alarm_service


@pytest.fixture
def hazards_logged(service, client, auth_headers):
    """One event of each engine-related type: IMPLAUSIBLE_VALUE, ARTEFACT_SUSPECTED, DATA_LOSS."""
    pairing = {"device_id": "D1", "patient_id": "P1", "patient_name": "Patient One"}
    assert client.post("/devices/pair", json=pairing, headers=auth_headers("Admin")).status_code == 201
    for second, values in ((0, {"hr": 350}), (1, {"hr": 75}), (2, {"hr": 140})):
        body = {"device_id": "D1", "timestamp": (T0 + timedelta(seconds=second)).isoformat(), **NORMAL, **values}
        assert client.post("/readings", json=body).status_code == 201
    service.tick(T0 + timedelta(seconds=10))
    return auth_headers


def test_hazard_log_lists_events_with_risk_ids_newest_first(service, client, hazards_logged):
    """TC-012 / REQ-012: GET /hazards returns time, patient, event type and RISK ID, newest first."""
    response = client.get("/hazards", headers=hazards_logged("Doctor"))
    assert response.status_code == 200
    events = response.json()
    assert [(e["event_type"], e["risk_id"], e["patient_id"]) for e in events] == [
        ("DATA_LOSS", "RISK-001", "P1"),
        ("ARTEFACT_SUSPECTED", "RISK-002", "P1"),
        ("IMPLAUSIBLE_VALUE", "RISK-002", "P1"),
    ]
    assert set(events[0]) == {"id", "timestamp", "patient_id", "device_id", "event_type", "risk_id", "detail"}
    assert events[0]["timestamp"] == "2026-11-28T10:00:10Z"
    # No vital values (KVKK). Exact formats instead of `"140" not in detail`: the DATA_LOSS
    # detail contains a random alarm UUID, which can contain "140" (flaky test found in R4).
    details = {e["event_type"]: e["detail"] for e in events}
    assert re.fullmatch(r"RCM-002b rate-of-change limit exceeded for hr; reading \d+", details["ARTEFACT_SUSPECTED"])
    assert re.fullmatch(r"RCM-001 no valid reading for >= 10 s; alarm [0-9a-f-]{36}", details["DATA_LOSS"])
    assert "350" not in details["IMPLAUSIBLE_VALUE"]


def test_hazard_log_limit_and_roles(service, client, hazards_logged):
    """TC-012 / REQ-012: Doctor and Auditor may read the hazard log (limit works); Nurse/Admin 403, no token 401."""
    assert len(client.get("/hazards", headers=hazards_logged("Auditor"), params={"limit": 1}).json()) == 1
    assert client.get("/hazards", headers=hazards_logged("Nurse")).status_code == 403
    assert client.get("/hazards", headers=hazards_logged("Admin")).status_code == 403
    assert client.get("/hazards").status_code == 401
    assert client.get("/hazards", headers=hazards_logged("Doctor"), params={"limit": 0}).status_code == 422


def test_hazard_log_read_is_audited(service, client, hazards_logged):
    """TC-012 / REQ-012, REQ-011: every read of the hazard log is written to the audit log."""
    client.get("/hazards", headers=hazards_logged("Doctor"))
    entries = client.get("/audit", headers=hazards_logged("Auditor"), params={"action": "hazards.list"}).json()
    assert [(e["actor"], e["outcome"], e["detail"]) for e in entries] == [("doctor", "OK", "3 events")]
