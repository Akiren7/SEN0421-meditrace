"""Tests of the append-only Audit Log (ARC-006, REQ-011) - TC-011.

Runs on in-memory SQLite by default and on PostgreSQL when ``TEST_DATABASE_URL``
is set (CI job ``backend-postgres``): the trigger statements differ per dialect.
"""
from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta

import pytest
from conftest import TEST_PASSWORD
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.audit.log import GENESIS_HASH, AuditLog, verify_chain
from app.db import Database
from app.storage.crypto import FieldCipher
from app.storage.repository import open_repository

T0 = datetime(2026, 11, 28, 10, 0, 0, tzinfo=UTC)
# Distinctive values: none of them may ever appear in an audit entry (A6.2, KVKK).
SECRET_NAME = "Zeynep Testoğlu"
VITALS = {"hr": 133, "sys_bp": 171, "dia_bp": 99, "spo2": 93}


def entries(repo, **filters) -> list:
    """Newest first. The read transaction is ended before and after: the test then sees
    what other sessions committed, and on PostgreSQL holds no lock on audit_log (an open
    read would block DROP TRIGGER below - found when running against PostgreSQL)."""
    repo.rollback()
    try:
        return repo.list_audit_entries(limit=1000, **filters)
    finally:
        repo.rollback()


def pair(client, auth_headers, device_id="D1", patient_id="P1", name=SECRET_NAME):
    body = {"device_id": device_id, "patient_id": patient_id, "patient_name": name}
    return client.post("/devices/pair", json=body, headers=auth_headers("Admin"))


def post_reading(client, device_id="D1", second=0, **values):
    body = {"device_id": device_id, "timestamp": (T0 + timedelta(seconds=second)).isoformat(),
            **VITALS, **values}
    return client.post("/readings", json=body)


def dialect(app) -> str:
    return app.state.database.engine.dialect.name


# --- entries for reads, changes, logins and denied calls ---------------------------------


def test_read_of_patient_data_is_audited_with_user_role_and_utc_time(client, auth_headers, repo):
    """TC-011 / REQ-011: GET readings -> one entry with user, role, action, resource, UTC time."""
    pair(client, auth_headers)
    post_reading(client)
    before = datetime.now(UTC)
    assert client.get("/patients/P1/readings", headers=auth_headers("Nurse")).status_code == 200
    (entry,) = entries(repo, action="readings.read")
    assert (entry.actor, entry.role, entry.resource, entry.outcome) == (
        "nurse", "Nurse", "patient/P1/readings", "OK",
    )
    assert entry.timestamp.utcoffset() == timedelta(0)
    assert before - timedelta(seconds=1) <= entry.timestamp <= datetime.now(UTC) + timedelta(seconds=1)


def test_patient_list_and_unknown_patient_are_audited(client, auth_headers, repo):
    """TC-011 / REQ-011: GET /patients -> patients.list; unknown patient -> readings.read FAILED."""
    pair(client, auth_headers)
    client.get("/patients", headers=auth_headers("Doctor"))
    client.get("/patients/NOPE/readings", headers=auth_headers("Doctor"))
    (listing,) = entries(repo, action="patients.list")
    assert (listing.actor, listing.detail) == ("doctor", "1 patients")
    (failed,) = entries(repo, action="readings.read")
    assert (failed.outcome, failed.resource) == ("FAILED", "patient/NOPE/readings")


def test_pairing_is_audited_including_conflicts(client, auth_headers, repo):
    """TC-011 / REQ-011: pairing (change of pairings) -> device.pair OK, already_paired, FAILED."""
    pair(client, auth_headers)
    pair(client, auth_headers)
    pair(client, auth_headers, device_id="D2")  # P1 already has D1 -> 409
    log = list(reversed(entries(repo, action="device.pair")))
    assert [(e.actor, e.role, e.resource, e.outcome) for e in log] == [
        ("admin", "Admin", "device/D1", "OK"),
        ("admin", "Admin", "device/D1", "OK"),
        ("admin", "Admin", "device/D2", "FAILED"),
    ]
    assert [e.detail for e in log] == [
        "patient P1: paired", "patient P1: already_paired", "patient P1: conflict",
    ]


def test_every_login_is_audited(client, repo, auth_clock):
    """TC-011 / REQ-011: login OK, failed (wrong password / unknown user) and locked attempts."""
    def login(username, password):
        return client.post("/auth/login", json={"username": username, "password": password})

    login("doctor", TEST_PASSWORD)
    login("ghost", "x")
    for _ in range(5):
        login("nurse", "wrong")
    login("nurse", TEST_PASSWORD)  # locked
    log = list(reversed(entries(repo, action="auth.login")))
    assert [(e.actor, e.outcome) for e in log] == (
        [("doctor", "OK"), ("ghost", "FAILED")] + [("nurse", "FAILED")] * 5 + [("nurse", "DENIED")]
    )
    assert log[1].role is None and log[2].role == "Nurse"
    assert "account locked" in log[6].detail and "locked" in log[7].detail
    assert all(TEST_PASSWORD not in e.detail + e.resource for e in log)


def test_denied_calls_are_audited(client, auth_headers, repo):
    """TC-011 / REQ-011: no token (401) and wrong role (403) -> DENIED entries."""
    client.get("/patients")
    client.get("/patients", headers={"Authorization": "Bearer forged"})
    client.get("/patients", headers=auth_headers("Auditor"))
    log = list(reversed(entries(repo, action="access.denied")))
    assert [(e.actor, e.role, e.outcome) for e in log] == [
        ("anonymous", None, "DENIED"), ("anonymous", None, "DENIED"), ("auditor", "Auditor", "DENIED"),
    ]
    assert {e.resource for e in log} == {"GET /patients"}
    assert [e.detail for e in log] == [
        "missing bearer token", "invalid or expired token", "role Auditor not in ['Doctor', 'Nurse']",
    ]


def test_decryption_failure_is_audited_as_failed(client, auth_headers, app, repo):
    """TC-011 / REQ-011: a reading that fails GCM authentication -> 500 and data.decrypt FAILED."""
    pair(client, auth_headers)
    post_reading(client)
    with app.state.database.engine.begin() as conn:
        blob = conn.execute(text("SELECT vitals_enc FROM readings")).scalar_one()
        conn.execute(text("UPDATE readings SET vitals_enc = :b"), {"b": blob[:-1] + bytes([blob[-1] ^ 1])})
    assert client.get("/patients/P1/readings", headers=auth_headers("Nurse")).status_code == 500
    (entry,) = entries(repo, action="data.decrypt")
    assert (entry.actor, entry.outcome, entry.resource) == ("nurse", "FAILED", "GET /patients/P1/readings")


def test_audit_details_never_contain_vitals_or_names(client, auth_headers, repo):
    """TC-011 / REQ-011: after pairing, readings, reads and failures no entry holds a name or vital."""
    pair(client, auth_headers)
    for second in range(3):
        post_reading(client, second=second)
    post_reading(client, second=3, hr=350)  # implausible
    for role in ("Nurse", "Doctor"):
        client.get("/patients", headers=auth_headers(role))
        client.get("/patients/P1/readings", headers=auth_headers(role))
    client.get("/audit", headers=auth_headers("Auditor"))
    log = entries(repo)
    assert len(log) >= 8
    forbidden = [SECRET_NAME, "Zeynep", *(str(v) for v in VITALS.values()), "350"]
    for entry in log:
        text_fields = " ".join([entry.actor, entry.resource, entry.action, entry.detail])
        assert not [word for word in forbidden if word in text_fields], entry


# --- append-only: triggers and hash chain --------------------------------------------------


def test_update_and_delete_on_audit_log_are_rejected_by_the_database(client, auth_headers, app):
    """TC-011 / REQ-011: raw UPDATE / DELETE (and TRUNCATE on PostgreSQL) on audit_log fail."""
    client.get("/patients", headers=auth_headers("Nurse"))
    statements = ["UPDATE audit_log SET detail = 'edited'", "DELETE FROM audit_log"]
    if dialect(app) == "postgresql":
        statements.append("TRUNCATE audit_log")
    for statement in statements:
        with pytest.raises(DBAPIError, match="audit_log is append-only"):
            with app.state.database.engine.begin() as conn:
                conn.execute(text(statement))
    with app.state.database.engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM audit_log WHERE detail = 'edited'")).scalar() == 0
        assert conn.execute(text("SELECT count(*) FROM audit_log")).scalar() >= 2


def _drop_triggers(app) -> None:
    drop = {
        "sqlite": ["DROP TRIGGER audit_log_no_update", "DROP TRIGGER audit_log_no_delete"],
        "postgresql": ["DROP TRIGGER audit_log_no_update_delete ON audit_log"],
    }[dialect(app)]
    with app.state.database.engine.begin() as conn:
        for statement in drop:
            conn.execute(text(statement))


def test_hash_chain_is_valid_and_links_every_entry(client, auth_headers, repo):
    """TC-011 / REQ-011: the first entry starts at the genesis hash, each next one links to it."""
    pair(client, auth_headers)
    client.get("/patients", headers=auth_headers("Nurse"))
    log = list(reversed(entries(repo)))
    assert log[0].prev_hash == GENESIS_HASH
    assert all(b.prev_hash == a.entry_hash for a, b in zip(log, log[1:], strict=False))
    result = verify_chain(repo)
    assert result.ok and result.entries == len(log) and result.first_broken_id is None


def test_verify_chain_finds_an_entry_edited_with_triggers_dropped(client, auth_headers, app, repo):
    """TC-011 / REQ-011: drop the trigger, edit one row directly -> verify_chain names that row."""
    pair(client, auth_headers)
    client.get("/patients", headers=auth_headers("Nurse"))
    client.get("/patients", headers=auth_headers("Doctor"))
    target = entries(repo, action="patients.list")[-1]  # the nurse's entry (older one)
    _drop_triggers(app)
    with app.state.database.engine.begin() as conn:
        conn.execute(text("UPDATE audit_log SET actor = 'doctor' WHERE id = :id"), {"id": target.id})
    repo.rollback()
    result = verify_chain(repo)
    assert not result.ok
    assert result.first_broken_id == target.id
    assert result.reason == "entry content does not match entry_hash"


def test_verify_chain_finds_a_deleted_entry(client, auth_headers, app, repo):
    """TC-011 / REQ-011: a deleted entry breaks the link of the entry after it."""
    pair(client, auth_headers)
    for role in ("Nurse", "Doctor"):
        client.get("/patients", headers=auth_headers(role))
    log = list(reversed(entries(repo)))
    victim, successor = log[2], log[3]
    _drop_triggers(app)
    with app.state.database.engine.begin() as conn:
        conn.execute(text("DELETE FROM audit_log WHERE id = :id"), {"id": victim.id})
    repo.rollback()
    result = verify_chain(repo)
    assert (result.ok, result.first_broken_id) == (False, successor.id)
    assert result.reason == "prev_hash does not match the previous entry"


def test_concurrent_writers_keep_one_unbroken_chain(tmp_path):
    """TC-011 / REQ-011: 8 threads x 15 entries on a file database -> 120 entries, one valid chain."""
    database = Database(f"sqlite:///{tmp_path / 'audit.db'}")
    database.create_all()
    cipher = FieldCipher(bytes(range(32)))
    log = AuditLog(database, cipher, bytes(range(32, 64)))

    def worker(n: int) -> None:
        for i in range(15):
            log.write(actor=f"user{n}", role="Nurse", action="patients.list", resource="patients",
                      detail=f"call {i}")

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    with open_repository(database, cipher, bytes(range(32, 64))) as repo:
        result = verify_chain(repo)
        hashes = [e.prev_hash for e in repo.iter_audit_chain()]
    database.dispose()
    assert result.ok and result.entries == 120
    assert len(set(hashes)) == 120  # no two entries share a predecessor (no fork)


def test_unknown_outcome_is_refused(app):
    """TC-011 / REQ-011: only OK / DENIED / FAILED can be written."""
    with pytest.raises(ValueError):
        app.state.audit_log.write(actor="x", role=None, action="a", resource="r", outcome="MAYBE")


# --- GET /audit -----------------------------------------------------------------------------


def test_get_audit_is_newest_first_with_filters(client, auth_headers):
    """TC-011 / REQ-011: GET /audit newest first; actor / action filters; limit; read is audited."""
    pair(client, auth_headers)
    client.get("/patients", headers=auth_headers("Nurse"))
    client.get("/patients", headers=auth_headers("Doctor"))
    auditor = auth_headers("Auditor")

    everything = client.get("/audit", headers=auditor).json()
    assert [e["id"] for e in everything] == sorted((e["id"] for e in everything), reverse=True)
    assert set(everything[0]) == {"id", "timestamp", "actor", "role", "action", "resource", "outcome", "detail"}
    assert everything[0]["timestamp"].endswith("Z")

    nurse_lists = client.get("/audit?actor=nurse&action=patients.list", headers=auditor).json()
    assert [(e["actor"], e["action"]) for e in nurse_lists] == [("nurse", "patients.list")]
    assert len(client.get("/audit?limit=2", headers=auditor).json()) == 2
    latest = client.get("/audit?limit=1", headers=auditor).json()[0]
    assert (latest["actor"], latest["action"]) == ("auditor", "audit.read")  # reading is audited


@pytest.mark.parametrize("query", ["limit=0", "limit=1001", "actor=" + "a" * 65])
def test_get_audit_rejects_invalid_queries(client, auth_headers, query):
    """TC-011 / REQ-011: limit outside 1..1000 or an over-long filter -> 422."""
    assert client.get(f"/audit?{query}", headers=auth_headers("Auditor")).status_code == 422


@pytest.mark.parametrize("role", ["Admin", "Doctor", "Nurse"])
def test_only_the_auditor_reads_the_audit_log(client, auth_headers, role):
    """TC-011 / REQ-011: audit entries are readable only by the Auditor role (AC 3)."""
    assert client.get("/audit", headers=auth_headers(role)).status_code == 403
    assert client.get("/audit").status_code == 401
    assert client.get("/audit", headers=auth_headers("Auditor")).status_code == 200
