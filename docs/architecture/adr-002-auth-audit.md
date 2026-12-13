# ADR-002 — Authentication, role checks and the append-only audit log

| Field | Value |
| --- | --- |
| Status | **Accepted** (Sprint 3, 28.11.2026; section 5 added after review on 28.11.2026; hash anchor (§4) and the v1.0 decision on the WebSocket token (§5) added in Sprint 4, 12.12.2026, PLN-22; §4 statement on rejected readings corrected in the release close-out, 13.12.2026, agreed with the author) |
| Decided by | Bahadır Duran (Backend & Security Developer); team decision D-05; reviewed in the PLN-10 pull request (reviewer: Ege Arıcan) |
| Issues | PLN-10; closes the remaining part of PLN-08 (#8, `pytest-cov` pin, RSK-18); token masking PR #26; Sprint 4: PLN-22 (#34) |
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
- **Not audited one by one: device readings** (`POST /readings`, 20 patients × 1 Hz ≈ 1.7 million entries per day). What remains of a reading depends on its kind (corrected 13.12.2026, see SRS v2.2 REQ-011): a plausible reading is stored with device, patient, measurement time and receive time; an out-of-range reading is stored with `valid = false` and creates an `IMPLAUSIBLE_VALUE` hazard event; a reading of an unpaired device gets 422 and creates an `UNPAIRED_DEVICE` hazard event; a malformed request (invalid JSON, missing field, wrong type) gets 422 and leaves **no** record (TC-019: 4 500 malformed requests, 0 hazard events for them). The earlier sentence "rejected readings are in the hazard log" was wrong for malformed requests. Confirmed in the SRS v2.2 wording of REQ-011.
- **Own session per entry**, committed at once, so a request that fails afterwards is still audited.
- **Two layers of append-only protection:**
  1. **Database triggers** created with the table: SQLite `BEFORE UPDATE/DELETE … RAISE(ABORT, 'audit_log is append-only')`; PostgreSQL a trigger function that raises an exception, for `UPDATE OR DELETE` (row trigger) and `TRUNCATE` (statement trigger, because `TRUNCATE` bypasses row triggers).
  2. **Hash chain:** `entry_hash = SHA-256(prev_hash + canonical JSON of the entry)`, first `prev_hash` = 64 zeros. `verify_chain()` recomputes it and reports the first broken entry, which also detects edits made with the triggers dropped (e.g. directly in the database file).
- Appends are serialised (process lock + PostgreSQL advisory lock), otherwise two parallel requests could chain to the same predecessor.
- `detail` texts contain only rule names, counts and IDs — never vital values, patient names or passwords (A6.2, KVKK). Patient IDs are pseudonymous ward numbers.
- **Hash anchor (Sprint 4, PLN-22).** The chain alone proves nothing against someone who can write to the database: after editing an entry they can recompute every later hash, and `verify_chain()` is satisfied again. The newest hash is therefore written down **outside** the database:
  1. `python -m app.audit.verify` (in the API environment, e.g. `docker compose exec api python -m app.audit.verify`) verifies the whole chain and prints the head: `write down <id>:<entry_hash> outside the database`. Exit code 0 = intact, 1 = broken, 2 = configuration/database error; only IDs, times and hashes are printed, never entry details, keys or the database password.
  2. The operator copies `<id>:<entry_hash>` to a place the database administrator cannot change: the release notes (at each release), a daily operations note, or a ticket.
  3. A later check `python -m app.audit.verify --anchor <id>:<entry_hash>` fails (exit 1, "anchored entry has a different hash") if any entry up to the anchored one was changed, deleted or re-chained — `tests/test_audit.py` rewrites a whole chain with the triggers dropped and shows that only the anchor catches it.
  - Limits: entries **after** the newest anchor are protected only by the triggers and the chain; the anchor is a manual step (no automatic daily job in v1).

### 5. Tokens in server logs (added after review, 28.11.2026)

- **Problem:** the A6.3 contract sends the token as a query parameter, `WS /ws/alarms?token=<jwt>`, because the browser WebSocket API cannot set an `Authorization` header. uvicorn 0.54 writes the path **with the query string** to its log for every WebSocket handshake (`'%s - "WebSocket %s" [accepted]'`, `... 403` and other close codes, logger `uvicorn.error`) and for every HTTP request (logger `uvicorn.access`). Whoever can read the server log (`docker compose logs`, a log file) could reuse a nurse's token for up to 8 h — acknowledge alarms, read patient data (RISK-006, RISK-007, KVKK). Our own code never logs tokens (audit entries use the path without the query string). Found by Ege in the review of PR #15.
- **Decision (Sprint 3): mask the token in the log.** `app.auth.log_redaction.TokenRedactingFilter` replaces the value of every `token=` / `access_token=` query parameter by `*`; `create_app()` attaches it to **both** `uvicorn.error` (WebSocket lines) and `uvicorn.access` (HTTP lines). uvicorn configures logging before it imports the app, so the filter stays in place. The filter masks the string arguments **in place**: uvicorn's `AccessFormatter` unpacks exactly five `record.args`; replacing the record by its rendered text with empty `args` (first idea) made every HTTP access line fail with `ValueError` — found only with a real uvicorn process, because `TestClient` does not run uvicorn.
- **Contract unchanged:** `?token=` stays; no change for the dashboard or `tests/test_rbac.py`.
- **Residual risk:** the token is still in the URL, so any other component that logs URLs (a reverse proxy in front of the API, browser history on a shared ward PC) needs the same masking. New risk proposed for the register (ISO 14971 §7.5, risk created by the WebSocket push design): **RISK-014** "JWT in the WebSocket URL is written to a server log and reused" — owner Ege.
- **Stronger alternative discussed for R4:** keep tokens out of URLs completely: `POST /ws/ticket` (Bearer header, Doctor/Nurse) returns a single-use ticket valid for 30 s, the WebSocket connects with `?ticket=`; a logged ticket is already used and expired. This changes the A6.3 contract for everybody (new endpoint + matrix row: Bahadır; ticket check in the WebSocket: Ege; ticket request before connecting: Mert; contract: Barış), so it is left for the R4 discussion after the feature freeze.

### 5a. Decision for release v1.0 (Sprint 4, 12.12.2026, PLN-22 — follow-up of RSK-24)

- **The protocol is not changed for v1.0.** The features are frozen (SDP §2.1, review R3), the dashboard (Mert) and `tests/test_rbac.py` depend on `WS /ws/alarms?token=<jwt>`, and a protocol change on the release day would need new code in three components without time for the R4 tests. `POST /ws/ticket` stays a **recommended future change** (description above).
- **What protects the token in v1.0:**
  1. uvicorn log lines mask every `token=` / `access_token=` value (`TokenRedactingFilter`, PR #26, `tests/test_log_redaction.py`, checked with a real uvicorn process);
  2. our own audit and hazard entries never contain the query string;
  3. the token lives at most 8 h, is bound to one user and role, and every use is audited with that user (`alarms.subscribe`, `alarm.ack`, `readings.read`, …), so a misuse is traceable to the token's owner.
  - Not a protection: a leaked token works just as well in an `Authorization` header, so whoever has it can do everything its role can (read patient data, acknowledge alarms) until it expires.
- **Residual risk (for Ege's evaluation, risk register v4.0):** a token can still leak from a place we do not control — a reverse proxy or browser history on a shared ward PC that keeps full URLs — and be reused until it expires. This belongs to **RISK-006** (unauthorised access) and **RISK-007** (health-data leak); RISK-014 was proposed in Sprint 3 as a separate entry and is not in register v3.0, so the risk owner decides whether to add it or to evaluate it under RISK-006/007. Deployment rule for the release notes: no proxy or access log in front of the API may store query strings unmasked.

## Consequences

- Every other member uses the same four names (`CurrentUser`, `get_current_user`, `require_roles`, `decode_token`) and `audit(request, user, action, resource, outcome, detail)`.
- Tests log in through `auth_headers(role)`; pairing in tests needs `auth_headers("Admin")`.
- The development mode (`uvicorn app.main:app --reload` without keys) creates the demo users only when `DEMO_PASSWORD` is set; no password is hard-coded.
- The hash chain proves integrity only for someone who trusts the newest hash. Since Sprint 4 the newest hash is anchored outside the database with `python -m app.audit.verify` (§4); the v1.0 anchor is written into the release notes.

## Out of scope for v1

Refresh tokens, logout / token revocation list, user-management UI and API (users are created by the demo seeding or directly in the database), password reset and password policy, multi-factor authentication, device authentication (D-05), rate limiting by IP address.
