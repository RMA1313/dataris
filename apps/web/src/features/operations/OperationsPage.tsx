import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import type { FormEvent } from 'react'
import { Button } from '../../shared/ui/Button'
import { Card } from '../../shared/ui/Card'
import { actionPath, isActiveOperation, operationApi, operationPrefix } from './operations-api'
import type { Operation, OperationPage } from './operations-api'
import { useTranslation } from 'react-i18next'

const pageSize = 20
const terminalStatuses = new Set(['succeeded', 'failed', 'cancelled'])

function displayDate(value: string | null, language: string) {
  return value ? new Intl.DateTimeFormat(language, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value)) : '—'
}

function StatusBadge({ operation }: { operation: Operation }) {
  const { t, i18n } = useTranslation()
  const statusLabel = i18n.language.startsWith('fa') ? ({ queued: 'در صف', running: 'در حال اجرا', succeeded: 'موفق', failed: 'ناموفق', cancelled: 'لغوشده' }[operation.status] ?? operation.status_label) : operation.status_label
  return <span className={`operation-status operation-status-${operation.status}`}>
    {statusLabel}{operation.cancellation_requested && operation.status !== 'cancelled' ? ` · ${i18n.language.startsWith('fa') ? 'لغو درخواست شده' : t('operations.cancellationRequested')}` : ''}
  </span>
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
    <div className="breadcrumbs"><Link to={base}>{t('common.project')}</Link> / <strong>{t('operations.title')}</strong></div>
    <header className="overview-intro"><div><span className="status-label">{t('operations.activity')}</span><h1>{t('operations.title')}</h1><p>{i18n.language.startsWith('fa') ? 'پردازش مدیریت‌شده برنز و سابقه اجرای ثبت‌شده آن.' : 'Managed Bronze processing and its persisted execution history.'}</p></div></header>
    <form className="operation-filter" role="search" onSubmit={applyAsset}>
      <label htmlFor="operation-asset-filter">{t('operations.filter')}</label>
      <input id="operation-asset-filter" value={assetId} onChange={(event) => setAssetId(event.target.value)} placeholder={t('operations.assetUuid')} />
      <Button type="submit">{t('operations.apply')}</Button>
      {filter && <Button type="button" variant="ghost" onClick={() => { setAssetId(''); const next = new URLSearchParams(params); next.delete('asset_id'); next.delete('offset'); setParams(next) }}>{t('common.clear')}</Button>}
    </form>
    {query.isPending ? <div role="status" className="loading-panel">{t('operations.loading')}</div>
      : query.isError ? <div role="alert" className="notice notice-error">{query.error.message}</div>
        : query.data.items.length === 0 ? <div className="empty-panel">{filter ? t('operations.emptyAsset') : t('operations.empty')}</div>
          : <>
      <div className="operation-list" aria-label="Project operations">{query.data.items.map((operation) => <OperationRow key={operation.operation_id} operation={operation} base={base} />)}</div>
            <nav className="catalog-pagination" aria-label={t('operations.pages')}>
              <span>{t('operations.page', { page: new Intl.NumberFormat(i18n.language).format(Math.floor(offset / pageSize) + 1) })}</span>
              <div><Button variant="secondary" disabled={offset === 0} onClick={() => setPage(Math.max(0, offset - pageSize))}>{t('common.previous')}</Button><Button variant="secondary" disabled={!query.data.has_more} onClick={() => setPage(offset + pageSize)}>{t('common.next')}</Button></div>
            </nav>
          </>}
  </main>
}

function OperationRow({ operation, base }: { operation: Operation; base: string }) {
  const { t, i18n } = useTranslation()
  return <Card className="operation-row">
    <div className="operation-row-main"><div><StatusBadge operation={operation} /><h2><Link to={`${base}/operations/${operation.operation_id}`}>{operation.type} {i18n.language.startsWith('fa') ? 'عملیات' : 'operation'}</Link></h2><p><code>{operation.operation_id}</code></p></div><dl><dt>{t('operations.attempt')}</dt><dd>{new Intl.NumberFormat(i18n.language).format(operation.attempt)}</dd><dt>{t('operations.created')}</dt><dd>{displayDate(operation.created_at, i18n.language)}</dd></dl></div>
    <div className="operation-row-meta"><span>{operation.progress_known ? t('operations.progress') : t('operations.noProgress')}</span><span>{t('operations.checkpoint')} {operation.checkpoint_available ? t('operations.available') : t('operations.unavailable')}</span><span>{t('operations.quota')} {operation.quota_reservation_state ?? t('operations.noReservation')}</span></div>
  </Card>
}

export function OperationDetailPage() {
  const { t, i18n } = useTranslation()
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
  if (query.isPending) return <main className="page-stack"><div role="status">{t('operations.loading')}</div></main>
  if (query.isError) return <main className="page-stack"><div className="breadcrumbs"><Link to={`/workspaces/${workspaceId}/projects/${projectId}/operations`}>Operations</Link></div><div role="alert" className="notice notice-error">{query.error.message}</div></main>
  const operation = query.data
  const pendingCancellation = operation.cancellation_requested && operation.status !== 'cancelled'
  const isTerminal = terminalStatuses.has(operation.status)
  const act = (action: 'cancel' | 'retry' | 'recover') => {
    const prompt = action === 'cancel' ? t('operations.cancelPrompt') : action === 'retry' ? t('operations.retryPrompt') : t('operations.recoverPrompt')
    if (!mutation.isPending && window.confirm(prompt)) mutation.mutate(action)
  }
  const base = `/workspaces/${workspaceId}/projects/${projectId}`
  return <main className="page-stack operation-page">
    <div className="breadcrumbs"><Link to={`${base}/operations`}>{t('operations.title')}</Link> / <strong>{operation.operation_id}</strong></div>
    <header className="overview-intro"><div><span className="status-label">{operation.type}</span><h1>{t('operations.details')}</h1><p><code>{operation.operation_id}</code></p></div><StatusBadge operation={operation} /></header>
    {pendingCancellation && <div className="notice notice-pending" role="status">{t('operations.cancellationNotice')}</div>}
    {errorMessage && <div className="notice notice-error" role="alert">{errorMessage}</div>}
    {mutation.isPending && <div className="notice" role="status">{mutation.variables === 'cancel' ? t('operations.cancelRequest') : mutation.variables === 'retry' ? t('operations.retryStart') : t('operations.recovering')}</div>}
    <section className="operation-actions" aria-label={t('operations.actions')}>
      {!isTerminal && allowedActions.includes('cancel') && !pendingCancellation && <Button variant="secondary" disabled={mutation.isPending} onClick={() => act('cancel')}>{t('operations.cancelOperation')}</Button>}
      {operation.status === 'failed' && allowedActions.includes('retry') && <Button variant="secondary" disabled={mutation.isPending} onClick={() => act('retry')}>{operation.resume_eligible ? t('operations.retryCheckpoint') : t('operations.retryOperation')}</Button>}
      {operation.recovery_eligible && <Button variant="secondary" disabled={mutation.isPending} onClick={() => act('recover')}>{t('operations.recover')}</Button>}
      {isTerminal && !operation.recovery_eligible && <span className="muted-copy">{t('operations.terminal')}</span>}
    </section>
    <section className="operation-detail-grid">
      <Card><h2>{t('operations.lifecycle')}</h2><dl className="operation-details"><dt>{t('operations.status')}</dt><dd>{operation.status_label}</dd><dt>{t('operations.created')}</dt><dd>{displayDate(operation.created_at, i18n.language)}</dd><dt>{t('operations.updated')}</dt><dd>{displayDate(operation.updated_at, i18n.language)}</dd><dt>{t('operations.attempt')}</dt><dd>{operation.attempt}</dd><dt>{t('operations.dispatched')}</dt><dd>{displayDate(operation.dispatch_handed_off_at, i18n.language)}</dd><dt>{t('operations.executionStarted')}</dt><dd>{displayDate(operation.execution_started_at, i18n.language)}</dd><dt>{t('operations.executionCompleted')}</dt><dd>{displayDate(operation.execution_completed_at, i18n.language)}</dd><dt>{t('operations.executionId')}</dt><dd>{operation.execution_id ? <code>{operation.execution_id}</code> : '—'}</dd></dl></Card>
      <Card><h2>{t('operations.verifiedProgress')}</h2>{operation.progress_known && operation.progress ? <pre>{JSON.stringify(operation.progress, null, 2)}</pre> : <p>{t('operations.progressPending')}</p>}<h3>{t('operations.quotaReservation')}</h3><p>{operation.quota_reservation_state ?? t('operations.noQuota')}</p><p>{t('operations.quotaCopy')}</p></Card>
    </section>
    <Card><h2>{t('operations.checkpointTitle')}</h2>{operation.current_checkpoint ? <div className="operation-checkpoint"><p>{operation.current_checkpoint.stage} · {t('operations.attempt')} {operation.current_checkpoint.attempt}</p><p>{t('operations.recorded')} {displayDate(operation.current_checkpoint.checkpointed_at, i18n.language)}</p><p>{t('operations.reuse')}: {operation.current_checkpoint.resume_eligible ? t('operations.eligible') : t('operations.notEligible')}</p><ul>{operation.current_checkpoint.verified_outputs.map((output) => <li key={output.asset_id}><Link to={`${base}/catalog/assets/${output.asset_id}`}>{output.asset_id}</Link>{output.sha256 ? ` · SHA-256 ${output.sha256}` : ''}</li>)}</ul></div> : <p>{t('operations.noneCheckpoint')}</p>}</Card>
    <Card><h2>{t('operations.history')}</h2>{operation.attempt_history.length ? <ol className="attempt-history">{operation.attempt_history.map((attempt) => <li key={attempt.attempt}><strong>{t('operations.attempt')} {attempt.attempt}</strong>{attempt.stage && <span> · {attempt.stage}</span>}{attempt.execution_id && <p>{t('operations.execution')} <code>{attempt.execution_id}</code></p>}{attempt.checkpointed_at && <p>{t('operations.checkpointed')} {displayDate(attempt.checkpointed_at, i18n.language)}</p>}{!attempt.stage && <p>{t('operations.noCheckpoint')}</p>}</li>)}</ol> : <p>{t('operations.noAttempts')}</p>}</Card>
    <Card><h2>{t('operations.results')}</h2>{operation.output_asset_ids.length ? <ul>{operation.output_asset_ids.map((id) => <li key={id}><Link to={`${base}/catalog/assets/${id}`}>{id}</Link></li>)}</ul> : <p>{t('operations.noResults')}</p>}</Card>
    <Card><h2>{t('operations.failure')}</h2>{Object.keys(operation.failure).length ? <pre>{JSON.stringify(operation.failure, null, 2)}</pre> : <p>{t('operations.noFailure')}</p>}</Card>
    <p className="muted-copy">{isTerminal ? t('operations.refreshStopped') : t('operations.refreshing')}</p>
  </main>
}
