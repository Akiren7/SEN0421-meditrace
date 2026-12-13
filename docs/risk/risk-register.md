# MediTrace — Risk Register (ISO 14971:2019 §5–7)

| Item | Value |
| --- | --- |
| Version | 4.2 (13.12.2026: the TC-022 walkthrough was not run; RISK-005 evidence corrected, residual kept, §4). 4.1: pending residuals of RISK-001 and RISK-003 confirmed with the TC-024 and TC-004 records. 4.0: final residual risk evaluation (PLN-20); 3.0: Sprint 3 (PLN-14); 2.0: Sprint 2 (PLN-03); 1: Progress Report 1, Annex C. |
| Owner / reviewer | Ege Arıcan (Risk Management Lead) / Barış Bağbekleyen (Project & Standards Lead) |
| Criteria | S, P, regions and status vocabulary are defined in [`risk-management-plan.md`](risk-management-plan.md) §4–6 |
| Status date | 2026-12-13 |

IDs are never renumbered. New items continue from the last number. RCM-002b and RCM-005b are refinements of RCM-002 and RCM-005.

## 1. Register

*Residual* is the **final residual risk (v4.0, confirmed in v4.1)** (residual risk evaluation, ISO 14971 §7.3, §3.8 below). A value below the initial one is claimed only where the control is verified by a passing test or a system-test record (plan §6). In v4.1 the two values that were *pending* in v4.0 (RISK-001, RISK-003) are confirmed by the TC-024 and TC-004 records. Regions: A = acceptable, ALARP, U = unacceptable.

| Risk ID | Hazardous situation | Harm | S | P | Score | Region | Control measure (RCM) | REQ | TC | Residual S × P | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| RISK-001 | Device or network drop goes unnoticed | Deterioration noticed late | 4 | 3 | 12 | U | RCM-001 data-loss technical alarm (HIGH) after 10 s | REQ-003, REQ-024 | TC-003, TC-024 | 4×1 = 4 (A) — confirmed in v4.1 | RCM-001 verified at unit, service and API level (TC-003) and in TC-019 (no false DATA_LOSS in 1 h with 10 % faulty input). TC-024 record **PASS** (`docs/test/results/TC-024-soak-restart.md`): 8 h at 20 × 1 Hz, 576 000 readings, 0 crashes; after the restart 4/4 HIGH alarms back unchanged and DATA_LOSS detected again after 9.5 s (PostgreSQL 20-min run: 6/6, 9.8 s). |
| RISK-002 | Artefact or faulty reading enters the system | False alarm, or a real alarm masked | 3 | 4 | 12 | U | RCM-002 plausibility range check; **RCM-002b rate-of-change artefact check (new, R2)** | REQ-002, REQ-019 | TC-002, TC-019 | 3×2 = 6 (**ALARP, accepted**) | RCM-002 verified (TC-002) and under load: TC-019 fault injection (`docs/test/results/TC-019-fault-injection.md`: every out-of-range reading invalid + IMPLAUSIBLE_VALUE, none forwarded). RCM-002b verified (TC-002, TC-012). Not lowered: gradual artefacts are not detected, and abrupt artefacts into the critical range give false HIGH alarms by design (RSK-33). Justification: §3.8 and risk management report §4. |
| RISK-003 | Alarm reaches the dashboard late | Delayed intervention | 4 | 2 | 8 | ALARP | RCM-003 3 s deadline after validation, audible HIGH alarm, WebSocket push | REQ-004, REQ-005, REQ-018, REQ-020 | TC-004, TC-005, TC-018, TC-020 | 4×1 = 4 (A) — confirmed in v4.1 | Push verified functionally (server and dashboard tests) and by measurement at 20 × 1 Hz: TC-004 server side (Bahadır, PostgreSQL) **240/240** alarms on the WebSocket ≤ 3 s, max 167 ms; TC-004 browser side (Mert) **60/60** alarms on the dashboard ≤ 3 s, max 1 016 ms. The browser sample (60 alarms) is smaller than the 200 alarms of the SRS wording; the margin (max 1.0 s of 3 s) is large. New risk from the push channel: RISK-013. |
| RISK-004 | Unauthorized user changes a threshold | Alarm silenced | 4 | 2 | 8 | ALARP | RCM-004 threshold change Doctor-only, every change audited | REQ-006 | TC-006 | 4×1 = 4 (A) | Verified (R3): Doctor-only `PUT /patients/{id}/thresholds`, 403 for the other roles, 422 for inconsistent values, audited `thresholds.update` with vital names only (TC-006 in `test_alarm_api.py`, Vitest TC-006 partial, role matrix TC-009). Overrides are stored encrypted and survive a restart. |
| RISK-005 | Alarm closes unnoticed, or alarm fatigue | Critical condition missed | 3 | 3 | 9 | ALARP | RCM-005 acknowledgement required, three priorities, smart validation; **RCM-005b escalation of an unacknowledged HIGH alarm after 60 s (accepted for R3)** | REQ-005, REQ-007, REQ-015, REQ-022, REQ-024 | TC-005, TC-007, TC-015, TC-022, TC-024 | **3×1 = 3 (A)** (lowered in v4.0) | All parts of RCM-005 / RCM-005b are verified: engine, service and API (TC-007, TC-025, §3.4) **and** dashboard (Vitest `TC-025 / REQ-025 (partial): an escalated HIGH alarm shows the ESCALATED mark and the alert sound repeats faster until acknowledged` and the TC-007 acknowledgement tests, PR #25). Usability of the acknowledgement: 2-click acknowledgement verified by component tests (TC-022 Vitest) and the R3 end-to-end check; the TC-022 walkthrough with 5 users was not run before v1.0 (team decision 13.12.2026, release notes known limitation 2). Residual kept at 3×1 in v4.2: the lowering rests on the verified re-alert and acknowledgement tests; the walkthrough was additional evidence (§4). The alarm-fatigue share of artefact HIGH alarms is evaluated under RISK-002. New risks from these controls: RISK-011, RISK-012. |
| RISK-006 | Unauthorized access (password guessing, out-of-role API call) | Misuse of data or settings | 3 | 3 | 9 | ALARP | RCM-006 Argon2 hashing, lockout after 5 failures, per-endpoint RBAC | REQ-008, REQ-009 | TC-008, TC-009 | 3×1 = 3 (A) | Implemented – verified (R3, PLN-10, PR #15: TC-008, TC-009 role matrix incl. the alarm routes). New risk from the lockout: RISK-012. |
| RISK-007 | Health-data leak after a database compromise | Privacy breach (KVKK) | 3 | 2 | 6 | ALARP | RCM-007 AES-256-GCM field encryption, append-only audit log | REQ-010, REQ-011 | TC-010, TC-011 | 3×1 = 3 (A) | Encryption implemented (R2, TC-010); alarm values and threshold overrides also encrypted (R3, TC-010 partial). Append-only audit log verified (R3, PLN-10, TC-011); alarm, threshold and hazard routes write audit entries. |
| RISK-008 | Reading attached to the wrong patient | Wrong-patient intervention | 4 | 2 | 8 | ALARP | RCM-008 1:1 device–patient pairing, unpaired data rejected and hazard-logged | REQ-013 | TC-013 | 4×1 = 4 (A) | Implemented (R2, TC-013); pairing Admin-only since R3 (PLN-10, D-05). |
| RISK-009 | Smart validation delays the alarm in a real deterioration (risk created by RCM-005, ISO 14971 §7.5) | Delayed intervention | 4 | 2 | 8 | ALARP | RCM-009 validation window limited to 5 readings (5 s), critical values bypass it | REQ-015 | TC-015 | 4×1 = 4 (A) | Implemented – unit verified (TC-015, R2) and live (R3). Re-evaluated for RCM-002b (R2) and D-01 (R3): HR ≤ 40 now bypasses the window. S and P unchanged. |
| RISK-010 | Compliance report shows an untested REQ as satisfied | Unverified safety measure released | 3 | 2 | 6 | ALARP | RCM-010 report built only from real CI results, missing or failing tests flagged | REQ-016 | TC-016 | 3×1 = 3 (A) | Verified (R3, PLN-13, TC-016): PARTIAL status for partially verified requirements (RSK-12); PASS/FAIL system-test records read by the reporter from R4 (PLN-21). |
| **RISK-011** *(new, R3)* | Escalation re-alerts add alarm noise (risk created by RCM-005b, §7.5) | Alarm fatigue, critical condition missed | 3 | 2 | 6 | ALARP | RCM-011: escalation only for HIGH alarms, only once per alarm (D-03), never after acknowledgement; MEDIUM/LOW never escalated | REQ-025 | TC-025 | 3×1 = 3 (A) | Implemented – unit and service verified (R3, §3.5). |
| **RISK-012** *(new, R3)* | A Nurse/Doctor account is locked (REQ-008 lockout) while a HIGH alarm is active, so the alarm cannot be acknowledged at the central station (risk created by RCM-006, §7.5) | Delayed response to a HIGH alarm | 3 | 2 | 6 | ALARP | RCM-012: lockout is per account, so other staff can acknowledge; an unacknowledged HIGH alarm is escalated on every dashboard after 60 s; bedside alarms are unaffected (external); treating the patient never needs the acknowledgement | REQ-008, REQ-025 | TC-008, TC-025 | 3×1 = 3 (A) | Controls verified (R3): `test_lockout_is_per_account` (TC-008, PLN-10) and the TC-025 escalation tests (§3.5). |
| **RISK-013** *(new, R3)* | The WebSocket connection drops silently, so new or changed alarms are not shown (risk created by RCM-003 push, §7.5) | Delayed intervention | 4 | 2 | 8 | ALARP | RCM-013: full snapshot of open alarms on every (re)connect; visible "connection lost" warning and automatic reconnect on the dashboard; HIGH alarms latch until acknowledged; bedside alarms (external) | REQ-004, REQ-007 | TC-004 (partial), TC-007 | **4×1 = 4 (A)** (lowered in v4.0) | All parts verified: server snapshot on every connect (`test_websocket_snapshot_then_live_events`, role matrix `WS /ws/alarms`) and dashboard (Vitest `shows "live alarms not connected" after 5 s without a WebSocket connection and hides it when connected`, `reconnects with back-off after the WebSocket drops and receives a fresh snapshot`, PR #25). WebSocket reconnects are also counted in the TC-024 soak. |
| **RISK-014** *(new, R4)* | The JWT in the WebSocket URL (`?token=`) is written to a server log and reused by someone who can read the log (risk created by the RCM-003 push design, §7.5; found in the review of PR #15, ADR-002 §5) | Misuse of data or settings for up to 8 h (one token lifetime) | 3 | 2 | 6 | ALARP | RCM-014: `TokenRedactingFilter` masks `token=` / `access_token=` on both uvicorn loggers (`uvicorn.error` for WebSocket lines, `uvicorn.access`); own code never logs tokens; tokens expire after 8 h | REQ-009, REQ-011 | TC-009 (`tests/test_log_redaction.py`) | 3×1 = 3 (A) | Verified (PR #26): `test_token_in_uvicorn_log_lines_is_masked`, `test_create_app_installs_the_filter_on_both_uvicorn_loggers_once`, `test_masked_lines_still_work_with_uvicorn_formatters`. Remaining exposure (a reverse proxy or browser history that logs URLs) is outside the v1 deployment; one-time WebSocket tickets stay a proposal (§3.8). |

**Summary (v4.1).** 14 risks. Before control: 2 unacceptable, 12 ALARP. After control: **13 acceptable, 1 ALARP (RISK-002, accepted with justification), 0 unacceptable**. All residuals are final; RISK-001 and RISK-003 were confirmed by the TC-024 and TC-004 records. RISK-011 – RISK-013 (Sprint 3) and RISK-014 (Sprint 4) are risks created by control measures (ISO 14971 §7.5).

### 1.1 Risk matrix positions

Before control:

| S \ P | 1 | 2 | 3 | 4 | 5 |
| --- | --- | --- | --- | --- | --- |
| **5** | | | | | |
| **4** | | RISK-003, RISK-004, RISK-008, RISK-009, RISK-013 | RISK-001 | | |
| **3** | | RISK-007, RISK-010, RISK-011, RISK-012, RISK-014 | RISK-005, RISK-006 | RISK-002 | |
| **2** | | | | | |
| **1** | | | | | |

After control (final residual, v4.0):

| S \ P | 1 | 2 | 3 | 4 | 5 |
| --- | --- | --- | --- | --- | --- |
| **5** | | | | | |
| **4** | RISK-001, RISK-003, RISK-004, RISK-008, RISK-009, RISK-013 | | | | |
| **3** | RISK-005, RISK-006, RISK-007, RISK-010, RISK-011, RISK-012, RISK-014 | RISK-002 | | | |
| **2** | | | | | |
| **1** | | | | | |

## 2. Risk control measures

ISO 14971 §7.1 lists three control options in priority order: inherent safety by design, protective measures, and information for safety. The **external** controls (bedside monitor alarms and nursing rounds) are outside the software. They are the basis of Class B and are communicated as information for safety in the release notes (R4).

| RCM | Measure | Option (§7.1) | Risk | REQ | ARC | TC | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| RCM-001 | DATA_LOSS HIGH technical alarm when `now − last reading ≥ 10 s` (server clock), raised once per silence; patients registered at pairing and at start-up; 1 Hz tick | Protective | RISK-001 | REQ-003 | ARC-003 | TC-003 | Implemented – unit and service verified (R3) |
| RCM-002 | Plausibility range check (HR 20–300, SpO₂ 50–100, sys 40–300, dia 20–200, sys > dia). Invalid readings excluded and hazard-logged. | Protective | RISK-002 | REQ-002 | ARC-002 | TC-002 | Implemented – verified (R2) |
| **RCM-002b** | Rate-of-change check. A suspected artefact is not counted in the confirmation window and produces a LOW ARTEFACT_SUSPECTED alarm and hazard event (§3.1). | Protective | RISK-002 | REQ-002 | ARC-003 | TC-002, TC-012 | Implemented – unit verified (R2), wired and service verified (R3) |
| RCM-003 | 3 s alarm deadline after validation, WebSocket push (not polling), audible HIGH alarm | Inherent by design (push) + protective | RISK-003 | REQ-004, REQ-005 | ARC-003, ARC-008 | TC-004, TC-005 | Server push implemented (R3); dashboard PLN-12; load test R4 |
| RCM-004 | Thresholds changeable only by Doctor, every change audited | Protective | RISK-004 | REQ-006 | ARC-003, ARC-005, ARC-006 | TC-006 | Implemented – verified (R3) |
| RCM-005 | HIGH alarm stays until acknowledged (D-02), three priorities, smart validation | Protective | RISK-005 | REQ-005, REQ-007, REQ-015 | ARC-003, ARC-008 | TC-005, TC-007, TC-015 | Verified: engine, service, API (R3) and dashboard (PR #25) |
| **RCM-005b** | Escalation of a HIGH alarm still ACTIVE 60 s after it was raised: `escalated = true`, `escalated_at`, broadcast, repeated sound on the dashboard; once per alarm (D-03, §3.4) | Protective | RISK-005 | **REQ-025** (SRS v2.1) | ARC-003, ARC-008 | TC-025 | Verified: engine, service, API (R3) and dashboard re-alert (PR #25) |
| RCM-006 | Argon2 hashing, 15 min lockout after 5 failures, RBAC on every endpoint | Protective | RISK-006 | REQ-008, REQ-009 | ARC-005 | TC-008, TC-009 | Implemented – verified (R3, PLN-10) |
| RCM-007 | AES-256-GCM field encryption (incl. alarm values and threshold overrides), only ARC-007 writes to the DB, append-only audit log | Inherent by design + protective | RISK-007 | REQ-010, REQ-011 | ARC-006, ARC-007 | TC-010, TC-011 | Encryption and audit log verified (R2/R3) |
| RCM-008 | One device ↔ one patient, unpaired data rejected and hazard-logged; pairing Admin-only (D-05) | Protective | RISK-008 | REQ-013 | ARC-002 | TC-013 | Implemented – verified (R2); Admin-only (R3) |
| RCM-009 | Confirmation window limited to 5 readings, critical values bypass it | Inherent by design | RISK-009 | REQ-015 | ARC-003 | TC-015 | Implemented – unit verified (R2) |
| RCM-010 | Compliance report only from real CI results, missing or failing tests flagged; PARTIAL status | Protective | RISK-010 | REQ-016 | ARC-009 | TC-016 | In progress (R3, PLN-13) |
| **RCM-011** *(R3)* | Escalation limited to HIGH alarms, once per alarm, stops at acknowledgement | Inherent by design | RISK-011 | REQ-025 | ARC-003 | TC-025 | Implemented – unit and service verified (R3) |
| **RCM-012** *(R3)* | Per-account lockout plus escalation to every dashboard; bedside alarms unaffected | Protective (existing measures) | RISK-012 | REQ-008, REQ-025 | ARC-005, ARC-003 | TC-008, TC-025 | Verified (R3): TC-008 `test_lockout_is_per_account`, TC-025 |
| **RCM-013** *(R3)* | Snapshot of all open alarms on every WebSocket (re)connect; "connection lost" warning and auto-reconnect on the dashboard | Protective | RISK-013 | REQ-004, REQ-007 | ARC-003, ARC-008 | TC-004 (partial), TC-007 | Verified (server R3, dashboard PR #25) |
| **RCM-014** *(R4)* | Token masking on both uvicorn loggers; tokens never logged by own code; 8 h token lifetime | Protective | RISK-014 | REQ-009, REQ-011 | ARC-005 | TC-009 (`test_log_redaction.py`) | Verified (PR #26) |

## 3. Risk work per sprint

Sections 3.1–3.3 are the Sprint 2 analysis (PLN-03), updated where a Sprint 3 team decision changed it. Sections 3.4–3.7 are new in Sprint 3 (PLN-11, PLN-14).

### 3.1 RCM-002b — rate-of-change artefact check (RISK-002)

**Why.** RCM-002 only removes values outside physiological ranges. Typical artefacts (probe slipping off, patient movement, ECG lead problems) often produce values that are **inside** those ranges and pass REQ-002. Such readings can start or feed the 5-reading confirmation window, or cause false alarms that add to alarm fatigue (RISK-005). After RCM-002, RISK-002 stays at ALARP (3×2 = 6), so ISO 14971 §7.1 requires checking whether a further practicable measure exists.

**Decision.** Accepted and implemented in Sprint 2 in the Alarm Engine (`AlarmEngine._is_suspected_artefact`, `ArtefactLimits` in `backend/app/alarm/`).

**Chosen limits** (between two consecutive readings at most 2 s apart; strict `>` like the threshold boundary rule):

| Vital | Suspected artefact when | Rationale |
| --- | --- | --- |
| HR | change of **more than 60 bpm** in either direction | Monitors report HR averaged over several beats, so a step of more than 60 bpm from one 1 Hz value to the next is far more often lead-off, motion or a counting error than physiology. A real abrupt onset (e.g. a tachyarrhythmia) that lands in the critical range still alarms immediately (decision 1 below). |
| SpO₂ | **drop of more than 15 points** | Pulse oximeters average over several seconds, and even in apnoea a real desaturation takes many seconds. A fall of more than 15 points within 1 s is typical of probe displacement. A fast **rise** is not checked: it cannot cause a false low-SpO₂ alarm, and it usually means the probe was reattached. |
| Systolic / diastolic BP | no rule in v1 | BP artefacts are handled by RCM-002 and by having no critical bypass for BP: a single outlier is absorbed by the 5-reading confirmation. To be revisited with simulator data in R3. |

**Design decisions:**

1. **The critical bypass wins.** A reading that is both a suspected artefact and critical still raises the HIGH alarm immediately, and the LOW artefact event is emitted next to it. Suppressing it would create a new risk of masking a real deterioration (ISO 14971 §7.5, same reasoning as RISK-009).
2. **The comparison is always with the immediately previous reading,** even if that reading was itself flagged. Comparing with the last *accepted* reading was considered and rejected: a real step change that persists (e.g. HR 75 → 140 and staying) would then be flagged on every reading, and the MEDIUM alarm would never be raised. With the chosen rule a step is flagged once and counts from the next reading. Worst case, the MEDIUM alarm comes after 6 readings instead of 5.
3. **A suspected artefact neither counts nor resets.** It cannot add to the confirmation window, and it cannot end a running window or an active alarm episode. This is the conservative choice.
4. **No check without a usable reference.** For the first reading of a patient, the first reading after a gap of more than 2 s (e.g. after data loss), or a reading that is not newer than the previous one, no artefact check is done. The limits are defined per second.
5. Every flagged reading produces an `ARTEFACT_SUSPECTED` / `LOW` event with `risk_id = RISK-002`. From Sprint 3 it is also written to the Hazard Log (event type ARTEFACT_SUSPECTED → RISK-002).

**Risks arising from the measure (§7.5).** The new hazardous situation is "a real abrupt change is flagged as an artefact". Its effect is bounded: critical values always alarm, and a non-critical alarm is delayed by at most one reading (1 s). This falls inside RISK-009 (smart validation delays a real deterioration), which was re-evaluated with S = 4 and P = 2 unchanged. No new RISK record was needed.

**Effectiveness and residual risk.** RCM-002b only detects **abrupt** in-range artefacts. Gradual artefacts (poor perfusion, a probe slowly slipping) are not detected. With the **default** thresholds, any SpO₂ drop of more than 15 points ends at ≤ 84 %, which is already critical. So the SpO₂ rule mainly adds information to a HIGH alarm, and it changes the counting only when a patient has lowered thresholds (e.g. non-critical < 88 %, critical < 80 %). For these reasons **P of RISK-002 is not lowered**: residual stays 3×2 = 6, ALARP. It will be re-estimated with Hazard Log counts from the simulator artefact scenarios in R3/R4.

Further measures considered and found not practicable:

- a signal-quality index from the device: simulated devices do not provide one, and real devices are out of scope;
- cross-checking HR from ECG against the pulse rate from the oximeter: the data contract has only one HR channel.

**Verification.** `tests/test_alarm_engine.py`, tests tagged `TC-002 / REQ-002`: HR jump flagged and not counted, isolated spike, no reset of a running window, SpO₂ drop vs rise, change equal to the limit, no reference after a gap, configurable limits. `test_artefact_never_masks_a_critical_value` (tagged `TC-015 / REQ-015, REQ-002`) covers decision 1.

**SRS impact (for PLN-01).** REQ-015 counts "consecutive valid readings". A suspected artefact is valid in the REQ-002 sense but is not counted. Proposed sentence for the acceptance criteria of REQ-002/REQ-015: *"A plausible reading whose change from the previous reading exceeds the RCM-002b limits is reported as ARTEFACT_SUSPECTED (LOW) and is not counted in the confirmation window; critical values are never suppressed."*

### 3.2 RCM-005b — escalation of unacknowledged HIGH alarms (RISK-005)

**Proposal evaluated.** A HIGH alarm that is still unacknowledged after **60 s** is re-alerted: the banner and sound are repeated and the alarm is marked "unacknowledged > 60 s". This repeats every 60 s until it is acknowledged, and each re-alert is recorded.

**Decision (Sprint 2): accepted, in scope for Sprint 3. Proposed SRS priority: Should.**

> **Sprint 3 update (team decision D-03).** The team made it a **Must** requirement, **REQ-025**, and chose to escalate **once per alarm** instead of repeating every 60 s. That choice also controls the new RISK-011 (re-alert noise). The implementation is described in §3.4.

The reasons:

- **The ALARP principle applies.** RISK-005 stays at ALARP (3×2 = 6) after RCM-005, and the measure is practicable. In the engine it is a periodic check like `check_data_loss(now)`. In the dashboard it repeats the existing HIGH banner and sound. So it should be implemented.
- **It cannot be done in Sprint 2.** Escalation needs the acknowledgement state of REQ-007 (persisted `Alarm` with `state`, `acknowledged_by` and `acknowledged_at`) and the WebSocket push. Both arrive in Sprint 3. A hook is documented in `backend/app/alarm/engine.py`.
- **Benefit.** It lowers the probability that a HIGH alarm stays unnoticed at the central station. The expected residual is 3×1 = 3 (acceptable), but this is **claimed only after verification** in R3. Until then the register keeps 3×2 = 6.
- **Risks arising from the measure (§7.5).** More audible alarms could increase alarm fatigue, which is part of RISK-005 itself. This is limited by applying escalation only to **HIGH** alarms (MEDIUM and LOW are not escalated in v1), using a 60 s interval, and stopping as soon as the alarm is acknowledged.
- **Alternative rejected.** Escalating to another person (pager, phone, second user) needs a mobile channel, which is out of scope.

Why "Should" and not "Must": without RCM-005b the residual RISK-005 is still ALARP with a documented justification. If R3 runs out of time, the R4 residual risk evaluation must explain why it was not implemented.

**Actions:**

- Project & Standards Lead: add the requirement to the SRS with the next free REQ number (REQ-021 stays reserved), linked to RISK-005.
- Risk Management Lead: implement `check_escalation(now)` in ARC-003, with tests.
- Frontend & Test Lead: implement the repeated banner and sound in ARC-008.

### 3.3 Threshold rationale

The values below are **educational defaults, configurable per patient** (only by a Doctor, REQ-006). They are **not clinical advice**. Two limits changed in Sprint 3 by team decision **D-01 (ALIGN with NEWS2)**: HR critical low 40 → **41** and systolic non-critical low 90 → **91**. The SRS, the engine defaults, the boundary tests and the dashboard thresholds are updated together.

| Vital | Non-critical (MEDIUM after 5 consecutive readings) | Critical (immediate HIGH) |
| --- | --- | --- |
| SpO₂ | < 92 % | < 85 % |
| HR | < 50 or > 120 bpm | **< 41** (alarms at ≤ 40) or > 150 bpm |
| Systolic BP | **< 91** (alarms at ≤ 90) or > 180 mmHg | none in v1 |
| Diastolic BP | none by default (can be set per patient) | none in v1 |

**Boundary rule.** A value **equal to** a limit is normal. Only strictly `<` or `>` is a violation. One unambiguous rule is used by the SRS, the engine (`Limit.violated_by`), the tests and the dashboard. Readings are integers, so each limit is the last normal value. This avoids off-by-one disagreements between documents and code. The same strict rule is used for the RCM-002b change limits. Boundary tests: `test_non_critical_boundaries` and `test_critical_boundaries` (TC-015).

**Literature check (PLN-03).** The defaults were compared with the Royal College of Physicians' *National Early Warning Score 2* (NEWS2, 2017), which UK wards use to trigger escalation of care.

- **SpO₂ < 92 %** alarms at ≤ 91 %. This is exactly NEWS2 Scale 1's highest-scoring band (≤ 91 % = 3 points).
  - **Critical < 85 %** is severe hypoxaemia, well below that band, so an immediate HIGH alarm without confirmation is justified (RCM-009).
  - Patients with a prescribed target of 88–92 % (hypercapnic respiratory failure; NEWS2 Scale 2, used only on a clinician's decision) would get constant alarms with the defaults. This is the main reason thresholds are **configurable per patient**. The tests use 88 % / 80 % as an example override.
- **HR** non-critical < 50 / > 120 bpm lies in the NEWS2 bands that score 1 (41–50) and 2 (111–130).
  - Critical < 41 / > 150 bpm: since D-01, HR ≤ 40 gets an immediate HIGH alarm, exactly like NEWS2's 3-point band (≤ 40).
  - The critical high limit (150) is deliberately above 131. NEWS2 is an escalation score, not an immediate alarm, and sinus tachycardia of 121–150 bpm (fever, pain) still gets a MEDIUM alarm after 5 s. An immediate HIGH alarm there would mainly add alarm fatigue (RISK-005).
- **Systolic BP < 91 mmHg** (alarms at ≤ 90) matches NEWS2's 3-point band (≤ 90) since D-01.
  - **> 180 mmHg** follows the "hypertensive crisis" level (systolic > 180 and/or diastolic > 120 mmHg) of the 2017 ACC/AHA high blood pressure guideline.
- **Known differences — closed by D-01 (Sprint 3).** In Sprint 2, because of the strict rule, HR = 40 was only non-critical and systolic = 90 was normal, while NEWS2 gives both 3 points (open point 7 of Report 2, RSK-22). The team chose to **align**: the limits moved to 41 / 91. The strict `<` / `>` rule stays, so the code still has one boundary rule. Verified by `test_critical_boundaries[hr-41-40]` and `test_non_critical_boundaries[sys_bp-91-90]` (TC-015).

**Why no critical bypass for blood pressure in v1:**

- Non-invasive cuff BP is measured intermittently and is prone to motion artefacts. A single extreme value should not raise a HIGH alarm.
- Dangerous hypotension usually comes with HR and/or SpO₂ changes, and those do have a critical bypass.
- The bedside monitor keeps its own BP alarms (external control).
- The 1 Hz BP from the simulator is not realistic for cuff measurements (RSK-04).

This is revisited in the R4 residual risk evaluation together with RISK-009.

**References:**

- Royal College of Physicians. *National Early Warning Score (NEWS) 2: Standardising the assessment of acute-illness severity in the NHS.* London: RCP, 2017.
- Whelton P.K. et al. *2017 ACC/AHA/AAPA/ABC/ACPM/AGS/APhA/ASH/ASPC/NMA/PCNA Guideline for the Prevention, Detection, Evaluation, and Management of High Blood Pressure in Adults.* Hypertension 71(6), e13–e115.
- IEC 60601-1-8 (alarm priorities). Only previews were available (RSK-01).

### 3.4 Sprint 3 — alarm life cycle (D-02) and escalation (D-03) as implemented

The life cycle is in `backend/app/alarm/lifecycle.py` (pure Python, time passed in). The service (`service.py`) connects it to ingestion, the encrypted store and the 1 Hz tick.

| Rule | Implementation | Verified by |
| --- | --- | --- |
| HIGH stays ACTIVE until acknowledged, also after the value is normal (latching) | `AlarmManager._clear` keeps an unacknowledged HIGH alarm open and only sets `condition_active = False` | `test_high_alarm_stays_active_after_value_normalises` (TC-007) |
| Acknowledgement records user and time; only ACTIVE alarms can be acknowledged | `acknowledge(alarm_id, user, now)` raises `AlarmNotActive` / `AlarmNotFound` (API: 409 / 404) | `test_acknowledge_records_user_and_time_then_resolves_when_condition_cleared`, `test_acknowledging_a_non_active_alarm_is_rejected`, `test_acknowledge_through_the_service` (TC-007) |
| ACKNOWLEDGED → RESOLVED when the condition clears; if it already cleared, the acknowledgement resolves at once | `acknowledge` + `_clear` | `test_acknowledging_an_already_cleared_high_alarm_resolves_it` (TC-007) |
| MEDIUM and LOW resolve by themselves | `_clear` / artefact handling in `process` | `test_medium_alarm_resolves_by_itself`, `test_artefact_low_alarm_is_deduplicated_and_resolves_on_next_plausible_reading` |
| A MEDIUM alarm is superseded when the same vital becomes critical | `process` resolves the MEDIUM alarm before creating the HIGH one | `test_high_supersedes_medium_of_the_same_vital` (TC-007) |
| Acknowledging never silences a new episode | the engine raises the next episode as a new alarm | `test_acknowledgement_never_silences_a_new_episode` (TC-007) |
| Escalation: HIGH, still ACTIVE, ≥ 60 s after it was raised, once | `check_escalation(now)`; measured from `raised_at` (server time) | `test_escalation_at_60_s_not_at_59_s_and_only_once`, `test_acknowledged_alarm_is_not_escalated`, `test_only_high_alarms_are_escalated`, `test_escalation_is_stored_and_broadcast` (TC-025) |
| Data loss detected before the first reading and after a restart | `register_patient` at pairing (hook `on_device_paired`) and for every paired patient at start-up | `test_paired_patient_without_readings_gets_data_loss`, `test_patients_paired_before_start_up_are_monitored` (TC-003) |
| No open alarm lost after a restart (REQ-024) | open alarms reloaded from the store; engine episode state restored so nothing is raised twice | `test_open_alarms_survive_a_restart`, `test_restored_alarms_are_not_raised_twice` (TC-024, partial: the 8 h soak is R4) |

**Design decision: server clock for data loss and escalation.** Data loss (REQ-003) and escalation (REQ-025) are measured with the **server's arrival time**, not with the device timestamps.

- A device whose clock is behind or ahead would otherwise cause false or missed DATA_LOSS alarms. Example: a device 5 min behind would give a DATA_LOSS alarm on every tick.
- Device timestamps are still used for the alarm `timestamp` and for the RCM-002b rate-of-change check.
- Test: `test_data_loss_uses_server_arrival_time`, `test_escalation_is_measured_from_server_time_of_raising`.

### 3.5 Risks created by the new control measures (ISO 14971 §7.5)

| New risk | Created by | Analysis | Control / reason for acceptance | Residual |
| --- | --- | --- | --- | --- |
| **RISK-011** re-alert noise | RCM-005b escalation | Repeated alerts add to the alarm load that RISK-005 is about. With 20 patients, a ward with several latched HIGH alarms would hear the sound again and again if escalation repeated every 60 s. | **RCM-011**: escalation only for HIGH alarms, **once** per alarm (D-03), never after acknowledgement, MEDIUM and LOW never escalated. Verified by TC-025 (`test_escalation_at_60_s_not_at_59_s_and_only_once`, `test_only_high_alarms_are_escalated`). | 3×2 = 6 → **3×1 = 3** (verified, R3) |
| **RISK-012** lockout during an alarm | RCM-006 lockout (REQ-008) | A nurse who mistypes the password 5 times is locked out for 15 min and cannot acknowledge alarms at the central station. Someone could also lock a known account on purpose. | **RCM-012** (existing measures, no new code): the lockout is per account, so another Nurse or Doctor can acknowledge. An unacknowledged HIGH alarm is escalated on every dashboard after 60 s. Bedside alarms are unaffected (external control). Acknowledging is a record, not a precondition for treating the patient. Accepted because these measures together make harm unlikely. | 3×2 = 6 → **3×1 = 3** (verified, R3: `test_lockout_is_per_account` passes on `main`) |
| **RISK-013** silent WebSocket drop | RCM-003 push design | With push instead of polling, a dropped connection means the dashboard simply stops getting updates. | **RCM-013**: the server sends a **snapshot of all open alarms** on every (re)connect, so nothing is missed after a reconnect. The dashboard shows a "connection lost" warning and reconnects automatically (PLN-12). HIGH alarms latch, so an alarm raised during the gap is still there. Bedside alarms (external). | 4×2 = 8 → 4×1 = 4, **claimed only when the dashboard reconnect test also passes** (the server snapshot test passes) |

Other side effects checked, no new record needed:

- **Latching HIGH alarms** (D-02) leave more alarms to acknowledge after a value normalises. This is the intended IEC 60601-1-8 behaviour for high-priority alarms and part of RISK-005.
- **The server clock decision (§3.4)** removes a false-alarm source; it creates no new hazard.

### 3.6 Verification status of earlier controls

- **RCM-002b:** unit verified since R2 (seven TC-002 tests in `test_alarm_engine.py`). Now also service verified: `test_artefact_gives_low_alarm_and_hazard_event` (TC-012) and `test_artefact_low_alarm_is_deduplicated_and_resolves_on_next_plausible_reading` (TC-002).
- **RCM-005:** priorities verified on the engine side (`test_priorities_of_all_alarm_kinds`, `test_alarms_are_sorted_high_medium_low_newest_first`, TC-005; closes the REQ-005 finding of Report 2, RSK-22). Acknowledgement verified at engine and service level (TC-007, §3.4). The API and dashboard parts are verified by PLN-11 / PLN-12 tests.

### 3.7 First probability review with simulator data (simulated, not clinical)

**Method.**
- Backend run locally with uvicorn on SQLite, 5 simulated patients at 1 Hz, about 3 minutes per scenario.
- Hazard events and alarms were counted directly in the database.
- Counts are scaled to "per hour per 5 patients" only to compare scenarios. **These are simulated data with invented fault rates.** They show that the controls react as designed; they do not show how often faults happen in a real ward. P values are therefore **not** changed on this basis.

**Results** (only events inside the run window; after a simulator stops, every patient correctly gets DATA_LOSS):

| Run | Readings (valid) | Hazard events | Alarms | Per hour, 5 patients |
| --- | --- | --- | --- | --- |
| `artefact` scenario as committed (plausible jump **+45 bpm**), 179 s | 900 (857) | 43 IMPLAUSIBLE_VALUE (RISK-002), **0 ARTEFACT_SUSPECTED** | **none** | ≈ 865 implausible readings, 0 false alarms |
| `artefact` with the jump changed to **+70 bpm** (local copy of the simulator, not committed), same seed, 179 s | 900 (857) | 43 IMPLAUSIBLE_VALUE, 44 ARTEFACT_SUSPECTED (RISK-002) | 23 LOW (artefact, all HR); **5 HIGH** HR alarms from jumps that landed above 150 bpm, 3 of them escalated | ≈ 885 artefact events, ≈ 100 false HIGH alarms |
| `disconnect` (first device stops after 30 s), 179 s | 750 (750) | 1 DATA_LOSS (RISK-001) | 1 DATA_LOSS HIGH: raised **10 s** after the last reading (39 s after start), escalated **exactly 60 s** later because nobody acknowledged it | – |

**Observations:**

1. **RCM-002 works as designed.** Every implausible value (≈ 4.8 % of readings in this scenario) was marked invalid and hazard-logged, and none reached the Alarm Engine.
2. **The committed `artefact` scenario never exercises RCM-002b.** Its "plausible jump" is +45 bpm, below the > 60 bpm limit. The 5-reading confirmation absorbed all 45 bpm spikes: no false MEDIUM alarm. This is a mismatch between ARC-001 and RCM-002b, reported to the simulator owner (open point 11).
3. **The +70 bpm run shows the cost of design decision 1 (§3.1).** RCM-002b flagged every jump and its return, and no jump produced a MEDIUM alarm. But jumps that land in the critical range (> 150 bpm) still raise an immediate HIGH alarm, which then escalates, because the critical bypass always wins. That trade-off was chosen on purpose: never mask a real critical value (RISK-009). The price is false HIGH alarms from abrupt artefacts, which feed alarm fatigue (RISK-005, RISK-011).
   - The rate in this run is meaningless clinically: the simulator injects an artefact in 8 % of readings.
   - The effect is real, though, and is taken to the R4 residual risk evaluation (open point 13).
4. **RCM-001 and RCM-005b react on time** on a real server with the 1 Hz tick (10 s, then 60 s).

**Effect on P:** none. The counts are driven by the simulator's invented fault rates, not by ward data (RSK-03, RSK-04). RISK-001 and RISK-002 keep their values; the review is repeated in R4 with the soak (TC-024) and fault-injection (TC-019) runs.

### 3.8 Sprint 4 — final residual risk evaluation (ISO 14971 §7.3, §7.4)

Rule (plan §6): a residual value below the initial one is claimed only where the control is verified by a passing test in CI or a system-test record in `docs/test/results/`. Overall residual risk, benefit-risk and the review of the plan are in [`risk-management-report.md`](risk-management-report.md).

| Risk | Initial | Final residual | Verification evidence (v1.0) | Evaluation |
| --- | --- | --- | --- | --- |
| RISK-001 | 4×3 = 12 U | 4×1 = 4 A | TC-003 (engine, service, API); TC-019 record (0 false DATA_LOSS in 1 h); TC-024 record PASS (8 h soak + restart) | Acceptable (confirmed in v4.1) |
| RISK-002 | 3×4 = 12 U | **3×2 = 6 ALARP** | TC-002, TC-012, TC-019 record (PostgreSQL, 20 parallel senders: PASS) | **Accepted as ALARP** (decision below) |
| RISK-003 | 4×2 = 8 ALARP | 4×1 = 4 A | WebSocket push tests (server + dashboard); TC-004 records PASS (server 240/240, browser 60/60 ≤ 3 s) | Acceptable (confirmed in v4.1) |
| RISK-004 | 4×2 = 8 ALARP | 4×1 = 4 A | TC-006 (API + dashboard), TC-009 role matrix | Acceptable |
| RISK-005 | 3×3 = 9 ALARP | 3×1 = 3 A | TC-005, TC-007, TC-015, TC-025 (server + dashboard), TC-022 component tests (walkthrough not run) | Acceptable (lowered in v4.0, kept in v4.2) |
| RISK-006 | 3×3 = 9 ALARP | 3×1 = 3 A | TC-008, TC-009 | Acceptable |
| RISK-007 | 3×2 = 6 ALARP | 3×1 = 3 A | TC-010, TC-011 | Acceptable |
| RISK-008 | 4×2 = 8 ALARP | 4×1 = 4 A | TC-013; TC-019 (every unknown-device reading rejected + UNPAIRED_DEVICE) | Acceptable |
| RISK-009 | 4×2 = 8 ALARP | 4×1 = 4 A | TC-015 (incl. `test_artefact_never_masks_a_critical_value`, D-01 boundaries) | Acceptable |
| RISK-010 | 3×2 = 6 ALARP | 3×1 = 3 A | TC-016 (PARTIAL status, system-test records) | Acceptable |
| RISK-011 | 3×2 = 6 ALARP | 3×1 = 3 A | TC-025 | Acceptable |
| RISK-012 | 3×2 = 6 ALARP | 3×1 = 3 A | TC-008 `test_lockout_is_per_account`, TC-025 | Acceptable |
| RISK-013 | 4×2 = 8 ALARP | 4×1 = 4 A | server snapshot test + dashboard warning/reconnect tests; reconnects in the TC-024 soak | Acceptable (lowered in v4.0) |
| RISK-014 | 3×2 = 6 ALARP | 3×1 = 3 A | `tests/test_log_redaction.py` | Acceptable for the v1 deployment |

**Decision on RSK-33 — false HIGH alarms from abrupt artefacts (RISK-002).** In Sprint 3 the simulator review (§3.7) showed that an abrupt artefact that lands in the critical range (e.g. HR jump above 150 bpm) raises an immediate HIGH alarm even though RCM-002b flags it, because the critical bypass always wins (§3.1, decision 1). Options evaluated:

| Option | Effect on RISK-002 (false alarm) | Effect on RISK-009 (delayed real alarm) | Decision |
| --- | --- | --- | --- |
| (a) keep "critical bypass wins" | false HIGH alarms remain (alarm fatigue, S = 3) | none | **chosen for v1.0** |
| (b) confirm "critical **and** suspected artefact" with one more reading | fewer false HIGH alarms | real abrupt critical events (e.g. arrhythmia onset) alarm up to 1 s later (S = 4) | not in v1.0: a new alarm rule after the feature freeze (SDP §2.1) would need its own analysis and verification; candidate for a future version with real artefact data |
| (c) suppress suspected artefacts | no false HIGH alarms | real abrupt critical events masked | rejected (unacceptable, §3.1) |

Reasons for (a): the harm of a missed or delayed critical value (S = 4) outweighs the harm of a false HIGH alarm (S = 3, alarm fatigue that the bedside monitor and the escalation do not make worse); the false HIGH rate in §3.7 comes from invented simulator fault rates (8 % artefacts), so a clinical rate is unknown (RSK-03, RSK-04); and MediTrace is a secondary monitor. RISK-002 therefore stays **3×2 = 6, ALARP, accepted**, and the behaviour is listed as a known limitation in the release notes.

**Decision on the WebSocket token (RISK-014, ADR-002 §5).** The team chose masking the token in both uvicorn loggers (PR #26) and kept the `?token=` contract. One-time WebSocket tickets (`POST /ws/ticket`) remain a proposal: they would change the A6.3 contract for all four components after the feature freeze. For the v1 deployment (one local backend, no reverse proxy) the residual is acceptable; the release notes state that any proxy in front of the API must mask URLs too.

**Other observations of Sprint 4:**
- TC-019 found that a reading with the **same device timestamp** as the previous one is accepted and stored a second time (the SRS has no rule for duplicates). A duplicated violating reading counts twice toward the 5-reading window, so a MEDIUM alarm can come one reading earlier (conservative direction); the 24-h chart can show the value twice. No new RISK record: no path to a missed or delayed alarm was found. Proposal for a future version: ignore a reading whose `(device_id, timestamp)` was already stored (open point 14).
- The simulator's plausible jump is still +45 bpm (below the RCM-002b limit, open point 11). It only affects test data, not the product.

## 4. Changes to S / P

**Sprint 4 (v4.2, 13.12.2026):**

| Risk | Change | Reason |
| --- | --- | --- |
| RISK-005 | Residual **kept** at 3×1; evidence corrected | The team decided not to run the TC-022 walkthrough (the SRS asks for 5 independent users, who could not be found). The v4.0 reduction 3×2 → 3×1 rests on the verified controls: escalation and repeated sound on the dashboard (TC-025), latching and acknowledgement (TC-007) at engine, service, API and dashboard level. The walkthrough would only have added evidence about how fast real users acknowledge. The 2-click acknowledgement itself is verified by the TC-022 component tests. The missing walkthrough is a known limitation of REQ-022 (Should) in the release notes, and a full usability file (IEC 62366) is out of scope. |

**Sprint 4 (v4.0):**

| Risk | Change | Reason |
| --- | --- | --- |
| RISK-001 … RISK-013 | **No initial S or P value changed.** | No field data; the simulator and soak runs use invented fault rates (§3.7, §3.8). |
| RISK-005 | Residual lowered 3×2 → **3×1** | Dashboard re-alert and acknowledgement verified (Vitest TC-025 / TC-007, PR #25); open point 9 of v3.0 closed. |
| RISK-013 | Residual lowered 4×2 → **4×1** | Dashboard warning and reconnect verified (PR #25); open point 8 of v3.0 closed. |
| RISK-014 | **New** (3×2 = 6 ALARP → 3×1 = 3 A) | Risk created by the WebSocket push design (ADR-002 §5); control verified (PR #26). |
| RISK-002 | Residual **kept** at 3×2, accepted as ALARP | §3.8 decision on RSK-33. |
| RISK-001, RISK-003 | Residual 4×1 **confirmed in v4.1** | TC-024 record PASS (8 h, restart 4/4); TC-004 records PASS (server 240/240, browser 60/60 ≤ 3 s). |

**Sprint 3:**

| Risk | Change | Reason |
| --- | --- | --- |
| RISK-001 … RISK-010 | **No initial S or P value changed.** | The simulator review (§3.7) uses invented fault rates, so it cannot justify a new P. |
| RISK-011, RISK-012, RISK-013 | **New** (S×P 6, 6, 8; ALARP before control) | Risks created by new control measures (§3.5). |
| RISK-011 | Residual lowered to 3×1 | RCM-011 verified by passing TC-025 tests (plan §6). |
| RISK-012 | Residual lowered to 3×1 | Both controls verified: per-account lockout (TC-008, PLN-10) and escalation (TC-025). |
| RISK-005 | Residual **kept** at 3×2 (target 3×1) | RCM-005 / RCM-005b are verified at engine, service and API level. The repeated sound on the dashboard (PLN-12) must also pass in CI on `main` before the reduction is claimed. |
| RISK-013 | Residual **not** lowered yet | The server snapshot is verified; the dashboard warning and reconnect (PLN-12) are not yet. |
| RISK-009 | Re-evaluated for D-01, S/P unchanged | HR ≤ 40 now alarms immediately, which only shortens the delay for one boundary value. |

**Sprint 2:**

| Risk | Change | Reason |
| --- | --- | --- |
| – | **No S or P value changed in Sprint 2.** | All initial values from Report 1 are kept. |
| RISK-002 | RCM-002b added; residual **not** lowered (3×2) | The measure detects only abrupt artefacts (§3.1). P is to be re-estimated with Hazard Log data in R3/R4. |
| RISK-005 | RCM-005b accepted for R3; residual target 3×1 recorded, current residual still 3×2 | The reduction is claimed only after verification (plan §6). |
| RISK-009 | Re-evaluated because of RCM-002b, S/P unchanged | Worst-case extra delay of one reading for non-critical alarms. Critical values are never suppressed. |
| All | REQ and TC columns extended with the SRS v2 requirements (REQ-018 – REQ-024) that reference these risks | Traceability (plan §6) |

## 5. Open points

Closed in Sprint 3 (numbers from version 2.0):

1. ~~Wire the engine into ingestion and a 1 Hz scheduler~~ — done (PLN-09). WebSocket push: server side done (PLN-11), client in PLN-12.
2. ~~Acknowledgement, persisted alarms, RCM-005b~~ — done at engine, service and API level (§3.4).
3. ~~Register a patient at device pairing~~ — done (hook `on_device_paired` and start-up registration).
4. ~~Hazard Log entries for ARTEFACT_SUSPECTED and DATA_LOSS, first P review~~ — done (§3.7).
5. ~~Partial verification in the compliance report~~ — handled by the PARTIAL status (PLN-13, RSK-12); partial tests are tagged `(partial)`.
7. ~~HR 40 / systolic 90 boundaries~~ — closed by D-01 (§3.3).

Still open:

6. The engine tracks one alarm episode per vital, not per direction. If a vital moves from the high side straight to the low side (e.g. HR 130 → 45) without a normal reading in between, the HR alarm stays active and is not lost. However, no new event with the new value is raised (unless the new value is critical). Still accepted for v1; to be reviewed in the R4 residual risk evaluation.
8. ~~RISK-013 residual~~ — lowered in v4.0 (dashboard warning and reconnect verified, PR #25).
9. ~~RISK-005 residual~~ — lowered in v4.0 (dashboard re-alert verified, PR #25).
10. Proposed SRS v2.1 acceptance criterion for REQ-004 (Project & Standards Lead): the dashboard shows a "connection lost" warning when the alarm stream is interrupted (RCM-013).
11. Simulator (ARC-001): its plausible HR jump (+45 bpm) is below the RCM-002b limit (> 60 bpm), so the `artefact` scenario never exercises RCM-002b (§3.7). Proposal for the simulator owner: a jump of +70 bpm, or a second jump size.
12. ~~R4 residual risk evaluation and overall residual risk~~ — done (§3.8, risk management report). P values not changed: the TC-019 and TC-024 runs use invented fault rates.
13. ~~False HIGH alarms from abrupt artefacts (RSK-33)~~ — decided in §3.8: kept for v1.0 (option a), option (b) for a future version.
14. Future version: ignore duplicate readings with the same `(device_id, timestamp)` (TC-019 observation, §3.8).
15. Future version: one-time WebSocket tickets instead of the token in the URL (RISK-014, ADR-002 §5).
16. ~~Confirm the pending residuals of RISK-001 and RISK-003~~ — confirmed in v4.1 (TC-024, TC-004 records).
17. Tool: `soak_test.py` measures the venv launcher instead of uvicorn on Windows, so the memory trend of the 8 h run is missing (TC-024 record, deviations); measure the child process in a future run.
18. Future version: TC-022 walkthrough with 5 independent users (REQ-022, Should); re-check RISK-005 with its result.

## 6. Change history

| Version | Date | Author | Change |
| --- | --- | --- | --- |
| 1 | 2026-10-31 | Ege Arıcan | Initial risk analysis (Progress Report 1, Annex C) |
| 2.0 | 2026-11-12 | Ege Arıcan | Register in the repository; RCM-002b, RCM-005b decision, threshold rationale (PLN-03) |
| 3.0 | 2026-11-28 | Ege Arıcan | RCM-005b → REQ-025, D-01, RISK-011 … RISK-013, first simulator P review (PLN-14) |
| 4.0 | 2026-12-12 | Ege Arıcan | Final residual risk evaluation, RISK-014, RSK-33 decision (PLN-20) |
| 4.1 | 2026-12-12 | Ege Arıcan | RISK-001 and RISK-003 confirmed by the TC-024 and TC-004 records |
| 4.2 | 2026-12-13 | Ege Arıcan | TC-022 walkthrough not run (team decision): RISK-005 evidence corrected, residual kept at 3×1 (§4); open point 18 |
