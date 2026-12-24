import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { CatalogPage, EntityPage } from './CatalogPages'
import type { Operation } from '../operations/operations-api'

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

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

const emptyOperationList = { items: [], limit: 50, offset: 0, has_more: false }

function makeOperation(overrides: Partial<Operation> = {}): Operation {
  return {
    operation_id: 'op-silver-1',
    project_id: 'project',
    type: 'silver',
    status: 'failed',
    cancellation_requested: false,
    cancellation_requested_at: null,
    status_label: 'Failed',
    status_label_key: 'operation.failed',
    attempt: 1,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:01:00Z',
    dispatch_handed_off_at: null,
    execution_started_at: null,
    execution_completed_at: null,
    airflow_run_id: 'run-silver-1',
    execution_id: null,
    result: null,
    output_asset_ids: [],
    failure: {},
    current_checkpoint: null,
    attempt_history: [],
    progress: null,
    progress_known: false,
    checkpoint_available: false,
    checkpoint_eligible: false,
    recovery_eligible: false,
    available_actions: [],
    quota_reservation_state: null,
    resume_eligible: false,
    restart_reason: null,
    ...overrides,
  }
}

function renderAssetEntity() {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/workspaces/workspace/projects/project/catalog/assets/asset-1']}>
        <Routes>
          <Route path="/workspaces/:workspaceId/projects/:projectId/catalog/:kind/:entityId" element={<EntityPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

function mockAssetFetch(options: {
  operationsResponse?: () => Promise<Response>
  onCall?: (url: string, init?: RequestInit) => void
} = {}) {
  vi.stubGlobal('fetch', vi.fn().mockImplementation((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    options.onCall?.(url, init)
    if (url.endsWith('/capabilities')) return Promise.resolve(new Response(JSON.stringify({ can_associate: false, can_update: false, can_read_asset_content: true }), { status: 200 }))
    if (url.includes('/operations?asset_id=')) return Promise.resolve(new Response(JSON.stringify(emptyOperationList), { status: 200 }))
    if (url.endsWith('/operations')) {
      return options.operationsResponse
        ? options.operationsResponse()
        : Promise.resolve(new Response(JSON.stringify(emptyOperationList), { status: 200 }))
    }
    if (url.endsWith('/storage/transfers')) return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }))
    if (url.endsWith('/storage')) return Promise.resolve(new Response(JSON.stringify({ items: [] }), { status: 200 }))
    if (url.endsWith('/transformations/assets')) return Promise.resolve(new Response(JSON.stringify({ items: [] }), { status: 200 }))
    if (url.endsWith('/transformation-recipes') && init?.method === 'POST') return Promise.resolve(new Response(JSON.stringify({ id: 'recipe-1', revision: 1 }), { status: 201 }))
    if (url.endsWith('/transformation-recipes')) return Promise.resolve(new Response(JSON.stringify({ items: [] }), { status: 200 }))
    if (url.endsWith('/transformations/preview')) return Promise.resolve(new Response(JSON.stringify({ valid: true, errors: [], before: { columns: ['year'], rows: [{ year: '2024' }] }, after: { columns: ['calendar_year'], rows: [{ calendar_year: 2024 }] }, schema: [{ name: 'calendar_year', type: 'int64' }], changes: { added: ['calendar_year'], removed: ['year'], renamed: [{ from: 'year', to: 'calendar_year' }] }, sample: { rows: 1, coverage: 'bounded first-row sample' } }), { status: 200 }))
    if (url.includes('/assets/asset-1/profile')) return Promise.resolve(new Response(JSON.stringify({ discovery: { structures: [{ fields: [{ name: 'year', declared_type: 'int64' }, { name: 'value', declared_type: 'decimal' }] }] }, execution_id: null, completed_at: null, is_current: true }), { status: 200 }))
    return Promise.resolve(new Response(JSON.stringify({ id: 'asset-1', original_filename: 'sample.csv', locations: [{ id: 'location-1', availability: 'available', integrity_status: 'verified' }] }), { status: 200 }))
  }))
}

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
    mockAssetFetch({ onCall: (url, init) => calls.push({ url, init }) })
    renderAssetEntity()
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

  it('renders loading state safely before operations resolve', async () => {
    let resolveOps!: (response: Response) => void
    mockAssetFetch({
      operationsResponse: () => new Promise<Response>((resolve) => { resolveOps = resolve }),
    })
    renderAssetEntity()
    fireEvent.click(await screen.findByRole('button', { name: 'Transformation' }))
    expect(await screen.findByText('Loading operations…')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    resolveOps(new Response(JSON.stringify(emptyOperationList), { status: 200 }))
    expect(await screen.findByRole('heading', { name: 'Silver execution' })).toBeInTheDocument()
  })

  it('handles a valid empty operations list without errors', async () => {
    mockAssetFetch({
      operationsResponse: () => Promise.resolve(new Response(JSON.stringify(emptyOperationList), { status: 200 })),
    })
    renderAssetEntity()
    fireEvent.click(await screen.findByRole('button', { name: 'Transformation' }))
    expect(await screen.findByRole('heading', { name: 'Silver execution' })).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Operation details' })).not.toBeInTheDocument()
  })

  it('renders only silver operations from a valid populated list', async () => {
    const silverOp = makeOperation({
      operation_id: 'op-silver-1',
      type: 'silver',
      status: 'failed',
      output_asset_ids: ['out-asset-9'],
      failure: { category: 'transform_error' },
    })
    const bronzeOp = makeOperation({
      operation_id: 'op-bronze-2',
      type: 'bronze',
      status: 'succeeded',
    })
    mockAssetFetch({
      operationsResponse: () => Promise.resolve(new Response(JSON.stringify({
        items: [silverOp, bronzeOp],
        limit: 50,
        offset: 0,
        has_more: false,
      }), { status: 200 })),
    })
    renderAssetEntity()
    fireEvent.click(await screen.findByRole('button', { name: 'Transformation' }))
    expect(await screen.findByRole('link', { name: 'Operation details' })).toHaveAttribute(
      'href',
      '/workspaces/workspace/projects/project/operations/op-silver-1',
    )
    expect(screen.getByRole('link', { name: /out-asset-9/ })).toHaveAttribute(
      'href',
      '/workspaces/workspace/projects/project/catalog/assets/out-asset-9',
    )
    expect(screen.getByText('Recipe execution failed.')).toBeInTheDocument()
    expect(screen.queryByText('succeeded')).not.toBeInTheDocument()
  })

  it('shows an error alert when the operations request fails', async () => {
    mockAssetFetch({
      operationsResponse: () => Promise.resolve(new Response(JSON.stringify({ error: { code: 'internal_error' } }), { status: 500 })),
    })
    renderAssetEntity()
    fireEvent.click(await screen.findByRole('button', { name: 'Transformation' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The operation request could not be completed. Try again.')
    expect(screen.getByRole('button', { name: 'Preview' })).toBeInTheDocument()
  })

  it('shows an error alert for a malformed operations object missing items', async () => {
    mockAssetFetch({
      operationsResponse: () => Promise.resolve(new Response(JSON.stringify({ id: 'asset-1', original_filename: 'sample.csv', locations: [] }), { status: 200 })),
    })
    renderAssetEntity()
    fireEvent.click(await screen.findByRole('button', { name: 'Transformation' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The request could not be completed.')
  })

  it('shows an error alert for an operations response missing pagination envelope fields', async () => {
    mockAssetFetch({
      operationsResponse: () => Promise.resolve(new Response(JSON.stringify({ items: [] }), { status: 200 })),
    })
    renderAssetEntity()
    fireEvent.click(await screen.findByRole('button', { name: 'Transformation' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The request could not be completed.')
  })
})
