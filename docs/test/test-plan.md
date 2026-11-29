# MediTrace — Software Test Plan (MT-STP)

| | |
| --- | --- |
| Document | MT-STP, version 1.1 (Sprint 3, PLN-15; v1.0 Sprint 2, PLN-07) |
| Owner | Mert Eser (Frontend & Test Lead) |
| Standards | IEC 62304:2006+A1:2015 §5.5 (unit verification), §5.6 (integration testing), §5.7 (system testing), §9 (problem resolution); IEEE 1012 (V&V, integrity levels) |
| Related documents | `docs/SRS.md` (requirements and acceptance criteria), `docs/SDP.md` §8 (verification strategy summary), `docs/risk/` (risk register), `docs/traceability.md` (generated), `docs/test/ui-wireframes.md` |
| Safety class | B (IEC 62304 §4.3) |

This plan says **what** is tested, **at which level**, **with which tools**, **by whom** and **when**, and
how test results become traceability evidence. The acceptance criteria themselves are in the SRS.

---

## 1. Scope and test items

| ID | Component | Location | Integrity level (§3) | Main test levels | State after Sprint 3 |
| --- | --- | --- | --- | --- | --- |
| ARC-001 | Device Simulator | `simulator/` | 2 | unit, system | tested (TC-001) |
| ARC-002 | Ingestion & Validation | `backend/app/ingestion/` | **3** | unit, integration, performance, fault injection | tested, branch gate in CI |
| ARC-003 | Alarm Engine | `backend/app/alarm/` | **3** | unit, integration, soak | tested: engine, life cycle, service, API, WebSocket (PR #24), branch coverage 100 % |
| ARC-004 | Hazard Log | `backend/app/hazard/` | 2 | unit, integration | tested incl. `GET /hazards` (TC-012, PR #24) |
| ARC-005 | Auth & RBAC | `backend/app/auth/` | 2 | unit, integration (endpoint × role) | tested (TC-008, TC-009) |
| ARC-006 | Audit Log | `backend/app/audit/` | 2 | integration, PostgreSQL trigger | tested (TC-011) on SQLite **and PostgreSQL** |
| ARC-007 | Encrypted Data Layer | `backend/app/storage/` | 2 | unit, inspection, benchmark | tested (TC-010, TC-020 smoke) |
| ARC-008 | Monitoring Dashboard | `frontend/` | 2 | unit/component, contract (mocked API/WebSocket), end-to-end, usability | live mode tested (§5, §8) |
| ARC-009 | Compliance Reporter | `tools/trace/` | 2 | unit | tested (TC-016); v1 in PLN-13 (Barış) |

**Out of scope:** real medical devices, HL7/FHIR, clinical validation, a full IEC 62366 usability file,
load beyond 20 patients × 1 Hz (the specified ward size).

## 2. Test levels

| Level | What | Tools | Environment | Who | When |
| --- | --- | --- | --- | --- | --- |
| **Unit** (§5.5) | Functions/classes in isolation, boundaries, error paths | pytest; Vitest + React Testing Library | local + CI | author of the code | every PR |
| **Integration** (§5.6) | API endpoints with the real components behind them; endpoint × role matrix; ingestion → alarm engine → hazard log | pytest + FastAPI `TestClient`, shared fixtures `tests/conftest.py` (`app`, `client`, `auth_headers`) | CI on SQLite (`tests`) **and PostgreSQL 16** (`backend-postgres`) | Bahadır, Ege | from R3 |
| **Frontend contract** (§5.6) | Dashboard against the A6.3 contract: `fetch` and `WebSocket` replaced by contract-shaped fakes (`frontend/src/test/fakes.ts`): status codes 401/403/409/422/423, WebSocket snapshot/events, close codes 4401/4403, reconnect | Vitest, fake timers | CI (`frontend`) | Mert | from R3 |
| **End-to-end** (§5.7) | Browser → Vite proxy → backend → simulator, scripted with Playwright (§8.2) | Playwright (Chromium), simulator | local | Mert | R3 (manual run), R4 |
| **System** (§5.7) | Simulator + full stack (backend, PostgreSQL, dashboard) as in operation | Docker Compose, simulator scenarios, browser | local (Docker) | Mert | R4 |
| **Performance / soak** | REQ-004, REQ-018, REQ-020, REQ-023, REQ-024 | simulator load mode, timing logs, browser Performance API | local / CI runner (REQ-020) | §9 | R4 |
| **Fault injection** | REQ-019: 10 % malformed/out-of-range input for 1 h | simulator fault scenario | local (Docker) | Bahadır, Mert | R4 |
| **Usability walkthrough** | REQ-022: 5 Nurse-role users acknowledge a HIGH alarm starting from the patient list | dashboard, screen recording, form (§9) | in person | Mert (facilitator) | R4 |

## 3. Integrity levels and coverage gates (IEEE 1012, team decision)

| Integrity level | Components | Required verification | Coverage gate (enforced in CI from Sprint 3) |
| --- | --- | --- | --- |
| **3** | ARC-002 Ingestion & Validation, ARC-003 Alarm Engine | Independent PR review on **every** change (reviewer ≠ author), boundary tests for every limit in the SRS, detailed design (§5.4) | **branch coverage ≥ 80 %** of `backend/app/alarm/*` + `backend/app/ingestion/*` |
| **2** | ARC-001, ARC-004 – ARC-009 | PR review | **≥ 60 %** backend total; dashboard **lines ≥ 60 %** |

How the gates are implemented (`.github/workflows/ci.yml`):
- `tests` job: `pytest --cov=backend/app --cov-branch --cov-fail-under=60 ...` (level 2, backend total).
- `tests` job, step "Coverage gate integrity level 3": `coverage report --include="backend/app/alarm/*,backend/app/ingestion/*" --fail-under=80`
  **and** a check of pure branch coverage from `coverage json` (covered branches / all branches ≥ 80 %). Reason: with
  `--cov-branch`, coverage.py's percentage is a *combined* line + branch figure, which can stay above 80 % while branch
  coverage alone is below it; the second check measures exactly what the integrity level requires.
- `frontend` job: Vitest with `@vitest/coverage-v8`, threshold `lines: 60` in `frontend/vite.config.ts`; the summary is
  uploaded as artifact `vitest-coverage`.

Values on 28.11.2026 (this branch on `main` 442590b, after PR #24): backend 99.1 % total, level-3 branch coverage 146/146 = 100 %;
dashboard 87 % lines, 80 % branches. Coverage is a minimum, not proof: a requirement is verified only by its tagged
test cases (§4–5).

## 4. Traceability tagging convention

The Compliance Reporter (ARC-009) parses these tags; a test without a tag is ignored for traceability.

| Where | Format | Example |
| --- | --- | --- |
| pytest | **first line of the docstring**: `TC-xxx / REQ-xxx[, REQ-yyy][ (partial)]: <what>` | `"""TC-015 / REQ-015: 4 violating readings give no alarm, the 5th gives MEDIUM."""` |
| Vitest | test name **starts with** `TC-xxx / REQ-xxx[ (partial)]:` in `frontend/src/**/*.test.ts(x)` | `it('TC-007 / REQ-007 (partial): ack sends POST /alarms/{id}/ack …', …)` |
| Python source | comment above the implementing function/class | `# Implements REQ-015` / `# Controls RISK-005` |
| TypeScript source | comment in non-test `frontend/src/**/*.ts(x)` | `// Implements REQ-005` / `// Controls RISK-003` |

Rules:
1. **TC number = REQ number** (TC-015 verifies REQ-015). TC-021 / REQ-021 are reserved.
2. One requirement may have several tests with the same TC ID; a test may name extra requirements after the first one.
3. **`(partial)` (new in Sprint 3, A8.3, RSK-12):** a test that verifies only part of a requirement's acceptance criteria
   adds `(partial)` right after the IDs. A requirement whose passing tests are **all** partial is shown **PARTIAL**,
   never OK (RISK-010). In the dashboard **every** TC-tagged test is partial: the UI part of REQ-005/007/022/025, the
   client part of REQ-004/006/008/014, and the short data-preparation smoke check of REQ-023. The complete verification
   is the API test (pytest) or the R4 system/usability test of the same TC.
4. **Do not tag a test with a requirement it does not verify.** Hiding a button by role in the UI is not a test of REQ-009
   (server-side RBAC): those tests stay untagged.
5. A requirement counts as verified only with a **real passing result** from CI (JUnit), see SDP §8 / RCM-010.

Known transition (28.11): the reporter of `main` (v0) does not recognise `(partial)` yet; Barış's PLN-13 (merged
after this PR, A10) adds it. Until then the dashboard tests are invisible in the matrix, which is the safe direction.

## 5. Test cases

Level: U = unit, I = integration (API), C = frontend contract, E = end-to-end, S = system, P = performance/soak,
D = demonstration. Status = 28.11.2026 on `main` 442590b (incl. Bahadır's PR #15 and Ege's PR #24) + this branch.

| TC | REQ | Level | Short procedure | Expected result | Owner | Sprint | Status (end of R3) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| TC-001 | REQ-001 | U, S | Simulator with 3 patients for 10 s | 10 ± 1 readings per patient, 1 s apart, contract fields, UTC; Admin login before pairing | Bahadır | R2/R3 | passing (18 pytest) |
| TC-002 | REQ-002 | U, I | Every plausibility limit and just outside; HR 350; RCM-002b artefact | Invalid → `valid=false`, not to the engine, `IMPLAUSIBLE_VALUE` hazard; artefact → LOW, not counted | Bahadır, Ege | R2 | passing (13 pytest) |
| TC-003 | REQ-003 | U, I | Silence of 9 s / 10 s; patient registered at pairing | HIGH `DATA_LOSS` at 10 s, not at 9 s; hazard event; 1 Hz scheduler | Ege | R2/R3 | passing (16 pytest: engine, 1 Hz scheduler, pairing hook) |
| TC-004 | REQ-004 | C, P | R3: WebSocket event appears in banner + list without reload. R4: 20 × 1 Hz, ≥ 200 alarms, timestamps at validation and render | R4: ≥ 99 % shown ≤ 3 s after validation | Mert, Ege | R3/R4 | 2 pytest (partial, WebSocket) + **1 Vitest (partial)** passing; e2e ≈ 1.5 s observed (§8.2); load test R4 |
| TC-005 | REQ-005 | U, C | One alarm of each priority; HIGH present | Order HIGH, MEDIUM, LOW; HIGH: banner + sound; distinct colours | Mert (UI), Ege (engine) | R2/R3 | 4 pytest (engine, service, API) + **4 Vitest (partial)** passing (RSK-22 closed) |
| TC-006 | REQ-006 | I, C | `PUT /patients/{id}/thresholds` as each role; inconsistent thresholds | Doctor 200 + audit; others 403; inconsistent 422 | Ege (API), Bahadır (guard), Mert (form) | R3 | 5 pytest (API) + **2 Vitest (partial)** passing (form only for Doctor, 403/422 shown) |
| TC-007 | REQ-007 | I, C | Ack as Nurse/Doctor, as Admin/Auditor; second ack | ACKNOWLEDGED with user + time; 403; 409; audit `alarm.ack` | Ege (API), Mert (UI) | R2/R3 | 15 pytest (engine, service, API) + **6 Vitest (partial)** passing |
| TC-008 | REQ-008 | I, C | 5 wrong passwords, then correct; 15 min; table content | Argon2id only; locked (423); `AUTH_FAILURE`; unlock after 15 min | Bahadır (API), Mert (login screen) | R3 | passing (18 pytest) + **3 Vitest (partial)** (one parametrized for 401/423) |
| TC-009 | REQ-009 | I | Every (endpoint, role) pair; no token | 2xx / 403 / 401 as in the matrix | Bahadır, Ege | R3 | passing (14 pytest, role matrix incl. the alarm routes and `WS /ws/alarms`) |
| TC-010 | REQ-010 | U, Inspection | Raw DB dump, tampering, blind index | No plaintext; GCM error on tampering | Bahadır | R2 | passing (17 pytest) |
| TC-011 | REQ-011 | I | Audited actions; UPDATE/DELETE on audit table | One entry per request; append-only (SQLite + PostgreSQL trigger); Auditor only | Bahadır | R3 | passing (16 pytest), also on PostgreSQL |
| TC-012 | REQ-012 | U, I | Each hazard event type; `GET /hazards` roles | One event with mapped RISK ID; Doctor/Auditor only | Ege, Bahadır | R3 | passing (7 pytest incl. `GET /hazards`) |
| TC-013 | REQ-013 | I | Pair D1–P1; D1–P2; unpaired D9; non-Admin pairing | 4xx, unchanged; D9 rejected + hazard; 403 | Bahadır | R2/R3 | passing (7 pytest) |
| TC-014 | REQ-014 | U, I | 30 h of readings incl. invalid; `GET /patients/{id}/readings?limit=86400` | Exactly the valid readings in [now − 24 h, now], 4 vitals | Mert (chart), Bahadır (API) | R2/R3 | 1 pytest + **3 Vitest (partial)** passing |
| TC-015 | REQ-015 | U | 4 vs 5 readings; reset; critical; boundaries (D-01: HR 40/41, systolic 90/91) | MEDIUM at the 5th; HIGH at once | Ege | R2/R3 | passing (24 pytest incl. D-01 boundaries) |
| TC-016 | REQ-016 | U | Untested Must REQ; failing test; partial tests | NO TEST, FAILING, PARTIAL, OK | Barış | R2/R3 | 11 pytest passing; PARTIAL in PLN-13 |
| TC-017 | REQ-017 | U | SpO₂ trend 98 → 93 vs 98 → 94 over 60 min | One LOW trend alert vs none | Ege | R4 (optional) | decision D-04 at feature freeze |
| TC-018 | REQ-018 | P | 20 × 1 Hz for 10 min; receipt → hand-over | p95 ≤ 200 ms | Bahadır, Mert | R4 | planned (§9) |
| TC-019 | REQ-019 | P | 1 h, 10 % malformed/out-of-range | 0 crashes, 4xx for malformed, hazards for out-of-range | Bahadır, Mert | R4 | planned (§9) |
| TC-020 | REQ-020 | P | 10 000 writes/reads with and without encryption | p95 difference ≤ 20 ms | Bahadır | R3/R4 | 1 smoke pytest; full benchmark R4 |
| TC-021 | REQ-021 | – | *reserved* | – | – | – | – |
| TC-022 | REQ-022 | C, D | R2/R3: automated click count (mock and live data). R4: 5 Nurse-role users from the patient list | ≤ 2 clicks and ≤ 5 s | Mert | R2–R4 | **3 Vitest (partial) passing**; e2e: 2 clicks, 120–133 ms; walkthrough R4 |
| TC-023 | REQ-023 | U, P | R2/R3: downsampling + data preparation smoke check. R4: 5 runs on a standard laptop, open detail → rendered chart | ≤ 1 000 points with bucket extremes; ≤ 2 s each run | Mert | R2–R4 | **2 Vitest (partial) passing**; detail route lazy-loaded; laptop run R4 |
| TC-024 | REQ-024 | P | 8 h at 20 × 1 Hz; restart with ≥ 3 active alarms | 0 crashes; same alarms after restart | Ege, Mert | R3/R4 | 6 pytest (partial: reload after restart) passing; 8-h soak R4 (§9) |
| TC-025 | REQ-025 | I, C | HIGH alarm unacknowledged for 60 s; acknowledged at 59 s | `escalated=true` once, `escalated_at`, WebSocket update; mark + faster sound until ack; none when acknowledged before 60 s | Ege (engine/API), Mert (UI) | R3 | 8 pytest (engine, service, API) + **1 Vitest (partial)** passing; e2e: escalation after 60 s on the real backend |

## 6. Entry and exit criteria

| Sprint | Entry criteria | Exit criteria (gate) |
| --- | --- | --- |
| R2 (1–15 Nov) | SRS v2.0 draft, CI job `tests` | All R2 unit tests tagged and green; JUnit artifact; test plan reviewed; **architecture frozen** — met (v0.2) |
| R3 (16–29 Nov) | Architecture frozen; A6 contract and decisions D-01…D-05 agreed | API tests for every Must REQ with an API part green on SQLite **and PostgreSQL**; coverage gates (§3) green; dashboard live mode passes its contract tests and the end-to-end check (§8.2); no open `bug` issue on a safety-related REQ; **features frozen** |
| R4 (30 Nov–13 Dec) | Features frozen; Docker Compose stack runs | §9 executed and recorded; every Must REQ OK in the matrix or a documented, risk-assessed exception; residual risk evaluation → release v1.0 |

A PR may be merged only with green CI and the independent review (SDP §3; reviewer pairs in A10).

## 7. Defect handling (IEC 62304 §9)

1. A failing test that is not fixed in the same PR, or any anomaly found in review/system test, is reported with the
   **Bug / anomaly** issue template (label `bug`).
2. If the defect touches a risk control measure or could create a hazardous situation, the issue links the RISK ID and gets
   label `risk`; Ege reviews the risk impact.
3. Fix on `fix/<issue-number>-<short-name>`; the PR adds a test that reproduces the defect (tagged with the affected
   `TC-xxx / REQ-xxx`) and closes the issue only when that test passes in CI.
4. Process problems are recorded in the members' report notes.

## 8. Test environment and executed checks

### 8.1 Environment and CI jobs

| Item | Version / setting |
| --- | --- |
| CI runner | GitHub Actions `ubuntu-latest` |
| Python | 3.12; `pip install -r backend/requirements.txt httpx` (pytest-cov pinned there since Sprint 3) |
| Databases | SQLite in memory (`tests`), **PostgreSQL 16** service container (`backend-postgres`, `TEST_DATABASE_URL`) |
| Node.js | 22 LTS; `npm ci` from `frontend/package-lock.json` |
| Frontend tests | Vitest 5.1 + jsdom + React Testing Library + `@vitest/coverage-v8` 5.1 (`npm test -- --run --coverage`) |
| Data | Simulated only (simulator, `frontend/src/mock/`); dummy passwords only |

CI jobs (`.github/workflows/ci.yml`): **`tests`** (pytest, coverage gates of §3, artifact `pytest-junit`),
**`backend-postgres`** (full pytest suite on PostgreSQL 16, artifact `pytest-junit-postgres`), **`frontend`**
(Vitest with coverage gate and JUnit, artifacts `vitest-junit` + `vitest-coverage`, then `npm run build`). The compliance
report runs in Barış's separate workflow `compliance.yml`.

Local check of the `backend-postgres` job (28.11, `main` 442590b): a PostgreSQL 16.15 server with the same database, user
and URL scheme as the CI service → **364 passed** (whole suite including the append-only trigger and the alarm store).

### 8.2 End-to-end check of the live dashboard (28.11.2026)

**Set-up (final run, 19:38 UTC).** Backend of `main` 442590b (Bahadır's auth/audit PR #15 and Ege's alarm service PR #24;
in-memory DB, demo users with a dummy password) + simulator `--patients 5 --scenario deterioration` + Vite dev server
(live mode, proxy with `ws: true`) + headless Chromium driven by a Playwright script. Earlier the same day (before PR #24)
the run was done three times with a throw-away contract stub on the `AlarmEngine` core (escalation after 20 s); the
results were the same, and the stub is not used any more.

| Step | Result (real backend) |
| --- | --- |
| Wrong password | "Invalid username or password." — audit `auth.login` FAILED + hazard `AUTH_FAILURE` |
| Nurse login → ward overview (`GET /patients`, every 5 s) | 5 patients; "Live alarms: connected"; age of last reading ticks every second |
| SpO₂ deterioration → HIGH alarm pushed over the WebSocket | banner + list without reload; shown about 1.5 s after the alarm's server timestamp (1 sample, second resolution; not the REQ-004 test) |
| 60 s unacknowledged → escalation event (REQ-025) | "ESCALATED" mark in banner and list 62 s after the alarm (1 Hz tick), faster sound pattern |
| Acknowledge from the banner on the patient list | 2 clicks, 108 ms; acknowledged list shows the server's user and time; audit `alarm.ack` |
| Patient detail (lazy route) on real readings | `GET /patients/{id}/readings?limit=86400` + `GET /patients/{id}/thresholds` (D-01 values: HR < 41, systolic 91); rendered 781 ms (dev server) |
| Doctor: thresholds | `PUT` → 200 + audit `thresholds.update`; inconsistent values rejected before sending |
| Auditor: logs | audit log (incl. `alarm.ack`, `thresholds.update`, FAILED login) and hazard log (`GET /hazards`) shown |
| Backend stopped while a Nurse is signed in | "Live alarms not connected — rely on bedside monitors" after 5.3 s; patient list shows the 502 error |

Screenshots in `docs/test/screens/` are from this final run (live mode, real backend).

## 9. Plan for Sprint 4 (verification)

| TC | What | How | Pass criterion | Who |
| --- | --- | --- | --- | --- |
| TC-004 / TC-018 | Load 20 patients × 1 Hz for 10 min with scripted violations (≥ 200 alarms) | simulator load mode; backend logs `validated_at` per reading and `created_at` per alarm; dashboard records the WebSocket receive time and render time (Performance API) and posts them to a test log | REQ-004 ≥ 99 % ≤ 3 s; REQ-018 p95 ≤ 200 ms | Mert, Bahadır |
| TC-019 | Fault injection 1 h, 10 % malformed or out of range | simulator fault scenario on Docker Compose; count crashes, 4xx answers and hazard events | 0 crashes; every out-of-range reading → hazard | Bahadır, Mert |
| TC-022 | Usability walkthrough, 5 users in the Nurse role | start on the patient list; a HIGH alarm is triggered; record clicks and seconds per user on a form in `docs/test/usability-tc022.md` | every user ≤ 2 clicks and ≤ 5 s | Mert |
| TC-023 | Chart rendering on a standard laptop (4 cores, 8 GB, current Chrome) | production build, patient with 86 400 readings, 5 runs, value shown on the detail screen | each run ≤ 2 s | Mert |
| TC-024 | Soak 8 h at 20 × 1 Hz + restart with ≥ 3 active alarms incl. an unacknowledged HIGH | Docker Compose with PostgreSQL; compare alarms (id, priority, state) before and after restart | 0 crashes; no lost alarm | Ege, Mert |

## 10. Change history

| Version | Date | Author | Change |
| --- | --- | --- | --- |
| 1.0 | 2026-11-14 | Mert Eser | First version (PLN-07, Sprint 2). |
| 1.1 | 2026-11-28 | Mert Eser | Sprint 3 (PLN-15): `(partial)` rule, coverage gates enforced, PostgreSQL CI job, frontend contract tests, TC-025, end-to-end check on the real backend (after PR #24), R4 plan. |
