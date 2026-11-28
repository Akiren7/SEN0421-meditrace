/**
 * Data source of the dashboard: `live` (REST API + alarm WebSocket, Sprint 3) or `mock`
 * (simulated ward of Sprint 2, used by tests, screenshots and demos without a backend).
 * Both implement the same interface so the screens do not know which one they use.
 *
 * Mode: `VITE_DATA_MODE=live|mock` (default `live` for `npm run dev`; `npm run dev:mock` and the
 * tests use `mock`).
 */
import type { PairDeviceRequest, PairDeviceResponse, AuditQuery } from '../api/endpoints'
import type { AlarmStream, AlarmStreamHandlers } from '../api/ws'
import type { Alarm, AuditEntry, CurrentUser, HazardEvent, Patient, Reading, Role, Thresholds, User } from '../types'

export type DataMode = 'live' | 'mock'

/** One patient of the ward overview: identity + the readings the card can use. */
export interface WardPatient {
  patient: Patient
  /** Recent readings, oldest first. Live: only `last_reading` of `GET /patients`. */
  recent: Reading[]
}

export interface DataSource {
  readonly mode: DataMode
  /** Ward overview refresh interval (ms) in live mode; undefined = no polling. */
  readonly pollMs?: number
  /** Current time for status/age: mock = fixed snapshot, live = browser clock corrected by the server clock. */
  now(): Date
  /** Synchronous initial ward (mock only), so the first render already has data. */
  initialWard?(): WardPatient[]
  /** Synchronous initial alarms (mock only). */
  initialAlarms?(): Alarm[]

  /** `role` is used only by the mock (demo role switch); live takes the role from the token. */
  login(username: string, password: string, role?: Role): Promise<User>
  ward(): Promise<WardPatient[]>
  /** Readings of one patient (any order). */
  readings(patientId: string, limit: number): Promise<Reading[]>
  thresholds(patientId: string): Promise<Thresholds>
  updateThresholds(patientId: string, thresholds: Thresholds): Promise<Thresholds>
  alarms(): Promise<Alarm[]>
  /** `user` is used only by the mock (the server takes the user from the token). */
  ackAlarm(alarmId: string, user: CurrentUser): Promise<Alarm>
  hazards(limit?: number): Promise<HazardEvent[]>
  audit(query?: AuditQuery): Promise<AuditEntry[]>
  pairDevice(body: PairDeviceRequest): Promise<PairDeviceResponse>
  openAlarmStream(token: string, handlers: AlarmStreamHandlers): AlarmStream
}

/** Ward patients' readings for the 24-h chart (REQ-014): the API maximum. */
export const DAY_READINGS_LIMIT = 86_400

export function dataModeFromEnv(): DataMode {
  return import.meta.env.VITE_DATA_MODE === 'mock' ? 'mock' : 'live'
}
