"""Tests of Auth & RBAC (ARC-005): login, Argon2id, lockout (TC-008) and tokens (TC-009).

Time is moved with the fake lockout clock (``auth_clock``), never with sleep.
"""
from __future__ import annotations

from datetime import timedelta

import jwt
import pytest
from argon2 import PasswordHasher, Type
from conftest import TEST_JWT_SECRET, TEST_PASSWORD, make_test_settings
from sqlalchemy import text

from app.auth.deps import require_roles
from app.auth.passwords import Passwords, default_password_hasher
from app.auth.service import AuthService
from app.auth.tokens import InvalidToken, create_access_token, decode_token
from app.config import ConfigError, Settings, generate_key
from app.models import utc_now

INVALID = {"detail": "invalid username or password"}


def login(client, username="nurse", password=TEST_PASSWORD):
    return client.post("/auth/login", json={"username": username, "password": password})


def auth_failures(repo) -> list:
    return [e for e in repo.list_hazard_events() if e.event_type == "AUTH_FAILURE"]


# --- TC-008: login and Argon2id ----------------------------------------------------------


def test_login_returns_bearer_token_for_one_shift(client):
    """TC-008 / REQ-008: correct username and password -> 200 with an 8-hour bearer token."""
    response = login(client)
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"access_token", "token_type", "expires_in", "username", "role"}
    assert (body["token_type"], body["expires_in"]) == ("bearer", 8 * 3600)
    assert (body["username"], body["role"]) == ("nurse", "Nurse")

    me = client.get("/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200 and me.json() == {"username": "nurse", "role": "Nurse"}


def test_wrong_password_and_unknown_user_get_the_same_answer(client, app, monkeypatch):
    """TC-008 / REQ-008: wrong password and unknown user -> same 401 text, both run Argon2."""
    verified = []
    passwords = app.state.auth_service.passwords
    real_verify = passwords.verify
    monkeypatch.setattr(passwords, "verify", lambda h, p: verified.append(h) or real_verify(h, p))

    wrong = login(client, password="wrong-password")
    unknown = login(client, username="nobody", password="wrong-password")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == INVALID
    assert wrong.headers["WWW-Authenticate"] == unknown.headers["WWW-Authenticate"] == "Bearer"
    assert len(verified) == 2  # the unknown user is checked against a dummy hash (similar timing)


def test_passwords_are_stored_only_as_argon2id_hashes(client, app):
    """TC-008 / REQ-008: the users table holds $argon2id$ hashes, never the password."""
    with app.state.database.engine.connect() as conn:
        rows = conn.execute(text("SELECT username, role, password_hash FROM users")).all()
    assert {(r.username, r.role) for r in rows} == {
        ("admin", "Admin"), ("doctor", "Doctor"), ("nurse", "Nurse"), ("auditor", "Auditor"),
    }
    for row in rows:
        assert row.password_hash.startswith("$argon2id$")
        assert TEST_PASSWORD not in row.password_hash
    assert TEST_PASSWORD not in login(client).text  # never returned either


def test_production_hasher_is_argon2id_with_library_defaults():
    """TC-008 / REQ-008: production parameters are the argon2-cffi Argon2id defaults."""
    hasher = default_password_hasher()
    assert hasher.type is Type.ID and (hasher.time_cost, hasher.memory_cost) == (3, 65536)
    with pytest.raises(ValueError, match="Argon2id"):
        Passwords(PasswordHasher(type=Type.I))
    passwords = Passwords(PasswordHasher(time_cost=1, memory_cost=8, parallelism=1))
    assert passwords.verify("not-a-hash", "x") is False and passwords.needs_rehash("not-a-hash")


def test_hash_with_old_parameters_is_upgraded_at_login(client, app, repo):
    """TC-008 / REQ-008: a hash made with other Argon2 parameters is re-hashed after login."""
    old_hash = PasswordHasher(time_cost=2, memory_cost=16, parallelism=1).hash(TEST_PASSWORD)
    repo.set_password_hash("doctor", old_hash)
    repo.commit()
    assert login(client, "doctor").status_code == 200
    new_hash = repo.get_user("doctor").password_hash
    assert new_hash != old_hash and new_hash.startswith("$argon2id$v=19$m=8,t=1,p=1$")


@pytest.mark.parametrize(
    "body",
    [{"username": "nurse"}, {"password": "x"}, {"username": "", "password": "x"},
     {"username": "nurse", "password": "x", "role": "Admin"}, {"username": "a b", "password": "x"},
     {"username": "nurse", "password": "x" * 257}],
)
def test_malformed_login_body_is_rejected(client, body):
    """TC-008 / REQ-008: malformed login bodies -> 422 (no role can be sent, password length capped)."""
    assert client.post("/auth/login", json=body).status_code == 422


# --- TC-008: lockout after 5 consecutive failures --------------------------------------


def test_fifth_failure_locks_and_right_password_is_refused_while_locked(client, repo, auth_clock):
    """TC-008 / REQ-008: 4 failures -> 401; 5th -> 423 locked; 6th with right password -> 423."""
    for _ in range(4):
        assert login(client, password="wrong").status_code == 401
    fifth = login(client, password="wrong")
    assert fifth.status_code == 423
    assert "locked for 15 minutes" in fifth.json()["detail"]
    sixth = login(client)  # correct password
    assert sixth.status_code == 423

    user = repo.get_user("nurse")
    assert user.locked_until == auth_clock.now + timedelta(minutes=15)
    events = auth_failures(repo)
    assert len(events) == 6  # every failed attempt is a hazard event (SRS REQ-008 AC 2)
    assert {e.risk_id for e in events} == {"RISK-006"}
    assert "account locked" in events[4].detail and "locked" in events[5].detail


def test_account_unlocks_after_15_minutes(client, auth_clock):
    """TC-008 / REQ-008: still locked at 14:59 min, the right password is accepted at 15:00 min."""
    for _ in range(5):
        login(client, password="wrong")
    auth_clock.advance(minutes=14, seconds=59)
    assert login(client).status_code == 423
    auth_clock.advance(seconds=1)
    assert login(client).status_code == 200


def test_attempts_while_locked_do_not_extend_the_lock(client, repo, auth_clock):
    """TC-008 / REQ-008: attempts during the lock neither extend it nor count as new failures."""
    for _ in range(5):
        login(client, password="wrong")
    locked_until = repo.get_user("nurse").locked_until
    auth_clock.advance(minutes=10)
    for _ in range(3):
        assert login(client, password="wrong").status_code == 423
    repo.rollback()  # see the committed state of the other session
    assert repo.get_user("nurse").locked_until == locked_until


def test_after_the_lock_the_counter_starts_again(client, auth_clock):
    """TC-008 / REQ-008: after the 15 min the user has 5 new attempts (4 x 401, then 423)."""
    for _ in range(5):
        login(client, password="wrong")
    auth_clock.advance(minutes=15)
    assert [login(client, password="wrong").status_code for _ in range(5)] == [401] * 4 + [423]


def test_success_before_the_fifth_failure_resets_the_counter(client, repo):
    """TC-008 / REQ-008: 4 failures, a success, 4 failures -> never locked (consecutive only)."""
    for _ in range(4):
        assert login(client, password="wrong").status_code == 401
    assert login(client).status_code == 200
    assert repo.get_user("nurse").failed_attempts == 0
    for _ in range(4):
        assert login(client, password="wrong").status_code == 401
    assert login(client).status_code == 200


def test_lockout_is_per_account(client):
    """TC-008 / REQ-008: locking the nurse does not affect the doctor."""
    for _ in range(5):
        login(client, password="wrong")
    assert login(client).status_code == 423
    assert login(client, "doctor").status_code == 200


def test_unknown_user_failures_are_hazard_events_without_lock(client, repo):
    """TC-008 / REQ-008: failures for an unknown username -> 401 + AUTH_FAILURE, never 423."""
    assert [login(client, "ghost", "x").status_code for _ in range(6)] == [401] * 6
    events = auth_failures(repo)
    assert len(events) == 6 and all("unknown username" in e.detail for e in events)


def test_auth_service_clock_and_demo_users(app, repo):
    """TC-008 / REQ-008: default clock is real UTC time; demo-user seeding is idempotent."""
    service = AuthService(app.state.auth_service.passwords)
    assert abs(service.clock() - utc_now()) < timedelta(seconds=5)
    assert service.ensure_demo_users(repo, TEST_PASSWORD) == ["admin", "doctor", "nurse", "auditor"]
    assert service.ensure_demo_users(repo, "another-password") == []  # idempotent, nothing reset


# --- TC-009: tokens (no / invalid / expired token -> 401) --------------------------------


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_missing_or_malformed_authorization_gives_401(client):
    """TC-009 / REQ-009: no header, wrong scheme or garbage token -> 401 with WWW-Authenticate."""
    for headers in ({}, {"Authorization": "Basic bnVyc2U6eA=="}, bearer("not-a-jwt"), bearer("")):
        response = client.get("/auth/me", headers=headers)
        assert response.status_code == 401, headers
        assert response.headers["WWW-Authenticate"] == "Bearer"
        assert response.json() == {"detail": "not authenticated"}


def test_expired_token_gives_401(client, app):
    """TC-009 / REQ-009: a token older than 8 h is rejected."""
    settings = app.state.settings
    expired, _ = create_access_token("nurse", "Nurse", settings, now=utc_now() - timedelta(hours=8, seconds=1))
    valid, _ = create_access_token("nurse", "Nurse", settings, now=utc_now() - timedelta(hours=7, minutes=59))
    assert client.get("/auth/me", headers=bearer(expired)).status_code == 401
    assert client.get("/auth/me", headers=bearer(valid)).status_code == 200


def test_tampered_token_gives_401(client, app):
    """TC-009 / REQ-009: changing the role claim breaks the signature -> 401 (no privilege escalation)."""
    token, _ = create_access_token("nurse", "Nurse", app.state.settings)
    header, payload, signature = token.split(".")
    forged_payload = jwt.utils.base64url_encode(
        jwt.utils.base64url_decode(payload).replace(b'"Nurse"', b'"Admin"')
    ).decode()
    assert client.get("/auth/me", headers=bearer(f"{header}.{forged_payload}.{signature}")).status_code == 401
    assert client.get("/auth/me", headers=bearer(token[:-2] + "xx")).status_code == 401


@pytest.mark.parametrize(
    ("claims", "key", "algorithm"),
    [
        ({"role": "Admin"}, b"another-secret-of-at-least-32-bytes!", "HS256"),  # wrong key
        ({"role": "Superuser"}, TEST_JWT_SECRET, "HS256"),  # unknown role
        ({"iss": "someone-else"}, TEST_JWT_SECRET, "HS256"),  # wrong issuer
        ({"role": None}, TEST_JWT_SECRET, "HS256"),  # role missing
        ({"exp": None}, TEST_JWT_SECRET, "HS256"),  # no expiry
        ({}, TEST_JWT_SECRET * 2, "HS512"),  # other algorithm
        ({}, None, "none"),  # unsigned token
    ],
)
def test_forged_tokens_are_rejected(client, app, claims, key, algorithm):
    """TC-009 / REQ-009: wrong key, unknown role, wrong issuer, missing claim, other alg, alg=none -> 401."""
    now = int(utc_now().timestamp())
    payload = {"iss": "meditrace", "sub": "mallory", "role": "Admin", "iat": now, "exp": now + 3600}
    payload.update(claims)
    payload = {k: v for k, v in payload.items() if v is not None}
    token = jwt.encode(payload, key, algorithm=algorithm)
    with pytest.raises(InvalidToken):
        decode_token(token, app.state.settings)
    assert client.get("/auth/me", headers=bearer(token)).status_code == 401


def test_token_from_another_deployment_is_rejected(app):
    """TC-009 / REQ-009: a token signed with another JWT_SECRET is invalid here."""
    other = make_test_settings(jwt_secret=b"x" * 32)
    token, _ = create_access_token("admin", "Admin", other)
    with pytest.raises(InvalidToken):
        decode_token(token, app.state.settings)
    assert decode_token(token, other).role == "Admin"


def test_require_roles_rejects_unknown_role_names():
    """TC-009 / REQ-009: a guard can only be built from the four roles of the matrix."""
    with pytest.raises(ValueError):
        require_roles("Admin", "Root")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        require_roles()
    assert require_roles("Doctor", "Nurse").allowed_roles == {"Doctor", "Nurse"}


# --- TC-008: configuration of secrets and demo users --------------------------------------


KEYS = {"DATA_KEY": generate_key(), "INDEX_KEY": generate_key()}


def test_jwt_secret_is_required_for_a_persistent_database():
    """TC-008 / REQ-008: no JWT_SECRET with a persistent database -> start-up error."""
    with pytest.raises(ConfigError, match="JWT_SECRET is required"):
        Settings.from_env(KEYS)
    with pytest.raises(ConfigError, match="at least 32 bytes"):
        Settings.from_env({**KEYS, "JWT_SECRET": "too-short"})
    settings = Settings.from_env({**KEYS, "JWT_SECRET": "s" * 32})
    assert settings.jwt_secret == b"s" * 32 and "s" * 32 not in repr(settings)
    assert settings.token_lifetime == timedelta(hours=8) and not settings.demo_users


def test_missing_jwt_secret_in_memory_gives_random_secret_with_warning(caplog):
    """TC-008 / REQ-008: development mode without JWT_SECRET -> random per-run secret + warning."""
    with caplog.at_level("WARNING", logger="meditrace.config"):
        first = Settings.from_env({**KEYS, "DATABASE_URL": "sqlite://"})
        second = Settings.from_env({})
    assert first.jwt_secret != second.jwt_secret and len(first.jwt_secret) >= 32
    assert "JWT_SECRET is not set" in caplog.text


def test_demo_users_need_a_password(caplog):
    """TC-008 / REQ-008: DEMO_USERS=1 needs DEMO_PASSWORD; dev mode without it has no demo users."""
    persistent = {**KEYS, "JWT_SECRET": "s" * 32}
    with pytest.raises(ConfigError, match="DEMO_PASSWORD"):
        Settings.from_env({**persistent, "DEMO_USERS": "1"})
    enabled = Settings.from_env({**persistent, "DEMO_USERS": "1", "DEMO_PASSWORD": "demo-pw"})
    assert enabled.demo_users and "demo-pw" not in repr(enabled)
    with caplog.at_level("WARNING", logger="meditrace.config"):
        dev = Settings.from_env({})
    assert not dev.demo_users and "DEMO_PASSWORD is not set" in caplog.text
    assert Settings.from_env({"DEMO_PASSWORD": "demo-pw"}).demo_users  # dev mode: always on


@pytest.mark.parametrize(
    "overrides",
    [{"jwt_secret": b"short"}, {"jwt_secret": bytes(range(32))}, {"token_lifetime": timedelta(0)},
     {"demo_users": True, "demo_password": None}],
)
def test_settings_reject_unsafe_auth_values(overrides):
    """TC-008 / REQ-008: short secret, secret equal to DATA_KEY, zero lifetime, demo users without password."""
    with pytest.raises(ConfigError):
        make_test_settings(**overrides)
