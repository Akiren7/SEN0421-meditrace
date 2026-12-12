---
tc: TC-004
req: [REQ-004]
level: system
result: PASS
date: 2026-12-12
commit: 03893c2
executed_by: Bahadır Duran
partial: true         # server side only; the browser part is Mert's TC-004 record
---

# TC-004 (server side) — Alarm delivery to the dashboard's WebSocket at 20 patients × 1 reading/s (REQ-004)

**Scope of this record:** from the critical reading to the moment the alarm message is **received on `WS /ws/alarms`** — the network layer of the dashboard. The browser part (message received → alarm shown in the banner) is Mert's record `TC-004-browser-alarm-latency.md`; REQ-004 is fully verified only by both records together.

## Environment

Same run and machine as `TC-018-ingestion-latency.md` (one harness run measures both):

| Item | Value |
| --- | --- |
| Machine | HP Victus 16-s0xxx laptop, AMD Ryzen 5 7640HS (6 cores / 12 threads), 15.3 GB RAM, Windows 11 Home 10.0.26300, AC power, "High performance" |
| Backend under test | `main` 03893c2 (`v0.3`). **Verdict run:** `docker compose up -d` — API `python:3.12-slim@sha256:5e2bdb1b…` (Python 3.12.16), PostgreSQL 16.16 `postgres:16@sha256:63e83b5a…`, uvicorn 0.54.0 without `--reload`, Docker Desktop 29.9.3 (WSL 2). Comparison run: in-memory development mode, uvicorn on the host (Python 3.12.10) |
| WebSocket client | `tools/perf/load_test.py`, `websockets` 17.4 (asyncio client), logged in as the demo `nurse`, **same machine as the server** |
| Node / browser | not used (browser part: Mert's record) |
| Database | **PostgreSQL 16.16 (verdict)**; SQLite in-memory (comparison) |

## Procedure

```powershell
docker compose down -v
docker compose up -d
python tools/perf/load_test.py --url http://localhost:8000 --patients 20 --rate 1 --duration 600 `
    --alarms 240 --password <DEMO_PASSWORD> --label postgres
```

1. The harness logs in as `nurse` and opens `WS /ws/alarms?token=…` (first message: snapshot) before the load starts.
2. 20 devices send 1 reading/s for 600 s (12 000 readings). 240 readings — 12 per patient, about every 48 s per patient, between t = 10 s and t = 583 s — carry **SpO₂ 84** (REQ-015 critical limit → immediate HIGH alarm; a drop of at most 15 points, so no RCM-002b artefact alarm).
3. For each critical reading: `t_sent` = `perf_counter()` immediately **before** the HTTP request; `t_ws` = `perf_counter()` when the matching WebSocket `alarm` message (`THRESHOLD`, `HIGH`, `ACTIVE`, vital `spo2`) arrives. Matching by patient and reading timestamp, which the engine copies into the alarm's `timestamp`. Latency = `t_ws − t_sent`. A missing alarm would count as late.
4. Each alarm is acknowledged at once (`POST /alarms/{id}/ack` as `nurse`); the device's next normal reading ends the episode, so the patient can raise the next HIGH alarm.

## Acceptance criterion

SRS v2.1, REQ-004: "Load test with 20 simulated patients × 1 reading/s for 10 min and scripted violations producing at least 200 threshold alarms: for ≥ 99 % of alarms the time from 'validation complete' (§2.6) to the alarm being rendered on the dashboard (WebSocket message received and alarm shown) is ≤ 3 s."

This record checks the first part ("WebSocket message received") with a clock that starts **earlier** than "validation complete" (before the request is sent).

## Results

| Run | Critical readings | Alarms received | Latency p50 | p95 | **p99** | max | **≤ 3 s** | Acknowledged (HTTP 200) | Raw data |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **PostgreSQL 16 (Docker) — verdict** | 240 | 240 (0 missing, 0 unmatched) | 97.04 ms | 135.58 ms | **157.53 ms** | 167.37 ms | **240 / 240 = 100 %** | 240 / 240 (p95 44.3 ms) | [`TC-004-server-alarms-postgres.csv`](TC-004-server-alarms-postgres.csv), [`TC-018-TC-004-summary-postgres.json`](TC-018-TC-004-summary-postgres.json) |
| SQLite in-memory (dev mode) — comparison, **FAIL** | 240 (37 before the server crashed at t ≈ 97 s) | 36 (1 reading got HTTP 500; 203 after the crash) | 43.00 ms ² | 65.04 ms ² | 68.44 ms ² | 68.44 ms ² | 36 / 240 = 15 % | 36 / 36 received | [`TC-004-server-alarms-inmemory.csv`](TC-004-server-alarms-inmemory.csv), [`TC-018-TC-004-summary-inmemory.json`](TC-018-TC-004-summary-inmemory.json) |

² of the 36 received alarms only.

Observation: in all 240 cases the WebSocket message arrived **before** the HTTP response of the triggering reading (1.6–19.8 ms earlier): the Alarm Engine runs and broadcasts inside the `POST /readings` request, so the alarm latency is essentially the ingestion time of TC-018. WebSocket reconnects: 0.

## Verdict

**PASS (server side)** — 240 of 240 alarms (100 % ≥ 99 %, ≥ 200 alarms) reached the dashboard's WebSocket within 3 s on PostgreSQL; the slowest took 167 ms, so 2.8 s of the 3 s budget remain for the browser part (Mert's record).

## Deviations / problems

1. **Clock start:** "validation complete" is not observable from outside without new server code (feature freeze); the clock starts before the request is sent, which includes request transfer and validation — an upper bound.
2. **Not the screen:** the WebSocket receipt is measured in a Python client, not in the browser; rendering is covered by `TC-004-browser-alarm-latency.md` (Mert).
3. **Client and server on one laptop** (see TC-018): makes the numbers worse, not better.
4. Only critical (immediate HIGH) alarms were scripted. For a non-critical MEDIUM alarm the clock starts at the 5th violating reading (SRS §5.2), which goes through the same code path (validation → engine → broadcast in the request); it was not measured separately.
5. In-memory comparison run: the development-mode backend crashed (segmentation fault) after 97 s because all threads share one SQLite connection — defect and cause analysis in `TC-018-ingestion-latency.md`, deviation 3. Every alarm that was raised before the crash arrived within 69 ms, so the alarm path itself is not slow; the failure is the shared connection. Not the product configuration; known limitation for the release notes.
