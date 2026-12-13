import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { StatusPage } from './StatusPage'

const sampleStatus = {
  application: { status: 'available' as const, version: '0.1.0' },
  engine: { version: '0.1.0', runtime: 'CPython 3.12' },
  database: { status: 'ready' as const },
  capabilities: { identity_provider: 'configuration_required', project_data_api: false, registry_api: false },
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={client}><StatusPage /></QueryClientProvider>)
}

afterEach(() => vi.restoreAllMocks())

describe('status page', () => {
  it('shows actual status response fields', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(sampleStatus), { status: 200 })))
    renderPage()
    expect(await screen.findByText('System overview')).toBeInTheDocument()
    expect(screen.getByText(/Runtime CPython 3\.12/)).toBeInTheDocument()
    expect(screen.getByText('Connection check passed')).toBeInTheDocument()
    expect(screen.getByText('Identity provider')).toBeInTheDocument()
  })

  it('offers retry when the API cannot be reached', async () => {
    const fetchMock = vi.fn().mockRejectedValue(new TypeError('Failed to fetch'))
    vi.stubGlobal('fetch', fetchMock)
    renderPage()
    expect(await screen.findByText('Application API is unavailable')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /try again/i }))
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })
})
