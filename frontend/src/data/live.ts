import type { ApiClient } from '../api/client'
import { endpoints } from '../api/endpoints'
import { alarmSocketUrl, openAlarmStream } from '../api/ws'
import type { PatientSummary } from '../types'
import type { DataSource, WardPatient } from './source'

/** Ward overview refresh: well below the 10 s data-loss limit, see test plan §2 (audit volume). */
export const WARD_POLL_MS = 5000

export function toWardPatient(summary: PatientSummary): WardPatient {
  return {
    patient: { id: summary.patient_id, display_name: summary.name, device_id: summary.device_id },
    recent: summary.last_reading ? [summary.last_reading] : [],
  }
}

/** Live data source: REST API through the client + alarm WebSocket (ARC-008 on ARC-002…007). */
export function liveSource(
  client: ApiClient,
  { WebSocketImpl, pollMs = WARD_POLL_MS }: { WebSocketImpl?: new (url: string) => WebSocket; pollMs?: number } = {},
): DataSource {
  const api = endpoints(client)
  return {
    mode: 'live',
    pollMs,
    now: () => new Date(Date.now() + client.serverOffsetMs()),
    login: (username, password) => api.login(username, password),
    ward: async () => (await api.patients()).map(toWardPatient),
    readings: (patientId, limit) => api.readings(patientId, limit),
    thresholds: (patientId) => api.thresholds(patientId),
    updateThresholds: (patientId, thresholds) => api.updateThresholds(patientId, thresholds),
    alarms: () => api.alarms(),
    ackAlarm: (alarmId) => api.ackAlarm(alarmId),
    hazards: (limit) => api.hazards(limit),
    audit: (query) => api.audit(query),
    pairDevice: (body) => api.pairDevice(body),
    openAlarmStream: (token, handlers) => openAlarmStream(alarmSocketUrl(token), handlers, { WebSocketImpl }),
  }
}
