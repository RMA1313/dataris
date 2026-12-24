import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../i18n'
import {
  ApiError,
  apiRequest,
  getCsrfToken,
  isItemsEnvelope,
  isPaginatedEnvelope,
  isTotalPaginatedEnvelope,
} from './http'

beforeEach(async () => {
  await i18n.changeLanguage('en')
  document.cookie = 'dataris_csrf=; max-age=0; path=/'
})

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('getCsrfToken', () => {
  it('decodes the dataris_csrf cookie and returns empty string when absent', () => {
    expect(getCsrfToken()).toBe('')
    document.cookie = 'other=1; path=/'
    document.cookie = 'dataris_csrf=tok%3D123; path=/'
    expect(getCsrfToken()).toBe('tok=123')
  })
})

describe('apiRequest', () => {
  it('attaches X-CSRF-Token and JSON Content-Type on mutations only', async () => {
    document.cookie = 'dataris_csrf=secret-csrf; path=/'
    const fetchMock = vi.fn().mockImplementation(() =>
      Promise.resolve(new Response(JSON.stringify({ ok: true }), { status: 200 })),
    )
    vi.stubGlobal('fetch', fetchMock)

    await apiRequest('/items')
    const getHeaders = new Headers((fetchMock.mock.calls[0]?.[1] as RequestInit).headers)
    expect(getHeaders.get('X-CSRF-Token')).toBeNull()
    expect(getHeaders.get('Content-Type')).toBeNull()

    await apiRequest('/items', { method: 'POST', body: JSON.stringify({ name: 'a' }) })
    const postHeaders = new Headers((fetchMock.mock.calls[1]?.[1] as RequestInit).headers)
    expect(postHeaders.get('X-CSRF-Token')).toBe('secret-csrf')
    expect(postHeaders.get('Content-Type')).toBe('application/json')

    const form = new FormData()
    form.set('file', 'abc')
    await apiRequest('/upload', { method: 'POST', body: form })
    const formHeaders = new Headers((fetchMock.mock.calls[2]?.[1] as RequestInit).headers)
    expect(formHeaders.get('X-CSRF-Token')).toBe('secret-csrf')
    expect(formHeaders.get('Content-Type')).toBeNull()
  })

  it('normalizes status errors and respects statusMessages overrides', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn()
        .mockResolvedValueOnce(new Response(JSON.stringify({ error: { code: 'denied' } }), { status: 403 }))
        .mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'nope' }), { status: 403 })),
    )

    await expect(apiRequest('/x')).rejects.toMatchObject({
      name: 'ApiError',
      status: 403,
      code: 'denied',
      message: 'You do not have permission to perform this action.',
    })

    await expect(
      apiRequest('/y', { statusMessages: { 403: 'Custom forbidden message.' } }),
    ).rejects.toMatchObject({
      status: 403,
      message: 'Custom forbidden message.',
    })
  })

  it('rejects malformed payloads when validate fails and handles 204 responses', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn()
        .mockResolvedValueOnce(new Response(JSON.stringify({ wrong: true }), { status: 200 }))
        .mockResolvedValueOnce(new Response(null, { status: 204 })),
    )

    await expect(apiRequest('/items', { validate: isItemsEnvelope })).rejects.toBeInstanceOf(ApiError)
    await expect(apiRequest('/items/1', { method: 'DELETE' })).resolves.toBeUndefined()
  })
})

describe('envelope guards', () => {
  it('validates items, paginated, and total paginated envelopes', () => {
    expect(isItemsEnvelope({ items: [] })).toBe(true)
    expect(isItemsEnvelope({})).toBe(false)
    expect(isPaginatedEnvelope({ items: [], limit: 20, offset: 0, has_more: false })).toBe(true)
    expect(isPaginatedEnvelope({ items: [] })).toBe(false)
    expect(isTotalPaginatedEnvelope({ items: [], total: 0, limit: 50, offset: 0 })).toBe(true)
    expect(isTotalPaginatedEnvelope({ items: [], limit: 50, offset: 0 })).toBe(false)
  })
})
