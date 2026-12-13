import '@testing-library/jest-dom/vitest'
import { cleanup, configure } from '@testing-library/react'
import { afterEach } from 'vitest'

afterEach(() => cleanup())

// PLN-23 / RSK-34: findBy*/waitFor default to 1 s, which is too short on slower Windows laptops
// (lazy routes and async API fakes). 5 s keeps the tests deterministic without hiding real hangs.
configure({ asyncUtilTimeout: 5000 })

// Recharts' ResponsiveContainer needs ResizeObserver, which jsdom does not provide.
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver
