import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { ApiError, createApiClient } from '../api/client'
import type { ConnectionState } from '../api/ws'
import { liveSource } from '../data/live'
import { mockSource } from '../data/mock'
import { dataModeFromEnv, type DataMode, type DataSource, type WardPatient } from '../data/source'
import { createAlarmSound, type AlarmSound } from '../lib/beep'
import { defaultHealthCheck } from '../lib/health'
import { can } from '../lib/permissions'
import { buildMockWard, type MockWard } from '../mock/ward'
import type { Alarm, CurrentUser, Role } from '../types'
import { SessionContext, WardContext, type AckResult, type SessionValue, type WardValue } from './contexts'

/** RISK-003: warn when live alarms have not been connected for this long. */
export const CONNECTION_LOST_AFTER_MS = 5000
export const SESSION_EXPIRED = 'Your session has ended or is no longer valid — please sign in again.'
const STORAGE_KEY = 'meditrace.session'
const NO_ALARMS: Alarm[] = []

interface StoredSession {
  token: string
  username: string
  role: Role
  expires_at: number
}

function readStoredSession(storage: Storage | undefined): StoredSession | null {
  try {
    const raw = storage?.getItem(STORAGE_KEY)
    if (!raw) return null
    const session = JSON.parse(raw) as StoredSession
    if (!session.token || session.expires_at <= Date.now()) {
      storage?.removeItem(STORAGE_KEY)
      return null
    }
    return session
  } catch {
    return null
  }
}

function defaultStorage(): Storage | undefined {
  try {
    return window.sessionStorage
  } catch {
    return undefined
  }
}

function upsert(alarms: Alarm[], alarm: Alarm): Alarm[] {
  const index = alarms.findIndex((a) => a.id === alarm.id)
  if (index === -1) return [...alarms, alarm]
  const next = alarms.slice()
  next[index] = alarm
  return next
}

interface Props {
  children: ReactNode
  /** `live` or `mock`; default from `VITE_DATA_MODE`. */
  mode?: DataMode
  /** Injection points for tests; defaults are the real implementations. */
  source?: DataSource
  ward?: MockWard
  initialUser?: CurrentUser | null
  initialToken?: string | null
  sound?: AlarmSound
  healthCheck?: () => Promise<boolean>
  /** Mock mode: clock for acknowledgement times. */
  clock?: () => Date
  fetchImpl?: typeof fetch
  WebSocketImpl?: new (url: string) => WebSocket
  /** Where the live session (token) is kept; default `sessionStorage` (cleared when the tab closes). */
  storage?: Storage
}

export function DashboardProvider({
  children,
  mode: modeProp,
  source: sourceProp,
  ward,
  initialUser = null,
  initialToken = null,
  sound: soundProp,
  healthCheck = defaultHealthCheck,
  clock,
  fetchImpl,
  WebSocketImpl,
  storage: storageProp,
}: Props) {
  const mode: DataMode = sourceProp?.mode ?? modeProp ?? dataModeFromEnv()
  const [storage] = useState(() => (mode === 'live' ? (storageProp ?? defaultStorage()) : undefined))
  const [stored] = useState(() => (initialUser ? null : readStoredSession(storage)))
  const [user, setUser] = useState<CurrentUser | null>(initialUser ?? (stored ? { username: stored.username, role: stored.role } : null))
  const [token, setToken] = useState<string | null>(initialToken ?? stored?.token ?? (initialUser ? 'test-token' : null))
  const [notice, setNotice] = useState<string | null>(null)
  const [sound] = useState(() => soundProp ?? createAlarmSound())

  const tokenRef = useRef(token)
  const logoutRef = useRef<(notice?: string) => void>(() => {})
  useEffect(() => {
    tokenRef.current = token
  }, [token])

  // The refs are only captured here; they are read later inside fetch/WebSocket callbacks,
  // never during render, so the client always sees the current token and logout function.
  // oxlint-disable-next-line react/refs
  const [source] = useState<DataSource>(() => {
    if (sourceProp) return sourceProp
    if (mode === 'mock') return mockSource(ward ?? buildMockWard(), clock)
    const client = createApiClient({
      getToken: () => tokenRef.current,
      // Implements REQ-009 (client side): any 401 → back to the login screen
      onUnauthorized: () => logoutRef.current(SESSION_EXPIRED),
      fetchImpl,
    })
    return liveSource(client, { WebSocketImpl })
  })

  const logout = useCallback(
    (message?: string) => {
      sound.stop()
      storage?.removeItem(STORAGE_KEY)
      setUser(null)
      setToken(null)
      setNotice(message ?? null)
    },
    [sound, storage],
  )
  useEffect(() => {
    logoutRef.current = logout
  }, [logout])

  const login = useCallback(
    async (username: string, password: string, role?: Role) => {
      const result = await source.login(username, password, role)
      const session: StoredSession = {
        token: result.access_token,
        username: result.username,
        role: result.role,
        expires_at: Date.now() + result.expires_in * 1000,
      }
      try {
        storage?.setItem(STORAGE_KEY, JSON.stringify(session))
      } catch {
        // storage unavailable: the session lasts until reload
      }
      setNotice(null)
      tokenRef.current = result.access_token
      setToken(result.access_token)
      const signedIn: CurrentUser = { username: result.username, role: result.role }
      setUser(signedIn)
      return signedIn
    },
    [source, storage],
  )

  const session = useMemo<SessionValue>(() => ({ user, token, mode, notice, login, logout }), [user, token, mode, notice, login, logout])

  // --- clock -------------------------------------------------------------------------------
  const [now, setNow] = useState(() => source.now())
  useEffect(() => {
    if (source.mode !== 'live') return
    const timer = setInterval(() => setNow(source.now()), 1000)
    return () => clearInterval(timer)
  }, [source])

  const clinical = can(user?.role, 'view_patients')

  // --- ward overview -----------------------------------------------------------------------
  const [patients, setPatients] = useState<WardPatient[]>(() => source.initialWard?.() ?? [])
  const [patientsError, setPatientsError] = useState<string | null>(null)
  useEffect(() => {
    if (!clinical || source.mode !== 'live') return
    let cancelled = false
    const load = async () => {
      try {
        const next = await source.ward()
        if (!cancelled) {
          setPatients(next)
          setPatientsError(null)
          setNow(source.now())
        }
      } catch (error) {
        if (!cancelled) setPatientsError(error instanceof ApiError ? error.message : 'could not load patients')
      }
    }
    void load()
    const timer = source.pollMs ? setInterval(load, source.pollMs) : undefined
    return () => {
      cancelled = true
      if (timer) clearInterval(timer)
    }
  }, [clinical, source])

  // --- alarms (WebSocket) ------------------------------------------------------------------
  const [alarms, setAlarms] = useState<Alarm[]>(() => (clinical ? (source.initialAlarms?.() ?? []) : []))
  const [connection, setConnection] = useState<ConnectionState>(source.mode === 'mock' ? 'open' : 'connecting')
  /** Time the alarm stream went down (null while open or not running). */
  const [downSince, setDownSince] = useState<number | null>(null)
  /** The `downSince` value for which the 5 s warning timer has fired. */
  const [warnedFor, setWarnedFor] = useState<number | null>(null)
  const streaming = clinical && token !== null

  useEffect(() => {
    if (!streaming || !token) return
    const stream = source.openAlarmStream(token, {
      onSnapshot: (list) => setAlarms(list),
      onAlarm: (alarm) => setAlarms((current) => upsert(current, alarm)),
      onState: (state) => {
        setConnection(state)
        setDownSince((since) => (state === 'open' ? null : (since ?? Date.now())))
      },
      onUnauthorized: () => logoutRef.current(SESSION_EXPIRED),
    })
    return () => {
      stream.stop()
      setDownSince(null)
    }
  }, [streaming, token, source])

  // Implements REQ-004 (client side)
  // Controls RISK-003
  useEffect(() => {
    if (downSince === null) return
    const timer = setTimeout(() => setWarnedFor(downSince), Math.max(0, downSince + CONNECTION_LOST_AFTER_MS - Date.now()))
    return () => clearTimeout(timer)
  }, [downSince])
  const connectionLost = streaming && downSince !== null && warnedFor === downSince
  const visibleAlarms = streaming ? alarms : NO_ALARMS

  const [ackNotes, setAckNotes] = useState<Record<string, AckResult>>({})

  // Implements REQ-007, REQ-022
  // Controls RISK-005
  const acknowledgeRaw = useCallback(
    async (alarmId: string): Promise<AckResult> => {
      if (!user) return { kind: 'error', message: 'not signed in' }
      try {
        const updated = await source.ackAlarm(alarmId, user)
        setAlarms((current) => upsert(current, updated))
        return { kind: 'ok' }
      } catch (error) {
        if (error instanceof ApiError && error.status === 409) {
          // Already acknowledged (e.g. by a colleague): not an error. Refresh the list in case
          // the WebSocket update has not arrived yet.
          source
            .alarms()
            .then((list) => setAlarms(list))
            .catch(() => undefined)
          return { kind: 'info', message: 'Already acknowledged by a colleague — the list is being updated.' }
        }
        if (error instanceof ApiError && error.status === 404) return { kind: 'error', message: 'Alarm not found (it may have been removed).' }
        if (error instanceof ApiError && error.status === 403) return { kind: 'error', message: 'Not permitted for your role.' }
        return { kind: 'error', message: error instanceof ApiError ? error.message : 'Acknowledgement failed.' }
      }
    },
    [user, source],
  )
  const acknowledge = useCallback(
    async (alarmId: string): Promise<AckResult> => {
      const result = await acknowledgeRaw(alarmId)
      setAckNotes((notes) => {
        const next = { ...notes }
        if (result.kind === 'ok') delete next[alarmId]
        else next[alarmId] = result
        return next
      })
      return result
    },
    [acknowledgeRaw],
  )

  const [muted, setMuted] = useState(false)

  const wardValue = useMemo<WardValue>(
    () => ({ source, now, patients, patientsError, alarms: visibleAlarms, connection, connectionLost, acknowledge, ackNotes, muted, setMuted, sound, healthCheck }),
    [source, now, patients, patientsError, visibleAlarms, connection, connectionLost, acknowledge, ackNotes, muted, sound, healthCheck],
  )

  return (
    <SessionContext.Provider value={session}>
      <WardContext.Provider value={wardValue}>{children}</WardContext.Provider>
    </SessionContext.Provider>
  )
}
