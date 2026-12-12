"""Integration tests of the alarm service (PLN-09): ingestion -> Alarm Engine -> store,
hazard log and broadcaster, plus the 1 Hz tick and the restart reload.

Patients are paired through the repository (not ``POST /devices/pair``), so
these tests do not depend on the Admin-only pairing of ARC-005. Time is
injected: the service clock is fixed and ``tick(now)`` is called directly.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import time  # noqa: E402
from contextlib import contextmanager  # noqa: E402
from datetime import UTC, datetime, timedelta  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.alarm import (  # noqa: E402
    AlarmKind,
    AlarmNotActive,
    AlarmNotFound,
    AlarmState,
    Limit,
    Priority,
    Thresholds,
    VitalThresholds,
)
from app.config import Settings, decode_key, generate_key  # noqa: E402
from app.main import create_app  # noqa: E402
from app.storage.repository import Repository  # noqa: E402

T0 = datetime(2026, 11, 28, 10, 0, 0, tzinfo=UTC)
NORMAL = {"hr": 75, "sys_bp": 120, "dia_bp": 80, "spo2": 97}


class Clock:
    """Fixed, settable server clock."""

    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'alarm.db'}",
        data_key=decode_key("DATA_KEY", generate_key()),
        index_key=decode_key("INDEX_KEY", generate_key()),
    )


@contextmanager
def running(settings: Settings, clock: Clock, *, tick_interval: float | None = None):
    """Start an app on ``settings``; the background ticker is off unless asked for."""
    app = create_app(settings)
    service = app.state.alarm_service
    service.clock = clock
    service.tick_interval = tick_interval
    messages: list[dict] = []
    service.broadcaster.add_listener(messages.append)
    try:
        with TestClient(app) as client:
            yield app, client, service, messages
    finally:
        app.state.database.dispose()


@pytest.fixture
def clock() -> Clock:
    return Clock(T0)


@pytest.fixture
def env(settings, clock):
    with running(settings, clock) as started:
        yield started


@contextmanager
def repository(app):
    session = app.state.database.session()
    try:
        yield Repository(session, app.state.cipher, app.state.settings.index_key)
    finally:
        session.close()


def pair(app, device_id="D1", patient_id="P1", name="Test Patient") -> None:
    """Pair through the Encrypted Data Layer (independent of the Admin-only endpoint)."""
    with repository(app) as repo:
        repo.pair_device(device_id, patient_id, name)
        repo.commit()


def post(client, second: float, device_id="D1", **values):
    body = {"device_id": device_id, "timestamp": (T0 + timedelta(seconds=second)).isoformat(),
            **NORMAL, **values}
    response = client.post("/readings", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def hazards(app, event_type=None):
    with repository(app) as repo:
        events = repo.list_hazard_events()
    return [e for e in events if event_type is None or e.event_type == event_type]


def at(second: float) -> datetime:
    return T0 + timedelta(seconds=second)


# ---------------------------------------------------------------------------
# Readings through POST /readings (REQ-015)
# ---------------------------------------------------------------------------


def test_critical_reading_creates_stored_and_broadcast_high_alarm(env):
    """TC-015 / REQ-015: a critical reading through POST /readings gives a stored and broadcast HIGH alarm."""
    app, client, service, messages = env
    pair(app)
    post(client, 0, spo2=82)

    [alarm] = service.list_alarms()
    assert (alarm.kind, alarm.priority, alarm.state, alarm.value) == (
        AlarmKind.THRESHOLD, Priority.HIGH, AlarmState.ACTIVE, 82)
    assert messages == [{"type": "alarm", "alarm": alarm.to_dict()}]
    assert set(messages[0]["alarm"]) == {
        "id", "patient_id", "kind", "priority", "vital", "value", "timestamp", "state",
        "acknowledged_by", "acknowledged_at", "risk_id", "escalated", "escalated_at",
    }


def test_five_violating_readings_through_the_api_give_one_medium(env):
    """TC-015 / REQ-015: smart validation works end to end: 4 readings no alarm, the 5th one MEDIUM."""
    app, client, service, _ = env
    pair(app)
    for second in range(4):
        post(client, second, hr=125)
    assert service.list_alarms() == []
    post(client, 4, hr=125)
    assert [(a.priority, a.vital.value) for a in service.list_alarms()] == [(Priority.MEDIUM, "hr")]


def test_invalid_reading_never_reaches_the_engine(env):
    """TC-015 / REQ-015, REQ-002: an implausible reading (HR 350) raises no threshold alarm."""
    app, client, service, _ = env
    pair(app)
    assert post(client, 0, hr=350) == {"status": "invalid"}
    assert service.list_alarms() == []


# ---------------------------------------------------------------------------
# Data loss (REQ-003) and hazard log (REQ-012)
# ---------------------------------------------------------------------------


def test_data_loss_after_10_s_not_9_s_with_hazard_event(env, clock):
    """TC-003 / REQ-003: 9 s of silence gives nothing, 10 s one DATA_LOSS HIGH alarm and one hazard event."""
    app, client, service, messages = env
    pair(app)
    post(client, 0)  # received at T0 (server clock)

    assert service.tick(at(9)) == []
    [loss] = service.tick(at(10))
    assert (loss.kind, loss.priority, loss.patient_id) == (AlarmKind.DATA_LOSS, Priority.HIGH, "P1")
    assert service.tick(at(11)) == []

    [event] = hazards(app, "DATA_LOSS")
    assert (event.patient_id, event.device_id, event.risk_id) == ("P1", "D1", "RISK-001")
    assert loss.id in event.detail
    assert messages[-1]["alarm"]["kind"] == "DATA_LOSS"


def test_paired_patient_without_readings_gets_data_loss(env):
    """TC-003 / REQ-003: a patient registered at pairing gets DATA_LOSS after 10 s without any reading."""
    app, _, service, _ = env
    pair(app, "D7", "P7")
    app.state.on_device_paired("P7", "D7")  # the pairing endpoint calls this hook (A6.5)

    assert service.tick(at(9)) == []
    assert [(a.patient_id, a.kind) for a in service.tick(at(10))] == [("P7", AlarmKind.DATA_LOSS)]
    assert hazards(app, "DATA_LOSS")[0].device_id == "D7"


def test_patients_paired_before_start_up_are_monitored(settings, clock):
    """TC-003 / REQ-003: after a (re)start every paired patient is registered for data loss."""
    with running(settings, clock) as (app, *_):
        pair(app, "D2", "P2")
    clock.now = at(100)
    with running(settings, clock) as (_, _, service, _):
        assert service.tick(at(109)) == []
        assert [a.patient_id for a in service.tick(at(110))] == ["P2"]


def test_artefact_gives_low_alarm_and_hazard_event(env):
    """TC-012 / REQ-012: a suspected artefact gives a LOW alarm and an ARTEFACT_SUSPECTED hazard event (RISK-002)."""
    app, client, service, _ = env
    pair(app)
    post(client, 0, hr=75)
    post(client, 1, hr=140)

    [low] = service.list_alarms()
    assert (low.kind, low.priority, low.risk_id) == (AlarmKind.ARTEFACT_SUSPECTED, Priority.LOW, "RISK-002")
    [event] = hazards(app, "ARTEFACT_SUSPECTED")
    assert (event.patient_id, event.device_id, event.risk_id) == ("P1", "D1", "RISK-002")
    assert event.timestamp == T0  # server arrival time (clock), not the device timestamp


def test_hazard_details_never_contain_vital_values(env):
    """TC-012 / REQ-012: hazard details name the rule and IDs only, never vital values (KVKK, RISK-007)."""
    app, client, service, _ = env
    pair(app)
    post(client, 0, hr=75)
    post(client, 1, hr=147)
    [loss] = service.tick(at(20))

    with repository(app) as repo:
        [_, artefact_reading] = sorted(r.id for r in repo.list_readings("P1", 10))
    assert [e.detail for e in hazards(app)] == [
        f"RCM-002b rate-of-change limit exceeded for hr; reading {artefact_reading}",
        f"RCM-001 no valid reading for >= 10 s; alarm {loss.id}",
    ]


# ---------------------------------------------------------------------------
# Escalation (REQ-025) and acknowledgement (REQ-007) through the service
# ---------------------------------------------------------------------------


def test_escalation_is_stored_and_broadcast(env):
    """TC-025 / REQ-025: the tick escalates an unacknowledged HIGH alarm at 60 s, stored and broadcast once."""
    app, client, service, messages = env
    pair(app)
    post(client, 0, spo2=82)

    assert all(not a.escalated for a in service.tick(at(59)))
    escalated = [a for a in service.tick(at(60)) if a.escalated]
    assert len(escalated) == 1
    [stored] = [a for a in service.list_alarms() if a.kind is AlarmKind.THRESHOLD]
    assert (stored.escalated, stored.escalated_at) == (True, at(60))
    assert messages[-1]["alarm"]["escalated"] is True
    assert [a for a in service.tick(at(61)) if a.escalated] == []


def test_acknowledge_through_the_service(env):
    """TC-007 / REQ-007: acknowledgement is stored with user and time; resolved or unknown alarms are rejected."""
    app, client, service, messages = env
    pair(app)
    post(client, 0, spo2=82)
    [alarm] = service.list_alarms()

    acked = service.acknowledge(alarm.id, "nurse", at(5))
    assert (acked.state, acked.acknowledged_by) == (AlarmState.ACKNOWLEDGED, "nurse")
    assert service.list_alarms(state=AlarmState.ACKNOWLEDGED)[0].acknowledged_at == at(5)
    assert messages[-1]["alarm"]["state"] == "ACKNOWLEDGED"

    with pytest.raises(AlarmNotActive):
        service.acknowledge(alarm.id, "nurse", at(6))
    post(client, 6, spo2=97)  # condition clears -> RESOLVED
    assert service.list_alarms(state=AlarmState.RESOLVED)[0].id == alarm.id
    with pytest.raises(AlarmNotActive):
        service.acknowledge(alarm.id, "nurse", at(7))
    with pytest.raises(AlarmNotFound):
        service.acknowledge("no-such-alarm", "nurse", at(7))


def test_list_alarms_filters_and_limits(env):
    """TC-005 / REQ-005: alarm lists can be filtered by state and patient and are ordered by priority."""
    app, client, service, _ = env
    pair(app)
    pair(app, "D2", "P2", "Other Patient")
    post(client, 0, spo2=82)
    for second in range(5):
        post(client, second, device_id="D2", hr=125)

    assert [a.priority for a in service.list_alarms()] == [Priority.HIGH, Priority.MEDIUM]
    assert [a.patient_id for a in service.list_alarms(patient_id="P2")] == ["P2"]
    assert len(service.list_alarms(limit=1)) == 1
    assert service.list_alarms(state=AlarmState.RESOLVED) == []
    assert [a["priority"] for a in service.snapshot()] == ["HIGH", "MEDIUM"]


# ---------------------------------------------------------------------------
# Encryption (REQ-010) and restart (REQ-024)
# ---------------------------------------------------------------------------


def test_alarm_value_and_thresholds_are_encrypted_in_the_raw_table(env):
    """TC-010 / REQ-010 (partial): alarm values and threshold overrides are not stored as plaintext."""
    app, client, service, _ = env
    pair(app)
    post(client, 0, spo2=82)
    service.set_thresholds("P1", Thresholds(spo2=VitalThresholds(Limit(low=88), Limit(low=80))))

    with app.state.database.engine.connect() as connection:
        columns = [row[1] for row in connection.execute(text("PRAGMA table_info(alarms)"))]
        [blob] = connection.execute(text("SELECT value_enc FROM alarms")).scalars()
        [thresholds_blob] = connection.execute(text("SELECT thresholds_enc FROM patient_thresholds")).scalars()
    assert "value" not in columns and "value_enc" in columns
    assert len(blob) == 12 + len(b"82") + 16  # nonce + ciphertext + GCM tag
    assert b'"low"' not in thresholds_blob and b"spo2" not in thresholds_blob
    assert app.state.cipher.decrypt_json(thresholds_blob, b"patient_thresholds|P1")["spo2"]["non_critical"] == {"low": 88}


def test_open_alarms_survive_a_restart(settings, clock):
    """TC-024 / REQ-024 (partial): ACTIVE and ACKNOWLEDGED alarms are reloaded after a restart, not duplicated."""
    with running(settings, clock) as (app, client, service, _):
        pair(app)
        pair(app, "D2", "P2", "Other Patient")
        post(client, 0, spo2=82)  # HIGH, stays ACTIVE
        for second in range(5):
            post(client, second, device_id="D2", hr=125)  # MEDIUM
        medium = service.list_alarms(patient_id="P2")[0]
        service.acknowledge(medium.id, "nurse", at(5))
        before = {a.id: a.state for a in service.list_alarms()}

    clock.now = at(30)
    with running(settings, clock) as (_, client, service, _):
        assert {a["id"]: a["state"] for a in service.snapshot()} == {k: v.value for k, v in before.items()}
        post(client, 31, spo2=82)
        post(client, 31, device_id="D2", hr=125)
        assert len(service.list_alarms()) == 2  # same episodes, no duplicate alarm
        high_id = next(k for k, v in before.items() if v is AlarmState.ACTIVE)
        changed = service.tick(at(60))  # also DATA_LOSS for both patients (last reading at 30 s)
        assert [a.id for a in changed if a.escalated] == [high_id]  # raised_at kept across the restart


def test_threshold_override_survives_a_restart(settings, clock):
    """TC-024 / REQ-024 (partial): a stored threshold override is applied again after a restart."""
    override = Thresholds(spo2=VitalThresholds(Limit(low=88), Limit(low=80)))
    with running(settings, clock) as (app, _, service, _):
        pair(app)
        service.set_thresholds("P1", Thresholds(spo2=VitalThresholds(Limit(low=90), Limit(low=82))))
        service.set_thresholds("P1", override)  # replaces the first override
    with running(settings, clock) as (_, client, service, _):
        assert service.thresholds_for("P1") == override
        post(client, 0, spo2=84)  # critical by default, only non-critical with the override
        assert service.list_alarms() == []


# ---------------------------------------------------------------------------
# Wiring details
# ---------------------------------------------------------------------------


def wait_until(condition, timeout: float = 10.0) -> bool:
    """Poll ``condition`` until it is true or ``timeout`` seconds have passed."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return condition()


def test_background_ticker_runs_and_survives_a_failing_tick(settings, clock):
    """TC-003 / REQ-003, REQ-024: the 1 Hz background task calls tick, and a failing tick does not stop it.

    PLN-23 / RSK-34: ``tick`` is replaced *before* start-up, so every call of the
    background task goes through ``flaky_tick`` (before, a real tick already in
    flight could raise the alarm and end the wait with 0 counted calls - flaky on
    Windows). The test waits for >= 2 calls and the alarm instead of a fixed sleep.
    """
    app = create_app(settings)
    service = app.state.alarm_service
    service.clock = clock
    service.tick_interval = 0.01
    calls = {"n": 0}
    real_tick = service.tick

    def flaky_tick(now=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("simulated failure")
        return real_tick(now)

    service.tick = flaky_tick
    try:
        with TestClient(app) as client:
            pair(app)
            post(client, 0)  # received at T0: no data loss yet
            clock.now = at(10)
            assert wait_until(lambda: calls["n"] >= 2 and bool(service.list_alarms()))
            assert [a.kind for a in service.list_alarms()] == [AlarmKind.DATA_LOSS]
    finally:
        app.state.database.dispose()


def test_custom_alarm_sink_is_kept(settings):
    """TC-015 / REQ-015: an app built with its own alarm_sink keeps it; the service is still installed."""
    forwarded = []
    app = create_app(settings, alarm_sink=forwarded.append)
    assert app.state.alarm_sink == forwarded.append
    assert app.state.on_device_paired == app.state.alarm_service.on_device_paired
    app.state.database.dispose()


def test_broadcaster_delivers_to_websocket_queues():
    """TC-004 / REQ-004 (partial): the broadcaster pushes every message to subscribed queues (no polling)."""
    import asyncio

    from app.alarm.service import AlarmBroadcaster

    async def scenario():
        broadcaster = AlarmBroadcaster()
        broadcaster.publish({"type": "alarm", "n": 0})  # not bound yet: dropped for queues
        broadcaster.bind(asyncio.get_running_loop())
        queue = broadcaster.subscribe()
        await asyncio.to_thread(broadcaster.publish, {"type": "alarm", "n": 1})  # from another thread
        message = await asyncio.wait_for(queue.get(), timeout=2)
        broadcaster.unsubscribe(queue)
        broadcaster.publish({"type": "alarm", "n": 2})
        await asyncio.sleep(0)
        return message, queue.qsize()

    message, left = asyncio.run(scenario())
    assert message == {"type": "alarm", "n": 1}
    assert left == 0
