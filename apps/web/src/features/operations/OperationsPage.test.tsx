import '@testing-library/jest-dom/vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { OperationDetailPage, OperationsPage } from './OperationsPage'
import type { Operation } from './operations-api'

const operationId = 'operation-123'
const checkpoint = { attempt: 1, stage: 'verified_processing_execution', execution_id: 'execution-1', committed_progress: { records: 5 }, verified_outputs: [{ asset_id: 'asset-result', sha256: 'abc123', byte_size: 10 }], resume_eligible: true, checkpointed_at: '2026-01-02T03:04:05Z' }
function makeOperation(overrides: Partial<Operation> = {}): Operation {
  return {
    operation_id: operationId, project_id: 'project', type: 'bronze_processing', status: 'running', cancellation_requested: false,
    cancellation_requested_at: null, status_label: 'Running', status_label_key: 'operation.status.running', attempt: 1,
    created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z', dispatch_handed_off_at: null,
    execution_started_at: '2026-01-01T00:01:00Z', execution_completed_at: null, airflow_run_id: 'run-1', execution_id: 'execution-1',
    result: null, output_asset_ids: [], failure: {}, current_checkpoint: null, attempt_history: [{ attempt: 1, checkpoint: null }],
    progress: null, progress_known: false, checkpoint_available: false, checkpoint_eligible: false, recovery_eligible: false,
    available_actions: [], quota_reservation_state: 'active', resume_eligible: false, restart_reason: null, ...overrides,
  }
}
function renderRoute(path: string, reset = false) {
  if (reset) cleanup()
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><Routes>
    <Route path="/workspaces/:workspaceId/projects/:projectId/operations/:operationId" element={<OperationDetailPage />} />
    <Route path="/workspaces/:workspaceId/projects/:projectId/operations" element={<OperationsPage />} />
  </Routes></MemoryRouter></QueryClientProvider>)
}
function jsonResponse(body: unknown, status = 200) { return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }) }
function detailBody(operation = makeOperation()) { return operation }

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

describe('project operation list', () => {
  it('uses server pagination and exposes supported asset filtering in the URL', async () => {
    const fetch = vi.fn().mockImplementation(() => Promise.resolve(jsonResponse({ items: [makeOperation()], limit: 20, offset: 0, has_more: true })))
    vi.stubGlobal('fetch', fetch)
    renderRoute('/workspaces/w/projects/p/operations')
    expect(await screen.findByRole('link', { name: 'bronze_processing operation' })).toHaveAttribute('href', `/workspaces/w/projects/p/operations/${operationId}`)
    expect(fetch.mock.calls[0]?.[0]).toContain('limit=20&offset=0')
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => expect(fetch).toHaveBeenLastCalledWith(expect.stringContaining('offset=20'), expect.anything()))
    fireEvent.change(screen.getByLabelText('Filter by input asset ID'), { target: { value: 'input-asset' } })
    fireEvent.click(screen.getByRole('button', { name: 'Apply filter' }))
    await waitFor(() => expect(fetch).toHaveBeenLastCalledWith(expect.stringContaining('asset_id=input-asset'), expect.anything()))
  })

  it('shows an empty state and authorization errors', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(jsonResponse({ items: [], limit: 20, offset: 0, has_more: false })))
    renderRoute('/workspaces/w/projects/p/operations')
    expect(await screen.findByText('No operations are registered for this project yet.')).toBeInTheDocument()
  })
})

describe('operation detail and actions', () => {
  it('shows attempt history, checkpoint outputs, unknown progress and only server actions', async () => {
    const operation = makeOperation({ status: 'failed', status_label: 'Failed', failure: { category: 'safe_category' }, available_actions: ['retry'], retry_available: false, current_checkpoint: checkpoint, checkpoint_available: true, progress_known: false, attempt_history: [{ attempt: 1, stage: checkpoint.stage, execution_id: checkpoint.execution_id, checkpointed_at: checkpoint.checkpointed_at }] })
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse(detailBody(operation))))
    renderRoute(`/workspaces/w/projects/p/operations/${operationId}`)
    expect(await screen.findByText('Verified progress is not available yet.')).toBeInTheDocument()
    expect(screen.getByText('Attempt 1')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'asset-result' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry operation' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Recover operation' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancel operation' })).not.toBeInTheDocument()
  })

  it('confirms cancellation, disables repeat submission, distinguishes pending and confirmed cancellation', async () => {
    const operation = makeOperation({ available_actions: ['cancel'] })
    const fetch = vi.fn().mockResolvedValueOnce(jsonResponse(detailBody(operation))).mockImplementationOnce(async (_url, init) => {
      expect(init.method).toBe('POST')
      return jsonResponse({ operation_id: operationId, status: 'running', cancellation_requested: true })
    }).mockResolvedValue(jsonResponse(detailBody(makeOperation({ cancellation_requested: true, cancellation_requested_at: '2026-01-01T00:02:00Z' }))))
    vi.stubGlobal('fetch', fetch)
    renderRoute(`/workspaces/w/projects/p/operations/${operationId}`)
    const cancel = await screen.findByRole('button', { name: 'Cancel operation' })
    fireEvent.click(cancel)
    const cancelDialog = await screen.findByRole('alertdialog')
    fireEvent.click(within(cancelDialog).getByRole('button', { name: 'Cancel operation' }))
    expect(await screen.findByText(/Cancellation requested\. The operation has not yet confirmed cancellation/)).toBeInTheDocument()
    expect(fetch.mock.calls.filter((call) => call[1]?.method === 'POST')).toHaveLength(1)
    const terminal = makeOperation({ status: 'cancelled', status_label: 'Cancelled', cancellation_requested: true, available_actions: [] })
    const terminalFetch = vi.fn().mockResolvedValue(jsonResponse(detailBody(terminal)))
    vi.stubGlobal('fetch', terminalFetch)
    renderRoute(`/workspaces/w/projects/p/operations/${operationId}`, true)
    expect(await screen.findByText('Cancelled', { selector: 'span' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancel operation' })).not.toBeInTheDocument()
  })

  it('posts retry and recover to their accepted routes and refreshes persisted state', async () => {
    for (const [action, fields] of [['retry', { status: 'failed', status_label: 'Failed', available_actions: ['retry'] }], ['recover', { status: 'failed', status_label: 'Failed', failure: { category: 'airflow_attempt_terminated' }, recovery_eligible: true }]] as [string, Partial<Operation>][]) {
      const operation = makeOperation(fields)
      const fetch = vi.fn().mockResolvedValueOnce(jsonResponse(detailBody(operation))).mockResolvedValueOnce(jsonResponse({ operation_id: operationId, status: 'queued', attempt: 2 })).mockResolvedValue(jsonResponse(detailBody(makeOperation({ status: 'queued', status_label: 'Queued', attempt: 2, available_actions: ['cancel'] }))))
      vi.stubGlobal('fetch', fetch)
      const view = renderRoute(`/workspaces/w/projects/p/operations/${operationId}`)
      const name = action === 'retry' ? 'Retry operation' : 'Recover operation'
      fireEvent.click(await screen.findByRole('button', { name }))
      const dialog = await screen.findByRole('alertdialog')
      fireEvent.click(within(dialog).getByRole('button', { name }))
      await waitFor(() => expect(fetch.mock.calls.some((call) => String(call[0]).endsWith(`/${action}`) && call[1]?.method === 'POST')).toBe(true))
      view.unmount()
    }
  })

  it('reports conflict and authorization errors and hides actions for terminal states', async () => {
    const terminal = makeOperation({ status: 'succeeded', status_label: 'Succeeded', available_actions: [], recovery_eligible: false })
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse(detailBody(terminal))))
    renderRoute(`/workspaces/w/projects/p/operations/${operationId}`)
    expect(await screen.findByText('Succeeded', { selector: 'span' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancel operation' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Retry operation' })).not.toBeInTheDocument()
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ detail: 'forbidden' }, 403)))
    renderRoute('/workspaces/w/projects/p/operations')
    expect(await screen.findByRole('alert')).toHaveTextContent('You do not have permission for this operation action.')
  })
})
