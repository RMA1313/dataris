import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import i18n from '../../shared/i18n'
import { ProjectStoragePage } from './ProjectStoragePage'

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/workspaces/w1/projects/p1/storage']}>
        <Routes>
          <Route path="/workspaces/:workspaceId/projects/:projectId/storage" element={<ProjectStoragePage />} />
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

describe('ProjectStoragePage', () => {
  it('keeps permit and destination selections independent and confirms destructive recovery', async () => {
    const fetchMock = vi.fn().mockImplementation((url: RequestInfo | URL, init?: RequestInit) => {
      const target = String(url)
      if (target.endsWith('/storage/registered')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              items: [
                { id: 'root-unpermitted', type: 'local_filesystem', role: 'preserved_data', selected_for: null, enabled: true, capabilities: { mode: 'direct', read_only: false } },
                { id: 'root-permitted', type: 'local_filesystem', role: 'preserved_data', selected_for: null, enabled: true, capabilities: { mode: 'direct', read_only: false } },
              ],
            }),
            { status: 200 },
          ),
        )
      }
      if (target.endsWith('/storage/quota')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              quota_bytes: 1000,
              committed_bytes: 100,
              reserved_bytes: 0,
              available_bytes: 900,
              operation_limit_bytes: 500,
              temporary_limit_bytes: 200,
            }),
            { status: 200 },
          ),
        )
      }
      if (target.endsWith('/storage/recovery') && init?.method === 'POST') {
        return Promise.resolve(new Response(JSON.stringify({ reconciled: 0 }), { status: 200 }))
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            items: [
              { id: 'root-permitted', type: 'local_filesystem', role: 'preserved_data', selected_for: null, capabilities: { mode: 'direct', read_only: false, direct_read: true, range_read: true, conditional_create: true } },
            ],
          }),
          { status: 200 },
        ),
      )
    })
    vi.stubGlobal('fetch', fetchMock)

    renderPage()
    const permitSelect = await screen.findByLabelText('Registered storage location')
    const destSelect = await screen.findByLabelText('Permitted location')

    fireEvent.change(permitSelect, { target: { value: 'root-unpermitted' } })
    expect(permitSelect).toHaveValue('root-unpermitted')
    expect(destSelect).toHaveValue('')

    fireEvent.change(destSelect, { target: { value: 'root-permitted' } })
    expect(permitSelect).toHaveValue('root-unpermitted')
    expect(destSelect).toHaveValue('root-permitted')

    // Changing purpose resets destination selection without affecting permit selection
    fireEvent.change(screen.getByLabelText('Purpose'), { target: { value: 'bronze_outputs' } })
    expect(destSelect).toHaveValue('')
    expect(permitSelect).toHaveValue('root-unpermitted')

    // Destructive reconcile requires confirmation dialog
    fireEvent.click(screen.getByRole('button', { name: 'Reconcile confirmed abandoned operations' }))
    const dialog = await screen.findByRole('alertdialog')
    expect(fetchMock.mock.calls.some((call) => String(call[0]).endsWith('/recovery'))).toBe(false)
    fireEvent.click(within(dialog).getByRole('button', { name: 'Reconcile confirmed abandoned operations' }))
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(
          (call) => String(call[0]).endsWith('/recovery') && call[1]?.method === 'POST',
        ),
      ).toBe(true),
    )
  })
})
