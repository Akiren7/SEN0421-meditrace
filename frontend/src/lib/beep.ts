/**
 * Audible alert for HIGH alarms (REQ-005) with the Web Audio API.
 *
 * Simplified demo pattern: three 880 Hz pulses every 2.5 s while a HIGH alarm is ACTIVE, and
 * every 1 s once a HIGH alarm is escalated (REQ-025, RCM-005b), until it is acknowledged.
 * This is NOT the IEC 60601-1-8 high-priority melody; the real sound design is a Sprint 4
 * usability item. Browsers only allow audio after a user gesture, so `unlock()` is called
 * from the Sign-in click.
 */
/** `high`: HIGH alarm active · `escalated`: a HIGH alarm unacknowledged for 60 s (REQ-025). */
export type SoundPattern = 'high' | 'escalated'

export interface AlarmSound {
  unlock(): void
  /** Start (or switch to) a repeating pattern; calling it again with the same pattern is a no-op. */
  start(pattern?: SoundPattern): void
  stop(): void
  readonly playing: boolean
  readonly pattern: SoundPattern | null
}

type AudioContextCtor = new () => AudioContext

function audioContextCtor(): AudioContextCtor | undefined {
  if (typeof window === 'undefined') return undefined
  const w = window as unknown as { AudioContext?: AudioContextCtor; webkitAudioContext?: AudioContextCtor }
  return w.AudioContext ?? w.webkitAudioContext
}

const PULSES = 3
const PULSE_S = 0.15
const GAP_S = 0.1
const REPEAT_MS: Record<SoundPattern, number> = { high: 2500, escalated: 1000 }

export function createAlarmSound(): AlarmSound {
  let ctx: AudioContext | undefined
  let timer: ReturnType<typeof setInterval> | undefined
  let current: SoundPattern | null = null

  const context = (): AudioContext | undefined => {
    if (!ctx) {
      const Ctor = audioContextCtor()
      if (!Ctor) return undefined // e.g. jsdom in unit tests
      ctx = new Ctor()
    }
    if (ctx.state === 'suspended') void ctx.resume()
    return ctx
  }

  const burst = () => {
    const c = context()
    if (!c) return
    for (let i = 0; i < PULSES; i++) {
      const at = c.currentTime + i * (PULSE_S + GAP_S)
      const osc = c.createOscillator()
      const gain = c.createGain()
      osc.type = 'square'
      osc.frequency.value = 880
      gain.gain.setValueAtTime(0.0001, at)
      gain.gain.exponentialRampToValueAtTime(0.2, at + 0.01)
      gain.gain.exponentialRampToValueAtTime(0.0001, at + PULSE_S)
      osc.connect(gain).connect(c.destination)
      osc.start(at)
      osc.stop(at + PULSE_S + 0.02)
    }
  }

  return {
    unlock() {
      context()
    },
    start(pattern: SoundPattern = 'high') {
      if (timer !== undefined && current === pattern) return
      if (timer !== undefined) clearInterval(timer)
      current = pattern
      burst()
      timer = setInterval(burst, REPEAT_MS[pattern])
    },
    stop() {
      if (timer !== undefined) clearInterval(timer)
      timer = undefined
      current = null
    },
    get playing() {
      return timer !== undefined
    },
    get pattern() {
      return current
    },
  }
}
