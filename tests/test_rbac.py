"""TC-009 / REQ-009: every registered route x 4 roles + no token against the role matrix.

The expected result of every route is written in ``MATRIX`` below (A6.3 / A6.7).
The test is parametrized over the routes that are **registered in the app**
(``app.routes``), so routes added by other branches are covered automatically
once they are merged. A registered route that is missing from ``MATRIX`` makes
``test_every_registered_route_is_in_the_role_matrix`` fail: nobody can add an
unguarded endpoint without deciding its roles here (RCM-006).

SRS REQ-009 acceptance criterion: an allowed (route, role) pair returns 2xx, a
forbidden pair 403, a request without a valid token 401. Public routes
(``/health``, API docs, ``POST /auth/login``, the device endpoint
``POST /readings`` - D-05) must answer without a token.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from conftest import TEST_PASSWORD, make_test_settings
from fastapi.routing import APIRoute, APIWebSocketRoute
from fastapi.testclient import TestClient
from starlette.routing import Route
from starlette.websockets import WebSocketDisconnect

from app.main import create_app

ROLES = ("Admin", "Doctor", "Nurse", "Auditor")
PUBLIC = frozenset({"public"})
ANY_ROLE = frozenset(ROLES)
CLINICAL = frozenset({"Doctor", "Nurse"})
IDENTITIES = (None, *ROLES)  # None = request without token
T0 = datetime(2026, 11, 28, 10, 0, 0, tzinfo=UTC)
PAIRING = {"device_id": "D1", "patient_id": "P1", "patient_name": "Test Patient"}
_ticks = iter(range(1, 1_000_000))


def _reading(_client, _headers) -> dict:
    timestamp = (T0 + timedelta(seconds=next(_ticks))).isoformat()
    return {"device_id": "D1", "timestamp": timestamp, "hr": 72, "sys_bp": 120, "dia_bp": 80, "spo2": 97}


def _current_thresholds(client, headers) -> Any:
    return client.get("/patients/P1/thresholds", headers=headers("Doctor")).json()


@dataclass(frozen=True)
class Rule:
    """Who may call a route and how to build a request that should succeed (2xx)."""

    allowed: frozenset[str]
    body: dict | Callable[[TestClient, Callable], Any] | None = None
    params: dict[str, str] = field(default_factory=dict)
    expect_2xx: bool = True  # False: success needs state the matrix cannot create (see note)


# (method, path with "{}" for every path parameter) -> Rule.  Keep in sync with A6.3.
MATRIX: dict[tuple[str, str], Rule] = {
    ("GET", "/health"): Rule(PUBLIC),
    ("GET", "/openapi.json"): Rule(PUBLIC),
    ("GET", "/docs"): Rule(PUBLIC),
    ("GET", "/docs/oauth2-redirect"): Rule(PUBLIC),
    ("GET", "/redoc"): Rule(PUBLIC),
    ("POST", "/auth/login"): Rule(PUBLIC, body={"username": "doctor", "password": TEST_PASSWORD}),
    ("GET", "/auth/me"): Rule(ANY_ROLE),
    ("POST", "/devices/pair"): Rule(frozenset({"Admin"}), body=PAIRING),
    ("POST", "/readings"): Rule(PUBLIC, body=_reading),  # device endpoint, D-05
    ("GET", "/patients"): Rule(CLINICAL),
    ("GET", "/patients/{}/readings"): Rule(CLINICAL, params={"limit": "5"}),
    # --- Ege, PLN-09/11/14 (covered as soon as the routes are registered) ---
    ("GET", "/patients/{}/thresholds"): Rule(CLINICAL),
    ("PUT", "/patients/{}/thresholds"): Rule(frozenset({"Doctor"}), body=_current_thresholds),
    ("GET", "/alarms"): Rule(CLINICAL),
    # 2xx needs an ACTIVE alarm (404 for an unknown ID): verified by TC-007 in Ege's tests.
    ("POST", "/alarms/{}/ack"): Rule(CLINICAL, expect_2xx=False),
    ("GET", "/hazards"): Rule(frozenset({"Doctor", "Auditor"})),
    ("GET", "/audit"): Rule(frozenset({"Auditor"})),
    ("WS", "/ws/alarms"): Rule(CLINICAL),
}
PATH_VALUES = {"patient_id": "P1"}  # any other path parameter gets "unknown-id"


def _template(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "{}", path)


def _walk(routes, prefix: str = ""):
    """Yield (method, path) of all routes, also inside included routers.

    FastAPI 0.162 keeps ``include_router`` routers as wrapper objects in
    ``app.routes`` instead of copying their routes (found in Sprint 3), so the
    routers are walked recursively.
    """
    for route in routes:
        inner = getattr(route, "original_router", None)
        if inner is not None:
            context = getattr(route, "include_context", None)
            yield from _walk(inner.routes, prefix + (getattr(context, "prefix", "") or ""))
        elif isinstance(route, APIWebSocketRoute):
            yield "WS", prefix + route.path
        elif isinstance(route, (APIRoute, Route)):
            for method in sorted(route.methods or ()):
                if method not in ("HEAD", "OPTIONS"):
                    yield method, prefix + route.path


def registered_routes() -> tuple[list[tuple[str, str]], set[tuple[str, str]]]:
    """Routes found by walking the app, and the (method, path) pairs of its OpenAPI schema."""
    application = create_app(make_test_settings())
    found = list(dict.fromkeys(_walk(application.routes)))
    openapi = {
        (method.upper(), path)
        for path, operations in application.openapi()["paths"].items()
        for method in operations
    }
    application.state.database.dispose()
    return found, openapi


ROUTES, OPENAPI_ROUTES = registered_routes()


def test_route_discovery_sees_every_documented_endpoint():
    """TC-009 / REQ-009: the walker finds every OpenAPI operation, so no route escapes the matrix."""
    assert OPENAPI_ROUTES <= set(ROUTES), f"not found by the walker: {OPENAPI_ROUTES - set(ROUTES)}"
    assert {("POST", "/auth/login"), ("POST", "/devices/pair"), ("GET", "/audit")} <= set(ROUTES)


def test_every_registered_route_is_in_the_role_matrix():
    """TC-009 / REQ-009: no registered route without an entry in the role matrix (RCM-006)."""
    missing = [f"{method} {path}" for method, path in ROUTES if (method, _template(path)) not in MATRIX]
    assert not missing, (
        f"routes without a role decision: {missing} - add them to MATRIX in tests/test_rbac.py "
        "(A6.3 / A6.7) and protect them with require_roles()"
    )


@pytest.fixture
def ward(client, auth_headers):
    """One paired patient with one reading, so that allowed calls can return 2xx."""
    assert client.post("/devices/pair", json=PAIRING, headers=auth_headers("Admin")).status_code == 201
    assert client.post("/readings", json=_reading(None, None)).status_code == 201
    return auth_headers


def _url(path: str) -> str:
    return re.sub(r"\{([^}]+)\}", lambda m: PATH_VALUES.get(m.group(1), "unknown-id"), path)


def _websocket_result(client: TestClient, path: str, token: str | None) -> int | str:
    url = _url(path) + (f"?token={token}" if token else "")
    try:
        with client.websocket_connect(url) as websocket:
            message = websocket.receive_json()
            return f"accepted:{message.get('type')}"
    except WebSocketDisconnect as exc:
        return exc.code


@pytest.mark.parametrize("identity", IDENTITIES, ids=lambda i: i or "no-token")
@pytest.mark.parametrize(("method", "path"), ROUTES, ids=[f"{m} {p}" for m, p in ROUTES])
def test_route_follows_the_role_matrix(ward, client, method, path, identity):
    """TC-009 / REQ-009: allowed role -> 2xx, other role -> 403, no token -> 401 (public: no token needed)."""
    rule = MATRIX.get((method, _template(path)))
    if rule is None:
        pytest.fail(f"{method} {path} is not in MATRIX (see test_every_registered_route_is_in_the_role_matrix)")
    headers = ward(identity) if identity else {}
    allowed = rule.allowed is PUBLIC or identity in rule.allowed

    if method == "WS":
        token = headers.get("Authorization", "").removeprefix("Bearer ") or None
        result = _websocket_result(client, path, token)
        expected = "accepted:snapshot" if allowed else (4401 if identity is None else 4403)
        assert result == expected, f"WS {path} as {identity or 'no token'}: got {result}"
        return

    body = rule.body(client, ward) if callable(rule.body) else rule.body
    response = client.request(method, _url(path), headers=headers, params=rule.params, json=body)
    who = identity or "no token"
    if allowed:
        assert response.status_code not in (401, 403), f"{method} {path} as {who}: {response.status_code}"
        if rule.expect_2xx:
            assert 200 <= response.status_code < 300, (
                f"{method} {path} as {who}: {response.status_code} {response.text[:200]}"
            )
        else:
            assert response.status_code < 500, f"{method} {path} as {who}: {response.status_code}"
    elif identity is None:
        assert response.status_code == 401, f"{method} {path} without token: {response.status_code}"
    else:
        assert response.status_code == 403, f"{method} {path} as {who}: {response.status_code}"
