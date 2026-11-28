import { useEffect, useState, type FormEvent } from 'react'
import { ApiError } from '../api/client'
import { can, ACTION_LABEL, PERMISSIONS, type Action } from '../lib/permissions'
import { formatUtcTime } from '../lib/status'
import { useSession, useWard } from '../state/contexts'
import { ROLES, type AuditEntry, type HazardEvent } from '../types'

const errorText = (error: unknown) => (error instanceof ApiError ? error.message : 'request failed')

function PermissionMatrix() {
  return (
    <table className="table" aria-label="Role permission matrix">
      <thead>
        <tr>
          <th>Action</th>
          {ROLES.map((r) => (
            <th key={r}>{r}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {(Object.keys(PERMISSIONS) as Action[]).map((action) => (
          <tr key={action}>
            <td>{ACTION_LABEL[action]}</td>
            {ROLES.map((r) => (
              <td key={r} className="center">
                {can(r, action) ? '✓' : '–'}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** Admin: pair a device with a patient (`POST /devices/pair`, REQ-013). No access to vitals. */
export function AdminPage() {
  const { source, patients } = useWard()
  const [form, setForm] = useState({ device_id: '', patient_id: '', patient_name: '' })
  const [message, setMessage] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null)

  const pair = async (event: FormEvent) => {
    event.preventDefault()
    try {
      const result = await source.pairDevice(form)
      setMessage({ kind: 'ok', text: `${result.device_id} → ${result.patient_id}: ${result.status.replace('_', ' ')}` })
    } catch (error) {
      setMessage({ kind: 'error', text: `Pairing rejected: ${errorText(error)}` })
    }
  }

  return (
    <section>
      <div className="page-head">
        <h1>Devices &amp; users</h1>
        <span className="muted">Admin · no access to patient vitals (REQ-009)</span>
      </div>
      <div className="panel">
        <h2>Pair a device (REQ-013, 1 device ↔ 1 patient)</h2>
        <form className="inline-form" onSubmit={(e) => void pair(e)} aria-label="Pair device">
          {(['device_id', 'patient_id', 'patient_name'] as const).map((field) => (
            <label key={field}>
              {field.replace('_', ' ')}
              <input value={form[field]} required onChange={(e) => setForm((f) => ({ ...f, [field]: e.target.value }))} />
            </label>
          ))}
          <button type="submit" className="btn btn--primary">
            Pair
          </button>
        </form>
        {message && (
          <p className={`form-msg form-msg--${message.kind}`} role={message.kind === 'error' ? 'alert' : 'status'}>
            {message.text}
          </p>
        )}
        {source.mode === 'mock' && patients.length > 0 && (
          <table className="table">
            <thead>
              <tr>
                <th>Device</th>
                <th>Paired with (mock ward)</th>
              </tr>
            </thead>
            <tbody>
              {patients.map(({ patient }) => (
                <tr key={patient.id}>
                  <td>{patient.device_id}</td>
                  <td>
                    {patient.id} {patient.bed && `(${patient.bed})`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="muted small">User management screens: not in v1.0 scope (demo users are created by the backend).</p>
      </div>
      <div className="panel">
        <h2>Role permission matrix</h2>
        <PermissionMatrix />
      </div>
    </section>
  )
}

function HazardLog() {
  const { source } = useWard()
  const [events, setEvents] = useState<HazardEvent[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    let cancelled = false
    source
      .hazards(100)
      .then((list) => !cancelled && setEvents(list))
      .catch((e: unknown) => !cancelled && setError(errorText(e)))
    return () => {
      cancelled = true
    }
  }, [source])

  return (
    <div className="panel">
      <h2>Hazard log (ARC-004, REQ-012)</h2>
      {error && <p role="alert">Could not load the hazard log: {error}</p>}
      {!events && !error && <p className="muted">Loading…</p>}
      {events && (
        <table className="table" data-testid="hazard-log">
          <thead>
            <tr>
              <th>Time</th>
              <th>Event</th>
              <th>Patient</th>
              <th>Device</th>
              <th>Risk</th>
              <th>Detail</th>
            </tr>
          </thead>
          <tbody>
            {events.map((h) => (
              <tr key={h.id}>
                <td>{formatUtcTime(h.timestamp)}</td>
                <td>{h.event_type}</td>
                <td>{h.patient_id ?? '—'}</td>
                <td>{h.device_id ?? '—'}</td>
                <td>{h.risk_id}</td>
                <td>{h.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}

function AuditLog() {
  const { source } = useWard()
  const [entries, setEntries] = useState<AuditEntry[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [filter, setFilter] = useState({ actor: '', action: '' })
  const [query, setQuery] = useState({ actor: '', action: '' })

  useEffect(() => {
    let cancelled = false
    source
      .audit({ limit: 100, actor: query.actor || undefined, action: query.action || undefined })
      .then((list) => {
        if (!cancelled) {
          setEntries(list)
          setError(null)
        }
      })
      .catch((e: unknown) => !cancelled && setError(errorText(e)))
    return () => {
      cancelled = true
    }
  }, [source, query])

  return (
    <div className="panel">
      <h2>Audit log (ARC-006, REQ-011) — append-only, newest first</h2>
      <form
        className="inline-form"
        aria-label="Filter audit log"
        onSubmit={(e) => {
          e.preventDefault()
          setQuery(filter)
        }}
      >
        <label>
          Actor
          <input value={filter.actor} onChange={(e) => setFilter((f) => ({ ...f, actor: e.target.value }))} />
        </label>
        <label>
          Action
          <input value={filter.action} placeholder="e.g. alarm.ack" onChange={(e) => setFilter((f) => ({ ...f, action: e.target.value }))} />
        </label>
        <button type="submit" className="btn">
          Filter
        </button>
      </form>
      {error && <p role="alert">Could not load the audit log: {error}</p>}
      {entries && (
        <table className="table" data-testid="audit-log">
          <thead>
            <tr>
              <th>Time</th>
              <th>Actor</th>
              <th>Role</th>
              <th>Action</th>
              <th>Resource</th>
              <th>Outcome</th>
              <th>Detail</th>
            </tr>
          </thead>
          <tbody>
            {entries.map((e) => (
              <tr key={e.id} className={e.outcome !== 'OK' ? 'row--warn' : undefined}>
                <td>{formatUtcTime(e.timestamp)}</td>
                <td>{e.actor}</td>
                <td>{e.role ?? '—'}</td>
                <td>{e.action}</td>
                <td>{e.resource}</td>
                <td>{e.outcome}</td>
                <td>{e.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}

/** Hazard log (Doctor, Auditor) and audit log (Auditor). */
export function LogsPage() {
  const { user } = useSession()
  if (!can(user?.role, 'read_hazard_log') && !can(user?.role, 'read_audit_log')) {
    return (
      <section className="panel forbidden" role="alert">
        <h2>403 — Not permitted</h2>
        <p>
          Role <strong>{user?.role}</strong> may not read the hazard or audit log (role permission matrix, REQ-009).
        </p>
      </section>
    )
  }
  return (
    <section>
      <div className="page-head">
        <h1>Logs</h1>
        <span className="muted">{user?.role} · read-only</span>
      </div>
      {can(user?.role, 'read_audit_log') && <AuditLog />}
      {can(user?.role, 'read_hazard_log') && <HazardLog />}
    </section>
  )
}
