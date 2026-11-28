# Database schema v2 (Sprint 2 PLN-04, extended in Sprint 3 PLN-10)

Owner: ARC-007 Encrypted Data Layer — the **only** component that writes to the database (design decision 2). Defined in `backend/app/models.py`; tables are created on start-up (`create_all`). PostgreSQL 16 in Docker Compose, SQLite for local development and tests (same SQLAlchemy code).

Legend: 🔒 = AES-256-GCM ciphertext (`nonce 12 B || ciphertext || tag 16 B`, REQ-010). All timestamps are stored and returned in **UTC**; naive timestamps are rejected.

## `patients`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | varchar(64) PK | Ward patient number (pseudonymous, e.g. `SIM-P001`) — in clear for queries |
| `name_enc` 🔒 | bytea | Patient name; associated data = patient ID (a ciphertext copied to another row does not decrypt) |
| `name_index` | varchar(64), indexed | `HMAC-SHA256(INDEX_KEY, normalized name)` — exact-match blind index (ADR-001) |
| `created_at` | timestamptz | |

## `devices`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | varchar(64) PK | Device ID sent by the bedside device / simulator |
| `patient_id` | varchar(64) FK → patients.id, **unique**, not null | 1:1 pairing (REQ-013, RCM-008): one device ↔ one patient |
| `paired_at` | timestamptz | |

## `readings`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | integer PK | |
| `patient_id` | varchar(64) FK → patients.id | Taken from the pairing, never from the request (RISK-008) |
| `device_id` | varchar(64) FK → devices.id | |
| `timestamp` | timestamptz | Device measurement time (UTC); index `(patient_id, timestamp)` for "newest first" |
| `received_at` | timestamptz | Server receive time (for the data-loss check REQ-003 in Sprint 3) |
| `valid` | boolean | `false` = failed the REQ-002 plausibility check; never forwarded to the Alarm Engine |
| `vitals_enc` 🔒 | bytea | JSON `{"dia_bp","hr","spo2","sys_bp"}`; associated data = patient ID + device ID |

## `hazard_events` (ARC-004 v0)

| Column | Type | Notes |
| --- | --- | --- |
| `id` | integer PK | |
| `timestamp` | timestamptz | Detection time (UTC) |
| `patient_id` | varchar(64) FK → patients.id, nullable | `null` when unknown (unpaired device) |
| `device_id` | varchar(64), nullable, **no FK** | Unpaired devices are not in `devices` |
| `event_type` | varchar(32), indexed | IMPLAUSIBLE_VALUE · UNPAIRED_DEVICE · DATA_LOSS · ARTEFACT_SUSPECTED · AUTH_FAILURE |
| `risk_id` | varchar(16) | Derived from `event_type` by the hazard log (RISK-002/008/001/002/006) |
| `detail` | text | Rule that was violated and the reading ID — **never** vital values or names |

## `users` (ARC-005, Sprint 3)

Usernames are not health data and stay in clear. Users are created by the demo seeding (`DEMO_USERS=1`); there is no user-management API in v1 (ADR-002).

| Column | Type | Notes |
| --- | --- | --- |
| `id` | integer PK | |
| `username` | varchar(64), **unique** | Login name (`admin`, `doctor`, `nurse`, `auditor` for the demo users) |
| `role` | varchar(16), check `IN ('Admin','Doctor','Nurse','Auditor')` | REQ-009, role matrix SRS §2.3 |
| `password_hash` | varchar(255) | **Argon2id** hash `$argon2id$v=19$m=…,t=…,p=…$salt$hash` — never the password (REQ-008 AC 1) |
| `failed_attempts` | integer | Consecutive failed logins; reset by a success and when the account is locked |
| `locked_until` | timestamptz, nullable | Set to *now + 15 min* by the 5th consecutive failure; login answers 423 until then |
| `created_at` | timestamptz | |

## `audit_log` (ARC-006, Sprint 3) — append-only

| Column | Type | Notes |
| --- | --- | --- |
| `id` | integer PK | Insertion order = chain order |
| `timestamp` | timestamptz | UTC |
| `actor` | varchar(64), indexed | Username; `anonymous` for a request without a valid token |
| `role` | varchar(16), nullable | Role of the actor; null when unknown |
| `action` | varchar(64), indexed | e.g. `auth.login`, `access.denied`, `device.pair`, `patients.list`, `readings.read`, `audit.read`, `data.decrypt` |
| `resource` | varchar(200) | e.g. `patient/P1/readings`, `device/D1`, `GET /patients` |
| `outcome` | varchar(8), check `IN ('OK','DENIED','FAILED')` | |
| `detail` | text | Rule names, counts and IDs only — **never** vital values, patient names or passwords |
| `prev_hash` | varchar(64) | `entry_hash` of the previous entry; 64 × `0` for the first one |
| `entry_hash` | varchar(64), unique | `SHA-256(prev_hash + canonical JSON of timestamp, actor, role, action, resource, outcome, detail)` |

**Append-only enforcement** (REQ-011 AC 2, TC-011), created together with the table:

- SQLite: triggers `audit_log_no_update` / `audit_log_no_delete` → `RAISE(ABORT, 'audit_log is append-only')`.
- PostgreSQL: function `audit_log_append_only()` raising an exception, row trigger `audit_log_no_update_delete` (`BEFORE UPDATE OR DELETE`) and statement trigger `audit_log_no_truncate` (`BEFORE TRUNCATE`).
- Hash chain checked by `app.audit.log.verify_chain()`: reports the first entry whose hash or link does not match (detects edits made with the triggers dropped).

## Not in this schema yet (planned)

- Sprint 3 (other components): `alarms` (ARC-003 persistence, acknowledgement REQ-007, `storage/alarm_store.py`), `thresholds` per patient (REQ-006) — documented by their owner.
- Schema migrations (Alembic) once the schema changes after the architecture freeze; until then `create_all` only creates missing tables.
- Device unpairing / re-pairing (Admin, with audit entry).
