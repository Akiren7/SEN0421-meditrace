# ADR-002 — Authentication, role checks and the append-only audit log

| Field | Value |
| --- | --- |
| Status | **Accepted** (Sprint 3, 28.11.2026; section 5 added after review on 28.11.2026) |
| Decided by | Bahadır Duran (Backend & Security Developer); team decision D-05; reviewed in the PLN-10 pull request (reviewer: Ege Arıcan) |
| Issues | PLN-10; closes the remaining part of PLN-08 (#8, `pytest-cov` pin, RSK-18) |
| Requirements / risks | REQ-008 (login, lockout), REQ-009 (roles), REQ-011 (audit log), REQ-012 (`AUTH_FAILURE` hazard events), REQ-013 (Admin-only pairing) · RISK-006 (unauthorised access), RISK-007 (health-data leak) |
| Components | ARC-005 Auth & RBAC (`backend/app/auth/`), ARC-006 Audit Log (`backend/app/audit/`), ARC-007 Encrypted Data Layer (`users`, `audit_log` tables) |

## Context

Until Sprint 2 every endpoint was open. REQ-008/009/011 require logins, the role permission matrix of SRS §2.3 on every endpoint and an append-only log of every access to patient data. The design decision "single auth gateway + append-only audit" (architecture, A6.1) leaves the details open; this record fixes them so that the other components (Alarm Engine API, Hazard Log API, dashboard) can code against one interface (A6.4).

## Decisions

### 1. Login and passwords (REQ-008)

| Topic | Decision | Reason |
| --- | --- | --- |
| Hashing | **Argon2id** (`argon2-cffi`) with the library defaults (t=3, m=64 MiB, p=4, RFC 9106). Fast parameters only in `tests/conftest.py`. A hash made with other parameters is re-hashed at the next successful login. | Memory-hard, the OWASP recommendation; SRS REQ-008 acceptance criterion 1 (`$argon2id$…` only). |
| Lockout | The **5th consecutive** failed attempt locks the account for **15 min**; the response is **HTTP 423**. While locked, every attempt (even with the right password) gets 423 and the lock is **not extended**. A success before the 5th failure resets the counter; after the lock the user has 5 new attempts. | SRS REQ-008 acceptance criteria 2–4. Not extending the lock prevents an attacker from keeping a nurse locked out for a whole shift by sending one request every 14 min. |
| User enumeration | Unknown user and wrong password give the **same 401 text** (`invalid username or password`), and an unknown user is checked against a dummy Argon2 hash so the timing is similar. | RISK-006: an attacker should not learn which usernames exist. **Known limitation:** the 423 answer does reveal that a *locked* account exists; we accept this because REQ-008/A6.3 require 423, and locking also unknown usernames would need state for arbitrary strings. |
| Hazard log | **Every** failed attempt (401 or 423) writes an `AUTH_FAILURE` hazard event (`RISK-006`); the detail holds only the attempt number, never a name or password. | SRS REQ-008 acceptance criterion 2 says "each failure". The task text mentioned only the lock event; the SRS wins. |
| Clock | `AuthService.clock` is injectable; tests move a fake clock instead of sleeping 15 min. | Testability (TC-008). |

### 2. Tokens

- **JWT, HS256** (`PyJWT`), signed with `JWT_SECRET` (≥ 32 bytes, RFC 7518 §3.2). Claims: `iss=meditrace`, `sub` (username), `role`, `iat`, `exp`.
- Lifetime **8 h** = one ward shift. No refresh token: after the shift the user logs in again.
- `decode_token` accepts **only** HS256 (fixed `algorithms=["HS256"]`), requires all claims and checks the issuer and the role against the four roles. `alg: none`, another algorithm, another key, a changed claim or an expired token → `InvalidToken` → 401.
- The token is stateless: a role change takes effect at the next login. Acceptable for v1 because there is no user-management UI (see "Out of scope").
- `JWT_SECRET` follows the key rule of `DATA_KEY`/`INDEX_KEY`: missing → random per-run secret with a warning **only** for an in-memory database, otherwise the backend refuses to start. It must differ from both data keys.

### 3. Role checks (REQ-009)

- One gateway: `app.auth.deps.get_current_user` (401) and `require_roles(*roles)` (403). Routers declare the roles per endpoint, e.g. `Depends(require_roles("Doctor", "Nurse"))`.
- **Denied calls are audited inside the gateway** (outcome `DENIED`), so a router cannot forget it.
- **TC-009** walks all routes registered in the app and checks every route × 4 roles + no token against a table written in `tests/test_rbac.py`. A route that is not in the table fails the test, so no endpoint can be added without a role decision (RCM-006). FastAPI 0.162 keeps included routers as wrapper objects in `app.routes`; the test walks them recursively and cross-checks against the OpenAPI schema.
- **D-05 — device endpoint:** `POST /readings` has no user token. Devices are on the trusted ward network (recorded assumption, device authentication is out of scope); pairing is Admin-only, so an unknown device still cannot inject data (REQ-013, RISK-008).

### 4. Audit log (REQ-011)

- Fields of the AuditEntry contract plus `prev_hash`, `entry_hash`. `actor` is the username (`anonymous` without a valid token), `role` may be null.
- **What is audited:** every read or change of patient data, pairings, thresholds and alarms (`readings.read`, `patients.list`, `device.pair`, `thresholds.update`, `alarm.ack`, …), every login (`auth.login` OK / FAILED / DENIED while locked), every 401/403 (`access.denied`), reading the audit log itself (`audit.read`) and decryption failures (`data.decrypt`, FAILED).
- **Not audited one by one: device readings** (`POST /readings`, 20 patients × 1 Hz ≈ 1.7 million entries per day). The `readings` row itself records device, patient, measurement time and receive time, and rejected readings are in the hazard log. To be confirmed in the SRS v2.1 wording of REQ-011.
- **Own session per entry**, committed at once, so a request that fails afterwards is still audited.
- **Two layers of append-only protection:**
  1. **Database triggers** created with the table: SQLite `BEFORE UPDATE/DELETE … RAISE(ABORT, 'audit_log is append-only')`; PostgreSQL a trigger function that raises an exception, for `UPDATE OR DELETE` (row trigger) and `TRUNCATE` (statement trigger, because `TRUNCATE` bypasses row triggers).
  2. **Hash chain:** `entry_hash = SHA-256(prev_hash + canonical JSON of the entry)`, first `prev_hash` = 64 zeros. `verify_chain()` recomputes it and reports the first broken entry, which also detects edits made with the triggers dropped (e.g. directly in the database file).
- Appends are serialised (process lock + PostgreSQL advisory lock), otherwise two parallel requests could chain to the same predecessor.
- `detail` texts contain only rule names, counts and IDs — never vital values, patient names or passwords (A6.2, KVKK). Patient IDs are pseudonymous ward numbers.

### 5. Tokens in server logs (added after review, 28.11.2026)

- **Problem:** the A6.3 contract sends the token as a query parameter, `WS /ws/alarms?token=<jwt>`, because the browser WebSocket API cannot set an `Authorization` header. uvicorn 0.54 writes the path **with the query string** to its log for every WebSocket handshake (`'%s - "WebSocket %s" [accepted]'`, `... 403` and other close codes, logger `uvicorn.error`) and for every HTTP request (logger `uvicorn.access`). Whoever can read the server log (`docker compose logs`, a log file) could reuse a nurse's token for up to 8 h — acknowledge alarms, read patient data (RISK-006, RISK-007, KVKK). Our own code never logs tokens (audit entries use the path without the query string). Found by Ege in the review of PR #15.
- **Decision (Sprint 3): mask the token in the log.** `app.auth.log_redaction.TokenRedactingFilter` replaces the value of every `token=` / `access_token=` query parameter by `*`; `create_app()` attaches it to **both** `uvicorn.error` (WebSocket lines) and `uvicorn.access` (HTTP lines). uvicorn configures logging before it imports the app, so the filter stays in place. The filter masks the string arguments **in place**: uvicorn's `AccessFormatter` unpacks exactly five `record.args`; replacing the record by its rendered text with empty `args` (first idea) made every HTTP access line fail with `ValueError` — found only with a real uvicorn process, because `TestClient` does not run uvicorn.
- **Contract unchanged:** `?token=` stays; no change for the dashboard or `tests/test_rbac.py`.
- **Residual risk:** the token is still in the URL, so any other component that logs URLs (a reverse proxy in front of the API, browser history on a shared ward PC) needs the same masking. New risk proposed for the register (ISO 14971 §7.5, risk created by the WebSocket push design): **RISK-014** "JWT in the WebSocket URL is written to a server log and reused" — owner Ege.
- **Stronger alternative for R4 (not decided):** keep tokens out of URLs completely: `POST /ws/ticket` (Bearer header, Doctor/Nurse) returns a single-use ticket valid for 30 s, the WebSocket connects with `?ticket=`; a logged ticket is already used and expired. This changes the A6.3 contract for everybody (new endpoint + matrix row: Bahadır; ticket check in the WebSocket: Ege; ticket request before connecting: Mert; contract: Barış), so it is left for the R4 discussion after the feature freeze.

## Consequences

- Every other member uses the same four names (`CurrentUser`, `get_current_user`, `require_roles`, `decode_token`) and `audit(request, user, action, resource, outcome, detail)`.
- Tests log in through `auth_headers(role)`; pairing in tests needs `auth_headers("Admin")`.
- The development mode (`uvicorn app.main:app --reload` without keys) creates the demo users only when `DEMO_PASSWORD` is set; no password is hard-coded.
- The hash chain proves integrity only for someone who trusts the newest hash. Anchoring it outside the database (e.g. printing the last `entry_hash` in the compliance report) is a possible Sprint 4 step.

## Out of scope for v1

Refresh tokens, logout / token revocation list, user-management UI and API (users are created by the demo seeding or directly in the database), password reset and password policy, multi-factor authentication, device authentication (D-05), rate limiting by IP address.
