import { EventEmitter } from 'node:events'
import type { IncomingMessage, ServerResponse } from 'node:http'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { resolveRuntimeMode } from '../../runtime-mode.ts'
import { createMockApiHandler } from '../../mock-api.ts'
import i18n from './i18n'
import { PreviewBadge } from './ui/PreviewBadge'

function invokeHandler(
  handler: ReturnType<typeof createMockApiHandler>,
  method: string,
  url: string,
  body?: unknown,
): Promise<{ status: number; headers: Record<string, string>; json: unknown; nextCalled: boolean }> {
  return new Promise((resolve) => {
    const req = new EventEmitter() as IncomingMessage
    req.method = method
    req.url = url

    let status = 200
    const headers: Record<string, string> = {}
    const chunks: string[] = []
    let nextCalled = false

    const res = {
      writeHead(code: number, hdrs?: Record<string, string>) {
        status = code
        if (hdrs) Object.assign(headers, hdrs)
        return this
      },
      end(data?: string) {
        if (data) chunks.push(data)
        const raw = chunks.join('')
        let json: unknown
        try {
          json = raw ? JSON.parse(raw) : null
        } catch {
          json = raw
        }
        resolve({ status, headers, json, nextCalled })
      },
    } as unknown as ServerResponse

    const promise = handler(req, res, () => {
      nextCalled = true
      resolve({ status: 0, headers: {}, json: null, nextCalled })
    })

    queueMicrotask(() => {
      if (body !== undefined) {
        req.emit('data', Buffer.from(JSON.stringify(body)))
      }
      req.emit('end')
    })

    void promise
  })
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('resolveRuntimeMode', () => {
  it('enables preview mode only when DATARIS_PREVIEW_MODE=true during serve', () => {
    const result = resolveRuntimeMode({
      command: 'serve',
      mode: 'development',
      env: { DATARIS_PREVIEW_MODE: 'true' },
    })
    expect(result).toEqual({
      runtimeMode: 'preview',
      apiOrigin: undefined,
      proxyTarget: undefined,
      enableMockApi: true,
    })
  })

  it('defaults to connected mode without mocks when DATARIS_API_ORIGIN is unset', () => {
    const devResult = resolveRuntimeMode({
      command: 'serve',
      mode: 'development',
      isPreview: false,
      env: {},
    })
    expect(devResult.runtimeMode).toBe('connected')
    expect(devResult.enableMockApi).toBe(false)
    expect(devResult.proxyTarget).toBe('http://127.0.0.1:8000')

    const previewServerResult = resolveRuntimeMode({
      command: 'serve',
      mode: 'production',
      isPreview: true,
      env: { DATARIS_PREVIEW_MODE: 'false' },
    })
    expect(previewServerResult.runtimeMode).toBe('connected')
    expect(previewServerResult.enableMockApi).toBe(false)
    expect(previewServerResult.proxyTarget).toBeUndefined()
  })

  it('uses explicit DATARIS_API_ORIGIN in connected mode', () => {
    const result = resolveRuntimeMode({
      command: 'serve',
      mode: 'production',
      isPreview: true,
      env: { DATARIS_API_ORIGIN: 'https://api.example.invalid/v1' },
    })
    expect(result).toEqual({
      runtimeMode: 'connected',
      apiOrigin: 'https://api.example.invalid',
      proxyTarget: 'https://api.example.invalid',
      enableMockApi: false,
    })
  })

  it('rejects DATARIS_PREVIEW_MODE=true during production builds', () => {
    expect(() =>
      resolveRuntimeMode({
        command: 'build',
        mode: 'production',
        env: { DATARIS_PREVIEW_MODE: 'true' },
      }),
    ).toThrow(/production build/i)
  })

  it('rejects conflicting DATARIS_PREVIEW_MODE=true with DATARIS_API_ORIGIN', () => {
    expect(() =>
      resolveRuntimeMode({
        command: 'serve',
        mode: 'development',
        env: {
          DATARIS_PREVIEW_MODE: 'true',
          DATARIS_API_ORIGIN: 'http://127.0.0.1:8000',
        },
      }),
    ).toThrow(/conflicting/i)
  })

  it('rejects invalid DATARIS_PREVIEW_MODE values and invalid API origins', () => {
    expect(() =>
      resolveRuntimeMode({
        command: 'serve',
        mode: 'development',
        env: { DATARIS_PREVIEW_MODE: 'maybe' },
      }),
    ).toThrow(/invalid dataris_preview_mode/i)

    expect(() =>
      resolveRuntimeMode({
        command: 'serve',
        mode: 'development',
        env: { DATARIS_API_ORIGIN: 'ftp://api.example.invalid' },
      }),
    ).toThrow(/protocol/i)
  })
})

describe('mock API OpenAPI alignment', () => {
  const ws = '11111111-1111-4111-8111-111111111111'
  const proj = '22222222-2222-4222-8222-222222222222'
  const ds = '33333333-3333-4333-8333-333333333333'
  const asset = '55555555-5555-4555-8555-555555555555'

  it('marks preview status transparently and returns LogoutResponse 200', async () => {
    const handler = createMockApiHandler()
    const statusRes = await invokeHandler(handler, 'GET', '/api/v1/status')
    expect(statusRes.status).toBe(200)
    expect(statusRes.headers['X-Dataris-Preview']).toBe('true')
    expect(statusRes.json).toMatchObject({
      application: { status: 'available', version: '0.1.0-preview' },
      database: { status: 'unavailable' },
    })

    const logoutRes = await invokeHandler(handler, 'POST', '/api/v1/auth/logout')
    expect(logoutRes.status).toBe(200)
    expect(logoutRes.json).toEqual({ status: 'logged_out' })
  })

  it('returns OpenAPI-aligned preview, evidence, and operation fixture shapes', async () => {
    const handler = createMockApiHandler()
    const previewRes = await invokeHandler(
      handler,
      'GET',
      `/api/v1/workspaces/${ws}/projects/${proj}/catalog/assets/${asset}/preview`,
    )
    expect(previewRes.status).toBe(200)
    expect(previewRes.json).toMatchObject({ state: 'available', truncated: true })

    const evidenceRes = await invokeHandler(
      handler,
      'GET',
      `/api/v1/workspaces/${ws}/projects/${proj}/catalog/datasets/${ds}/evidence`,
    )
    expect(evidenceRes.status).toBe(200)
    expect(evidenceRes.json).toMatchObject({
      schema: { state: 'available' },
      profiling: { state: 'unavailable', items: [] },
      quality: { state: 'unavailable', items: [] },
      acceptance: { state: 'unavailable', items: [] },
    })

    const opsRes = await invokeHandler(
      handler,
      'GET',
      `/api/v1/workspaces/${ws}/projects/${proj}/operations`,
    )
    expect(opsRes.status).toBe(200)
    const ops = opsRes.json as { items: Record<string, unknown>[]; has_more: boolean }
    expect(ops.has_more).toBe(false)
    expect(ops.items[0]).toMatchObject({
      status: 'failed',
      execution_id: null,
      progress: null,
      progress_known: false,
    })
  })

  it('preserves gated 501/503 responses and returns structured errors for invalid or unknown routes', async () => {
    const handler = createMockApiHandler()

    const urlGate = await invokeHandler(
      handler,
      'POST',
      `/api/v1/workspaces/${ws}/projects/${proj}/acquisitions/url`,
      {},
    )
    expect(urlGate.status).toBe(501)
    expect(urlGate.json).toEqual({
      error: { code: 'request_error', message: 'network_acquisition_unavailable' },
    })

    const crawlGate = await invokeHandler(
      handler,
      'POST',
      `/api/v1/workspaces/${ws}/projects/${proj}/operations/crawls`,
      {},
    )
    expect(crawlGate.status).toBe(503)
    expect(crawlGate.json).toEqual({
      error: { code: 'request_error', message: 'Crawl submission is unavailable' },
    })

    const bronzeRes = await invokeHandler(
      handler,
      'POST',
      `/api/v1/workspaces/${ws}/projects/${proj}/operations/bronze`,
      { asset_id: asset },
    )
    expect(bronzeRes.status).toBe(501)

    const validationRes = await invokeHandler(handler, 'POST', '/api/v1/workspaces', { name: '' })
    expect(validationRes.status).toBe(422)
    expect(validationRes.json).toEqual({
      error: { code: 'invalid_request', message: 'Request validation failed' },
    })

    const missingRes = await invokeHandler(handler, 'GET', '/api/v1/does-not-exist')
    expect(missingRes.status).toBe(404)
    expect(missingRes.json).toMatchObject({ error: { code: 'not_found' } })
  })
})

describe('PreviewBadge', () => {
  it('renders nothing in connected mode', () => {
    vi.stubGlobal('__DATARIS_PREVIEW_MODE__', false)
    const { container } = render(<PreviewBadge />)
    expect(container).toBeEmptyDOMElement()
  })

  it('renders bilingual label and accessible explanation in preview mode', async () => {
    vi.stubGlobal('__DATARIS_PREVIEW_MODE__', true)
    await i18n.changeLanguage('en')
    const { rerender } = render(<PreviewBadge />)
    const badgeEn = screen.getByRole('note')
    expect(badgeEn).toHaveTextContent('Preview environment; sample data.')
    expect(badgeEn).toHaveAttribute(
      'aria-label',
      'Preview environment; sample data. This environment is not connected to an operational system.',
    )

    await i18n.changeLanguage('fa')
    rerender(<PreviewBadge />)
    const badgeFa = screen.getByRole('note')
    expect(badgeFa).toHaveTextContent('محیط پیش‌نمایش؛ داده‌ها نمونه‌اند.')
    expect(badgeFa).toHaveAttribute(
      'aria-label',
      'محیط پیش‌نمایش؛ داده‌ها نمونه‌اند. این محیط به سامانه عملیاتی متصل نیست.',
    )
  })
})
