import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { loginErrorMessage } from '../lib/messages'
import { homePath } from '../lib/permissions'
import { useSession, useWard } from '../state/contexts'
import { ROLES, type Role } from '../types'

const DEMO_USER: Record<Role, string> = {
  Doctor: 'dr.demo',
  Nurse: 'nurse.demo',
  Admin: 'admin.demo',
  Auditor: 'auditor.demo',
}

/**
 * Sign-in. Live mode: `POST /auth/login` (Argon2, lockout and JWT on the server, REQ-008); the
 * role comes from the token response. Mock mode: no authentication, a demo role switch instead.
 */
export function LoginPage() {
  const { login, mode, notice } = useSession()
  const { sound } = useWard()
  const navigate = useNavigate()
  const live = mode === 'live'
  const [role, setRole] = useState<Role>('Nurse')
  const [username, setUsername] = useState(live ? '' : DEMO_USER.Nurse)
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const chooseRole = (next: Role) => {
    if (username === DEMO_USER[role]) setUsername(DEMO_USER[next])
    setRole(next)
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    sound.unlock() // user gesture: browsers allow audio from now on (REQ-005 audible alert)
    setBusy(true)
    setError(null)
    try {
      const signedIn = await login(username.trim() || (live ? '' : DEMO_USER[role]), password, live ? undefined : role)
      navigate(homePath(signedIn.role))
    } catch (err) {
      setError(loginErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="login">
      <form className="login__card" onSubmit={(e) => void submit(e)} aria-labelledby="login-title">
        <div className="brand brand--dark">
          <span className="brand__mark" aria-hidden="true">
            ♥
          </span>
          MediTrace
        </div>
        <h1 id="login-title">Sign in</h1>
        <p className="muted">Central vital-sign monitor · Ward 3B</p>
        {notice && (
          <p className="login__notice" role="status">
            {notice}
          </p>
        )}

        <label>
          Username
          <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required={live} />
        </label>
        <label>
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            placeholder={live ? '' : 'not checked in mock mode'}
            required={live}
          />
        </label>

        {!live && (
          <fieldset className="roles">
            <legend>Role (mock mode demo switch)</legend>
            {ROLES.map((r) => (
              <label key={r} className={`role ${r === role ? 'role--on' : ''}`}>
                <input type="radio" name="role" value={r} checked={r === role} onChange={() => chooseRole(r)} />
                {r}
              </label>
            ))}
          </fieldset>
        )}

        {error && (
          <p className="login__error" role="alert">
            {error}
          </p>
        )}

        <button type="submit" className="btn btn--primary btn--block" disabled={busy}>
          {busy ? 'Signing in…' : live ? 'Sign in' : `Sign in as ${role}`}
        </button>
        <p className="login__note">
          {live
            ? 'Accounts are locked for 15 minutes after 5 failed attempts. Simulated data, not for clinical use.'
            : 'Mock mode — no real authentication. Simulated data, not for clinical use.'}
        </p>
      </form>
    </div>
  )
}
