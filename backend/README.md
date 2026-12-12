# Backend (Python 3.12 / FastAPI)

Components: ARC-002 Ingestion & Validation · ARC-003 Alarm Engine · ARC-004 Hazard Log · ARC-005 Auth & RBAC · ARC-006 Audit Log · ARC-007 Encrypted Data Layer.

SOUP (exact versions in `requirements.txt`, rationale in `docs/architecture/soup.md`): FastAPI, uvicorn, SQLAlchemy, PostgreSQL 16 (psycopg), `cryptography` (AES-256-GCM), `argon2-cffi` (Argon2id), PyJWT (HS256 tokens), websockets.

## Run locally (development mode)

From `backend/`, without any keys the backend uses random per-run keys and an **in-memory** database (everything is lost on restart). Set `DEMO_PASSWORD` to get the demo users `admin`, `doctor`, `nurse`, `auditor` (one per role):

```bash
pip install -r requirements.txt
DEMO_PASSWORD=dev-demo uvicorn app.main:app --reload      # bash
# PowerShell:  $env:DEMO_PASSWORD="dev-demo"; uvicorn app.main:app --reload
```

Then, from the repository root, the simulator logs in as `admin` (it reads `DEMO_PASSWORD` or `--password`):

```bash
python simulator/simulator.py --patients 5 --password dev-demo
```

API docs: http://localhost:8000/docs (use **Authorize** with the `access_token` from `POST /auth/login`).

> **Limitation of the in-memory mode (found 12.12.2026, PLN-17):** it shares **one** SQLite connection between all threads (`StaticPool`). Requests that arrive at the same time corrupt each other's transactions — HTTP 500 and false "device not paired" (422) answers. The sequential simulator and one dashboard rarely trigger it; parallel senders (load or fault-injection tools) do. For load tests, the soak test and the demo with many patients use PostgreSQL (`docker compose up`) — see `tools/perf/README.md`.

## Environment variables

| Variable | Meaning |
| --- | --- |
| `DATABASE_URL` | SQLAlchemy URL; default `sqlite:///./meditrace.db` with keys, in-memory without |
| `DATA_KEY`, `INDEX_KEY` | Base64 of 32 random bytes each, different (REQ-010, ADR-001) |
| `JWT_SECRET` | ≥ 32 bytes, signs the 8-hour access tokens; required with a persistent database (ADR-002) |
| `DEMO_USERS` | `1` = create the four demo users at start-up (always on in development mode) |
| `DEMO_PASSWORD` | Password of the demo users; required with `DEMO_USERS=1` |
| `TEST_DATABASE_URL` | Tests only: run the suite against this database (e.g. PostgreSQL) instead of in-memory SQLite |

Docker Compose (PostgreSQL 16) reads the same variables from `.env` (copy `.env.example`; never commit `.env`).

## API and roles (Sprint 3)

`POST /auth/login` (public) → bearer token · `GET /auth/me` (any role) · `POST /devices/pair` (Admin) · `POST /readings` (device endpoint, no user token — D-05) · `GET /patients`, `GET /patients/{id}/readings` (Doctor, Nurse) · `GET /audit` (Auditor). Alarm, threshold and hazard endpoints: see the alarm service. Every role check and every access to patient data is written to the append-only audit log (ADR-002).

## Audit hash anchor (Sprint 4, PLN-22)

`python -m app.audit.verify` verifies the audit hash chain and prints its head, `<id>:<entry_hash>`, which is written down outside the database (release notes, operations note). `--anchor <id>:<entry_hash>` checks a written-down anchor later; `--json` for machine-readable output. Run it with the same environment as the API, e.g. `docker compose exec api python -m app.audit.verify`. Exit code 0 intact, 1 broken or anchor mismatch, 2 configuration error (ADR-002 §4).

## Performance (Sprint 4, PLN-17)

Load harness and encryption benchmark: `tools/perf/README.md`; results in `docs/test/results/` (TC-018, TC-004 server side, TC-020).

## Tests

`pytest` from the repository root. Shared fixtures in `tests/conftest.py`: `app`, `client`, `auth_headers(role)`, `auth_clock`, `repo`.
