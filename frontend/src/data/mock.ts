/**
 * Mock data source: the simulated ward of Sprint 2 behind the same interface as the live API.
 * Acknowledgement, thresholds and errors behave like the server contract (409 when not ACTIVE,
 * 422 for inconsistent thresholds) so the screens can be tested without a backend.
 * SIMULATED DATA ONLY.
 */
import { ApiError } from '../api/client'
import { acknowledgeAlarm } from '../lib/alarms'
import { DEFAULT_THRESHOLDS, thresholdProblems } from '../lib/thresholds'
import { generateReadings } from '../mock/history'
import { baseProfile, buildMockWard, type MockWard } from '../mock/ward'
import type { Alarm, AuditEntry, Thresholds, User } from '../types'
import type { AlarmStreamHandlers } from '../api/ws'
import type { DataSource, WardPatient } from './source'

const clone = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T

export function mockSource(ward: MockWard = buildMockWard(), clock: () => Date = () => new Date()): DataSource {
  let alarms: Alarm[] = ward.alarms.map((a) => ({ ...a }))
  const thresholds = new Map<string, Thresholds>()
  const listeners = new Set<AlarmStreamHandlers>()
  const audit: AuditEntry[] = [
    { id: 3, timestamp: new Date(ward.now.getTime() - 60_000).toISOString(), actor: 'nurse.demo', role: 'Nurse', action: 'patients.list', resource: 'patients', outcome: 'OK', detail: '8 patients' },
    { id: 2, timestamp: new Date(ward.now.getTime() - 1_800_000).toISOString(), actor: 'nurse.x', role: 'Nurse', action: 'auth.login', resource: 'user/nurse.x', outcome: 'FAILED', detail: 'failed login 5/5: account locked' },
    { id: 1, timestamp: new Date(ward.now.getTime() - 2_610_000).toISOString(), actor: 'dr.demo', role: 'Doctor', action: 'alarm.ack', resource: 'alarm/A-0997', outcome: 'OK', detail: '' },
  ]

  const wardPatients = (): WardPatient[] => ward.patients.map((p) => ({ patient: p, recent: ward.readings[p.id] ?? [] }))
  const publish = (alarm: Alarm) => listeners.forEach((l) => l.onAlarm(alarm))

  return {
    mode: 'mock',
    now: () => ward.now,
    initialWard: wardPatients,
    initialAlarms: () => alarms.map((a) => ({ ...a })),

    async login(username, _password, role = 'Nurse'): Promise<User> {
      return { access_token: 'mock-token', token_type: 'bearer', expires_in: 8 * 3600, username, role }
    },
    ward: async () => wardPatients(),
    async readings(patientId) {
      const patient = ward.patients.find((p) => p.id === patientId)
      const base = baseProfile(patientId)
      if (!patient || !base) throw new ApiError(404, 'unknown patient')
      const recent = ward.readings[patientId] ?? []
      const last = recent.filter((r) => r.valid).at(-1)
      if (!last) return recent
      return generateReadings(patientId, patient.device_id ?? '', base, new Date(last.timestamp), recent)
    },
    async thresholds(patientId) {
      return clone(thresholds.get(patientId) ?? DEFAULT_THRESHOLDS)
    },
    async updateThresholds(patientId, next) {
      const problems = thresholdProblems(next)
      if (problems.length) throw new ApiError(422, problems.join('; '))
      thresholds.set(patientId, clone(next))
      return clone(next)
    },
    alarms: async () => alarms.map((a) => ({ ...a })),
    async ackAlarm(alarmId, user) {
      const alarm = alarms.find((a) => a.id === alarmId)
      if (!alarm) throw new ApiError(404, 'unknown alarm')
      if (alarm.state !== 'ACTIVE') throw new ApiError(409, `alarm is ${alarm.state}`)
      const updated = acknowledgeAlarm(alarm, user, clock())
      alarms = alarms.map((a) => (a.id === alarmId ? updated : a))
      publish(updated)
      return { ...updated }
    },
    hazards: async () => ward.hazards.map((h) => ({ ...h })),
    audit: async () => audit.map((e) => ({ ...e })),
    async pairDevice(body) {
      return { device_id: body.device_id, patient_id: body.patient_id, status: 'paired' }
    },
    openAlarmStream(_token, handlers) {
      listeners.add(handlers)
      handlers.onState('open')
      handlers.onSnapshot(alarms.map((a) => ({ ...a })))
      return { stop: () => void listeners.delete(handlers) }
    },
  }
}
