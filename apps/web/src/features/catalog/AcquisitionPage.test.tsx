import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import i18n from '../../shared/i18n'
import { AcquisitionPage } from './AcquisitionPage'

function renderPage(initialEntry = '/workspaces/w1/projects/p1/acquisitions') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initialEntry]}>
        <Routes>
          <Route path="/workspaces/:workspaceId/projects/:projectId/acquisitions" element={<AcquisitionPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(async () => {
  await i18n.changeLanguage('en')
  sessionStorage.clear()
})

afterEach(() => {
  cleanup()
  sessionStorage.clear()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('AcquisitionPage', () => {
  it('clears upload-sha256 storage key when cancelling a stored upload session', async () => {
    sessionStorage.setItem(
      'upload:p1',
      JSON.stringify({ id: 'sess-1', offset: 0, expected_size: 10, status: 'open' }),
    )
    sessionStorage.setItem('upload-name:p1', 'sample.csv')
    sessionStorage.setItem('upload-sha256:p1', 'deadbeef')

    const fetchMock = vi.fn().mockImplementation((url: RequestInfo | URL, init?: RequestInit) => {
      const target = String(url)
      if (target.includes('/upload-sessions/sess-1') && init?.method === 'DELETE') {
        return Promise.resolve(new Response(null, { status: 204 }))
      }
      return Promise.resolve(new Response(JSON.stringify({ items: [{ id: 'd1', name: 'Dataset 1' }] }), { status: 200 }))
    })
    vi.stubGlobal('fetch', fetchMock)

    renderPage()
    fireEvent.click(await screen.findByRole('button', { name: 'Cancel upload' }))
    const dialog = await screen.findByRole('alertdialog')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel upload' }))

    await waitFor(() => expect(sessionStorage.getItem('upload:p1')).toBeNull())
    expect(sessionStorage.getItem('upload-name:p1')).toBeNull()
    expect(sessionStorage.getItem('upload-sha256:p1')).toBeNull()
    expect(await screen.findByText(/Upload cancelled/)).toBeInTheDocument()
  })

  it('reads crawl candidate handoff params through router search params', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(new Response(JSON.stringify({ items: [] }), { status: 200 })),
    )
    renderPage('/workspaces/w1/projects/p1/acquisitions?candidate=cand-42&endpoint=https%3A%2F%2Fexample.org%2Fapi')
    expect(await screen.findByText(/cand-42/)).toBeInTheDocument()
    expect(screen.getByLabelText('API endpoint')).toHaveValue('https://example.org/api')
  })
})
