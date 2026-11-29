/**
 * Shared data contract (Part A6 of the sprint brief, IEEE 1016 Information viewpoint).
 *
 * Field names are identical to the backend (ARC-002 Ingestion, ARC-003 Alarm Engine,
 * ARC-004 Hazard Log) so that the Sprint 3 REST/WebSocket payloads can be used without
 * mapping. All timestamps are ISO 8601 strings in UTC (e.g. "2026-11-14T09:30:00.000Z").
 */

export type Vital = 'hr' | 'sys_bp' | 'dia_bp' | 'spo2'

export const VITALS: readonly Vital[] = ['hr', 'sys_bp', 'dia_bp', 'spo2']

/** Reading (out) — GET /patients/{id}/readings. Invalid readings are kept but never alarm. */
export interface Reading {
  patient_id: string
  device_id: string
  timestamp: string
  hr: number
  sys_bp: number
  dia_bp: number
  spo2: number
  valid: boolean
}

export type AlarmKind = 'THRESHOLD' | 'DATA_LOSS' | 'ARTEFACT_SUSPECTED'
export type AlarmPriority = 'HIGH' | 'MEDIUM' | 'LOW'
export type AlarmState = 'ACTIVE' | 'ACKNOWLEDGED' | 'RESOLVED'

export interface Alarm {
  /** UUID string (Sprint 3 API). */
  id: string
  patient_id: string
  kind: AlarmKind
  priority: AlarmPriority
  /** null for technical alarms (DATA_LOSS). */
  vital: Vital | null
  value: number | null
  timestamp: string
  state: AlarmState
  acknowledged_by?: string | null
  acknowledged_at?: string | null
  /** RISK-001 data loss · RISK-002 artefact · RISK-005 smart validation · RISK-009 critical bypass */
  risk_id: string
  /** REQ-025 / RCM-005b: a HIGH alarm still ACTIVE 60 s after it was raised (once per alarm). */
  escalated: boolean
  escalated_at: string | null
}

export type HazardEventType =
  | 'IMPLAUSIBLE_VALUE'
  | 'UNPAIRED_DEVICE'
  | 'DATA_LOSS'
  | 'ARTEFACT_SUSPECTED'
  | 'AUTH_FAILURE'

export interface HazardEvent {
  id: string | number
  timestamp: string
  patient_id: string | null
  device_id: string | null
  event_type: HazardEventType
  risk_id: string
  detail: string
}

/** Event type → risk mapping of A6 (used to check mock data and, later, API data). */
export const HAZARD_RISK: Record<HazardEventType, string> = {
  IMPLAUSIBLE_VALUE: 'RISK-002',
  UNPAIRED_DEVICE: 'RISK-008',
  DATA_LOSS: 'RISK-001',
  ARTEFACT_SUSPECTED: 'RISK-002',
  AUTH_FAILURE: 'RISK-006',
}

/** Roles of REQ-009, enforced server-side by ARC-005 (Sprint 3). */
export type Role = 'Admin' | 'Doctor' | 'Nurse' | 'Auditor'

export const ROLES: readonly Role[] = ['Doctor', 'Nurse', 'Admin', 'Auditor']

/** The signed-in user (`GET /auth/me`). */
export interface CurrentUser {
  username: string
  role: Role
}

/** User (token response of `POST /auth/login`). */
export interface User extends CurrentUser {
  access_token: string
  token_type: 'bearer'
  /** Seconds until the token expires. */
  expires_in: number
}

/** PatientSummary — `GET /patients`. */
export interface PatientSummary {
  patient_id: string
  name: string
  device_id: string | null
  last_reading: Reading | null
}

export type AuditOutcome = 'OK' | 'DENIED' | 'FAILED'

/** AuditEntry — `GET /audit` (Auditor only). */
export interface AuditEntry {
  id: string | number
  timestamp: string
  actor: string
  role: Role | null
  action: string
  resource: string
  outcome: AuditOutcome
  detail: string
}

/** One limit pair; a missing/null `low` or `high` means "no limit on that side". */
export interface Limit {
  low?: number | null
  high?: number | null
}

export interface VitalThresholds {
  non_critical: Limit
  critical: Limit
}

/** Thresholds JSON (A6.6) — `GET/PUT /patients/{id}/thresholds`. */
export type Thresholds = Record<Vital, VitalThresholds>

/** Dashboard view model of one patient (built from PatientSummary or the mock ward). */
export interface Patient {
  id: string
  display_name: string
  /** Bed label: only the mock ward has one; live data shows the patient ID instead. */
  bed?: string
  device_id: string | null
}

/** Status shown on a patient card (derived in lib/status.ts). */
export type PatientStatus = 'normal' | 'warning' | 'alarm' | 'data_loss'
