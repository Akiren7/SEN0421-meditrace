---
tc: TC-024
req: [REQ-024]
level: system
result: PASS
date: 2026-12-12
commit: 04ce937
executed_by: Ege Arıcan
---

# TC-024 — 8-hour soak and restart (REQ-024)

## Environment

| Item | Value |
| --- | --- |
| Machine | Ege's laptop, on AC power; the script blocked system sleep (`SetThreadExecutionState`). The laptop was used lightly at the same time: VS Code, git, and one 20 × run of a single pytest test. |
| CPU / RAM | Intel64 Family 6 Model 186, 16 logical processors / RAM not recorded |
| OS | Windows 11 (10.0.26300) |
| Python | 3.12.10 in a virtual environment; packages from `backend/requirements.txt` (FastAPI 0.162.7, uvicorn 0.54.0, SQLAlchemy 2.1.8, httpx 0.28.1, websockets 17.4) |
| Database | **SQLite file** (`soak.db` in the run folder), throwaway keys for this run. The task file allows this when PostgreSQL is not used. PostgreSQL restart evidence: see "Supporting run". |
| Code under test | `04ce937` on `feature/PLN-18-soak-fault-risk`; the backend code is identical to `v0.3` (`03893c2`): `git diff 03893c2 04ce937 -- backend/` is empty |
| Run time | 12.12.2026, 15:46:56 – 23:46:56 (Istanbul) soak, restart check until 23:47:12 |

## Procedure

```
.venv\Scripts\python.exe tools/perf/soak_test.py          # defaults: 8 h, 20 patients, port 8000
```

`tools/perf/soak_test.py` starts the backend itself (`python -m uvicorn app.main:app`, no `--reload`, no access log) and pairs 20 devices as Admin. Then for 8 h:

- **Load:** all 20 devices send one reading per second (576 000 readings).
- **Critical episodes:** every 10 min, one patient (in turn) sends SpO₂ 82 % for 30 s, so HIGH alarms exist all the time.
- **Simulated nurse:** acknowledges HIGH alarms that are older than 5 min (`POST /alarms/{id}/ack`).
- **WebSocket client:** one client (Nurse) stays connected to `WS /ws/alarms`, counts messages and would reconnect.
- **Samples:** one per minute, written to the CSV.

**Restart check at the end:**
1. **Set up open alarms.** In the last 3 min, P01–P03 stay critical and P04 gets a short episode (both are HIGH). Then P02's alarm is acknowledged.
2. **Restart.** The backend is stopped gracefully with Ctrl+Break, the Windows equivalent of Ctrl+C (uvicorn handles SIGBREAK), and started again on the same database.
3. **Compare** `GET /alarms` (ACTIVE + ACKNOWLEDGED) before and after the restart: `id`, `state`, `acknowledged_by`, `priority`, `kind`, `patient_id`.
4. **Data loss and duplicates.** All patients send again except P20, which must get a DATA_LOSS alarm. P01–P03 keep sending critical values, which must not create duplicate alarms.

## Acceptance criterion

SRS v2.1, REQ-024: *"(1) 8-hour soak test at 20 patients × 1 reading/s (576 000 readings): 0 crashes, 0 unhandled exceptions. (2) With N ≥ 3 active alarms (including one HIGH not yet acknowledged), the backend is restarted → after restart the same N alarms are present with the same `id`, `priority` and `state`."*

## Results

Raw data: [`TC-024-soak-restart.csv`](TC-024-soak-restart.csv) (480 minute samples) and [`TC-024-soak-restart.json`](TC-024-soak-restart.json) (summary, alarms before/after the restart).

**Soak (8.00 h):**

| After | Readings sent (all HTTP 201) | HTTP errors | Open HIGH alarms | Acknowledgements (total) | WebSocket messages / reconnects |
| --- | --- | --- | --- | --- | --- |
| 1 h | 72 020 | 0 | 1 | 5 | 28 / 0 |
| 2 h | 144 020 | 0 | 1 | 11 | 52 / 0 |
| 4 h | 288 020 | 0 | 1 | 23 | 110 / 0 |
| 6 h | 432 020 | 0 | 1 | 35 | 172 / 0 |
| 8 h | **576 000** | **0** | 4 (final phase) | 47 | 236 / **0** |

- **Backend:** alive in all 480 samples, **0 crashes** (no restart by the script), 0 time gaps (no sleep or hibernation).
- **Client:** loop lag ≤ 0.02 s except in 2 minutes (max 0.44 s); the client kept the 20 readings/s.
- **Unhandled exceptions:** **0** — the backend log of the run (`backend.log`) contains no `Traceback` line (checked on the laptop with `Select-String -Pattern Traceback`: 0 matches). Every unhandled exception in uvicorn is logged with a traceback.

**Restart:**

| Alarm (patient) | Before the restart | After the restart |
| --- | --- | --- |
| `a43d0797…` (P01) | HIGH, ACTIVE, escalated | HIGH, ACTIVE, escalated |
| `263eb435…` (P02) | HIGH, ACKNOWLEDGED by `nurse`, escalated | HIGH, ACKNOWLEDGED by `nurse`, escalated |
| `a191013c…` (P03) | HIGH, ACTIVE, escalated | HIGH, ACTIVE, escalated |
| `8982d47c…` (P04) | HIGH, ACTIVE, escalated (value already normal: latched) | HIGH, ACTIVE, escalated |

- **Alarms:** **N = 4** (≥ 3, three of them HIGH not acknowledged). Lost: **0**, changed: **0** (same `id`, `priority`, `state`, `acknowledged_by`, `escalated_at`).
- **Duplicates:** 0 new HIGH alarms for P01–P03 while their critical values continued after the restart.
- **Stop and start:** graceful stop in 0.33 s; start-up 3.97 s until `/health` answered.
- **Data loss after the restart:** the DATA_LOSS HIGH alarm for the silent patient P20 was raised **9.5 s** after the backend was healthy again (14.3 s after the stop command, which includes stop and start-up). Patients are registered at start-up, so the 10 s window counts from the start of the new process.

**Supporting run (product database).** 20-min soak with the same restart check on **PostgreSQL 16** (cloud container, Linux): **PASS**.
- 24 000 readings, 0 errors.
- N = 6 HIGH alarms (5 ACTIVE, 1 ACKNOWLEDGED) before and after the restart, 0 lost, 0 changed, 0 duplicates.
- DATA_LOSS after 9.8 s.
- Raw data: [`TC-024-soak-restart-pg20min.csv`](TC-024-soak-restart-pg20min.csv), [`.json`](TC-024-soak-restart-pg20min.json).

## Verdict

**PASS** — (1) 8 h at 20 patients × 1 reading/s, 576 000 readings, 0 crashes, 0 unhandled exceptions and 0 HTTP errors; (2) after a restart with N = 4 open HIGH alarms (three of them unacknowledged) the same 4 alarms were present with the same `id`, `priority` and `state`, and data-loss detection worked again.

## Deviations / problems

- **Memory and CPU trend not measured on Windows (tool defect).**
  - The script measured the process ID it had started. On Windows, `.venv\Scripts\python.exe` is a launcher that starts the real interpreter as a child process, so the samples show the launcher (RSS 4.4 MB, CPU 0 %), not uvicorn. The `rss_mb` / `cpu_percent` columns of this run must therefore be ignored.
  - Indicative values from Linux runs of the same backend: PostgreSQL 20-min soak 90.9 → 91.3 MB, TC-019 on PostgreSQL 93.3 → 95.3 MB over 1 h. The memory trend is not part of the REQ-024 criterion.
  - Fix for a future run: measure the child process of the launcher.
- **Exit code 3 at the stop.** After its graceful shutdown, uvicorn re-raises the captured Ctrl+Break signal (`uvicorn/server.py`, `capture_signals`). On Windows the C runtime ends the process with code 3 for that signal. The stop was graceful: the process ended by itself in 0.33 s and the database was intact (all alarms back). uvicorn's start-up failure code is also 3, but it does not apply: the server had been running for 8 h.
- **Earlier soak runs stopped early (not used as evidence).** Two runs in the Claude Code cloud container — 15:39 (SQLite file) and 17:10 (PostgreSQL) — ended after 59 and 67 min.
  - Cause: the container itself was restarted (all processes ended at once). They were not backend crashes: 0 errors until then.
  - Their raw data was lost when the cloud workspace was replaced.
- **Client and server on one laptop**, which makes the run harder, not easier.
