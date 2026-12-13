# MediTrace — Traceability matrix

> **Generated file — do not edit by hand.** Produced by the Compliance Reporter v1 (ARC-009, REQ-016) with `python -m tools.trace.trace`. Sources: `docs/SRS.md`, `# Implements REQ-xxx` tags, `TC-xxx / REQ-xxx` test tags, the pytest and Vitest JUnit results, the system/manual test records and the risk register.

- Generated: 2026-12-13 11:15:58 UTC
- Source commit: `d1ba942`
- pytest results: `report.xml`
- Vitest results: `frontend/vitest-report.xml`
- Test records: `docs/test/results`

## Summary

- 18/18 Must requirements fully verified, 0 partially
- 24 requirements evaluated (OK: 21, PARTIAL: 1, FAILING: 1, NO TEST: 1)
- 13/14 risks have all their control requirements fully verified
- pytest results from report.xml: 449 passed, 0 failed, 0 skipped
- Vitest results from frontend/vitest-report.xml: 55 passed, 0 failed, 0 skipped
- System/manual test records in docs/test/results: 8 (7 PASS, 1 FAIL)

## Matrix

| REQ | Priority | Risks | Implemented in | Tests | Status |
| --- | --- | --- | --- | --- | --- |
| REQ-001 | Must | – | `backend/app/ingestion/router.py`<br>`simulator/simulator.py` | TC-001 ×17 (17 passed) | OK |
| REQ-002 | Must | RISK-002 | `backend/app/alarm/engine.py`<br>`backend/app/alarm/service.py`<br>`backend/app/ingestion/router.py`<br>`backend/app/ingestion/validation.py` | TC-002 ×13, TC-015 ×2 (15 passed) | OK |
| REQ-003 | Must | RISK-001 | `backend/app/alarm/engine.py`<br>`backend/app/alarm/lifecycle.py`<br>`backend/app/alarm/service.py` | TC-003 ×16, TC-015 ×1 (17 passed) | OK |
| REQ-004 | Must | RISK-003, RISK-013 | `backend/app/alarm/router.py`<br>`frontend/src/api/ws.ts`<br>`frontend/src/components/ConnectionBanner.tsx`<br>`frontend/src/state/DashboardProvider.tsx` | TC-004 ×5 (5 passed, 4 partial, 1 frontend, 2 system records) | OK |
| REQ-005 | Must | RISK-003 | `backend/app/alarm/engine.py`<br>`backend/app/alarm/lifecycle.py`<br>`backend/app/alarm/router.py`<br>`backend/app/alarm/service.py`<br>`frontend/src/components/HighAlarmBanner.tsx`<br>`frontend/src/lib/alarms.ts` | TC-005 ×8 (8 passed, 4 partial, 4 frontend) | OK |
| REQ-006 | Must | RISK-004 | `backend/app/alarm/router.py`<br>`frontend/src/components/ThresholdsPanel.tsx` | TC-006 ×7 (7 passed, 2 partial, 2 frontend) | OK |
| REQ-007 | Must | RISK-005, RISK-013 | `backend/app/alarm/lifecycle.py`<br>`backend/app/alarm/router.py`<br>`backend/app/alarm/service.py`<br>`backend/app/storage/alarm_store.py`<br>`frontend/src/components/AckControl.tsx`<br>`frontend/src/lib/alarms.ts`<br>`frontend/src/state/DashboardProvider.tsx` | TC-003 ×1, TC-007 ×21 (22 passed, 6 partial, 6 frontend) | OK |
| REQ-008 | Must | RISK-006, RISK-012 | `backend/app/auth/passwords.py`<br>`backend/app/auth/router.py`<br>`backend/app/auth/service.py`<br>`backend/app/auth/tokens.py`<br>`backend/app/config.py`<br>`backend/app/storage/repository.py` | TC-008 ×19 (19 passed, 1 partial, 1 frontend) | OK |
| REQ-009 | Must | RISK-006, RISK-014 | `backend/app/auth/deps.py`<br>`backend/app/auth/tokens.py`<br>`backend/app/ingestion/router.py`<br>`frontend/src/state/DashboardProvider.tsx` | TC-001 ×1, TC-009 ×21 (22 passed) | OK |
| REQ-010 | Must | RISK-007 | `backend/app/ingestion/router.py`<br>`backend/app/storage/alarm_store.py`<br>`backend/app/storage/crypto.py`<br>`backend/app/storage/repository.py` | TC-010 ×18 (18 passed, 1 partial) | OK |
| REQ-011 | Must | RISK-007, RISK-014 | `backend/app/audit/log.py`<br>`backend/app/audit/router.py`<br>`backend/app/audit/verify.py`<br>`backend/app/ingestion/router.py`<br>`backend/app/storage/repository.py` | TC-011 ×21, TC-012 ×1 (22 passed) | OK |
| REQ-012 | Must | RISK-001, RISK-002, RISK-003, RISK-004, RISK-005, RISK-006, RISK-007, RISK-008, RISK-009, RISK-010 | `backend/app/alarm/service.py`<br>`backend/app/auth/router.py`<br>`backend/app/hazard/log.py`<br>`backend/app/hazard/router.py` | TC-012 ×7 (7 passed) | OK |
| REQ-013 | Must | RISK-008 | `backend/app/ingestion/router.py`<br>`backend/app/ingestion/validation.py`<br>`backend/app/storage/repository.py` | TC-001 ×1, TC-009 ×2, TC-013 ×7 (10 passed) | OK |
| REQ-014 | Should | – | `backend/app/ingestion/router.py`<br>`frontend/src/components/VitalChart.tsx`<br>`frontend/src/lib/chart.ts` | TC-014 ×4 (4 passed, 3 partial, 3 frontend, 1 system record) | OK |
| REQ-015 | Must | RISK-005, RISK-009 | `backend/app/alarm/engine.py`<br>`backend/app/alarm/lifecycle.py`<br>`backend/app/alarm/service.py` | TC-006 ×1, TC-015 ×24 (25 passed) | OK |
| REQ-016 | Must | RISK-010 | `tools/trace/pdf.py`<br>`tools/trace/trace.py` | TC-016 ×30 (30 passed) | OK |
| REQ-017 | Optional | – | – | – | **NO TEST** |
| REQ-018 | Should | RISK-003 | `backend/app/ingestion/router.py` | TC-018 ×1 (1 passed, 1 system record) | OK |
| REQ-019 | Must | RISK-002 | `backend/app/ingestion/router.py` | TC-019 ×1 (1 passed, 1 system record) | OK |
| REQ-020 | Should | RISK-003 | `backend/app/storage/crypto.py` | TC-020 ×2 (2 passed, 1 system record) | OK |
| REQ-022 | Should | RISK-005 | `frontend/src/components/AckControl.tsx`<br>`frontend/src/components/HighAlarmBanner.tsx`<br>`frontend/src/state/DashboardProvider.tsx` | TC-022 ×3 (3 passed, 3 partial, 3 frontend) | **PARTIAL** |
| REQ-023 | Should | – | `frontend/src/lib/chart.ts`<br>`frontend/src/lib/downsample.ts` | TC-023 ×3 (2 passed, 1 failed, 2 partial, 2 frontend, 1 system record) | **FAILING** |
| REQ-024 | Must | RISK-001, RISK-005 | `backend/app/alarm/engine.py`<br>`backend/app/alarm/lifecycle.py`<br>`backend/app/alarm/service.py`<br>`backend/app/storage/alarm_store.py` | TC-003 ×1, TC-024 ×7 (8 passed, 6 partial, 1 system record) | OK |
| REQ-025 | Must | RISK-005, RISK-011, RISK-012 | `backend/app/alarm/lifecycle.py`<br>`backend/app/alarm/router.py`<br>`backend/app/alarm/service.py`<br>`frontend/src/components/EscalatedMark.tsx`<br>`frontend/src/components/HighAlarmBanner.tsx` | TC-007 ×1, TC-025 ×9 (10 passed, 1 partial, 1 frontend) | OK |

Reserved IDs (not evaluated): REQ-021.

## Risk control verification (RISK → REQ → status)

Shows for every risk whether the requirements that implement its control measures are verified by passing tests (ISO 14971 §7.2). A residual risk may only be lowered when its verdict is *verified*.

| Risk | Requirements (status) | Verdict |
| --- | --- | --- |
| RISK-001 | REQ-003 OK, REQ-012 OK, REQ-024 OK | verified |
| RISK-002 | REQ-002 OK, REQ-012 OK, REQ-019 OK | verified |
| RISK-003 | REQ-004 OK, REQ-005 OK, REQ-012 OK, REQ-018 OK, REQ-020 OK | verified |
| RISK-004 | REQ-006 OK, REQ-012 OK | verified |
| RISK-005 | REQ-007 OK, REQ-012 OK, REQ-015 OK, REQ-022 PARTIAL, REQ-024 OK, REQ-025 OK | **partially verified** |
| RISK-006 | REQ-008 OK, REQ-009 OK, REQ-012 OK | verified |
| RISK-007 | REQ-010 OK, REQ-011 OK, REQ-012 OK | verified |
| RISK-008 | REQ-012 OK, REQ-013 OK | verified |
| RISK-009 | REQ-012 OK, REQ-015 OK | verified |
| RISK-010 | REQ-012 OK, REQ-016 OK | verified |
| RISK-011 | REQ-025 OK | verified |
| RISK-012 | REQ-008 OK, REQ-025 OK | verified |
| RISK-013 | REQ-004 OK, REQ-007 OK | verified |
| RISK-014 | REQ-009 OK, REQ-011 OK | verified |

## Status legend

| Status | Meaning |
| --- | --- |
| OK | All tests passed and at least one of them is not partial |
| PARTIAL | Tests passed, but all of them are tagged `(partial)`: only part of the acceptance criteria is verified — not counted as verified |
| OK (frontend, not in JUnit) | No Vitest result file was given; only Vitest tests reference the requirement (local runs only) |
| FAILING | At least one test failed or errored |
| NO TEST | No test references the requirement |
| NOT IMPLEMENTED | Tests exist but no `Implements REQ-xxx` tag in the code |
| NO RESULT | Tests exist but no passing result is available (not run, skipped or missing from the JUnit file) — RCM-010 |

A system or manual test record (`docs/test/results/TC-*.md`) counts like one test: `result: PASS` like a passing non-partial test, `result: FAIL` like a failing test.

## System and manual test records

| Record | TC | Requirements | Level | Result | Date | Commit | Executed by |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `docs/test/results/TC-004-browser-alarm-latency.md` | TC-004 | REQ-004 | system | PASS | 2026-12-12 | `03893c2` | Mert Eser |
| `docs/test/results/TC-004-server-alarm-latency.md` | TC-004 | REQ-004 | system | PASS (partial) | 2026-12-12 | `03893c2` | Bahadır Duran |
| `docs/test/results/TC-014-chart-window.md` | TC-014 | REQ-014 | system | PASS | 2026-12-12 | `03893c2` | Mert Eser |
| `docs/test/results/TC-018-ingestion-latency.md` | TC-018 | REQ-018 | system | PASS | 2026-12-12 | `03893c2` | Bahadır Duran |
| `docs/test/results/TC-019-fault-injection.md` | TC-019 | REQ-019 | system | PASS | 2026-12-12 | `598e703` | Ege Arıcan |
| `docs/test/results/TC-020-encryption-benchmark.md` | TC-020 | REQ-020 | system | PASS | 2026-12-12 | `03893c2` | Bahadır Duran |
| `docs/test/results/TC-023-chart-laptop.md` | TC-023 | REQ-023 | system | **FAIL** | 2026-12-12 | `03893c2` | Mert Eser |
| `docs/test/results/TC-024-soak-restart.md` | TC-024 | REQ-024 | system | PASS | 2026-12-12 | `04ce937` | Ege Arıcan |

## Tagged tests

| Test | Tag | Result |
| --- | --- | --- |
| `frontend/src/lib/alarms.test.ts::alarms are sorted HIGH → MEDIUM → LOW, oldest first within a priority` | TC-005 / REQ-005 (partial) | passed |
| `frontend/src/lib/alarms.test.ts::only ACTIVE HIGH alarms trigger the banner/sound condition` | TC-005 / REQ-005 (partial) | passed |
| `frontend/src/lib/alarms.test.ts::acknowledging records the user and the UTC time and leaves the original alarm unchanged` | TC-007 / REQ-007 (partial) | passed |
| `frontend/src/lib/alarms.test.ts::an alarm that is not ACTIVE cannot be acknowledged again` | TC-007 / REQ-007 (partial) | passed |
| `frontend/src/lib/chart.test.ts::HR, systolic BP, diastolic BP and SpO₂ series are produced and no invalid value is plotted` | TC-014 / REQ-014 (partial) | passed |
| `frontend/src/lib/chart.test.ts::the mock history covers 24 h at 1 Hz and ends with the newest card reading` | TC-014 / REQ-014 (partial) | passed |
| `frontend/src/lib/chart.test.ts::with 30 h of readings, exactly the valid readings in [now − 24 h, now] are charted, in time order` | TC-014 / REQ-014 (partial) | passed |
| `frontend/src/lib/downsample.test.ts::86 400 points are reduced to ≤ 1 000 points that keep the min and max of every bucket` | TC-023 / REQ-023 (partial) | passed |
| `frontend/src/lib/downsample.test.ts::preparing one patient’s 24-h chart data (86 400 readings, 4 vitals) takes well under 2 s` | TC-023 / REQ-023 (partial) | passed |
| `frontend/src/live.test.tsx::an alarm event on the WebSocket appears in the banner and the alarm list without reload` | TC-004 / REQ-004 (partial) | passed |
| `frontend/src/live.test.tsx::a 422 from the server is shown; a successful save updates the shown thresholds` | TC-006 / REQ-006 (partial) | passed |
| `frontend/src/live.test.tsx::only a Doctor sees the threshold form; a 403 from the server is shown` | TC-006 / REQ-006 (partial) | passed |
| `frontend/src/live.test.tsx::409 (already acknowledged by a colleague) is shown as information, not as an error` | TC-007 / REQ-007 (partial) | passed |
| `frontend/src/live.test.tsx::acknowledge sends POST /alarms/{id}/ack and shows the user and time returned by the server` | TC-007 / REQ-007 (partial) | passed |
| `frontend/src/live.test.tsx::login stores the token and sends it on the next API call; the role comes from the server` | TC-008 / REQ-008 (partial) | passed |
| `frontend/src/live.test.tsx::on live data a HIGH alarm is still acknowledged with 2 clicks from the patient list` | TC-022 / REQ-022 (partial) | passed |
| `frontend/src/live.test.tsx::an escalated HIGH alarm shows the ESCALATED mark and the alert sound repeats faster until acknowledged` | TC-025 / REQ-025 (partial) | passed |
| `frontend/src/pages/AlarmsPage.test.tsx::active alarms are listed HIGH → MEDIUM → LOW and a HIGH alarm shows the red banner and plays the sound` | TC-005 / REQ-005 (partial) | passed |
| `frontend/src/pages/AlarmsPage.test.tsx::muting (demo toggle) stops the sound but keeps the visual banner` | TC-005 / REQ-005 (partial) | passed |
| `frontend/src/pages/AlarmsPage.test.tsx::a HIGH alarm stays active until acknowledged; acknowledging records user and time` | TC-007 / REQ-007 (partial) | passed |
| `frontend/src/pages/AlarmsPage.test.tsx::the banner and the sound stop only after every HIGH alarm is acknowledged` | TC-007 / REQ-007 (partial) | passed |
| `frontend/src/pages/AlarmsPage.test.tsx::on the alarm screen any active alarm is acknowledged with 2 clicks` | TC-022 / REQ-022 (partial) | passed |
| `frontend/src/pages/AlarmsPage.test.tsx::starting from the patient list, a HIGH alarm is acknowledged with at most 2 clicks` | TC-022 / REQ-022 (partial) | passed |
| `tests/test_alarm_api.py::test_acknowledge_active_alarm` | TC-007 / REQ-007 | passed |
| `tests/test_alarm_api.py::test_acknowledge_rejections` | TC-007 / REQ-007 | passed |
| `tests/test_alarm_api.py::test_alarm_list_order_and_filters` | TC-005 / REQ-005 | passed |
| `tests/test_alarm_api.py::test_escalation_is_visible_in_the_api` | TC-025 / REQ-025 | passed |
| `tests/test_alarm_api.py::test_get_thresholds_returns_defaults` | TC-006 / REQ-006 | passed |
| `tests/test_alarm_api.py::test_high_alarm_latches_until_acknowledged` | TC-007 / REQ-007 | passed |
| `tests/test_alarm_api.py::test_invalid_thresholds_are_rejected` | TC-006 / REQ-006 | passed |
| `tests/test_alarm_api.py::test_medium_alarm_resolves_without_acknowledgement` | TC-007 / REQ-007 | passed |
| `tests/test_alarm_api.py::test_only_doctor_changes_thresholds_and_change_is_audited` | TC-006 / REQ-006 | passed |
| `tests/test_alarm_api.py::test_threshold_change_changes_the_alarm_outcome` | TC-006 / REQ-006, REQ-015 | passed |
| `tests/test_alarm_api.py::test_thresholds_of_unknown_patient_cannot_be_changed` | TC-006 / REQ-006 | passed |
| `tests/test_alarm_api.py::test_websocket_rejects_missing_token_and_wrong_role` | TC-009 / REQ-009 | passed |
| `tests/test_alarm_api.py::test_websocket_snapshot_then_live_events` | TC-004 / REQ-004 (partial) | passed |
| `tests/test_alarm_engine.py::test_acknowledge_records_user_and_time_then_resolves_when_condition_cleared` | TC-007 / REQ-007 | passed |
| `tests/test_alarm_engine.py::test_acknowledged_alarm_is_not_escalated` | TC-025 / REQ-025 | passed |
| `tests/test_alarm_engine.py::test_acknowledged_medium_alarm_resolves_when_condition_clears` | TC-007 / REQ-007 | passed |
| `tests/test_alarm_engine.py::test_acknowledgement_never_silences_a_new_episode` | TC-007 / REQ-007 | passed |
| `tests/test_alarm_engine.py::test_acknowledging_a_non_active_alarm_is_rejected` | TC-007 / REQ-007 | passed |
| `tests/test_alarm_engine.py::test_acknowledging_an_already_cleared_high_alarm_resolves_it` | TC-007 / REQ-007 | passed |
| `tests/test_alarm_engine.py::test_alarm_can_be_raised_again_after_values_return_to_normal` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_engine.py::test_alarm_record_serialises_to_the_contract` | TC-007 / REQ-007, REQ-025 | passed |
| `tests/test_alarm_engine.py::test_alarms_are_sorted_high_medium_low_newest_first` | TC-005 / REQ-005 | passed |
| `tests/test_alarm_engine.py::test_artefact_does_not_reset_a_running_confirmation` | TC-002 / REQ-002 | passed |
| `tests/test_alarm_engine.py::test_artefact_low_alarm_is_deduplicated_and_resolves_on_next_plausible_reading` | TC-002 / REQ-002 | passed |
| `tests/test_alarm_engine.py::test_artefact_never_masks_a_critical_value` | TC-015 / REQ-015, REQ-002 | passed |
| `tests/test_alarm_engine.py::test_blood_pressure_has_no_critical_bypass_in_v1` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_engine.py::test_change_equal_to_the_limit_is_not_an_artefact` | TC-002 / REQ-002 | passed |
| `tests/test_alarm_engine.py::test_confirmation_count_is_configurable` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_engine.py::test_critical_boundaries` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_engine.py::test_critical_value_gives_immediate_high` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_engine.py::test_custom_artefact_limits` | TC-002 / REQ-002 | passed |
| `tests/test_alarm_engine.py::test_custom_default_thresholds` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_engine.py::test_data_loss_alarm_at_10_s_not_at_9_s_and_not_duplicated` | TC-003 / REQ-003 | passed |
| `tests/test_alarm_engine.py::test_data_loss_alarm_latches_until_acknowledged` | TC-003 / REQ-003, REQ-007 | passed |
| `tests/test_alarm_engine.py::test_data_loss_check_rejects_naive_time` | TC-003 / REQ-003 | passed |
| `tests/test_alarm_engine.py::test_data_loss_is_raised_again_after_data_returned` | TC-003 / REQ-003 | passed |
| `tests/test_alarm_engine.py::test_data_loss_is_tracked_per_patient` | TC-003 / REQ-003 | passed |
| `tests/test_alarm_engine.py::test_data_loss_timeout_is_configurable` | TC-003 / REQ-003 | passed |
| `tests/test_alarm_engine.py::test_data_loss_uses_server_arrival_time` | TC-003 / REQ-003 | passed |
| `tests/test_alarm_engine.py::test_duplicate_alarm_id_never_overwrites_an_open_alarm` | TC-024 / REQ-024 (partial) | passed |
| `tests/test_alarm_engine.py::test_engine_rejects_invalid_parameters` | TC-015 / REQ-015, REQ-003 | passed |
| `tests/test_alarm_engine.py::test_escalation_at_60_s_not_at_59_s_and_only_once` | TC-025 / REQ-025 | passed |
| `tests/test_alarm_engine.py::test_escalation_is_measured_from_server_time_of_raising` | TC-025 / REQ-025 | passed |
| `tests/test_alarm_engine.py::test_events_serialize_with_contract_field_names` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_engine.py::test_first_reading_after_registration_has_no_artefact_reference` | TC-002 / REQ-002 | passed |
| `tests/test_alarm_engine.py::test_four_violations_no_alarm_fifth_gives_one_medium` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_engine.py::test_high_alarm_stays_active_after_value_normalises` | TC-007 / REQ-007 | passed |
| `tests/test_alarm_engine.py::test_high_supersedes_medium_of_the_same_vital` | TC-007 / REQ-007 | passed |
| `tests/test_alarm_engine.py::test_inconsistent_thresholds_are_rejected` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_engine.py::test_invalid_escalation_delay_is_rejected` | TC-025 / REQ-025 | passed |
| `tests/test_alarm_engine.py::test_isolated_spike_raises_only_low_events` | TC-002 / REQ-002 | passed |
| `tests/test_alarm_engine.py::test_latched_high_alarm_is_escalated_even_after_value_normalised` | TC-025 / REQ-025 | passed |
| `tests/test_alarm_engine.py::test_medium_alarm_is_raised_once_per_episode` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_engine.py::test_medium_alarm_resolves_by_itself` | TC-007 / REQ-007 | passed |
| `tests/test_alarm_engine.py::test_medium_escalates_to_high_and_high_is_kept_until_normal` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_engine.py::test_no_data_loss_without_known_patients` | TC-003 / REQ-003 | passed |
| `tests/test_alarm_engine.py::test_non_critical_boundaries` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_engine.py::test_normal_reading_resets_the_counter` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_engine.py::test_only_high_alarms_are_escalated` | TC-025 / REQ-025 | passed |
| `tests/test_alarm_engine.py::test_per_patient_override_changes_the_outcome` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_engine.py::test_priorities_of_all_alarm_kinds` | TC-005 / REQ-005 | passed |
| `tests/test_alarm_engine.py::test_process_rejects_naive_now` | TC-007 / REQ-007 | passed |
| `tests/test_alarm_engine.py::test_rate_check_needs_a_recent_previous_reading` | TC-002 / REQ-002 | passed |
| `tests/test_alarm_engine.py::test_reading_rejects_naive_timestamp` | TC-003 / REQ-003 | passed |
| `tests/test_alarm_engine.py::test_register_and_received_at_reject_naive_time` | TC-003 / REQ-003 | passed |
| `tests/test_alarm_engine.py::test_registered_patient_gets_data_loss_without_any_reading` | TC-003 / REQ-003 | passed |
| `tests/test_alarm_engine.py::test_registering_a_known_patient_keeps_the_running_silence` | TC-003 / REQ-003 | passed |
| `tests/test_alarm_engine.py::test_restore_skips_closed_alarms_and_registers_latched_and_artefact_patients` | TC-024 / REQ-024 (partial) | passed |
| `tests/test_alarm_engine.py::test_restored_alarm_clears_and_escalates_normally` | TC-024 / REQ-024 (partial) | passed |
| `tests/test_alarm_engine.py::test_restored_alarms_are_not_raised_twice` | TC-024 / REQ-024 (partial) | passed |
| `tests/test_alarm_engine.py::test_spo2_drop_is_flagged_but_rise_is_not` | TC-002 / REQ-002 | passed |
| `tests/test_alarm_engine.py::test_sudden_hr_jump_is_flagged_and_not_counted` | TC-002 / REQ-002 | passed |
| `tests/test_alarm_engine.py::test_threshold_change_keeps_running_confirmation` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_engine.py::test_thresholds_json_round_trip_and_missing_vital_keeps_default` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_engine.py::test_unknown_patient_has_no_active_alarm` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_engine.py::test_vitals_are_confirmed_independently` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_service.py::test_acknowledge_through_the_service` | TC-007 / REQ-007 | passed |
| `tests/test_alarm_service.py::test_alarm_value_and_thresholds_are_encrypted_in_the_raw_table` | TC-010 / REQ-010 (partial) | passed |
| `tests/test_alarm_service.py::test_artefact_gives_low_alarm_and_hazard_event` | TC-012 / REQ-012 | passed |
| `tests/test_alarm_service.py::test_background_ticker_runs_and_survives_a_failing_tick` | TC-003 / REQ-003, REQ-024 | passed |
| `tests/test_alarm_service.py::test_broadcaster_delivers_to_websocket_queues` | TC-004 / REQ-004 (partial) | passed |
| `tests/test_alarm_service.py::test_critical_reading_creates_stored_and_broadcast_high_alarm` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_service.py::test_custom_alarm_sink_is_kept` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_service.py::test_data_loss_after_10_s_not_9_s_with_hazard_event` | TC-003 / REQ-003 | passed |
| `tests/test_alarm_service.py::test_escalation_is_stored_and_broadcast` | TC-025 / REQ-025 | passed |
| `tests/test_alarm_service.py::test_five_violating_readings_through_the_api_give_one_medium` | TC-015 / REQ-015 | passed |
| `tests/test_alarm_service.py::test_hazard_details_never_contain_vital_values` | TC-012 / REQ-012 | passed |
| `tests/test_alarm_service.py::test_invalid_reading_never_reaches_the_engine` | TC-015 / REQ-015, REQ-002 | passed |
| `tests/test_alarm_service.py::test_list_alarms_filters_and_limits` | TC-005 / REQ-005 | passed |
| `tests/test_alarm_service.py::test_open_alarms_survive_a_restart` | TC-024 / REQ-024 (partial) | passed |
| `tests/test_alarm_service.py::test_paired_patient_without_readings_gets_data_loss` | TC-003 / REQ-003 | passed |
| `tests/test_alarm_service.py::test_patients_paired_before_start_up_are_monitored` | TC-003 / REQ-003 | passed |
| `tests/test_alarm_service.py::test_threshold_override_survives_a_restart` | TC-024 / REQ-024 (partial) | passed |
| `tests/test_audit.py::test_audit_details_never_contain_vitals_or_names` | TC-011 / REQ-011 | passed |
| `tests/test_audit.py::test_concurrent_writers_keep_one_unbroken_chain` | TC-011 / REQ-011 | passed |
| `tests/test_audit.py::test_decryption_failure_is_audited_as_failed` | TC-011 / REQ-011 | passed |
| `tests/test_audit.py::test_denied_calls_are_audited` | TC-011 / REQ-011 | passed |
| `tests/test_audit.py::test_every_login_is_audited` | TC-011 / REQ-011 | passed |
| `tests/test_audit.py::test_get_audit_is_newest_first_with_filters` | TC-011 / REQ-011 | passed |
| `tests/test_audit.py::test_get_audit_rejects_invalid_queries` | TC-011 / REQ-011 | passed |
| `tests/test_audit.py::test_hash_chain_is_valid_and_links_every_entry` | TC-011 / REQ-011 | passed |
| `tests/test_audit.py::test_only_the_auditor_reads_the_audit_log` | TC-011 / REQ-011 | passed |
| `tests/test_audit.py::test_pairing_is_audited_including_conflicts` | TC-011 / REQ-011 | passed |
| `tests/test_audit.py::test_patient_list_and_unknown_patient_are_audited` | TC-011 / REQ-011 | passed |
| `tests/test_audit.py::test_read_of_patient_data_is_audited_with_user_role_and_utc_time` | TC-011 / REQ-011 | passed |
| `tests/test_audit.py::test_unknown_outcome_is_refused` | TC-011 / REQ-011 | passed |
| `tests/test_audit.py::test_update_and_delete_on_audit_log_are_rejected_by_the_database` | TC-011 / REQ-011 | passed |
| `tests/test_audit.py::test_verify_chain_finds_a_deleted_entry` | TC-011 / REQ-011 | passed |
| `tests/test_audit.py::test_verify_chain_finds_an_entry_edited_with_triggers_dropped` | TC-011 / REQ-011 | passed |
| `tests/test_audit.py::test_verify_cli_detects_a_rewritten_chain_with_the_anchor` | TC-011 / REQ-011 | passed |
| `tests/test_audit.py::test_verify_cli_prints_the_chain_head_as_anchor` | TC-011 / REQ-011 | passed |
| `tests/test_audit.py::test_verify_cli_reports_an_unknown_anchor_and_a_missing_table` | TC-011 / REQ-011 | passed |
| `tests/test_audit.py::test_verify_cli_reports_usage_and_configuration_errors` | TC-011 / REQ-011 | passed |
| `tests/test_audit.py::test_verify_cli_text_output_for_an_empty_log_and_a_broken_chain` | TC-011 / REQ-011 | passed |
| `tests/test_auth.py::test_account_unlocks_after_15_minutes` | TC-008 / REQ-008 | passed |
| `tests/test_auth.py::test_after_the_lock_the_counter_starts_again` | TC-008 / REQ-008 | passed |
| `tests/test_auth.py::test_attempts_while_locked_do_not_extend_the_lock` | TC-008 / REQ-008 | passed |
| `tests/test_auth.py::test_auth_service_clock_and_demo_users` | TC-008 / REQ-008 | passed |
| `tests/test_auth.py::test_demo_users_need_a_password` | TC-008 / REQ-008 | passed |
| `tests/test_auth.py::test_expired_token_gives_401` | TC-009 / REQ-009 | passed |
| `tests/test_auth.py::test_fifth_failure_locks_and_right_password_is_refused_while_locked` | TC-008 / REQ-008 | passed |
| `tests/test_auth.py::test_forged_tokens_are_rejected` | TC-009 / REQ-009 | passed |
| `tests/test_auth.py::test_hash_with_old_parameters_is_upgraded_at_login` | TC-008 / REQ-008 | passed |
| `tests/test_auth.py::test_jwt_secret_is_required_for_a_persistent_database` | TC-008 / REQ-008 | passed |
| `tests/test_auth.py::test_lockout_is_per_account` | TC-008 / REQ-008 | passed |
| `tests/test_auth.py::test_login_returns_bearer_token_for_one_shift` | TC-008 / REQ-008 | passed |
| `tests/test_auth.py::test_malformed_login_body_is_rejected` | TC-008 / REQ-008 | passed |
| `tests/test_auth.py::test_missing_jwt_secret_in_memory_gives_random_secret_with_warning` | TC-008 / REQ-008 | passed |
| `tests/test_auth.py::test_missing_or_malformed_authorization_gives_401` | TC-009 / REQ-009 | passed |
| `tests/test_auth.py::test_passwords_are_stored_only_as_argon2id_hashes` | TC-008 / REQ-008 | passed |
| `tests/test_auth.py::test_production_hasher_is_argon2id_with_library_defaults` | TC-008 / REQ-008 | passed |
| `tests/test_auth.py::test_require_roles_rejects_unknown_role_names` | TC-009 / REQ-009 | passed |
| `tests/test_auth.py::test_settings_reject_unsafe_auth_values` | TC-008 / REQ-008 | passed |
| `tests/test_auth.py::test_success_before_the_fifth_failure_resets_the_counter` | TC-008 / REQ-008 | passed |
| `tests/test_auth.py::test_tampered_token_gives_401` | TC-009 / REQ-009 | passed |
| `tests/test_auth.py::test_token_from_another_deployment_is_rejected` | TC-009 / REQ-009 | passed |
| `tests/test_auth.py::test_unknown_user_failures_are_hazard_events_without_lock` | TC-008 / REQ-008 | passed |
| `tests/test_auth.py::test_wrong_password_and_unknown_user_get_the_same_answer` | TC-008 / REQ-008 | passed |
| `tests/test_hazard_api.py::test_hazard_log_limit_and_roles` | TC-012 / REQ-012 | passed |
| `tests/test_hazard_api.py::test_hazard_log_lists_events_with_risk_ids_newest_first` | TC-012 / REQ-012 | passed |
| `tests/test_hazard_api.py::test_hazard_log_read_is_audited` | TC-012 / REQ-012, REQ-011 | passed |
| `tests/test_ingestion.py::test_admin_and_auditor_cannot_read_patient_data` | TC-009 / REQ-009 | passed |
| `tests/test_ingestion.py::test_boundary_hr_20_and_300_are_accepted` | TC-002 / REQ-002 | passed |
| `tests/test_ingestion.py::test_device_endpoint_needs_no_user_token` | TC-009 / REQ-009, REQ-013 | passed |
| `tests/test_ingestion.py::test_every_hazard_event_has_required_fields` | TC-012 / REQ-012 | passed |
| `tests/test_ingestion.py::test_hazard_log_maps_every_event_type_to_its_risk` | TC-012 / REQ-012 | passed |
| `tests/test_ingestion.py::test_hr_350_is_invalid_with_hazard_event` | TC-002 / REQ-002 | passed |
| `tests/test_ingestion.py::test_only_admin_can_pair_devices` | TC-009 / REQ-009, REQ-013 | passed |
| `tests/test_ingestion.py::test_pair_then_post_is_accepted` | TC-013 / REQ-013 | passed |
| `tests/test_ingestion.py::test_pairing_tells_the_alarm_engine_about_the_patient` | TC-013 / REQ-013 | passed |
| `tests/test_ingestion.py::test_patient_id_with_different_name_conflicts` | TC-013 / REQ-013 | passed |
| `tests/test_ingestion.py::test_patient_list_has_decrypted_names_devices_and_latest_reading` | TC-010 / REQ-010 | passed |
| `tests/test_ingestion.py::test_patient_list_is_empty_without_patients` | TC-010 / REQ-010 | passed |
| `tests/test_ingestion.py::test_plausibility_limits_are_inclusive` | TC-002 / REQ-002 | passed |
| `tests/test_ingestion.py::test_readings_query_validation` | TC-001 / REQ-001 | passed |
| `tests/test_ingestion.py::test_repairing_device_to_other_patient_conflicts` | TC-013 / REQ-013 | passed |
| `tests/test_ingestion.py::test_same_pairing_again_is_idempotent` | TC-013 / REQ-013 | passed |
| `tests/test_ingestion.py::test_second_device_for_same_patient_conflicts` | TC-013 / REQ-013 | passed |
| `tests/test_ingestion.py::test_several_violations_give_one_hazard_event` | TC-002 / REQ-002 | passed |
| `tests/test_ingestion.py::test_tampered_reading_gives_clear_error_not_wrong_data` | TC-010 / REQ-010 | passed |
| `tests/test_ingestion.py::test_timestamps_are_stored_in_utc` | TC-001 / REQ-001 | passed |
| `tests/test_ingestion.py::test_unknown_device_is_rejected_with_hazard_event` | TC-013 / REQ-013 | passed |
| `tests/test_ingestion.py::test_valid_reading_stored_and_returned_newest_first` | TC-001 / REQ-001 | passed |
| `tests/test_log_redaction.py::test_broken_record_is_passed_through` | TC-009 / REQ-009 | passed |
| `tests/test_log_redaction.py::test_create_app_installs_the_filter_on_both_uvicorn_loggers_once` | TC-009 / REQ-009 | passed |
| `tests/test_log_redaction.py::test_filter_masks_records_logged_through_the_uvicorn_logger` | TC-009 / REQ-009 | passed |
| `tests/test_log_redaction.py::test_mapping_arguments_and_non_string_messages_are_handled` | TC-009 / REQ-009 | passed |
| `tests/test_log_redaction.py::test_masked_lines_still_work_with_uvicorn_formatters` | TC-009 / REQ-009 | passed |
| `tests/test_log_redaction.py::test_other_query_parameters_are_kept` | TC-009 / REQ-009 | passed |
| `tests/test_log_redaction.py::test_token_hidden_in_a_non_string_argument_is_still_masked` | TC-009 / REQ-009 | passed |
| `tests/test_log_redaction.py::test_token_in_uvicorn_log_lines_is_masked` | TC-009 / REQ-009 | passed |
| `tests/test_rbac.py::test_every_registered_route_is_in_the_role_matrix` | TC-009 / REQ-009 | passed |
| `tests/test_rbac.py::test_route_discovery_sees_every_documented_endpoint` | TC-009 / REQ-009 | passed |
| `tests/test_rbac.py::test_route_follows_the_role_matrix` | TC-009 / REQ-009 | passed |
| `tests/test_simulator.py::test_artefact_scenario_produces_out_of_range_spikes` | TC-001 / REQ-001 | passed |
| `tests/test_simulator.py::test_boundary_scenario_covers_limits` | TC-001 / REQ-001 | passed |
| `tests/test_simulator.py::test_credentials_come_from_arguments_then_environment` | TC-001 / REQ-001 | passed |
| `tests/test_simulator.py::test_deterioration_scenario_trends_down` | TC-001 / REQ-001 | passed |
| `tests/test_simulator.py::test_disconnect_scenario_stops_one_device` | TC-001 / REQ-001 | passed |
| `tests/test_simulator.py::test_generate_reading_is_deterministic_and_checks_input` | TC-001 / REQ-001 | passed |
| `tests/test_simulator.py::test_main_without_password_exits_with_error` | TC-001 / REQ-001 | passed |
| `tests/test_simulator.py::test_normal_scenario_stays_inside_non_critical_limits` | TC-001 / REQ-001 | passed |
| `tests/test_simulator.py::test_readings_follow_the_data_contract` | TC-001 / REQ-001 | passed |
| `tests/test_simulator.py::test_run_against_real_api` | TC-001 / REQ-001, REQ-013 | passed |
| `tests/test_simulator.py::test_run_sends_one_reading_per_patient_per_second` | TC-001 / REQ-001 | passed |
| `tests/test_simulator.py::test_unpaired_scenario_adds_unknown_device` | TC-001 / REQ-001 | passed |
| `tests/test_simulator.py::test_wrong_credentials_stop_the_run_before_pairing` | TC-001 / REQ-001, REQ-009 | passed |
| `tests/test_storage.py::test_blind_index_depends_on_separate_key` | TC-010 / REQ-010 | passed |
| `tests/test_storage.py::test_blind_index_finds_exact_name_not_partial` | TC-010 / REQ-010 | passed |
| `tests/test_storage.py::test_blind_index_handles_turkish_dotted_and_dotless_i` | TC-010 / REQ-010 | passed |
| `tests/test_storage.py::test_blind_index_search_does_not_decrypt_all_rows` | TC-010 / REQ-010 | passed |
| `tests/test_storage.py::test_cipher_uses_fresh_nonce_and_checks_input` | TC-010 / REQ-010 | passed |
| `tests/test_storage.py::test_ciphertext_moved_to_other_patient_raises` | TC-010 / REQ-010 | passed |
| `tests/test_storage.py::test_decrypt_round_trip` | TC-010 / REQ-010 | passed |
| `tests/test_storage.py::test_development_mode_api_works_without_keys` | TC-010 / REQ-010 | passed |
| `tests/test_storage.py::test_encryption_overhead_p95` | TC-020 / REQ-020 | passed |
| `tests/test_storage.py::test_persistent_database_requires_keys` | TC-010 / REQ-010 | passed |
| `tests/test_storage.py::test_raw_database_contains_no_plaintext` | TC-010 / REQ-010 | passed |
| `tests/test_storage.py::test_settings_validate_keys` | TC-010 / REQ-010 | passed |
| `tests/test_storage.py::test_settings_without_keys_use_ephemeral_keys` | TC-010 / REQ-010 | passed |
| `tests/test_storage.py::test_tampered_ciphertext_raises` | TC-010 / REQ-010 | passed |
| `tests/test_storage.py::test_utc_timestamps_survive_storage` | TC-001 / REQ-001 | passed |
| `tests/test_storage.py::test_wrong_key_cannot_decrypt` | TC-010 / REQ-010 | passed |
| `tests/test_trace.py::test_activity_summary_checks_that_evidence_exists` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_cli_exits_zero_even_when_srs_is_missing` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_cli_writes_compliance_pdf` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_fail_on_failing_exit_codes` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_fail_on_failing_rejects_missing_inputs` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_fail_record_makes_requirement_failing` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_failing_partial_test_makes_requirement_failing` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_failing_test_in_junit_makes_requirement_failing` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_frontend_vitest_names_count_as_tests` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_generation_time_is_utc` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_implements_tags_are_collected_per_requirement` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_malformed_record_exits_2_in_strict_mode_with_file_name` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_malformed_record_is_rejected_with_reason` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_markdown_output_and_cli_exit_code` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_must_requirement_without_test_is_no_test` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_no_junit_or_skipped_test_is_never_reported_ok` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_open_items_list_every_requirement_that_is_not_ok` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_parametrized_cases_are_merged_and_any_failure_wins` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_partial_only_requirement_is_partial_never_ok` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_partial_plus_full_passing_test_is_ok` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_partial_tag_is_parsed_from_docstring` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_pass_record_turns_partial_into_ok` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_pdf_without_reportlab_fails_only_in_strict_mode` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_record_for_unknown_requirement_is_reported` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_record_front_matter_variants_are_accepted` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_risk_chain_shows_verification_per_risk` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_srs_ids_priorities_and_risks_are_parsed` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_tags_are_read_from_test_docstrings_untagged_ignored` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_vitest_junit_results_are_matched_by_file_and_title` | TC-016 / REQ-016 | passed |
| `tests/test_trace.py::test_vitest_test_missing_from_junit_is_no_result` | TC-016 / REQ-016 | passed |
