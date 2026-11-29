import type { Limit, Thresholds, Vital } from '../types'

export type { Limit, Thresholds, VitalThresholds } from '../types'

/**
 * Default alarm thresholds (A6.6) — educational defaults, configurable per patient,
 * not clinical advice. Same JSON shape as `GET/PUT /patients/{id}/thresholds`.
 * A value equal to a limit is normal; a violation is strictly `<` low or `>` high.
 *
 * D-01 (Sprint 3, NEWS2 alignment): HR critical low 41 (alarms at ≤ 40) and systolic
 * non-critical low 91 (alarms at ≤ 90).
 */
export const DEFAULT_THRESHOLDS: Thresholds = {
  hr: { non_critical: { low: 50, high: 120 }, critical: { low: 41, high: 150 } },
  // No critical bypass for blood pressure in v1.
  sys_bp: { non_critical: { low: 91, high: 180 }, critical: {} },
  // No default diastolic limits in v1; a Doctor may set them per patient (REQ-006).
  dia_bp: { non_critical: {}, critical: {} },
  spo2: { non_critical: { low: 92 }, critical: { low: 85 } },
}

/** REQ-015: consecutive valid violating readings before a MEDIUM alarm. */
export const CONFIRMATION_READINGS = 5

/** REQ-003: silence (ms) after which a patient is in "data loss" (`>=`). */
export const DATA_LOSS_TIMEOUT_MS = 10_000

const has = (n: number | null | undefined): n is number => n !== undefined && n !== null

export function violates(limit: Limit, value: number): boolean {
  return (has(limit.low) && value < limit.low) || (has(limit.high) && value > limit.high)
}

/** Short text of a limit pair, e.g. "50–120", "≥ 92", "≤ 180", "none". */
export function formatLimit(limit: Limit): string {
  if (has(limit.low) && has(limit.high)) return `${limit.low}–${limit.high}`
  if (has(limit.low)) return `≥ ${limit.low}`
  if (has(limit.high)) return `≤ ${limit.high}`
  return 'none'
}

/** Alarm condition of a critical limit pair, e.g. "< 41 or > 150", "< 85", "none". */
export function formatCritical(limit: Limit): string {
  const parts = [has(limit.low) ? `< ${limit.low}` : null, has(limit.high) ? `> ${limit.high}` : null].filter(Boolean)
  return parts.length ? parts.join(' or ') : 'none'
}

/**
 * Client-side copy of the server rule (the server stays authoritative, 422):
 * low < high, and a critical limit is at least as extreme as the non-critical one.
 * Returns the problems found (empty = consistent).
 */
export function thresholdProblems(t: Thresholds): string[] {
  const problems: string[] = []
  for (const vital of Object.keys(t) as Vital[]) {
    const { non_critical: nc, critical: cr } = t[vital]
    for (const [name, l] of [['non-critical', nc], ['critical', cr]] as const) {
      if (has(l.low) && has(l.high) && l.low >= l.high) problems.push(`${VITAL_LABEL[vital]}: ${name} low must be below high`)
    }
    if (has(cr.low) && has(nc.low) && cr.low > nc.low) problems.push(`${VITAL_LABEL[vital]}: critical low is inside the non-critical range`)
    if (has(cr.high) && has(nc.high) && cr.high < nc.high) problems.push(`${VITAL_LABEL[vital]}: critical high is inside the non-critical range`)
  }
  return problems
}

export const VITAL_LABEL: Record<Vital, string> = {
  hr: 'HR',
  sys_bp: 'Systolic BP',
  dia_bp: 'Diastolic BP',
  spo2: 'SpO₂',
}

export const VITAL_UNIT: Record<Vital, string> = {
  hr: 'bpm',
  sys_bp: 'mmHg',
  dia_bp: 'mmHg',
  spo2: '%',
}
