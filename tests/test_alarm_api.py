"""API tests of the Alarm Engine endpoints (A6.3): alarms, acknowledgement,
thresholds and the alarm WebSocket.

Uses the shared fixtures of ``tests/conftest.py`` (A6.4). The ``service``
fixture is listed first in every test: it fixes the alarm-service clock and
switches the background ticker off *before* ``client`` starts the app, so the
tests call ``service.tick(now)`` themselves and never sleep.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from starlette.websockets import WebSocketDisconnect

T0 = datetime(2026, 11, 28, 10, 0, 0, tzinfo=UTC)
NORMAL = {"hr": 75, "sys_bp": 120, "dia_bp": 80, "spo2": 97}
DEFAULT_THRESHOLDS = {
    "hr": {"non_critical": {"low": 50, "high": 120}, "critical": {"low": 41, "high": 150}},
    "sys_bp": {"non_critical": {"low": 91, "high": 180}, "critical": {}},
    "dia_bp": {"non_critical": {}, "critical": {}},
    "spo2": {"non_critical": {"low": 92}, "critical": {"low": 85}},
}
COPD_LIKE = {**DEFAULT_THRESHOLDS, "spo2": {"non_critical": {"low": 88}, "critical": {"low": 80}}}


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock(T0)


@pytest.fixture
def service(app, clock):
    """The alarm service of ``app`` with a fixed clock and no background ticker."""
    alarm_service = app.state.alarm_service
    alarm_service.clock = clock
    alarm_service.tick_interval = None
    return alarm_service


@pytest.fixture
def ward(service, client, auth_headers):
    """Two paired patients (P1/D1, P2/D2), paired by the Admin."""
    for device_id, patient_id in (("D1", "P1"), ("D2", "P2")):
        body = {"device_id": device_id, "patient_id": patient_id, "patient_name": f"Patient {patient_id}"}
        assert client.post("/devices/pair", json=body, headers=auth_headers("Admin")).status_code == 201
    return auth_headers


def post(client, second: float, device_id: str = "D1", **values) -> None:
    body = {"device_id": device_id, "timestamp": (T0 + timedelta(seconds=second)).isoformat(),
            **NORMAL, **values}
    assert client.post("/readings", json=body).status_code == 201


def alarms(client, headers, **params) -> list[dict]:
    response = client.get("/alarms", headers=headers, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def audit_entries(client, auth_headers, action: str) -> list[dict]:
    response = client.get("/audit", headers=auth_headers("Auditor"), params={"action": action})
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------------------
# REQ-007 acknowledgement
# ---------------------------------------------------------------------------


def test_acknowledge_active_alarm(service, client, ward):
    """TC-007 / REQ-007: a Nurse acknowledges an ACTIVE HIGH alarm; user and time are recorded and audited."""
    post(client, 0, spo2=82)
    [alarm] = alarms(client, ward("Nurse"))
    assert (alarm["priority"], alarm["state"], alarm["escalated"]) == ("HIGH", "ACTIVE", False)

    service.clock.now = T0 + timedelta(seconds=7)
    response = client.post(f"/alarms/{alarm['id']}/ack", headers=ward("Nurse"))
    assert response.status_code == 200
    acked = response.json()
    assert (acked["id"], acked["state"], acked["acknowledged_by"]) == (alarm["id"], "ACKNOWLEDGED", "nurse")
    assert acked["acknowledged_at"] == "2026-11-28T10:00:07Z"

    [entry] = audit_entries(client, ward, "alarm.ack")
    assert (entry["actor"], entry["role"], entry["outcome"]) == ("nurse", "Nurse", "OK")
    assert entry["resource"] == f"alarm/{alarm['id']}"
    assert "82" not in entry["detail"]  # no vital values in the audit log


def test_acknowledge_rejections(service, client, ward):
    """TC-007 / REQ-007: second ack -> 409, unknown alarm -> 404, Admin/Auditor -> 403, no token -> 401."""
    post(client, 0, spo2=82)
    [alarm] = alarms(client, ward("Doctor"))
    url = f"/alarms/{alarm['id']}/ack"

    assert client.post(url, headers=ward("Admin")).status_code == 403
    assert client.post(url, headers=ward("Auditor")).status_code == 403
    assert client.post(url).status_code == 401
    assert client.post(url, headers=ward("Doctor")).status_code == 200
    assert client.post(url, headers=ward("Nurse")).status_code == 409
    assert client.post("/alarms/no-such-alarm/ack", headers=ward("Nurse")).status_code == 404
    assert [e["outcome"] for e in audit_entries(client, ward, "alarm.ack")] == ["FAILED", "FAILED", "OK"]


def test_high_alarm_latches_until_acknowledged(service, client, ward):
    """TC-007 / REQ-007: a HIGH alarm stays ACTIVE after the value normalises; the ack then resolves it."""
    post(client, 0, spo2=82)
    post(client, 1, spo2=97)
    [alarm] = alarms(client, ward("Nurse"))
    assert alarm["state"] == "ACTIVE"

    acked = client.post(f"/alarms/{alarm['id']}/ack", headers=ward("Nurse")).json()
    assert (acked["state"], acked["acknowledged_by"]) == ("RESOLVED", "nurse")
    assert alarms(client, ward("Nurse"), state="ACTIVE") == []


def test_medium_alarm_resolves_without_acknowledgement(service, client, ward):
    """TC-007 / REQ-007: a MEDIUM alarm resolves by itself when the value is normal again."""
    for second in range(5):
        post(client, second, hr=125)
    assert [a["state"] for a in alarms(client, ward("Nurse"))] == ["ACTIVE"]
    post(client, 5, hr=80)
    assert [a["state"] for a in alarms(client, ward("Nurse"))] == ["RESOLVED"]


# ---------------------------------------------------------------------------
# REQ-005 ordering and filters
# ---------------------------------------------------------------------------


def test_alarm_list_order_and_filters(service, client, ward):
    """TC-005 / REQ-005: GET /alarms lists HIGH -> MEDIUM -> LOW and filters by state and patient."""
    post(client, 0, hr=75)
    post(client, 1, hr=140)  # LOW artefact (P1, HR)
    for second in range(5):
        post(client, second, device_id="D2", spo2=90)  # MEDIUM (P2)
    post(client, 2, spo2=82)  # HIGH (P1, SpO2)

    listed = alarms(client, ward("Doctor"))
    assert [(a["priority"], a["patient_id"]) for a in listed] == [("HIGH", "P1"), ("MEDIUM", "P2"), ("LOW", "P1")]
    assert [a["priority"] for a in alarms(client, ward("Doctor"), patient_id="P2")] == ["MEDIUM"]
    assert len(alarms(client, ward("Doctor"), limit=1)) == 1
    assert alarms(client, ward("Doctor"), state="ACKNOWLEDGED") == []
    assert client.get("/alarms", headers=ward("Doctor"), params={"state": "OPEN"}).status_code == 422
    assert client.get("/alarms", headers=ward("Auditor")).status_code == 403


# ---------------------------------------------------------------------------
# REQ-006 thresholds
# ---------------------------------------------------------------------------


def test_get_thresholds_returns_defaults(service, client, ward):
    """TC-006 / REQ-006: GET thresholds returns the A6.6 defaults (Doctor and Nurse); unknown patient -> 404."""
    for role in ("Doctor", "Nurse"):
        response = client.get("/patients/P1/thresholds", headers=ward(role))
        assert response.status_code == 200
        assert response.json() == DEFAULT_THRESHOLDS
    assert client.get("/patients/P9/thresholds", headers=ward("Doctor")).status_code == 404
    assert client.get("/patients/P1/thresholds", headers=ward("Admin")).status_code == 403


def test_only_doctor_changes_thresholds_and_change_is_audited(service, client, ward):
    """TC-006 / REQ-006: only a Doctor may change thresholds (others 403); the change is audited without values."""
    for role in ("Nurse", "Admin", "Auditor"):
        assert client.put("/patients/P1/thresholds", json=COPD_LIKE, headers=ward(role)).status_code == 403

    response = client.put("/patients/P1/thresholds", json=COPD_LIKE, headers=ward("Doctor"))
    assert response.status_code == 200
    assert response.json() == COPD_LIKE
    assert client.get("/patients/P1/thresholds", headers=ward("Nurse")).json() == COPD_LIKE

    [entry] = audit_entries(client, ward, "thresholds.update")
    assert (entry["actor"], entry["outcome"], entry["detail"]) == ("doctor", "OK", "changed: spo2")
    assert "88" not in entry["detail"] and "80" not in entry["detail"]


def test_threshold_change_changes_the_alarm_outcome(service, client, ward):
    """TC-006 / REQ-006, REQ-015: after the Doctor's override, SpO2 84 % is non-critical for that patient."""
    assert client.put("/patients/P1/thresholds", json=COPD_LIKE, headers=ward("Doctor")).status_code == 200
    post(client, 0, spo2=84)
    post(client, 0, device_id="D2", spo2=84)
    assert [a["patient_id"] for a in alarms(client, ward("Nurse"))] == ["P2"]  # default: critical


@pytest.mark.parametrize(
    "body",
    [
        {**DEFAULT_THRESHOLDS, "spo2": {"non_critical": {"low": 88}, "critical": {"low": 90}}},  # critical inside
        {**DEFAULT_THRESHOLDS, "hr": {"non_critical": {"low": 120, "high": 50}, "critical": {}}},  # low >= high
        {**DEFAULT_THRESHOLDS, "spo2": {"non_critical": {"low": 88.5}, "critical": {}}},  # not an integer
        {key: value for key, value in DEFAULT_THRESHOLDS.items() if key != "hr"},  # vital missing
        {**DEFAULT_THRESHOLDS, "temp": {}},  # unknown field
    ],
)
def test_invalid_thresholds_are_rejected(service, client, ward, body):
    """TC-006 / REQ-006: inconsistent or malformed thresholds -> 422 and nothing changes."""
    response = client.put("/patients/P1/thresholds", json=body, headers=ward("Doctor"))
    assert response.status_code == 422
    assert client.get("/patients/P1/thresholds", headers=ward("Doctor")).json() == DEFAULT_THRESHOLDS


def test_thresholds_of_unknown_patient_cannot_be_changed(service, client, ward):
    """TC-006 / REQ-006: PUT thresholds for an unknown patient -> 404."""
    response = client.put("/patients/P9/thresholds", json=COPD_LIKE, headers=ward("Doctor"))
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# REQ-025 escalation and WebSocket
# ---------------------------------------------------------------------------


def test_escalation_is_visible_in_the_api(service, client, ward):
    """TC-025 / REQ-025: an unacknowledged HIGH alarm shows escalated=true and escalated_at after 60 s."""
    post(client, 0, spo2=82)
    service.tick(T0 + timedelta(seconds=59))
    assert alarms(client, ward("Nurse"))[0]["escalated"] is False

    service.tick(T0 + timedelta(seconds=60))
    [alarm] = [a for a in alarms(client, ward("Nurse")) if a["kind"] == "THRESHOLD"]
    assert (alarm["escalated"], alarm["escalated_at"]) == (True, "2026-11-28T10:01:00Z")


def test_websocket_snapshot_then_live_events(service, client, ward):
    """TC-004 / REQ-004 (partial): the alarm WebSocket sends a snapshot, then pushes new, acknowledged and escalated alarms."""
    post(client, 0, device_id="D2", spo2=82)  # already open before the connection
    token = ward("Nurse")["Authorization"].removeprefix("Bearer ")
    with client.websocket_connect(f"/ws/alarms?token={token}") as websocket:
        snapshot = websocket.receive_json()
        assert snapshot["type"] == "snapshot"
        assert [a["patient_id"] for a in snapshot["alarms"]] == ["P2"]

        websocket.send_text("ping")  # client messages are ignored
        post(client, 1, spo2=82)
        created = websocket.receive_json()
        assert (created["type"], created["alarm"]["patient_id"], created["alarm"]["priority"]) == ("alarm", "P1", "HIGH")

        client.post(f"/alarms/{created['alarm']['id']}/ack", headers=ward("Nurse"))
        assert websocket.receive_json()["alarm"]["state"] == "ACKNOWLEDGED"

        service.tick(T0 + timedelta(seconds=60))  # DATA_LOSS for P1 and P2, then P2's HIGH escalated
        pushed = [websocket.receive_json()["alarm"] for _ in range(3)]
        assert [(a["patient_id"], a["kind"], a["escalated"]) for a in pushed] == [
            ("P1", "DATA_LOSS", False),
            ("P2", "DATA_LOSS", False),
            ("P2", "THRESHOLD", True),
        ]


@pytest.mark.parametrize(("role", "code"), [(None, 4401), ("bad-token", 4401), ("Admin", 4403), ("Auditor", 4403)])
def test_websocket_rejects_missing_token_and_wrong_role(service, client, ward, role, code):
    """TC-009 / REQ-009: the alarm WebSocket closes with 4401 without a valid token and 4403 for a wrong role."""
    if role is None:
        url = "/ws/alarms"
    elif role == "bad-token":
        url = "/ws/alarms?token=not-a-jwt"
    else:
        url = "/ws/alarms?token=" + ward(role)["Authorization"].removeprefix("Bearer ")
    with pytest.raises(WebSocketDisconnect) as closed:
        with client.websocket_connect(url) as websocket:
            websocket.receive_json()
    assert closed.value.code == code
    assert audit_entries(client, ward, "access.denied")[0]["resource"] == "WS /ws/alarms"
