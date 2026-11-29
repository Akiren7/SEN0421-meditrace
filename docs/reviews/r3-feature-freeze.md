# Feature-freeze review — end of Sprint 3 (R3)

| Field | Value |
| --- | --- |
| Date | 29.11.2026 |
| Baseline | `main` 2a3a043 (PRs #15, #24, #25, #26, #27 merged) → tag `v0.3` after this close-out |
| Lead | Barış Bağbekleyen (Project & Standards Lead) |
| Inputs | `docs/traceability.md` (regenerated on 2a3a043), Report 3 notes of all four members, risk register v3.0, SRS v2.1 |
| Standards | IEC 62304 §5.2 (requirements baseline), §5.3 (architecture), §8.1.3 (configuration identification) |

From tag `v0.3` on, **no new features** are merged (SDP §2.1): only defect fixes, verification work for R4 (tests, measurements, documentation) and the release activities.

## 1. Team decisions of Sprint 3

| ID | Decision | Reason | Implemented in |
| --- | --- | --- | --- |
| D-01 | NEWS2 boundaries **aligned**: HR critical low 41 (alarm at ≤ 40), systolic non-critical low 91 (alarm at ≤ 90); strict `<` / `>` rule kept | HR 40 and systolic 90 score 3 points in NEWS2 but were "normal" in MediTrace; systolic 90 raised no alarm at all (RSK-22 of Report 2) | Engine defaults + boundary tests (PR #24), `frontend/src/lib/thresholds.ts` (PR #25), SRS v2.1, risk register v3.0 |
| D-02 | HIGH alarms stay ACTIVE until acknowledged; MEDIUM/LOW resolve when the condition clears | REQ-007, IEC 60601-1-8 latching of high-priority alarms | `backend/app/alarm/lifecycle.py` (PR #24) |
| D-03 | Unacknowledged HIGH alarm escalated **once** after 60 s → new **REQ-025** | RCM-005b (RISK-005); escalating once limits re-alert noise (new RISK-011) | PR #24 (server), PR #25 (ESCALATED mark, repeated sound), SRS v2.1 |
| D-04 | **REQ-017 trend alert deferred** — not implemented in v1.0, stays Optional | Optional requirement; R4 is reserved for verification of the Must requirements; adding a new alarm source after the freeze would need a new risk analysis (ISO 14971 §7.5) | SRS v2.1 decision table |
| D-05 | `POST /readings` without a user token (trusted ward network); pairing Admin-only | Device authentication out of scope (SRS assumptions); unknown devices are still rejected (REQ-013) | PR #15, SRS v2.1 REQ-009 |

## 2. Requirement status at the freeze

Source: Compliance Reporter v1 on `main` 2a3a043 — 385 pytest and 55 Vitest results, 0 failed. Summary: **16/18 Must requirements fully verified, 1 partially, 1 without test**; 24 requirements evaluated (OK 17, PARTIAL 4, NO TEST 3); 9/13 risks with all control requirements fully verified.

| Status | Requirements | What R4 must still do |
| --- | --- | --- |
| OK | REQ-001, 002, 003, 005, 006, 007, 008, 009, 010, 011, 012, 013, 015, 016, 020, 024, 025 | REQ-020: full p95 benchmark; REQ-024: TC-024 8 h soak and restart (current tests are partial plus the restart test); REQ-007/025: confirm in the usability walkthrough |
| PARTIAL | REQ-004 (Must), REQ-014, REQ-022, REQ-023 | REQ-004: TC-004 latency measurement (≥ 99 % within 3 s at 20 × 1 Hz); REQ-014 and REQ-023: chart test on a standard laptop; REQ-022: walkthrough with a timed form |
| NO TEST | REQ-019 (Must), REQ-018, REQ-017 (deferred, D-04) | REQ-019: TC-019 fault injection (10 % malformed input, 1 h); REQ-018: TC-018 load test |

## 3. Open problems carried to R4

| Problem | Owner | Source |
| --- | --- | --- |
| `test_background_ticker_runs_and_survives_a_failing_tick` fails on Windows (timing race), green on Linux CI | Ege | Notes: Bahadır 17, Barış 4 |
| Two Vitest tests fail on a slower Windows laptop (`findBy…` timeout with the lazy route) | Mert | Notes: Barış 5 |
| WebSocket token in the URL: masked in the logs since PR #26; one-time WebSocket tickets proposed | Bahadır | Notes: Bahadır 14, Mert 3 |
| Audit volume of the 5-s ward refresh (≈ 720 entries/hour per dashboard); readings not audited one by one (ADR-002) | Team decision | Notes: Mert 4, Bahadır 10 |
| Simulator artefact jump (+45 bpm) below the RCM-002b limit; false HIGH alarms from artefacts above 150 bpm | Ege, Bahadır | Notes: Ege 8, 9 |
| RISK-005 and RISK-013 residuals not lowered until the dashboard re-alert/reconnect controls are reviewed in the register | Ege | Notes: Ege 11, Mert open point |
| Make the `compliance` job a required check in `protect-main` | Barış | Notes: Barış open point |
| Pin Docker image digests; anchor the newest audit `entry_hash` outside the database | Bahadır | Notes: Bahadır open points |

## 4. Release criteria for `v1.0` (13.12.2026)

1. Every **Must** requirement OK in the CI-generated matrix (no PARTIAL, no NO TEST).
2. No open defect with high impact; all Windows-only test failures explained or fixed.
3. Residual risk evaluation of RISK-001 … RISK-013: each acceptable, or ALARP with a written justification (ISO 14971 §7.4, §8).
4. SOUP list complete and pinned (including Docker image digests).
5. Compliance report PDF with the IEC 62304 summary generated in CI (REQ-016 full scope).
6. Tag `v1.0` on a `main` commit whose CI (`tests`, `backend-postgres`, `frontend`, `compliance`) is green.
