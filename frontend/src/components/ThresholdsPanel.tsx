import { useState, type FormEvent } from 'react'
import { thresholdsErrorMessage } from '../lib/messages'
import { can } from '../lib/permissions'
import { formatCritical, formatLimit, thresholdProblems, VITAL_LABEL, VITAL_UNIT } from '../lib/thresholds'
import { useSession, useWard } from '../state/contexts'
import { VITALS, type Limit, type Thresholds, type Vital } from '../types'

type Field = 'non_critical.low' | 'non_critical.high' | 'critical.low' | 'critical.high'
const FIELDS: Array<{ key: Field; label: string }> = [
  { key: 'non_critical.low', label: 'Low' },
  { key: 'non_critical.high', label: 'High' },
  { key: 'critical.low', label: 'Critical low' },
  { key: 'critical.high', label: 'Critical high' },
]

const read = (t: Thresholds, vital: Vital, field: Field): string => {
  const [level, side] = field.split('.') as ['non_critical' | 'critical', keyof Limit]
  const value = t[vital][level][side]
  return value === undefined || value === null ? '' : String(value)
}

function toThresholds(values: Record<string, string>): Thresholds {
  const out = {} as Thresholds
  for (const vital of VITALS) {
    const limit = (level: 'non_critical' | 'critical'): Limit => {
      const result: Limit = {}
      for (const side of ['low', 'high'] as const) {
        const raw = values[`${vital}.${level}.${side}`]?.trim()
        if (raw) result[side] = Number(raw)
      }
      return result
    }
    out[vital] = { non_critical: limit('non_critical'), critical: limit('critical') }
  }
  return out
}

// Implements REQ-006
// Controls RISK-004
/**
 * Per-patient thresholds: shown to Doctor and Nurse, editable only by a Doctor (form hidden for
 * other roles; the server enforces it with 403 and audits every change). Values must be whole
 * numbers; an empty field means "no limit".
 */
export function ThresholdsPanel({ patientId, thresholds, onSaved }: { patientId: string; thresholds: Thresholds; onSaved(t: Thresholds): void }) {
  const { user } = useSession()
  const { source } = useWard()
  const [editing, setEditing] = useState(false)
  const [values, setValues] = useState<Record<string, string>>({})
  const [message, setMessage] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const mayEdit = can(user?.role, 'change_thresholds')

  const startEdit = () => {
    const initial: Record<string, string> = {}
    for (const vital of VITALS) for (const f of FIELDS) initial[`${vital}.${f.key}`] = read(thresholds, vital, f.key)
    setValues(initial)
    setMessage(null)
    setEditing(true)
  }

  const save = async (event: FormEvent) => {
    event.preventDefault()
    const bad = Object.entries(values).find(([, v]) => v.trim() !== '' && !/^-?\d+$/.test(v.trim()))
    if (bad) {
      setMessage({ kind: 'error', text: `Whole numbers only (${bad[0]}).` })
      return
    }
    const next = toThresholds(values)
    const problems = thresholdProblems(next)
    if (problems.length) {
      setMessage({ kind: 'error', text: problems.join('; ') })
      return
    }
    setBusy(true)
    try {
      const saved = await source.updateThresholds(patientId, next)
      onSaved(saved)
      setEditing(false)
      setMessage({ kind: 'ok', text: 'Thresholds saved — they apply from the next reading of this patient (change audited).' })
    } catch (error) {
      setMessage({ kind: 'error', text: thresholdsErrorMessage(error) })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="panel" data-testid="thresholds-panel">
      <div className="panel-head">
        <h2>Alarm thresholds</h2>
        {mayEdit && !editing && (
          <button type="button" className="btn" onClick={startEdit}>
            Edit thresholds
          </button>
        )}
      </div>
      {!editing ? (
        <table className="table table--compact">
          <thead>
            <tr>
              <th>Vital</th>
              <th>Normal range</th>
              <th>Critical — immediate HIGH when</th>
            </tr>
          </thead>
          <tbody>
            {VITALS.map((vital) => (
              <tr key={vital}>
                <td>
                  {VITAL_LABEL[vital]} <span className="muted">({VITAL_UNIT[vital]})</span>
                </td>
                <td>{formatLimit(thresholds[vital].non_critical)}</td>
                <td>{formatCritical(thresholds[vital].critical)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <form onSubmit={(e) => void save(e)} aria-label="Edit thresholds">
          <table className="table table--compact">
            <thead>
              <tr>
                <th>Vital</th>
                {FIELDS.map((f) => (
                  <th key={f.key}>{f.label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {VITALS.map((vital) => (
                <tr key={vital}>
                  <td>{VITAL_LABEL[vital]}</td>
                  {FIELDS.map((f) => (
                    <td key={f.key}>
                      <input
                        className="num"
                        inputMode="numeric"
                        aria-label={`${VITAL_LABEL[vital]} ${f.label}`}
                        value={values[`${vital}.${f.key}`] ?? ''}
                        onChange={(e) => setValues((v) => ({ ...v, [`${vital}.${f.key}`]: e.target.value }))}
                      />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          <div className="form-actions">
            <button type="submit" className="btn btn--primary" disabled={busy}>
              {busy ? 'Saving…' : 'Save thresholds'}
            </button>
            <button
              type="button"
              className="btn btn--ghost"
              onClick={() => {
                setEditing(false)
                setMessage(null)
              }}
              disabled={busy}
            >
              Cancel
            </button>
            <span className="muted small">Empty = no limit. A value equal to a limit is normal.</span>
          </div>
        </form>
      )}
      {message && (
        <p className={`form-msg form-msg--${message.kind}`} role={message.kind === 'error' ? 'alert' : 'status'}>
          {message.text}
        </p>
      )}
    </div>
  )
}
