import { render } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi, type Mock } from 'vitest'
import { App } from '../App'
import type { AlarmSound, SoundPattern } from '../lib/beep'
import { buildMockWard } from '../mock/ward'
import { DashboardProvider } from '../state/DashboardProvider'
import type { CurrentUser } from '../types'
import type { FakeWebSocket } from './fakes'

/** Fixed mock snapshot time so tests are deterministic. */
export const NOW = new Date('2026-11-14T09:30:00.000Z')
/** Fixed time used as "acknowledged_at". */
export const ACK_TIME = new Date('2026-11-14T09:31:00.000Z')

export interface FakeSound extends AlarmSound {
  unlock: Mock<() => void>
  start: Mock<(pattern?: SoundPattern) => void>
  stop: Mock<() => void>
}

export function fakeSound(): FakeSound {
  let playing: SoundPattern | null = null
  return {
    unlock: vi.fn<() => void>(),
    start: vi.fn<(pattern?: SoundPattern) => void>((pattern = 'high') => {
      playing = pattern
    }),
    stop: vi.fn<() => void>(() => {
      playing = null
    }),
    get playing() {
      return playing !== null
    },
    get pattern() {
      return playing
    },
  }
}

export const NURSE: CurrentUser = { username: 'nurse.demo', role: 'Nurse' }
export const DOCTOR: CurrentUser = { username: 'dr.demo', role: 'Doctor' }
export const ADMIN: CurrentUser = { username: 'admin.demo', role: 'Admin' }
export const AUDITOR: CurrentUser = { username: 'auditor.demo', role: 'Auditor' }

/** Mock mode (simulated ward, no backend) — the Sprint 2 screens. */
export function renderApp({ route = '/', user = null as CurrentUser | null, sound = fakeSound() } = {}) {
  const ward = buildMockWard(NOW)
  const result = render(
    <MemoryRouter initialEntries={[route]}>
      <DashboardProvider mode="mock" ward={ward} initialUser={user} sound={sound} healthCheck={() => Promise.resolve(false)} clock={() => ACK_TIME}>
        <App />
      </DashboardProvider>
    </MemoryRouter>,
  )
  return { ...result, ward, sound }
}

interface LiveOptions {
  route?: string
  user?: CurrentUser | null
  token?: string | null
  fetchImpl: typeof fetch
  WebSocketImpl?: new (url: string) => FakeWebSocket
  sound?: FakeSound
  storage?: Storage
}

/** Live mode with a mocked `fetch` and WebSocket (contract A6.3). */
export function renderLive({ route = '/', user = null, token = user ? 'jwt-test' : null, fetchImpl, WebSocketImpl, sound = fakeSound(), storage }: LiveOptions) {
  const result = render(
    <MemoryRouter initialEntries={[route]}>
      <DashboardProvider
        mode="live"
        initialUser={user}
        initialToken={token}
        sound={sound}
        healthCheck={() => Promise.resolve(true)}
        fetchImpl={fetchImpl}
        WebSocketImpl={WebSocketImpl as unknown as new (url: string) => WebSocket}
        storage={storage}
      >
        <App />
      </DashboardProvider>
    </MemoryRouter>,
  )
  return { ...result, sound }
}
