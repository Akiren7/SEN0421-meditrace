# MediTrace — Risk Management Report (ISO 14971:2019 §8, §9)

| Item | Value |
| --- | --- |
| Document | Risk management report, part of the risk management file (`docs/risk/`) |
| Version | 1.2 (Sprint 4, PLN-20) — release `v1.0`; 1.1 confirms RISK-001 and RISK-003 with the TC-024 and TC-004 records; 1.2 notes that the TC-022 walkthrough was not run (register v4.2, RISK-005 residual unchanged) |
| Owner | Ege Arıcan, Risk Management Lead |
| Reviewer | Barış Bağbekleyen, Project & Standards Lead |
| Inputs | [`risk-management-plan.md`](risk-management-plan.md) v1.0, [`risk-register.md`](risk-register.md) v4.2, SRS v2.1, `docs/traceability.md` (CI), system-test records in `docs/test/results/` |
| Date | 2026-12-12 |

> Educational project: MediTrace processes simulated data only. Nothing in this report is clinical advice or a regulatory submission.

## 1. Scope and intended use

**Device.** MediTrace v1.0 is a central vital-sign monitoring and data management system for one general hospital ward: simulated bedside devices send HR, systolic/diastolic BP and SpO₂ once per second per patient; the backend validates, stores (AES-256-GCM) and evaluates them (Alarm Engine), pushes alarms to a web dashboard over WebSocket and keeps an append-only audit log and a hazard log. Components ARC-001 … ARC-009.

**Intended use.** A **secondary (central) monitor**. The bedside monitors keep their own alarms and the nurses do periodic rounds; these external risk controls are the basis of software safety **Class B** (IEC 62304 §4.3). Users: Doctor, Nurse, Admin, Auditor.

**Foreseeable misuse** (plan §1): use as the primary alarm system or in an ICU, bedside alarms switched off, shared logins, thresholds widened to silence alarms. These are addressed by the intended-use statement in the release notes (information for safety), RCM-004 and RCM-006.

**Life-cycle phases covered:** planning to release (R1–R4, 17 Oct – 13 Dec 2026). Maintenance and post-production are out of scope (§6).

## 2. Summary of the risk analysis and risk control

14 risks were identified: 10 in Report 1, three created by control measures in Sprint 3 (RISK-011 … RISK-013) and one in Sprint 4 (RISK-014), all following ISO 14971 §7.5. Values: S × P on the 5×5 matrix of the plan (1–4 acceptable, 5–9 ALARP, 10–25 unacceptable).

| Risk | Hazardous situation (short) | Before control | Control measures | Final residual | Region |
| --- | --- | --- | --- | --- | --- |
| RISK-001 | Device/network drop unnoticed | 4×3 = 12 U | RCM-001 data-loss alarm (10 s, server clock, registration at pairing and start-up) | 4×1 = 4 | A |
| RISK-002 | Artefact or faulty reading enters the system | 3×4 = 12 U | RCM-002 plausibility check, RCM-002b rate-of-change check | 3×2 = 6 | **ALARP (accepted, §4)** |
| RISK-003 | Alarm reaches the dashboard late | 4×2 = 8 | RCM-003 WebSocket push, 3 s deadline, audible HIGH | 4×1 = 4 | A |
| RISK-004 | Unauthorized threshold change | 4×2 = 8 | RCM-004 Doctor-only, audited | 4×1 = 4 | A |
| RISK-005 | Alarm closes unnoticed / alarm fatigue | 3×3 = 9 | RCM-005 latching + acknowledgement, priorities, smart validation; RCM-005b escalation | 3×1 = 3 | A |
| RISK-006 | Unauthorized access | 3×3 = 9 | RCM-006 Argon2id, lockout, RBAC on every route | 3×1 = 3 | A |
| RISK-007 | Health-data leak | 3×2 = 6 | RCM-007 AES-256-GCM, append-only hash-chained audit log | 3×1 = 3 | A |
| RISK-008 | Reading attached to the wrong patient | 4×2 = 8 | RCM-008 1:1 pairing (Admin-only), unpaired data rejected | 4×1 = 4 | A |
| RISK-009 | Smart validation delays a real deterioration | 4×2 = 8 | RCM-009 5-reading window, critical bypass | 4×1 = 4 | A |
| RISK-010 | Compliance report shows an untested REQ as satisfied | 3×2 = 6 | RCM-010 report only from CI results, PARTIAL status | 3×1 = 3 | A |
| RISK-011 | Escalation re-alert noise | 3×2 = 6 | RCM-011 HIGH only, once per alarm | 3×1 = 3 | A |
| RISK-012 | Account locked during an alarm | 3×2 = 6 | RCM-012 per-account lockout + escalation to every dashboard | 3×1 = 3 | A |
| RISK-013 | WebSocket drops silently | 4×2 = 8 | RCM-013 snapshot on reconnect, "connection lost" warning, auto-reconnect | 4×1 = 4 | A |
| RISK-014 | Token in the WebSocket URL reused from a log | 3×2 = 6 | RCM-014 token masking in both uvicorn loggers, 8 h lifetime | 3×1 = 3 | A |

**Before control:** 2 unacceptable, 12 ALARP. **After control:** 0 unacceptable, 1 ALARP (RISK-002), 13 acceptable. RISK-001 and RISK-003 are confirmed by the TC-024 record (8 h soak + restart: PASS) and the TC-004 records (server 240/240, browser 60/60 alarms ≤ 3 s: PASS). The evidence per risk (test names and records) is in register §3.8.

**Completeness of risk control (§7.6).** Every risk has at least one RCM; every RCM traces to a REQ and a TC (register §2); every RCM is implemented and verified by passing tests in CI or by a system-test record. Every RCM that created a new risk was analysed (RISK-009, RISK-011 … RISK-014).

## 3. Overall residual risk evaluation (ISO 14971 §8)

Method from plan §7: all residual risks together, combinations, completeness, benefit-risk.

**Combinations checked:**

| Combination | Analysis | Result |
| --- | --- | --- |
| RISK-002 + RISK-009 (artefact handling vs. delayed real alarm) | RCM-002b never suppresses a critical value (`test_artefact_never_masks_a_critical_value`); worst case +1 reading for a non-critical alarm | No added risk; the price is false HIGH alarms (RISK-002, §4) |
| RISK-005 + RISK-011 + RISK-002 (alarm load at 20 patients) | Escalation once per alarm, MEDIUM after 5 readings, LOW for artefacts; false HIGH alarms only from abrupt artefacts into the critical range | Alarm load limited by design; residual fatigue share evaluated under RISK-002 |
| RISK-001 + RISK-005 (data loss during an active alarm) | Open alarms are persisted and reloaded after a restart; DATA_LOSS is its own HIGH alarm and latches | Covered by REQ-024 (restart record) |
| RISK-003 + RISK-013 (late alarm + dropped connection) | Snapshot on every reconnect, warning after 5 s, bedside alarms unaffected | Covered; latency measured by TC-004 |
| RISK-006 + RISK-012 + RISK-014 (access controls vs. availability) | Per-account lockout, escalation on all dashboards, tokens masked in logs | No path to a lost alarm found |

**Criteria of the plan (§7) for accepting the overall residual risk:**

| Criterion | Status at v1.0 |
| --- | --- |
| No individual residual risk in the unacceptable region | Met (0 unacceptable) |
| Every ALARP residual risk has a documented justification | Met: RISK-002 (§4) |
| Every RCM *Verified* in the compliance report generated from CI | Met: all RCMs are verified by tests, and the system-test records of this sprint pass — TC-004 (server + browser), TC-019 and TC-024 — completing REQ-004, REQ-019 and REQ-024. |
| Benefits outweigh the residual risk for the intended use | Met (below) |

**Benefit–risk argument (ISO 14971 §7.4, §8).** For a general ward the benefit of MediTrace is a **central overview** of all patients (earlier recognition of deterioration between rounds, data-loss alarms when a device stops sending), **data retention** (24-h trends instead of handwritten values) and **traceable access** (audit log, KVKK). The remaining risk is dominated by false or late alarms. MediTrace is a **secondary** monitor: the bedside monitors keep their own alarms and the nurses keep their rounds, so a false or late alarm at the central station does not remove the primary protection. Under this intended use the benefits outweigh the residual risk. **Conclusion: the overall residual risk is acceptable** for the intended use, on the condition stated in the release notes that MediTrace is not used as the primary alarm system or in an ICU (that use would make it Class C and invalidate the probability estimates).

## 4. Risks accepted as ALARP

**RISK-002 — artefact or faulty reading (3×2 = 6).**

- Measures implemented and verified: RCM-002 (plausibility range check, TC-002, and under load TC-019: every out-of-range reading invalid and hazard-logged, none forwarded), RCM-002b (rate-of-change check, TC-002, TC-012).
- Why not lower: gradual artefacts (poor perfusion, a slowly slipping probe) pass both checks; abrupt artefacts into the critical range raise a false HIGH alarm on purpose, because the critical bypass must not be weakened (RSK-33, register §3.8).
- Further measures considered: confirming "critical + suspected artefact" with one more reading (delays real critical alarms, RISK-009; a new alarm rule after the feature freeze); a signal-quality index from the device (not available from the simulated devices; real devices out of scope); cross-checking ECG HR against the oximeter pulse (one HR channel in the data contract).
- Justification: the remaining harm is a false or nuisance alarm (S = 3) at a secondary monitor; the alternatives would increase a more severe risk (S = 4) or are not practicable in this project. Accepted; listed as a known limitation in the release notes.

**RISK-001 and RISK-003 (contingency not needed).** Their acceptable residuals were claimed only on the condition that the TC-024 and TC-004 records pass. Both passed: TC-024 (8 h, 576 000 readings, 0 crashes, restart with 4/4 alarms unchanged), TC-004 (server 240/240, browser 60/60 ≤ 3 s). No further ALARP justification is needed.

## 5. Review of the risk management plan (ISO 14971 §9)

| Plan item | Done? | Evidence / deviation |
| --- | --- | --- |
| §2 Responsibilities | Yes | Risk work by the Risk Management Lead; RCMs implemented by the component owners; reviews by the Project & Standards Lead |
| §3 Reviews | Yes | Every risk-relevant PR reviewed independently (PR #12, #15, #24, #25, #26 …); sprint risk reviews in Reports 2–4; feature-freeze review (`docs/reviews/r3-feature-freeze.md`) |
| §4 Acceptability criteria | Yes | Unchanged 5×5 matrix used for all 14 risks |
| §5 Software failure method | Yes, with a deviation | P estimated as "hazardous situation leads to harm"; **P values were never changed**: the hazard-log counts came from simulator runs with invented fault rates (§3.7 and §3.8 of the register), not from use. The plan's idea of updating P with Hazard Log data needs real use data. |
| §5.6 SOUP anomaly review | Partly | SOUP pinned (`backend/requirements.txt`, `docs/architecture/soup.md`); the review of published anomaly lists is documented by the Backend & Security Developer (PLN-22), not repeated here |
| §6 Verification of RCMs | Yes | REQ → TC traceability for every RCM; CI-generated matrix; system-test records for performance and robustness |
| §7 Overall residual risk | Yes | §3 of this report |
| §8 Post-production | Tailored out | §6 of this report |

**What worked:** risks created by control measures were found early because every new RCM got a §7.5 check (RISK-009, RISK-011 … RISK-014); the rule "lower a residual only after verification" kept the register honest (RISK-005 and RISK-013 stayed ALARP for one sprint until the dashboard tests existed).
**What did not work as planned:** probability estimates could not be updated with real data; the simulator's artefact profile did not exercise RCM-002b (+45 bpm jump below the 60 bpm limit) until a local variant was used.

## 6. Production and post-production information (ISO 14971 §10)

**Out of scope for this educational project:** there is no deployment, no field use and no real patient data, so no production or post-production information exists.

A real manufacturer would, before and after release:

- collect information from use: complaints and service reports, alarm and hazard-log statistics from the sites (alarm rates per bed, acknowledgement times, data-loss frequency, false-alarm rate) and feed them into the probability estimates;
- monitor SOUP and security sources (CVE feeds for FastAPI, `cryptography`, `argon2-cffi`, PyJWT, React) and update the SOUP list (IEC 62304 §6, §7.1.3, §8);
- run problem resolution (IEC 62304 §9) and a maintenance process (IEC 62304 §6) with a risk analysis for every change (§7.4);
- review state-of-the-art alarm management literature (IEC 60601-1-8, alarm fatigue studies) and similar devices;
- report serious incidents to the authorities (vigilance under MDR) and update the risk management file after each review.

## 7. Conclusion

All 14 risks were analysed, controlled and verified; the overall residual risk is **acceptable** for the intended use as a secondary central monitor on a general ward, with one ALARP risk (RISK-002) accepted with justification. The last two conditional residuals (RISK-001, RISK-003) were confirmed by the TC-024 and TC-004 records before the `v1.0` tag.

## 8. Sign-off

Approval is given by reviewing and approving the pull request that contains this report (IEC 62304 lightweight QA, SDP).

| Name | Role | Responsibility in risk management | Approved (PR, date) |
| --- | --- | --- | --- |
| Ege Arıcan | Risk Management Lead | Author; risk analysis, evaluation, RCM-001/002b/005/005b/009/011/013 | |
| Barış Bağbekleyen | Project & Standards Lead | Reviewer; SRS, compliance reporter (RCM-010), release | |
| Bahadır Duran | Backend & Security Developer | RCM-002/006/007/008/012/014 | |
| Mert Eser | Frontend & Test Lead | Dashboard parts of RCM-003/005/005b/013, usability (TC-022 component tests; walkthrough not run) | |
