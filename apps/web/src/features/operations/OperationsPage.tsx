import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import type { FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { Button } from '../../shared/ui/Button'
import { Card } from '../../shared/ui/Card'
import { ConfirmDialog } from '../../shared/ui/ConfirmDialog'
import { OperationsSubNav } from '../../shared/ui/LifecycleSubNav'
import { PageHeader } from '../../shared/ui/PageHeader'
import { formatCount, formatDateTime } from '../../shared/format'
import { actionPath, isActiveOperation, isOperation, isOperationList, operationApi, operationPrefix } from './operations-api'
import type { Operation, OperationPage } from './operations-api'

const pageSize = 20
const terminalStatuses = new Set(['succeeded', 'failed', 'cancelled'])

function displayDate(value: string | null, language: string) {
  return formatDateTime(value, language)
}

function StatusBadge({ operation }: { operation: Operation }) {
  const { t, i18n } = useTranslation()
  const statusLabels: Record<string, string> = {
    queued: t('operations.statusValues.queued'),
    running: t('operations.statusValues.running'),
    succeeded: t('operations.statusValues.succeeded'),
    failed: t('operations.statusValues.failed'),
    cancelled: t('operations.statusValues.cancelled'),
  }
  const statusLabel = i18n.language.startsWith('fa')
    ? (statusLabels[operation.status] ?? operation.status_label)
    : operation.status_label
  return (
    <span className={`operation-status operation-status-${operation.status}`}>
      {statusLabel}
      {operation.cancellation_requested && operation.status !== 'cancelled'
        ? ` · ${t('operations.cancellationRequested')}`
        : ''}
    </span>
  )
}

export function OperationsPage() {
  const { t, i18n } = useTranslation()
  const { workspaceId = '', projectId = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const [assetId, setAssetId] = useState(params.get('asset_id') ?? '')
  const offset = Math.max(0, Number(params.get('offset') ?? 0) || 0)
  const filter = params.get('asset_id') ?? ''
  const prefix = operationPrefix(workspaceId, projectId)
  const query = useQuery({
    queryKey: ['operations', workspaceId, projectId, offset, filter],
    queryFn: () =>
      operationApi<OperationPage>(
        `${prefix}?limit=${pageSize}&offset=${offset}${filter ? `&asset_id=${encodeURIComponent(filter)}` : ''}`,
        { validate: isOperationList },
      ),
    refetchInterval: (state) =>
      Array.isArray(state.state.data?.items) && state.state.data.items.some((item) => isActiveOperation(item.status))
        ? 3000
        : false,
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
  const items = Array.isArray(query.data?.items) ? query.data.items : []
  return (
    <div className="page-canvas page-canvas-wide operation-page">
      <PageHeader
        breadcrumbs={[{ label: t('common.project'), to: base }, { label: t('operations.title') }]}
        eyebrow={t('operations.activity')}
        title={t('operations.title')}
        description={t('operations.intro')}
      />
      <OperationsSubNav workspaceId={workspaceId} projectId={projectId} />
      <form className="operation-filter" role="search" onSubmit={applyAsset}>
        <label htmlFor="operation-asset-filter">{t('operations.filter')}</label>
        <input id="operation-asset-filter" value={assetId} onChange={(event) => setAssetId(event.target.value)} placeholder={t('operations.assetUuid')} />
        <Button type="submit">{t('operations.apply')}</Button>
        {filter && <Button type="button" variant="ghost" onClick={() => { setAssetId(''); const next = new URLSearchParams(params); next.delete('asset_id'); next.delete('offset'); setParams(next) }}>{t('common.clear')}</Button>}
      </form>
      {query.isPending ? <div role="status" className="loading-panel">{t('operations.loading')}</div>
        : query.isError ? <div role="alert" className="notice notice-error">{query.error.message}</div>
          : items.length === 0 ? <div className="empty-panel">{filter ? t('operations.emptyAsset') : t('operations.empty')}</div>
            : <>
              <div className="operation-list" aria-label={t('operations.activity')}>{items.map((operation) => <OperationRow key={operation.operation_id} operation={operation} base={base} />)}</div>
              <nav className="catalog-pagination" aria-label={t('operations.pages')}>
                <span>{t('operations.page', { page: formatCount(Math.floor(offset / pageSize) + 1, i18n.language) })}</span>
                <div><Button variant="secondary" disabled={offset === 0} onClick={() => setPage(Math.max(0, offset - pageSize))}>{t('common.previous')}</Button><Button variant="secondary" disabled={!query.data.has_more} onClick={() => setPage(offset + pageSize)}>{t('common.next')}</Button></div>
              </nav>
            </>}
    </div>
  )
}

function OperationRow({ operation, base }: { operation: Operation; base: string }) {
  const { t, i18n } = useTranslation()
  return <Card className="operation-row">
    <div className="operation-row-main"><div><StatusBadge operation={operation} /><h2><Link to={`${base}/operations/${operation.operation_id}`}><bdi dir="ltr">{operation.type}</bdi> {t('operations.operationNoun')}</Link></h2><p><code><bdi dir="ltr">{operation.operation_id}</bdi></code></p></div><dl><dt>{t('operations.attempt')}</dt><dd>{formatCount(operation.attempt, i18n.language)}</dd><dt>{t('operations.created')}</dt><dd>{displayDate(operation.created_at, i18n.language)}</dd></dl></div>
    <div className="operation-row-meta"><span>{operation.progress_known ? t('operations.progress') : t('operations.noProgress')}</span><span>{t('operations.checkpoint')} {operation.checkpoint_available ? t('operations.available') : t('operations.unavailable')}</span><span>{t('operations.quota')} {operation.quota_reservation_state ?? t('operations.noReservation')}</span></div>
  </Card>
}

export function OperationDetailPage() {
  const { t, i18n } = useTranslation()
  const { workspaceId = '', projectId = '', operationId = '' } = useParams()
  const prefix = operationPrefix(workspaceId, projectId)
  const queryClient = useQueryClient()
  const [pendingAction, setPendingAction] = useState<'cancel' | 'retry' | 'recover' | null>(null)
  const query = useQuery({
    queryKey: ['operation', workspaceId, projectId, operationId],
    queryFn: () => operationApi<Operation>(`${prefix}/${operationId}`, { validate: isOperation }),
    refetchInterval: (state) => state.state.data && isActiveOperation(state.state.data.status) ? 2500 : false,
    refetchIntervalInBackground: false,
  })
  const mutation = useMutation({
    mutationFn: async (action: 'cancel' | 'retry' | 'recover') =>
      operationApi<Partial<Operation>>(`${prefix}/${operationId}/${action === 'cancel' ? 'cancel' : actionPath(action)}`, { method: 'POST' }),
    onSuccess: async () => {
      setPendingAction(null)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['operation', workspaceId, projectId, operationId] }),
        queryClient.invalidateQueries({ queryKey: ['operations', workspaceId, projectId] }),
        queryClient.invalidateQueries({ queryKey: ['asset-operations', workspaceId, projectId] }),
      ])
    },
    onError: async () => {
      setPendingAction(null)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['operation', workspaceId, projectId, operationId] }),
        queryClient.invalidateQueries({ queryKey: ['operations', workspaceId, projectId] }),
      ])
    },
  })
  const errorMessage = mutation.error?.message
  const allowedActions = useMemo(() => query.data?.available_actions ?? [], [query.data?.available_actions])
  if (query.isPending) return <div className="page-canvas page-canvas-wide"><div role="status">{t('operations.loading')}</div></div>
  if (query.isError) return <div className="page-canvas page-canvas-wide"><div className="breadcrumbs"><Link to={`/workspaces/${workspaceId}/projects/${projectId}/operations`}>{t('operations.title')}</Link></div><div role="alert" className="notice notice-error">{query.error.message}</div></div>
  const operation = query.data
  const pendingCancellation = operation.cancellation_requested && operation.status !== 'cancelled'
  const isTerminal = terminalStatuses.has(operation.status)
  const confirmPrompt = pendingAction === 'cancel'
    ? t('operations.cancelPrompt')
    : pendingAction === 'retry'
      ? t('operations.retryPrompt')
      : t('operations.recoverPrompt')
  const confirmLabel = pendingAction === 'cancel'
    ? t('operations.cancelOperation')
    : pendingAction === 'retry'
      ? (operation.resume_eligible ? t('operations.retryCheckpoint') : t('operations.retryOperation'))
      : t('operations.recover')
  const base = `/workspaces/${workspaceId}/projects/${projectId}`
  return (
    <div className="page-canvas page-canvas-wide operation-page">
      <PageHeader
        breadcrumbs={[{ label: t('operations.title'), to: `${base}/operations` }, { label: <bdi dir="ltr">{operation.operation_id}</bdi> }]}
        eyebrow={<bdi dir="ltr">{operation.type}</bdi>}
        title={t('operations.details')}
        description={<code><bdi dir="ltr">{operation.operation_id}</bdi></code>}
        actions={<StatusBadge operation={operation} />}
      />
    {pendingCancellation && <div className="notice notice-pending" role="status">{t('operations.cancellationNotice')}</div>}
    {errorMessage && <div className="notice notice-error" role="alert">{errorMessage}</div>}
    {mutation.isPending && <div className="notice" role="status">{mutation.variables === 'cancel' ? t('operations.cancelRequest') : mutation.variables === 'retry' ? t('operations.retryStart') : t('operations.recovering')}</div>}
    <section className="operation-actions" aria-label={t('operations.actions')}>
      {!isTerminal && allowedActions.includes('cancel') && !pendingCancellation && <Button variant="secondary" disabled={mutation.isPending} onClick={() => setPendingAction('cancel')}>{t('operations.cancelOperation')}</Button>}
      {operation.status === 'failed' && allowedActions.includes('retry') && <Button variant="secondary" disabled={mutation.isPending} onClick={() => setPendingAction('retry')}>{operation.resume_eligible ? t('operations.retryCheckpoint') : t('operations.retryOperation')}</Button>}
      {operation.recovery_eligible && <Button variant="secondary" disabled={mutation.isPending} onClick={() => setPendingAction('recover')}>{t('operations.recover')}</Button>}
      {isTerminal && !operation.recovery_eligible && <span className="muted-copy">{t('operations.terminal')}</span>}
    </section>
    <ConfirmDialog
      open={pendingAction !== null}
      title={t('operations.confirmActionTitle')}
      description={confirmPrompt}
      confirmLabel={confirmLabel}
      cancelLabel={t('common.cancel')}
      destructive={pendingAction === 'cancel'}
      pending={mutation.isPending}
      onCancel={() => setPendingAction(null)}
      onConfirm={() => { if (pendingAction && !mutation.isPending) mutation.mutate(pendingAction) }}
    />
    <section className="operation-detail-grid">
      <Card><h2>{t('operations.lifecycle')}</h2><dl className="operation-details"><dt>{t('operations.status')}</dt><dd>{operation.status_label}</dd><dt>{t('operations.created')}</dt><dd>{displayDate(operation.created_at, i18n.language)}</dd><dt>{t('operations.updated')}</dt><dd>{displayDate(operation.updated_at, i18n.language)}</dd><dt>{t('operations.attempt')}</dt><dd>{formatCount(operation.attempt, i18n.language)}</dd><dt>{t('operations.dispatched')}</dt><dd>{displayDate(operation.dispatch_handed_off_at, i18n.language)}</dd><dt>{t('operations.executionStarted')}</dt><dd>{displayDate(operation.execution_started_at, i18n.language)}</dd><dt>{t('operations.executionCompleted')}</dt><dd>{displayDate(operation.execution_completed_at, i18n.language)}</dd><dt>{t('operations.executionId')}</dt><dd>{operation.execution_id ? <code><bdi dir="ltr">{operation.execution_id}</bdi></code> : '—'}</dd></dl></Card>
      <Card><h2>{t('operations.verifiedProgress')}</h2>{operation.progress_known && operation.progress ? <pre dir="ltr">{JSON.stringify(operation.progress, null, 2)}</pre> : <p>{t('operations.progressPending')}</p>}<h3>{t('operations.quotaReservation')}</h3><p>{operation.quota_reservation_state ?? t('operations.noQuota')}</p><p>{t('operations.quotaCopy')}</p></Card>
    </section>
    <Card><h2>{t('operations.checkpointTitle')}</h2>{operation.current_checkpoint ? <div className="operation-checkpoint"><p><bdi dir="ltr">{operation.current_checkpoint.stage}</bdi> · {t('operations.attempt')} {formatCount(operation.current_checkpoint.attempt, i18n.language)}</p><p>{t('operations.recorded')} {displayDate(operation.current_checkpoint.checkpointed_at, i18n.language)}</p><p>{t('operations.reuse')}: {operation.current_checkpoint.resume_eligible ? t('operations.eligible') : t('operations.notEligible')}</p><ul>{operation.current_checkpoint.verified_outputs.map((output) => <li key={output.asset_id}><Link to={`${base}/catalog/assets/${output.asset_id}`}><bdi dir="ltr">{output.asset_id}</bdi></Link>{output.sha256 ? <> · <bdi dir="ltr">{`SHA-256 ${output.sha256}`}</bdi></> : ''}</li>)}</ul></div> : <p>{t('operations.noneCheckpoint')}</p>}</Card>
    <Card><h2>{t('operations.history')}</h2>{operation.attempt_history.length ? <ol className="attempt-history">{operation.attempt_history.map((attempt) => <li key={attempt.attempt}><strong>{t('operations.attempt')} {formatCount(attempt.attempt, i18n.language)}</strong>{attempt.stage && <span> · <bdi dir="ltr">{attempt.stage}</bdi></span>}{attempt.execution_id && <p>{t('operations.execution')} <code><bdi dir="ltr">{attempt.execution_id}</bdi></code></p>}{attempt.checkpointed_at && <p>{t('operations.checkpointed')} {displayDate(attempt.checkpointed_at, i18n.language)}</p>}{!attempt.stage && <p>{t('operations.noCheckpoint')}</p>}</li>)}</ol> : <p>{t('operations.noAttempts')}</p>}</Card>
    <Card><h2>{t('operations.results')}</h2>{operation.output_asset_ids.length ? <ul>{operation.output_asset_ids.map((id) => <li key={id}><Link to={`${base}/catalog/assets/${id}`}><bdi dir="ltr">{id}</bdi></Link></li>)}</ul> : <p>{t('operations.noResults')}</p>}</Card>
    <Card><h2>{t('operations.failure')}</h2>{Object.keys(operation.failure).length ? <pre dir="ltr">{JSON.stringify(operation.failure, null, 2)}</pre> : <p>{t('operations.noFailure')}</p>}</Card>
    <p className="muted-copy">{isTerminal ? t('operations.refreshStopped') : t('operations.refreshing')}</p>
    </div>
  )
}

