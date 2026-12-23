import i18n from '../i18n'

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

const MUTATION_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])

/**
 * Reads the current CSRF cookie value set by the backend.
 * Single authoritative reader for all API requests.
 */
export function getCsrfToken(): string {
  if (typeof document === 'undefined') return ''
  const entry = document.cookie
    .split('; ')
    .find((part) => part.startsWith('dataris_csrf='))
  if (!entry) return ''
  const raw = entry.split('=').slice(1).join('=')
  try {
    return decodeURIComponent(raw)
  } catch {
    return raw
  }
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

export function isItemsEnvelope<T>(
  value: unknown,
  itemGuard?: (item: unknown) => item is T,
): value is { items: T[] } {
  if (!isRecord(value) || !Array.isArray(value.items)) return false
  return itemGuard ? value.items.every(itemGuard) : true
}

export function isPaginatedEnvelope<T>(
  value: unknown,
  itemGuard?: (item: unknown) => item is T,
): value is { items: T[]; limit: number; offset: number; has_more: boolean } {
  if (!isRecord(value)) return false
  if (
    !Array.isArray(value.items) ||
    typeof value.limit !== 'number' ||
    typeof value.offset !== 'number' ||
    typeof value.has_more !== 'boolean'
  ) {
    return false
  }
  return itemGuard ? value.items.every(itemGuard) : true
}

export function isTotalPaginatedEnvelope<T>(
  value: unknown,
  itemGuard?: (item: unknown) => item is T,
): value is { items: T[]; total: number; limit: number; offset: number } {
  if (!isRecord(value)) return false
  if (
    !Array.isArray(value.items) ||
    typeof value.total !== 'number' ||
    typeof value.limit !== 'number' ||
    typeof value.offset !== 'number'
  ) {
    return false
  }
  return itemGuard ? value.items.every(itemGuard) : true
}

function localizedStatusMessage(status: number): { code: string; message: string } {
  if (status === 401) {
    return { code: 'unauthenticated', message: i18n.t('apiErrors.unauthenticated') }
  }
  if (status === 403) {
    return { code: 'forbidden', message: i18n.t('apiErrors.forbidden') }
  }
  if (status === 404) {
    return { code: 'not_found', message: i18n.t('apiErrors.not_found') }
  }
  if (status === 409) {
    return { code: 'conflict', message: i18n.t('apiErrors.conflict') }
  }
  return { code: 'unavailable', message: i18n.t('apiErrors.unavailable') }
}

async function parseErrorEnvelope(response: Response): Promise<{ code: string; message: string }> {
  const fallback = localizedStatusMessage(response.status)
  try {
    const data: unknown = await response.json()
    if (isRecord(data) && isRecord(data.error)) {
      const code = typeof data.error.code === 'string' ? data.error.code : fallback.code
      return { code, message: fallback.message }
    }
  } catch {
    // Non-JSON error bodies fall back to status-mapped localized messages.
  }
  return fallback
}

export type ApiRequestInit = RequestInit & {
  validate?: (value: unknown) => boolean
  statusMessages?: Partial<Record<number, string>>
  allowEmpty?: boolean
}

/**
 * Shared same-origin API helper preserving cookie sessions, X-CSRF-Token headers,
 * status-mapped localized errors, and optional runtime payload validation.
 */
export async function apiRequest<T>(path: string, init?: ApiRequestInit): Promise<T> {
  const { validate, statusMessages, allowEmpty, ...fetchInit } = init ?? {}
  const method = (fetchInit.method ?? 'GET').toUpperCase()
  const isFormData = typeof FormData !== 'undefined' && fetchInit.body instanceof FormData
  const isJsonBody = typeof fetchInit.body === 'string'
  const csrf = MUTATION_METHODS.has(method) ? getCsrfToken() : ''

  const headers = new Headers(fetchInit.headers)
  if (!headers.has('Accept')) headers.set('Accept', 'application/json')
  if (isJsonBody && !isFormData && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  if (csrf && !headers.has('X-CSRF-Token')) {
    headers.set('X-CSRF-Token', csrf)
  }

  const response = await fetch(`/api/v1${path}`, {
    credentials: 'same-origin',
    ...fetchInit,
    method,
    headers,
  })

  if (!response.ok) {
    const { code, message } = await parseErrorEnvelope(response)
    throw new ApiError(response.status, code, statusMessages?.[response.status] ?? message)
  }

  if (response.status === 204 || allowEmpty) {
    return undefined as T
  }

  let payload: unknown
  try {
    payload = await response.json()
  } catch {
    throw new ApiError(response.status, 'invalid_response', i18n.t('apiErrors.invalid_response'))
  }

  if (validate && !validate(payload)) {
    throw new ApiError(response.status, 'invalid_response', i18n.t('apiErrors.invalid_response'))
  }

  return payload as T
}
