# Report 3 notes — Ege Arıcan (Risk Management Lead)

## Work done
- **D-01 (NEWS2 ALIGN):** engine defaults HR critical low 41, systolic non-critical low 91; boundary tests updated (HR 41 not critical / 40 → HIGH, systolic 91 normal / 90 → MEDIUM). Commit fff992d. TC-015.
- **PLN-11 — alarm life cycle and escalation** (`backend/app/alarm/lifecycle.py`, pure Python, time passed in). Commit c4d8819.
  - D-02: HIGH alarms latch until acknowledged; MEDIUM/LOW resolve themselves; MEDIUM superseded by HIGH; an acknowledgement never silences a new episode.
  - `acknowledge(alarm_id, user, now)`, rejecting non-active alarms.
  - D-03 / RCM-005b / **REQ-025:** `check_escalation(now)`, once per alarm, 60 s after it was raised.
  - `register_patient(patient_id, now)` (REQ-003 gap from Report 2).
  - Restart restore of open alarms without raising them twice (REQ-024).
- **Encrypted alarm store** (`backend/app/storage/alarm_store.py`, extension of ARC-007):
  - `alarms` table with the value AES-256-GCM encrypted (REQ-010);
  - `patient_thresholds` table, so a Doctor's threshold override survives a restart.
  - Commit 9608195.
- **PLN-09 — alarm service** (`backend/app/alarm/service.py`, `install_alarm_service(app)`, one line in `main.py`). Commit 16946d1.
  - `alarm_sink`, plus `on_device_paired` for Bahadır's pairing endpoint.
  - 1 Hz background tick: data loss and escalation.
  - Hazard events DATA_LOSS (RISK-001) and ARTEFACT_SUSPECTED (RISK-002), with no vital values in `detail`.
  - Broadcaster for the WebSocket (thread-safe).
  - Start-up: reload open alarms and thresholds, register every paired patient.
- **PLN-11 — API** (after merging Bahadır's PR #15 into my branch): commits 50b1e95, 914b794.
  - `GET /alarms` (HIGH → MEDIUM → LOW, filters), `POST /alarms/{id}/ack` (200/403/404/409, audited `alarm.ack`).
  - `GET`/`PUT /patients/{id}/thresholds` (Doctor only, 422 if inconsistent, audited `thresholds.update` with vital names only).
  - `WS /ws/alarms?token=` (snapshot, then events; 4401/4403); `GET /hazards` (Doctor, Auditor).
  - All new routes pass Bahadır's role-matrix test `tests/test_rbac.py` without changes to it.
- **Tests:**
  - `tests/test_alarm_engine.py`: 63 functions / 77 cases (TC-002, TC-003, TC-005, TC-007, TC-015, TC-024 partial, TC-025).
  - `tests/test_alarm_service.py`: 17 tests (TC-003, TC-004 partial, TC-005, TC-007, TC-010 partial, TC-012, TC-015, TC-024 partial, TC-025).
  - `tests/test_alarm_api.py`: 13 functions / 20 cases (TC-004 partial, TC-005, TC-006, TC-007, TC-009, TC-025, WebSocket).
  - `tests/test_hazard_api.py`: 3 tests (TC-012).
  - Commits c16407c, 060b3fe, ea73576.
  - Whole suite **364 passed** on SQLite and also on a local **PostgreSQL 16** (`TEST_DATABASE_URL`); 132 at sprint start. Branch coverage **100 %** for `backend/app/alarm/`, `backend/app/hazard/` and `alarm_store.py` (level 3 needs ≥ 80 %).
- **PLN-14 — risk register v3.0** (`docs/risk/risk-register.md`). Commit 0995a8d.
  - Statuses with test names; RCM-005b → REQ-025 / TC-025; D-01 threshold rationale.
  - **ISO 14971 §7.5:** new RISK-011 (escalation noise), RISK-012 (lockout during an alarm), RISK-013 (silent WebSocket drop), each with a control.
  - **First P review with simulator data** (artefact, disconnect and a local +70 bpm variant; §3.7).
  - Residuals lowered only where the control is verified: RISK-011 and RISK-012. RISK-005 and RISK-013 were kept, with the reasons given (dashboard parts not verified yet). Commits 0995a8d, 5b7edb7.
- **Report 2 open points closed:** wiring + 1 Hz scheduler, acknowledgement / persisted alarms / RCM-005b (engine + service level), registration at pairing, hazard log entries + first P review, NEWS2 boundaries (D-01), engine-side REQ-005 test (RSK-22).
- PR: #<fill in> — Closes #<PLN-09>, #<PLN-11>, #<PLN-14>

## Problems encountered and how they were handled
| # | Problem | Impact | How it was detected (test, CI, review, analysis) | What we did | Status |
| - | ------- | ------- | ------------------------------------------------ | ----------- | ------ |
| 1 | Bahadır's auth branch (`feature/PLN-10-auth-audit`, due Sat 12:00) was not on GitHub when I started (checked 16:32, 16:44 and 16:50). | The API part (B2.3: `GET /alarms`, ack, thresholds, WebSocket, `GET /hazards`) depends on `require_roles` / `audit` and could not be built or tested. | `git ls-remote` before starting | Followed the task order: engine, service, store and risk work first, none of which need auth. After Bahadır's PR #15 was merged into `main` (about 17:10), I merged `origin/main` into my branch and built the API against his real `require_roles` / `audit` / fixtures. | Resolved (late) |
| 2 | Data loss measured with the **device** timestamps would fire immediately in every test that uses fixed past timestamps once a real 1 Hz ticker runs. That could also break other members' tests, e.g. hazard-event counts in the ingestion tests. It is also a real safety issue: a device clock 5 min behind would give a false DATA_LOSS alarm on every tick. | Flaky tests across the team; false data-loss alarms in use | Design analysis before wiring the ticker | Data loss and escalation now use the **server arrival time** (`received_at`, `raised_at`). Device timestamps stay for the alarm time and the RCM-002b check. Tests inject the clock and turn the ticker off. Tests: `test_data_loss_uses_server_arrival_time`, `test_escalation_is_measured_from_server_time_of_raising`. | Resolved |
| 3 | The ingestion tests pass their own `alarm_sink` to `create_app`. Installing the service unconditionally would have replaced it. | Bahadır's tests would break after the merge | Full `pytest` run after wiring | `install_alarm_service(app, sink_override=alarm_sink)`: a custom sink is kept, the other hooks are still installed. Test: `test_custom_alarm_sink_is_kept`. | Resolved |
| 4 | The 1 Hz task must start in the app lifespan, but the lifespan in `main.py` belongs to Bahadır (shared file, A10.4). | Merge conflict risk | Reading `main.py` | The service wraps `app.router.lifespan_context` (tables are created first, then alarms are reloaded and the ticker starts). `main.py` only got the one agreed line plus its import. | Resolved |
| 5 | In a restart test, both managers generated the IDs A1, A2, …, and a new alarm silently overwrote a reloaded one. | A real duplicate ID would lose an open alarm (REQ-024: "0 lost alarms") | Failing test | Tests now use random UUIDs for the "after restart" manager. `_create` raises an error instead of overwriting an open alarm (`test_duplicate_alarm_id_never_overwrites_an_open_alarm`). | Resolved |
| 6 | Several of my new test assertions were wrong at first. One expected one DATA_LOSS when two patients were silent; one did not expect a latched alarm to be reported twice; one did not expect the restart test's tick to also raise data loss. | Time lost; no code defect | Failing tests | Checked each against the rules and fixed the tests, not the code | Resolved |
| 7 | Readings arrive in FastAPI's thread pool while the tick runs in another thread; the engine is not thread-safe. | Possible race conditions (lost or duplicate alarms) | Design review | One lock in the service around engine and store. The broadcaster hands messages to the event loop with `call_soon_threadsafe`. Test `test_broadcaster_delivers_to_websocket_queues`. | Resolved |
| 8 | The simulator's "plausible jump" (+45 bpm) is below the RCM-002b limit (> 60 bpm), so the `artefact` scenario never triggers RCM-002b. | The P review would wrongly suggest "no in-range artefacts" | Simulator run for the P review: 0 ARTEFACT_SUSPECTED events | Reported to the simulator owner (register open point 11). Ran an uncommitted local copy with +70 bpm for comparison. | Open (simulator owner) |
| 9 | In the +70 bpm run, jumps that land above 150 bpm raise **false HIGH alarms** that then escalate (5 HIGH, 3 escalated in 3 min). This is the price of "critical bypass always wins" (Sprint 2 decision). | Alarm fatigue (RISK-005, RISK-011) | Simulator P review | Documented as observation 3 in register §3.7. Option for R4 (one confirming reading for "critical + suspected artefact", max +1 s, weigh against RISK-009). P not changed: invented fault rates. | Open (R4) |
| 10 | Team decision D-03 (escalate **once**) differs from my Sprint 2 proposal (repeat every 60 s). | Different behaviour than in the Report 2 risk register | Comparing the task file with register §3.2 | Implemented D-03. Updated §3.2 and recorded it as the control of the new RISK-011. | Resolved |
| 11 | RISK-005 could not be lowered although RCM-005b is implemented: the acknowledgement API and the dashboard re-alert are not verified yet. | Residual stays ALARP (3×2) this sprint | Plan §6 rule ("lower only after verification") | Kept 3×2 with the reason; open point 9 in the register | Open |
| 12 | The cloud Claude Code session still had no GitHub access (no linked account), so I could not push from it. | Extra manual step | Push refused (HTTP 403) | Got the commits as a git bundle and pushed from my own computer, like in Sprint 2 | <fill in> |
| 13 | Merge conflict in `backend/app/main.py` when merging `origin/main` (Bahadır's auth/audit imports and router vs. my `install_alarm_service` import and call). | Expected shared lines (A10.4) | `git merge origin/main` | Kept both sides: his imports and `include_router(audit_router)`, then my one call at the end so that it replaces his no-op `on_device_paired` hook. All 311 tests green after the merge. Commit e5e61f3. | Resolved |
| 14 | `GET /hazards` "newest first" was wrong in a test: the ingestion hazard events are stamped with the server time, but my ARTEFACT_SUSPECTED events used the device timestamp, so sorting by time mixed two clocks. | Wrong order in the hazard log | Failing API test | ARTEFACT_SUSPECTED events now use the server time too, and the list is ordered by insertion (ID). | Resolved |
| 15 | WebSocket test expected the escalation as the next message, but the same tick also (correctly) sent DATA_LOSS alarms for both silent patients first. | Test mistake | Failing test | Test now reads the three messages and checks all of them | Resolved |

## Time spent
- Approx. real hours this sprint: <fill in your real hours>

## Open points for Sprint 4
- Lower RISK-005 / RISK-013 residuals once the dashboard re-alert and reconnect tests (PLN-12) pass in CI on `main` (register open points 8, 9).
- `GET /hazards` reads the whole table and slices in Python; fine for v1, but a `limit` query in the repository is needed for the 8 h soak (R4).
- False HIGH alarms from abrupt artefacts in the critical range (register open point 13), for the R4 residual risk evaluation.
- Simulator jump size (+45 bpm vs RCM-002b limit), with the simulator owner.
- REQ-024: the 8 h soak + restart test (TC-024 full) and a P review with soak and fault-injection data (TC-019).
- One alarm episode per vital, not per direction (register open point 6).
