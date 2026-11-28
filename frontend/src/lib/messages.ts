import { ApiError } from '../api/client'

/** Message for a failed login (REQ-008): 401 wrong credentials, 423 locked, 0 network. */
export function loginErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return 'Invalid username or password.'
    if (error.status === 423) return `Account locked: ${error.detail}. Try again later or ask an administrator.`
    if (error.status === 422) return 'Please enter a valid username and password.'
    if (error.status === 0) return 'The MediTrace backend is not reachable.'
    return `Sign-in failed (${error.message}).`
  }
  return 'Sign-in failed.'
}

/** Server error of `PUT /patients/{id}/thresholds` as a user message (REQ-006). */
export function thresholdsErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 403) return 'Not permitted: only a Doctor may change thresholds (HTTP 403).'
    if (error.status === 422) return `Rejected by the server (HTTP 422): ${error.detail}`
    return `Could not save thresholds: ${error.message}`
  }
  return 'Could not save thresholds.'
}
