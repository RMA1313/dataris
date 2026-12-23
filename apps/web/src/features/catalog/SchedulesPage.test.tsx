import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import i18n from '../../shared/i18n'
import { SchedulesPage } from './SchedulesPage'

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/workspaces/w1/projects/p1/schedules']}>
        <Routes>
          <Route path="/workspaces/:workspaceId/projects/:projectId/schedules" element={<SchedulesPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(async () => {
  await i18n.changeLanguage('en')
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('SchedulesPage', () => {
  it('labels delete clearly and requires confirmation before sending DELETE', async () => {
    const fetchMock = vi.fn().mockImplementation((url: RequestInfo | URL, init?: RequestInit) => {
      const target = String(url)
      if (target.endsWith('/history')) {
        return Promise.resolve(new Response(JSON.stringify({ items: [] }), { status: 200 }))
      }
      if (init?.method === 'DELETE') {
        return Promise.resolve(new Response(null, { status: 204 }))
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            items: [
              {
                id: 'sched-1',
                name: 'Hourly feed',
                kind: 'url',
                schedule_type: 'interval',
                schedule_value: '3600',
                timezone: 'UTC',
                enabled: true,
                next_run_at: '2026-01-01T01:00:00Z',
                configuration: {},
              },
            ],
          }),
          { status: 200 },
        ),
      )
    })
    vi.stubGlobal('fetch', fetchMock)

    renderPage()
    expect(await screen.findByText(/Hourly feed/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancel' })).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Delete schedule' }))
    const dialog = await screen.findByRole('alertdialog')
    expect(fetchMock.mock.calls.some((call) => call[1]?.method === 'DELETE')).toBe(false)

    fireEvent.click(within(dialog).getByRole('button', { name: 'Delete schedule' }))
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(
          (call) => String(call[0]).endsWith('/schedules/sched-1') && call[1]?.method === 'DELETE',
        ),
      ).toBe(true),
    )
  })
})
