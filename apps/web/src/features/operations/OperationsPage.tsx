import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import type { FormEvent } from 'react'
import { Button } from '../../shared/ui/Button'
import { Card } from '../../shared/ui/Card'
import { actionPath, isActiveOperation, operationApi, operationPrefix } from './operations-api'
import type { Operation, OperationPage } from './operations-api'

const pageSize = 20
const terminalStatuses = new Set(['succeeded', 'failed', 'cancelled'])

function displayDate(value: string | null) {
  return value ? new Date(value).toLocaleString() : '—'
}

function StatusBadge({ operation }: { operation: Operation }) {
  return <span className={`operation-status operation-status-${operation.status}`}>
    {operation.status_label}{operation.cancellation_requested && operation.status !== 'cancelled' ? ' · cancellation requested' : ''}
  </span>
}

export function OperationsPage() {
  const { workspaceId = '', projectId = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const [assetId, setAssetId] = useState(params.get('asset_id') ?? '')
  const offset = Math.max(0, Number(params.get('offset') ?? 0) || 0)
  const filter = params.get('asset_id') ?? ''
  const prefix = operationPrefix(workspaceId, projectId)
  const query = useQuery({
    queryKey: ['operations', workspaceId, projectId, offset, filter],
    queryFn: () => operationApi<OperationPage>(`${prefix}?limit=${pageSize}&offset=${offset}${filter ? `&asset_id=${encodeURIComponent(filter)}` : ''}`),
    refetchInterval: (state) => state.state.data?.items.some((item) => isActiveOperation(item.status)) ? 3000 : false,
    refetchIntervalInBackground: false,
  })
  const setPage = (nextOffset: number) => {
    const next = new URLSearchParams(params)
    if (nextOffset) next.set('offset', String(nextOffset))
    else next.delete('offset')
    setParams(next)
  }
  const applyAsset = (event: FormEvent) => {
    event.preventDefault()
    const next = new URLSearchParams(params)
    if (assetId.trim()) next.set('asset_id', assetId.trim())
    else next.delete('asset_id')
    next.delete('offset')
    setParams(next)
  }
  const base = `/workspaces/${workspaceId}/projects/${projectId}`
  return <main className="page-stack operation-page">
    <div className="breadcrumbs"><Link to={base}>Project</Link> / <strong>Operations</strong></div>
    <header className="overview-intro"><div><span className="status-label">Project activity</span><h1>Operations</h1><p>Managed Bronze processing and its persisted execution history.</p></div></header>
    <form className="operation-filter" role="search" onSubmit={applyAsset}>
      <label htmlFor="operation-asset-filter">Filter by input asset ID</label>
      <input id="operation-asset-filter" value={assetId} onChange={(event) => setAssetId(event.target.value)} placeholder="Asset UUID" />
      <Button type="submit">Apply filter</Button>
      {filter && <Button type="button" variant="ghost" onClick={() => { setAssetId(''); const next = new URLSearchParams(params); next.delete('asset_id'); next.delete('offset'); setParams(next) }}>Clear</Button>}
    </form>
    {query.isPending ? <div role="status" className="loading-panel">Loading operations…</div>
      : query.isError ? <div role="alert" className="notice notice-error">{query.error.message}</div>
        : query.data.items.length === 0 ? <div className="empty-panel">{filter ? 'No operations are registered for this input asset.' : 'No operations are registered for this project yet.'}</div>
          : <>
      <div className="operation-list" aria-label="Project operations">{query.data.items.map((operation) => <OperationRow key={operation.operation_id} operation={operation} base={base} />)}</div>
            <nav className="catalog-pagination" aria-label="Operation pages">
              <span>Page {Math.floor(offset / pageSize) + 1}</span>
              <div><Button variant="secondary" disabled={offset === 0} onClick={() => setPage(Math.max(0, offset - pageSize))}>Previous</Button><Button variant="secondary" disabled={!query.data.has_more} onClick={() => setPage(offset + pageSize)}>Next</Button></div>
            </nav>
          </>}
  </main>
}

function OperationRow({ operation, base }: { operation: Operation; base: string }) {
  return <Card className="operation-row">
    <div className="operation-row-main"><div><StatusBadge operation={operation} /><h2><Link to={`${base}/operations/${operation.operation_id}`}>{operation.type} operation</Link></h2><p><code>{operation.operation_id}</code></p></div><dl><dt>Attempt</dt><dd>{operation.attempt}</dd><dt>Created</dt><dd>{displayDate(operation.created_at)}</dd></dl></div>
    <div className="operation-row-meta"><span>{operation.progress_known ? 'Verified progress available' : 'Progress not available'}</span><span>Checkpoint {operation.checkpoint_available ? 'available' : 'not available'}</span><span>Quota {operation.quota_reservation_state ?? 'not reserved'}</span></div>
  </Card>
}

export function OperationDetailPage() {
  const { workspaceId = '', projectId = '', operationId = '' } = useParams()
  const prefix = operationPrefix(workspaceId, projectId)
  const queryClient = useQueryClient()
  const query = useQuery({
    queryKey: ['operation', workspaceId, projectId, operationId],
    queryFn: () => operationApi<Operation>(`${prefix}/${operationId}`),
    refetchInterval: (state) => state.state.data && isActiveOperation(state.state.data.status) ? 2500 : false,
    refetchIntervalInBackground: false,
  })
  const mutation = useMutation({
    mutationFn: async (action: 'cancel' | 'retry' | 'recover') => operationApi<Partial<Operation>>(`${prefix}/${operationId}/${action === 'cancel' ? 'cancel' : actionPath(action)}`, { method: 'POST' }),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['operation', workspaceId, projectId, operationId] }),
        queryClient.invalidateQueries({ queryKey: ['operations', workspaceId, projectId] }),
        queryClient.invalidateQueries({ queryKey: ['asset-operations', workspaceId, projectId] }),
      ])
    },
    onError: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['operation', workspaceId, projectId, operationId] }),
        queryClient.invalidateQueries({ queryKey: ['operations', workspaceId, projectId] }),
      ])
    },
  })
  const errorMessage = mutation.error?.message
  const allowedActions = useMemo(() => query.data?.available_actions ?? [], [query.data?.available_actions])
  if (query.isPending) return <main className="page-stack"><div role="status">Loading operation…</div></main>
  if (query.isError) return <main className="page-stack"><div className="breadcrumbs"><Link to={`/workspaces/${workspaceId}/projects/${projectId}/operations`}>Operations</Link></div><div role="alert" className="notice notice-error">{query.error.message}</div></main>
  const operation = query.data
  const pendingCancellation = operation.cancellation_requested && operation.status !== 'cancelled'
  const isTerminal = terminalStatuses.has(operation.status)
  const act = (action: 'cancel' | 'retry' | 'recover') => {
    const prompt = action === 'cancel' ? 'Request cancellation of this operation? Work may take time to stop.' : action === 'retry' ? 'Start another attempt for this failed operation?' : 'Recover this operation after verifying its worker has stopped?'
    if (!mutation.isPending && window.confirm(prompt)) mutation.mutate(action)
  }
  const base = `/workspaces/${workspaceId}/projects/${projectId}`
  return <main className="page-stack operation-page">
    <div className="breadcrumbs"><Link to={`${base}/operations`}>Operations</Link> / <strong>{operation.operation_id}</strong></div>
    <header className="overview-intro"><div><span className="status-label">{operation.type}</span><h1>Operation details</h1><p><code>{operation.operation_id}</code></p></div><StatusBadge operation={operation} /></header>
    {pendingCancellation && <div className="notice notice-pending" role="status">Cancellation requested. The operation has not yet confirmed cancellation.</div>}
    {errorMessage && <div className="notice notice-error" role="alert">{errorMessage}</div>}
    {mutation.isPending && <div className="notice" role="status">{mutation.variables === 'cancel' ? 'Requesting cancellation…' : mutation.variables === 'retry' ? 'Starting retry…' : 'Recovering operation…'}</div>}
    <section className="operation-actions" aria-label="Available operation actions">
      {!isTerminal && allowedActions.includes('cancel') && !pendingCancellation && <Button variant="secondary" disabled={mutation.isPending} onClick={() => act('cancel')}>Cancel operation</Button>}
      {operation.status === 'failed' && allowedActions.includes('retry') && <Button variant="secondary" disabled={mutation.isPending} onClick={() => act('retry')}>{operation.resume_eligible ? 'Retry using verified checkpoint' : 'Retry operation'}</Button>}
      {operation.recovery_eligible && <Button variant="secondary" disabled={mutation.isPending} onClick={() => act('recover')}>Recover operation</Button>}
      {isTerminal && !operation.recovery_eligible && <span className="muted-copy">This operation is terminal.</span>}
    </section>
    <section className="operation-detail-grid">
      <Card><h2>Lifecycle</h2><dl className="operation-details"><dt>Status</dt><dd>{operation.status_label}</dd><dt>Created</dt><dd>{displayDate(operation.created_at)}</dd><dt>Updated</dt><dd>{displayDate(operation.updated_at)}</dd><dt>Attempt</dt><dd>{operation.attempt}</dd><dt>Dispatch handed off</dt><dd>{displayDate(operation.dispatch_handed_off_at)}</dd><dt>Execution started</dt><dd>{displayDate(operation.execution_started_at)}</dd><dt>Execution completed</dt><dd>{displayDate(operation.execution_completed_at)}</dd><dt>Execution ID</dt><dd>{operation.execution_id ? <code>{operation.execution_id}</code> : '—'}</dd></dl></Card>
      <Card><h2>Verified progress</h2>{operation.progress_known && operation.progress ? <pre>{JSON.stringify(operation.progress, null, 2)}</pre> : <p>Verified progress is not available yet.</p>}<h3>Quota reservation</h3><p>{operation.quota_reservation_state ?? 'No quota reservation'}</p><p>Quota state reflects reservation and settlement recorded for this operation.</p></Card>
    </section>
    <Card><h2>Checkpoint</h2>{operation.current_checkpoint ? <div className="operation-checkpoint"><p>{operation.current_checkpoint.stage} · attempt {operation.current_checkpoint.attempt}</p><p>Recorded {displayDate(operation.current_checkpoint.checkpointed_at)}</p><p>Reuse eligibility: {operation.current_checkpoint.resume_eligible ? 'eligible after server validation' : 'not eligible'}</p><ul>{operation.current_checkpoint.verified_outputs.map((output) => <li key={output.asset_id}><Link to={`${base}/catalog/assets/${output.asset_id}`}>{output.asset_id}</Link>{output.sha256 ? ` · SHA-256 ${output.sha256}` : ''}</li>)}</ul></div> : <p>No verified checkpoint is available.</p>}</Card>
    <Card><h2>Attempt history</h2>{operation.attempt_history.length ? <ol className="attempt-history">{operation.attempt_history.map((attempt) => <li key={attempt.attempt}><strong>Attempt {attempt.attempt}</strong>{attempt.stage && <span> · {attempt.stage}</span>}{attempt.execution_id && <p>Execution <code>{attempt.execution_id}</code></p>}{attempt.checkpointed_at && <p>Checkpointed {displayDate(attempt.checkpointed_at)}</p>}{!attempt.stage && <p>No verified checkpoint recorded.</p>}</li>)}</ol> : <p>No attempts have been dispatched.</p>}</Card>
    <Card><h2>Result assets</h2>{operation.output_asset_ids.length ? <ul>{operation.output_asset_ids.map((id) => <li key={id}><Link to={`${base}/catalog/assets/${id}`}>{id}</Link></li>)}</ul> : <p>No result assets have been registered.</p>}</Card>
    <Card><h2>Failure details</h2>{Object.keys(operation.failure).length ? <pre>{JSON.stringify(operation.failure, null, 2)}</pre> : <p>No failure details recorded.</p>}</Card>
    <p className="muted-copy">{isTerminal ? 'Status refresh is stopped for this terminal operation.' : 'Status refresh runs every few seconds while this page is active.'}</p>
  </main>
}
