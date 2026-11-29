/**
 * One typed function per route of the Sprint 3 API (A6.3). Role checks are done by the
 * server (ARC-005): every call may fail with 401 (handled by the client: logout) or 403.
 * `POST /readings` is the device endpoint and is not used by the dashboard.
 */
import type { Alarm, AlarmState, AuditEntry, CurrentUser, HazardEvent, PatientSummary, Reading, Thresholds, User } from '../types'
import type { ApiClient } from './client'

const seg = encodeURIComponent

export interface PairDeviceRequest {
  device_id: string
  patient_id: string
  patient_name: string
}

export interface PairDeviceResponse {
  device_id: string
  patient_id: string
  status: 'paired' | 'already_paired'
}

export interface AuditQuery {
  limit?: number
  actor?: string
  action?: string
}

export function endpoints(client: ApiClient) {
  return {
    /** `GET /health` — public. */
    health: () => client.request<{ status: string }>('GET', '/health', { auth: false }),
    /** `POST /auth/login` — public; 401 invalid credentials, 423 locked (REQ-008). */
    login: (username: string, password: string) =>
      client.request<User>('POST', '/auth/login', { body: { username, password }, auth: false }),
    /** `GET /auth/me` — any role. */
    me: () => client.request<CurrentUser>('GET', '/auth/me'),
    /** `POST /devices/pair` — Admin (REQ-013). */
    pairDevice: (body: PairDeviceRequest) => client.request<PairDeviceResponse>('POST', '/devices/pair', { body }),
    /** `GET /patients` — Doctor, Nurse. */
    patients: () => client.request<PatientSummary[]>('GET', '/patients'),
    /** `GET /patients/{id}/readings?limit=` — Doctor, Nurse; newest first (REQ-014). */
    readings: (patientId: string, limit: number) =>
      client.request<Reading[]>('GET', `/patients/${seg(patientId)}/readings`, { query: { limit } }),
    /** `GET /patients/{id}/thresholds` — Doctor, Nurse. */
    thresholds: (patientId: string) => client.request<Thresholds>('GET', `/patients/${seg(patientId)}/thresholds`),
    /** `PUT /patients/{id}/thresholds` — Doctor only; 422 inconsistent (REQ-006). */
    updateThresholds: (patientId: string, thresholds: Thresholds) =>
      client.request<Thresholds>('PUT', `/patients/${seg(patientId)}/thresholds`, { body: thresholds }),
    /** `GET /alarms?state=&patient_id=` — Doctor, Nurse. */
    alarms: (query: { state?: AlarmState; patient_id?: string } = {}) => client.request<Alarm[]>('GET', '/alarms', { query }),
    /** `POST /alarms/{id}/ack` — Doctor, Nurse; 404 unknown, 409 not ACTIVE (REQ-007). */
    ackAlarm: (alarmId: string) => client.request<Alarm>('POST', `/alarms/${seg(alarmId)}/ack`),
    /** `GET /hazards?limit=` — Doctor, Auditor (REQ-012). */
    hazards: (limit = 100) => client.request<HazardEvent[]>('GET', '/hazards', { query: { limit } }),
    /** `GET /audit?limit=&actor=&action=` — Auditor (REQ-011). */
    audit: (query: AuditQuery = {}) => client.request<AuditEntry[]>('GET', '/audit', { query: { limit: 100, ...query } }),
  }
}

export type Endpoints = ReturnType<typeof endpoints>
