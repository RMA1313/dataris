import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { CatalogPage, EntityPage } from './CatalogPages'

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
    expect(await screen.findByRole('alert')).toHaveTextContent('This project or record is unavailable.')
  })
})

describe('transformation editor', () => {
  it('previews against the API and saves a project recipe', async () => {
    const calls: { url: string; init?: RequestInit }[] = []
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      calls.push({ url, init })
      if (url.endsWith('/capabilities')) return Promise.resolve(new Response(JSON.stringify({ can_associate: false, can_update: false, can_read_asset_content: true }), { status: 200 }))
      if (url.includes('/operations?asset_id=')) return Promise.resolve(new Response(JSON.stringify({ items: [] }), { status: 200 }))
      if (url.endsWith('/storage/transfers')) return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }))
      if (url.endsWith('/storage')) return Promise.resolve(new Response(JSON.stringify({ items: [] }), { status: 200 }))
      if (url.endsWith('/transformation-recipes') && init?.method === 'POST') return Promise.resolve(new Response(JSON.stringify({ id: 'recipe-1', revision: 1 }), { status: 201 }))
      if (url.endsWith('/transformation-recipes')) return Promise.resolve(new Response(JSON.stringify({ items: [] }), { status: 200 }))
      if (url.endsWith('/transformations/preview')) return Promise.resolve(new Response(JSON.stringify({ valid: true, errors: [], before: { columns: ['year'], rows: [{ year: '2024' }] }, after: { columns: ['calendar_year'], rows: [{ calendar_year: 2024 }] }, schema: [{ name: 'calendar_year', type: 'int64' }], changes: { added: ['calendar_year'], removed: ['year'], renamed: [{ from: 'year', to: 'calendar_year' }] }, sample: { rows: 1, coverage: 'bounded first-row sample' } }), { status: 200 }))
      if (url.includes('/assets/asset-1/profile')) return Promise.resolve(new Response(JSON.stringify({ discovery: { structures: [{ fields: [{ name: 'year', declared_type: 'int64' }, { name: 'value', declared_type: 'decimal' }] }] }, execution_id: null, completed_at: null, is_current: true }), { status: 200 }))
      return Promise.resolve(new Response(JSON.stringify({ id: 'asset-1', original_filename: 'sample.csv', locations: [{ id: 'location-1', availability: 'available', integrity_status: 'verified' }] }), { status: 200 }))
    }))
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={['/workspaces/workspace/projects/project/catalog/assets/asset-1']}><Routes><Route path="/workspaces/:workspaceId/projects/:projectId/catalog/:kind/:entityId" element={<EntityPage />} /></Routes></MemoryRouter></QueryClientProvider>)
    fireEvent.click(await screen.findByRole('button', { name: 'Transformation' }))
    expect(await screen.findAllByDisplayValue('year')).toHaveLength(2)
    fireEvent.change(screen.getAllByLabelText('Output name')[0], { target: { value: 'calendar_year' } })
    fireEvent.click(screen.getByRole('button', { name: 'Preview' }))
    expect(await screen.findByText(/bounded first-row sample/)).toBeInTheDocument()
    expect(calls.some((call) => call.url.endsWith('/transformations/preview'))).toBe(true)
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Annual years' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save as recipe' }))
    expect(await screen.findByRole('button', { name: 'Save changes' })).toBeInTheDocument()
    expect(calls.some((call) => call.url.endsWith('/transformation-recipes'))).toBe(true)
  })
})
