import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import i18n from '../../shared/i18n'
import { CrawlResultsPage } from './CrawlResultsPage'

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/workspaces/w/projects/p/crawls']}>
        <Routes>
          <Route path="/workspaces/:workspaceId/projects/:projectId/crawls" element={<CrawlResultsPage />} />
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

describe('CrawlResultsPage URL safety', () => {
  it('renders safe external links with noopener noreferrer and blocks unsafe schemes', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            items: [
              {
                id: 'c-safe',
                url: 'https://example.org/report.csv',
                resource_type: 'download',
                title: 'Safe report',
                status_code: 200,
                depth: 1,
                provenance: {},
                selected: false,
                operation_id: 'op-12345678',
                run_status: 'succeeded',
                created_at: '2026-01-01T00:00:00Z',
              },
              {
                id: 'c-evil',
                url: 'javascript:alert(1)',
                resource_type: 'page',
                title: 'Bad link',
                status_code: 200,
                depth: 1,
                provenance: {},
                selected: false,
                operation_id: 'op-87654321',
                run_status: 'succeeded',
                created_at: '2026-01-01T00:00:00Z',
              },
            ],
            limit: 25,
            offset: 0,
            has_more: false,
          }),
          { status: 200 },
        ),
      ),
    )

    renderPage()
    const safeLink = await screen.findByRole('link', { name: 'https://example.org/report.csv' })
    expect(safeLink).toHaveAttribute('rel', 'noopener noreferrer')
    expect(safeLink).toHaveAttribute('target', '_blank')

    expect(screen.queryByRole('link', { name: /javascript:/i })).not.toBeInTheDocument()
    expect(screen.getByText(/Unsupported URL scheme/)).toBeInTheDocument()

    // Open details for unsafe candidate: API handoff link must not appear
    const viewButtons = screen.getAllByRole('button', { name: 'View' })
    fireEvent.click(viewButtons[1]!)
    expect(await screen.findByRole('heading', { name: 'Bad link' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Configure API acquisition' })).not.toBeInTheDocument()
  })
})
