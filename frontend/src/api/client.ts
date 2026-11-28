/**
 * Fetch wrapper for the MediTrace API (A6.3): base `/api` (Vite proxy → backend, prefix
 * removed), bearer token, JSON in/out, errors as {@link ApiError}.
 *
 * A 401 on an authenticated call means the token is missing, invalid or expired: the
 * `onUnauthorized` callback logs the user out (back to the login screen). `POST /auth/login`
 * is sent with `auth: false`, so a wrong password there is an ordinary 401 error.
 */

export class ApiError extends Error {
  readonly status: number
  readonly detail: string

  constructor(status: number, detail: string) {
    super(status === 0 ? detail : `HTTP ${status}: ${detail}`)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

export interface RequestOptions {
  body?: unknown
  query?: Record<string, string | number | undefined | null>
  /** Send the bearer token and treat 401 as "logged out" (default true). */
  auth?: boolean
}

export interface ApiClient {
  request<T>(method: string, path: string, options?: RequestOptions): Promise<T>
  /** Server clock minus browser clock (ms), from the HTTP `Date` header; 0 until known. */
  serverOffsetMs(): number
}

export interface ApiClientOptions {
  baseUrl?: string
  getToken(): string | null
  onUnauthorized(): void
  fetchImpl?: typeof fetch
}

/** FastAPI errors: `{"detail": "text"}` or `{"detail": [{"msg": ...}, ...]}` (422). */
function errorDetail(body: unknown, fallback: string): string {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    const messages = detail.map((d) => (d as { msg?: unknown })?.msg).filter((m): m is string => typeof m === 'string')
    if (messages.length) return messages.join('; ')
  }
  return fallback
}

function buildQuery(query: RequestOptions['query']): string {
  if (!query) return ''
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== '') params.set(key, String(value))
  }
  const text = params.toString()
  return text ? `?${text}` : ''
}

export function createApiClient({ baseUrl = '/api', getToken, onUnauthorized, fetchImpl }: ApiClientOptions): ApiClient {
  let offsetMs = 0
  const doFetch = fetchImpl ?? ((input: RequestInfo | URL, init?: RequestInit) => fetch(input, init))

  async function request<T>(method: string, path: string, { body, query, auth = true }: RequestOptions = {}): Promise<T> {
    const headers: Record<string, string> = { Accept: 'application/json' }
    if (body !== undefined) headers['Content-Type'] = 'application/json'
    const token = auth ? getToken() : null
    if (token) headers.Authorization = `Bearer ${token}`

    let response: Response
    try {
      response = await doFetch(`${baseUrl}${path}${buildQuery(query)}`, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
      })
    } catch {
      throw new ApiError(0, 'backend not reachable (network error)')
    }

    const date = response.headers.get('date')
    if (date) {
      const server = Date.parse(date)
      if (!Number.isNaN(server)) offsetMs = server - Date.now()
    }

    const text = await response.text()
    let parsed: unknown = undefined
    if (text) {
      try {
        parsed = JSON.parse(text)
      } catch {
        parsed = undefined
      }
    }
    if (!response.ok) {
      if (response.status === 401 && auth) onUnauthorized()
      throw new ApiError(response.status, errorDetail(parsed, response.statusText || 'request failed'))
    }
    return parsed as T
  }

  return { request, serverOffsetMs: () => offsetMs }
}
