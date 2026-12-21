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
  it('edits a local draft and resets it without sending a transformation request', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation((input: RequestInfo | URL) => {
      const url = String(input)
      if (url.endsWith('/capabilities')) return Promise.resolve(new Response(JSON.stringify({ can_associate: false, can_update: false, can_read_asset_content: true }), { status: 200 }))
      if (url.includes('/operations?asset_id=')) return Promise.resolve(new Response(JSON.stringify({ items: [] }), { status: 200 }))
      if (url.endsWith('/storage/transfers')) return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }))
      if (url.endsWith('/storage')) return Promise.resolve(new Response(JSON.stringify({ items: [] }), { status: 200 }))
      if (url.includes('/assets/asset-1/profile')) return Promise.resolve(new Response(JSON.stringify({ discovery: { structures: [{ fields: [{ name: 'year', declared_type: 'int64' }, { name: 'value', declared_type: 'decimal' }] }] }, execution_id: null, completed_at: null, is_current: true }), { status: 200 }))
      return Promise.resolve(new Response(JSON.stringify({ id: 'asset-1', original_filename: 'sample.csv', locations: [] }), { status: 200 }))
    }))
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={['/workspaces/workspace/projects/project/catalog/assets/asset-1']}><Routes><Route path="/workspaces/:workspaceId/projects/:projectId/catalog/:kind/:entityId" element={<EntityPage />} /></Routes></MemoryRouter></QueryClientProvider>)
    fireEvent.click(await screen.findByRole('button', { name: 'Transformation' }))
    expect(await screen.findByDisplayValue('year')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Output name year'), { target: { value: 'calendar_year' } })
    fireEvent.change(screen.getByLabelText('Target type year'), { target: { value: 'string' } })
    fireEvent.change(screen.getByLabelText('Step type'), { target: { value: 'trim' } })
    fireEvent.change(screen.getByLabelText('Column'), { target: { value: 'year' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add step' }))
    expect(screen.getByText('calendar_year')).toBeInTheDocument()
    expect(screen.getByText('Local draft · held in this page only · no execution or persistence')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Reset changes' }))
    expect(screen.getByLabelText('Output name year')).toHaveValue('year')
    expect(screen.queryByText('trim')).not.toBeInTheDocument()
    expect(vi.mocked(fetch)).not.toHaveBeenCalledWith(expect.stringContaining('/transformations'), expect.anything())
  })
})
