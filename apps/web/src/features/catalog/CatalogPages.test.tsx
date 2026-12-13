import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { CatalogPage } from './CatalogPages'

function renderCatalog() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/workspaces/workspace/projects/project/catalog/datasets']}>
        <Routes><Route path="/workspaces/:workspaceId/projects/:projectId/catalog/:kind" element={<CatalogPage />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

afterEach(() => vi.restoreAllMocks())

describe('catalog list', () => {
  it('renders canonical records returned by the project catalog API', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({
      items: [{ id: 'dataset-1', name: 'Retained synthetic dataset', description: 'Persisted pilot' }],
      total: 1,
      limit: 50,
      offset: 0,
    }), { status: 200 })))
    renderCatalog()
    expect(await screen.findByRole('link', { name: 'Open' })).toHaveAttribute('href', '/workspaces/workspace/projects/project/catalog/datasets/dataset-1')
    expect(screen.getByText('Retained synthetic dataset')).toBeInTheDocument()
    expect(screen.getByText('Persisted pilot')).toBeInTheDocument()
  })

  it('preserves access denied errors from the API', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: { code: 'not_found' } }), { status: 404 })))
    renderCatalog()
    expect(await screen.findByRole('alert')).toHaveTextContent('This project or catalog record is unavailable.')
  })
})
