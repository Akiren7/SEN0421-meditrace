import { createContext, useContext } from 'react'
import type { ConnectionState } from '../api/ws'
import type { DataMode, DataSource, WardPatient } from '../data/source'
import type { AlarmSound } from '../lib/beep'
import type { Alarm, CurrentUser, Role } from '../types'

export interface SessionValue {
  user: CurrentUser | null
  token: string | null
  mode: DataMode
  /** Message for the login screen (e.g. "session expired"). */
  notice: string | null
  /** Throws `ApiError` (401 invalid credentials, 423 locked, 0 network). */
  login(username: string, password: string, role?: Role): Promise<CurrentUser>
  logout(notice?: string): void
}

/** Result of an acknowledgement, shown next to the alarm. */
export type AckResult = { kind: 'ok' } | { kind: 'info'; message: string } | { kind: 'error'; message: string }

export interface WardValue {
  source: DataSource
  /** Clock for "time since last reading" and status (live: ticks every second). */
  now: Date
  patients: WardPatient[]
  patientsError: string | null
  alarms: Alarm[]
  /** Alarm WebSocket state (mock: always open). */
  connection: ConnectionState
  /** True when the alarm stream has not been open for more than 5 s (RISK-003 warning). */
  connectionLost: boolean
  acknowledge(alarmId: string): Promise<AckResult>
  /** Last non-OK acknowledgement result per alarm (kept when the alarm moves between lists). */
  ackNotes: Record<string, AckResult>
  muted: boolean
  setMuted(muted: boolean): void
  sound: AlarmSound
  healthCheck(): Promise<boolean>
}

export const SessionContext = createContext<SessionValue | null>(null)
export const WardContext = createContext<WardValue | null>(null)

export function useSession(): SessionValue {
  const value = useContext(SessionContext)
  if (!value) throw new Error('useSession must be used inside <DashboardProvider>')
  return value
}

export function useWard(): WardValue {
  const value = useContext(WardContext)
  if (!value) throw new Error('useWard must be used inside <DashboardProvider>')
  return value
}

/** Bed label if known (mock ward), otherwise the patient ID (live data). */
export function bedOf(patients: readonly WardPatient[], patientId: string): string {
  const patient = patients.find((p) => p.patient.id === patientId)?.patient
  return patient?.bed ?? patient?.display_name ?? patientId
}
