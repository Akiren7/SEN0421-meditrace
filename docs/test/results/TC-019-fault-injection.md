---
tc: TC-019
req: [REQ-019]
level: system
result: PASS
date: 2026-12-12
commit: 598e703
executed_by: Ege Arıcan
---

# TC-019 — Fault injection (REQ-019)

This record reports **run 3** (PostgreSQL, 20 parallel senders). That is the product configuration, and its raw data is attached. Runs 1 and 2 are summarised at the end; their raw files were lost when the cloud workspace was replaced, so they do not count as evidence here.

## Environment

| Item | Value |
| --- | --- |
| Machine | Claude Code cloud container (Linux), run on behalf of Ege Arıcan. A 20-min soak with restart check (port 8003) used the same machine during the first 20 minutes; this run used its own backend on port 8001. |
| CPU / RAM | 4 vCPU Intel Xeon @ 2.10 GHz / 15 GB |
| OS | Ubuntu 24.04.5 LTS |
| Python | 3.12.3; FastAPI 0.162.7, uvicorn 0.54.0, SQLAlchemy 2.1.8, psycopg 3.3.9, httpx 0.28.1 (pinned, `backend/requirements.txt`) |
| Database | **PostgreSQL 16.15** (local server, fresh database `meditrace_fault`); throwaway keys for this run |
| Code under test | `598e703` on `feature/PLN-18-soak-fault-risk`. The backend code is identical to `v0.3` (`03893c2`): `git diff 03893c2 598e703 -- backend/` is empty. |
| Run time | 12.12.2026, 19:46:44 – 20:46:44 (Istanbul), 3 600 s |

## Procedure

```
python tools/perf/fault_injection.py --minutes 60 --port 8001 \
    --database-url postgresql+psycopg://meditrace@localhost:5433/meditrace_fault
```

The script starts `uvicorn app.main:app` (no `--reload`, no access log) and pairs 20 devices as Admin. It then sends **20 devices × 1 reading/s for 60 min** (72 000 readings) to `POST /readings`.
- **Parallel:** the 20 readings of each second are sent in parallel (`--concurrency 20`: one request in flight per device, like 20 real devices).
- **Fault rate:** in every second exactly **2 of the 20 readings are faulty (10 %)**. The faults cycle through eight types, 900 each:

| Fault type | Example sent | Expected (SRS / code) |
| --- | --- | --- |
| `out_of_range` | HR 350, HR 15, SpO₂ 40 (all also *critical* values) | 201 `invalid` + `IMPLAUSIBLE_VALUE` hazard (REQ-002) |
| `sys_le_dia` | systolic 95, diastolic 100 | 201 `invalid` + `IMPLAUSIBLE_VALUE` (REQ-002) |
| `wrong_type` | `"72"`, `97.5`, `true`, `null` | 422 |
| `missing_field` | one vital or the timestamp left out | 422 |
| `extra_field` | `patient_id` or `temperature` added | 422 |
| `unknown_device` | a device that was never paired | 422 + `UNPAIRED_DEVICE` hazard (REQ-013) |
| `broken_json` | truncated JSON body | 422 |
| `duplicate_ts` | valid values with the previous reading's timestamp | **not specified in the SRS** (observation) |

After the last reading, before a 10 s silence could raise DATA_LOSS, the script:
1. reads `GET /alarms`, `GET /hazards?limit=10000` and `GET /patients/{id}/readings` for all 20 patients (as Doctor);
2. stops the backend with SIGINT;
3. scans the backend log for tracebacks.

The out-of-range values are chosen so that each one would raise an **immediate HIGH alarm** if it ever reached the Alarm Engine.

## Acceptance criterion

SRS v2.1, REQ-019: *"1-hour fault-injection run at 20 patients × 1 reading/s (72 000 readings), 10 % of them malformed (missing fields, wrong types, invalid JSON) or out of range: (1) 0 crashes / unhandled exceptions / restarts of the service; (2) every valid reading is stored and forwarded; (3) every out-of-range reading produces an `IMPLAUSIBLE_VALUE` hazard event; malformed requests are answered with an HTTP 4xx status."*

## Results

Raw data: [`TC-019-fault-injection.csv`](TC-019-fault-injection.csv) (one row per minute) and [`TC-019-fault-injection.json`](TC-019-fault-injection.json) (summary, responses per fault type).

| Fault type | Sent | Responses | Hazard events |
| --- | --- | --- | --- |
| valid | 64 800 | 201 `accepted` × 64 800 | – |
| out_of_range | 900 | 201 `invalid` × 900 | IMPLAUSIBLE_VALUE: 1 800 for both rows (900 + 900) |
| sys_le_dia | 900 | 201 `invalid` × 900 | (included above) |
| wrong_type | 900 | 422 × 900 | – |
| missing_field | 900 | 422 × 900 | – |
| extra_field | 900 | 422 × 900 | – |
| unknown_device | 900 | 422 × 900 | UNPAIRED_DEVICE: 900 |
| broken_json | 900 | 422 × 900 | – |
| duplicate_ts | 900 | 201 `accepted` × 900 | – (stored as an additional valid reading) |
| **Total** | **72 000** (7 200 faulty = 10.0 %) | 5xx: **0**, transport errors: **0** | |

| Check | Result |
| --- | --- |
| (1) Crashes / unhandled exceptions / restarts | **0**: backend alive for the whole run, 0 tracebacks and 0 "error"/"exception" lines in its log, graceful stop (exit code 0) |
| (2) Every valid reading stored | 64 800 valid sent, 64 800 accepted; **65 700** stored as valid = 64 800 + 900 duplicates |
| (2) Valid readings forwarded to the Alarm Engine | Indirect evidence: **0 DATA_LOSS alarms** for 20 patients in 1 h (the engine received each patient's valid readings) |
| Invalid readings **not** forwarded | **0 THRESHOLD alarms**, although 900 out-of-range readings had critical values (HR 350/15, SpO₂ 40) |
| (3) `IMPLAUSIBLE_VALUE` per out-of-range reading | 1 800 events for 1 800 readings (both implausible types); 1 800 stored with `valid = false` |
| Malformed → 4xx | 4 500 / 4 500 (wrong type, missing field, extra field, unknown device, broken JSON) |
| Unknown device → hazard | 900 `UNPAIRED_DEVICE` events for 900 readings |
| Backend memory (RSS) and CPU | 93.3 MB after 1 min → 94.9 MB after 30 min → 95.3 MB after 60 min (stable; data in PostgreSQL); CPU ≈ 8 % of one core |

## Verdict

**PASS.** All parts of the REQ-019 criterion are met with the product database and 20 parallel devices:
- 0 crashes;
- every valid reading accepted and stored;
- every out-of-range reading marked invalid, with an `IMPLAUSIBLE_VALUE` event, and never forwarded (0 alarms despite critical values);
- every malformed request answered with 422.

## Deviations / problems

- **Earlier runs (same script, same day; raw files lost, so not used as evidence).** Both gave the same counts as run 3: 72 000 readings, 0 × 5xx, 64 800 / 64 800 valid accepted, 65 700 stored valid, 1 800 IMPLAUSIBLE_VALUE, 900 UNPAIRED_DEVICE, 4 500 × 422, 0 alarms.
  - *Run 1*, 15:27–16:27: in-memory SQLite development mode, sequential sender.
  - *Run 2*, 17:10–18:10: PostgreSQL, 20 parallel senders.
  - Run 1 was repeated because Bahadır's TC-018 load test found that the in-memory mode shares one SQLite connection between threads and fails under **parallel** requests (HTTP 500, wrong 422, segfault). Run 1 was sequential, so it did not trigger that defect, but it did not use the product configuration either. The limitation is documented in the TC-018 record and `backend/README.md`.
  - The raw files of runs 1 and 2 were lost when the cloud workspace was replaced at ≈ 19:35, before they were pushed. Run 3 was therefore made with the same script and PostgreSQL configuration as run 2.
- **Duplicate timestamps (observation, not part of the criterion).**
  - A reading with the same `(device_id, timestamp)` as the previous one is accepted and stored again; the SRS has no rule for this.
  - Effect, analysed in risk register v4.0 §3.8 (open point 14): a duplicated violating reading counts twice in the 5-reading window (alarm one reading earlier), and the 24-h chart can show a value twice.
  - No path to a missed alarm was found.
- **Forwarding is shown indirectly** (0 DATA_LOSS alarms), because the test is black-box against the running server; the forwarding itself is unit-tested (TC-015, `tests/test_alarm_service.py`).
- **Machine.** The run used a cloud container, not the laptop named in the task file. CPU stayed low (≈ 8 %), so the 20-min soak that ran at the same time did not limit it.
