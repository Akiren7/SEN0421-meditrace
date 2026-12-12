---
tc: TC-018
req: [REQ-018]
level: system
result: PASS
date: 2026-12-12
commit: 03893c2
executed_by: Bahadır Duran
---

# TC-018 — Ingestion latency at 20 patients × 1 reading/s (REQ-018)

## Environment

| Item | Value |
| --- | --- |
| Machine | HP Victus 16-s0xxx laptop, on AC power, Windows power plan "High performance" |
| CPU / RAM | AMD Ryzen 5 7640HS (6 cores / 12 threads, up to 4.3 GHz) / 15.3 GB |
| OS | Windows 11 Home 10.0.26300 |
| Docker | Docker Desktop 29.9.3, WSL 2 VM with 12 CPUs and 7.4 GiB |
| Backend under test | `main` 03893c2 (`v0.3`; the backend code is unchanged on the PR branch). PostgreSQL run: API container `python:3.12-slim@sha256:5e2bdb1b…` (Python 3.12.16) + `postgres:16@sha256:63e83b5a…` (PostgreSQL 16.16), started with `docker compose up -d`, uvicorn without `--reload`, default log level (access log on). In-memory run: uvicorn on the host, Python 3.12.10, no `--reload`, default log level |
| Packages | `backend/requirements.txt` (fastapi 0.162.7, uvicorn 0.54.0, SQLAlchemy 2.1.8, psycopg 3.3.9, cryptography 50.0.2, websockets 17.4) |
| Load generator | `tools/perf/load_test.py` (this PR), host Python 3.12.10, httpx 0.28.1, **same machine as the server** |
| Node | not used |
| Database | **PostgreSQL 16.16 (verdict run)**; SQLite in-memory development mode (comparison run) |

## Procedure

```powershell
# PostgreSQL run (12.12.2026, 15:27:29–15:37:29 local time)
docker compose down -v
docker compose up -d          # .env: DEMO_USERS=1 and a local DEMO_PASSWORD; images pinned by digest
python tools/perf/load_test.py --url http://localhost:8000 --patients 20 --rate 1 --duration 600 `
    --alarms 240 --password <DEMO_PASSWORD> --label postgres `
    --database "PostgreSQL 16.16 (docker compose, pinned digest); API in python:3.12-slim container"

# In-memory comparison run
cd backend; $env:DEMO_PASSWORD="dev-demo"; python -m uvicorn app.main:app --port 8010
python tools/perf/load_test.py --url http://127.0.0.1:8010 --patients 20 --rate 1 --duration 600 `
    --alarms 240 --password dev-demo --label inmemory
```

The harness pairs 20 simulated devices (`SIM-DEV-001…020` → `SIM-P001…020`), then each device sends one reading per second for 600 s with the simulator's `normal` profile; 240 of the 12 000 readings carry a critical SpO₂ 84 (the TC-004 part of the same run). Sending is open loop (every request starts on its own schedule). The HTTP round trip of every `POST /readings` is measured in the client with `time.perf_counter()`. Percentiles: nearest rank.

## Acceptance criterion

SRS v2.1, REQ-018: "Load of 20 simulated patients × 1 reading/s for 10 min (12 000 readings): the time from receipt of `POST /readings` to hand-over of the validated reading to the Alarm Engine and storage is ≤ 200 ms for at least 95 % of readings."

Measured quantity: the client-side HTTP round trip, which **contains** the server time of the criterion plus local network and client overhead — an upper bound (see Deviations).

## Results

| Run | Readings sent | HTTP status | Offered rate | Round trip p50 | **p95** | p99 | max | Schedule lag p95 | Raw data |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **PostgreSQL 16 (Docker) — verdict** | 12 000 | 201 × 12 000 (0 errors) | 20.03 /s | 93.11 ms | **135.89 ms** | 161.37 ms | 205.16 ms | 20.70 ms | [`TC-018-readings-postgres.csv`](TC-018-readings-postgres.csv), [`TC-018-TC-004-summary-postgres.json`](TC-018-TC-004-summary-postgres.json) |
| SQLite in-memory (dev mode) — comparison, **FAIL** | 12 000 offered; **server crashed at t ≈ 97 s** | 201 × 1 922 · **500 × 14** · **422 × 8** (false "not paired") · no answer × 10 056 (connection refused after the crash) | 20.03 /s | 44.54 ms ¹ | 75.29 ms ¹ (all 12 000: 2 060.53 ms) | 105.23 ms ¹ | 307.44 ms ¹ | 19.41 ms | [`TC-018-readings-inmemory.csv`](TC-018-readings-inmemory.csv), [`TC-018-TC-004-summary-inmemory.json`](TC-018-TC-004-summary-inmemory.json) |

¹ of the 1 922 accepted readings only (in-memory run 15:38:06–15:48:18 local time).

PostgreSQL run, p95 per minute (ms): 141.3 · 129.3 · 123.5 · 135.4 · 152.3 · 140.9 · 137.0 · 132.7 · 124.4 · 132.5 — no upward trend over the 10 minutes. 2 of 12 000 readings took more than 200 ms (204.9 ms and 205.2 ms, both at t = 591 s).

## Verdict

**PASS** — on the product configuration (PostgreSQL, Docker) the p95 of the round trip, an upper bound of the REQ-018 time, is 135.89 ms ≤ 200 ms, and all 12 000 readings were accepted (HTTP 201).

## Deviations / problems

1. **Measured in the client, not inside the server.** REQ-018 asks for "receipt → hand-over" inside the backend; the backend has no timing log for this (test plan §9 assumed one; adding it would be new code during the feature freeze). The round trip includes it, so a pass of the round trip implies a pass of the criterion; the true server time is lower.
2. **Client and server on one laptop.** The harness, Docker Desktop and the WSL 2 VM share the CPU; requests to the container also cross the Windows ↔ WSL 2 port forwarding. This makes the numbers worse, not better. The schedule lag (p95 20.7 ms) shows the client kept the 20 readings/s.
3. **In-memory development mode — defect found (not the product configuration).** The in-memory mode (no `DATABASE_URL`, no keys) uses **one** SQLite connection for all threads (`StaticPool`, `backend/app/db.py`). With 20 devices sending in parallel, requests interleave on that connection: 14 × HTTP 500 (`sqlite3.InterfaceError: bad parameter or other API misuse`, `OperationalError: cannot start a transaction within a transaction`, `ValueError: Invalid isoformat string: ''`) and 8 × false 422 "device … is not paired" in the first 97 s, then the uvicorn process died with **exit code 139 (segmentation fault)** — the `sqlite3` C library is not safe for concurrent use of one connection. The same defect showed in a 40-s smoke test with 5 devices (5 × 500, 3 × 422 of 200). Not seen in Sprints 2–3 because the simulator sends sequentially and `TestClient` tests run one request at a time.
   - One reasonable cause was checked (task B2.2.4): the same harness against a **SQLite file** database (`DATABASE_URL=sqlite:///…`, normal connection pool, one connection per thread), 20 devices for 2 min: **2 400 / 2 400 HTTP 201, 40 / 40 alarms, no error** — so the cause is the shared in-memory connection, not SQLite or the load as such. The file database is slower (round trip p95 334.58 ms, > 200 ms: writes are serialised by SQLite's file lock), so it is not a substitute for PostgreSQL in TC-018. Raw data: [`TC-018-readings-sqlitefile.csv`](TC-018-readings-sqlitefile.csv), [`TC-004-server-alarms-sqlitefile.csv`](TC-004-server-alarms-sqlitefile.csv), [`TC-018-TC-004-summary-sqlitefile.json`](TC-018-TC-004-summary-sqlitefile.json) (`--duration 120 --alarms 40`; its "FAIL" flags come from the 200 ms limit and from fewer than 200 alarms in a 2-min check).
   - Not fixed in this sprint (feature freeze, release day): serialising the shared connection with a lock could deadlock where a second session is opened before the first one is committed (audit pattern, ADR-002 / Report 3 problem 8). Recorded as a **known limitation** for the release notes: use PostgreSQL (`docker compose up`) or a SQLite file database for anything with parallel requests (load and fault-injection tools, demo with many patients); the in-memory mode is for single-user development only. This affects Ege's TC-019 (second backend instance, planned in-memory) and Mert's TC-004 browser run and demo: both should use PostgreSQL.
4. The run used the access log at the default level (as shipped); no debug logging, no `--reload`.
