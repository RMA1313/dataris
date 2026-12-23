import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { apiRequest } from '../../shared/api/http'
import { formatCount, formatDateTime } from '../../shared/format'
import { Button } from '../../shared/ui/Button'
import { ConfirmDialog } from '../../shared/ui/ConfirmDialog'
import { ProcessingSubNav } from '../../shared/ui/LifecycleSubNav'
import { PageHeader } from '../../shared/ui/PageHeader'
import {
  getPipelineCapabilities,
  listPipelineRuns,
  listPipelines,
  pipelinesPrefix,
  type PipelineRecord,
  type PipelineRun,
} from './pipelines-api'

type Tab = 'definitions' | 'runs'

const DEFAULT_DEFINITION = JSON.stringify({ nodes: [], edges: [] }, null, 2)

function parseDefinition(text: string): Record<string, unknown> | null {
  try {
    const parsed: unknown = JSON.parse(text)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return null
    return parsed as Record<string, unknown>
  } catch {
    return null
  }
}

export function PipelinesPage() {
  const { workspaceId = '', projectId = '' } = useParams()
  const { t, i18n } = useTranslation()
  const client = useQueryClient()
  const base = pipelinesPrefix(workspaceId, projectId)
  const [tab, setTab] = useState<Tab>('definitions')

  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [definitionText, setDefinitionText] = useState(DEFAULT_DEFINITION)
  const [feedback, setFeedback] = useState('')
  const [error, setError] = useState('')
  const [archiveTarget, setArchiveTarget] = useState<PipelineRecord | null>(null)
  const [runAction, setRunAction] = useState<{ kind: 'cancel' | 'retry'; run: PipelineRun } | null>(null)

  const capabilities = useQuery({
    queryKey: ['pipeline-capabilities', workspaceId, projectId],
    queryFn: () => getPipelineCapabilities(workspaceId, projectId),
  })
  const pipelines = useQuery({
    queryKey: ['pipelines', workspaceId, projectId],
    queryFn: () => listPipelines(workspaceId, projectId),
  })
  const runs = useQuery({
    queryKey: ['pipeline-runs', workspaceId, projectId],
    queryFn: () => listPipelineRuns(workspaceId, projectId),
  })

  const validateMutation = useMutation({
    mutationFn: () => {
      const definition = parseDefinition(definitionText)
      if (!definition) throw new Error(t('pipelines.invalidJson'))
      return apiRequest<Record<string, unknown>>(`${base}/pipelines/validate`, {
        method: 'POST',
        body: JSON.stringify({ name: name.trim() || 'draft', description, definition }),
      })
    },
    onSuccess: (res) => {
      setError('')
      const valid = res.valid !== false
      setFeedback(valid ? t('pipelines.validDefinition') : `${t('pipelines.invalidDefinition')} ${JSON.stringify(res)}`)
    },
    onError: (err) => {
      setFeedback('')
      setError(err.message)
    },
  })

  const createMutation = useMutation({
    mutationFn: () => {
      const definition = parseDefinition(definitionText)
      if (!definition) throw new Error(t('pipelines.invalidJson'))
      return apiRequest<PipelineRecord>(`${base}/pipelines`, {
        method: 'POST',
        body: JSON.stringify({ name: name.trim(), description, definition }),
      })
    },
    onSuccess: async (res) => {
      setName('')
      setDescription('')
      setError('')
      setFeedback(`${t('common.saved')} · ${res.name} (r${res.revision ?? 1})`)
      await client.invalidateQueries({ queryKey: ['pipelines', workspaceId, projectId] })
    },
    onError: (err) => {
      setFeedback('')
      setError(err.message)
    },
  })

  const startRunMutation = useMutation({
    mutationFn: (pipelineId: string) =>
      apiRequest<{ run_id?: string; id?: string }>(`${base}/pipelines/${pipelineId}/runs`, {
        method: 'POST',
        body: JSON.stringify({}),
      }),
    onSuccess: async (res) => {
      setError('')
      setFeedback(t('pipelines.runStarted', { id: res.run_id ?? res.id ?? '—' }))
      setTab('runs')
      await client.invalidateQueries({ queryKey: ['pipeline-runs', workspaceId, projectId] })
    },
    onError: (err) => {
      setFeedback('')
      setError(err.message)
    },
  })

  const archiveMutation = useMutation({
    mutationFn: (pipelineId: string) =>
      apiRequest(`${base}/pipelines/${pipelineId}/archive`, { method: 'POST' }),
    onSuccess: async () => {
      setArchiveTarget(null)
      await client.invalidateQueries({ queryKey: ['pipelines', workspaceId, projectId] })
    },
    onError: (err) => {
      setArchiveTarget(null)
      setError(err.message)
    },
  })

  const runActionMutation = useMutation({
    mutationFn: ({ kind, runId }: { kind: 'cancel' | 'retry'; runId: string }) =>
      apiRequest(`${base}/pipeline-runs/${runId}/${kind}`, { method: 'POST' }),
    onSuccess: async () => {
      setRunAction(null)
      await client.invalidateQueries({ queryKey: ['pipeline-runs', workspaceId, projectId] })
    },
    onError: (err) => {
      setRunAction(null)
      setError(err.message)
    },
  })

  const pipelineItems = Array.isArray(pipelines.data?.items) ? pipelines.data.items : []
  const runItems = Array.isArray(runs.data?.items) ? runs.data.items : []
  const runIdOf = (run: PipelineRun) => String(run.run_id ?? run.id ?? '')

  const onCreate = (event: FormEvent) => {
    event.preventDefault()
    createMutation.mutate()
  }

  return (
    <div className="page-canvas page-canvas-wide">
      <PageHeader
        breadcrumbs={[{ label: t('common.project'), to: base }, { label: t('pipelines.title') }]}
        title={t('pipelines.title')}
        description={t('pipelines.intro')}
      />
      <ProcessingSubNav workspaceId={workspaceId} projectId={projectId} />

      <nav className="dataset-tabs" aria-label={t('pipelines.title')}>
        <button type="button" className={tab === 'definitions' ? 'selected' : ''} aria-current={tab === 'definitions' ? 'page' : undefined} onClick={() => setTab('definitions')}>
          {t('pipelines.definitionsTab')}
        </button>
        <button type="button" className={tab === 'runs' ? 'selected' : ''} aria-current={tab === 'runs' ? 'page' : undefined} onClick={() => setTab('runs')}>
          {t('pipelines.runsTab')} ({formatCount(runItems.length, i18n.language)})
        </button>
      </nav>

      {feedback && <p role="status" className="notice">{feedback}</p>}
      {error && <p role="alert" className="notice notice-error">{error}</p>}

      {tab === 'definitions' && (
        <>
          {capabilities.data && (
            <section className="catalog-section">
              <h2>{t('pipelines.capabilitiesTitle')}</h2>
              <p>
                {t('pipelines.limitsCopy', {
                  nodes: formatCount(capabilities.data.limits?.nodes ?? 200, i18n.language),
                  edges: formatCount(capabilities.data.limits?.edges ?? 500, i18n.language),
                })}
              </p>
              <pre dir="ltr">{JSON.stringify(capabilities.data.nodes, null, 2)}</pre>
            </section>
          )}

          <form className="project-form" onSubmit={onCreate}>
            <h2>{t('pipelines.createPipeline')}</h2>
            <label>
              {t('pipelines.pipelineName')}
              <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={255} />
            </label>
            <label>
              {t('common.description')}
              <input value={description} onChange={(e) => setDescription(e.target.value)} maxLength={4000} />
            </label>
            <label>
              {t('pipelines.definitionJson')}
              <textarea value={definitionText} onChange={(e) => setDefinitionText(e.target.value)} dir="ltr" />
            </label>
            <div className="form-actions">
              <Button type="button" variant="secondary" disabled={validateMutation.isPending} onClick={() => validateMutation.mutate()}>
                {t('pipelines.validate')}
              </Button>
              <Button type="submit" disabled={createMutation.isPending || !name.trim()}>
                {t('pipelines.createPipeline')}
              </Button>
            </div>
          </form>

          <section className="catalog-section">
            <h2>{t('pipelines.definitionsTab')} ({formatCount(pipelineItems.length, i18n.language)})</h2>
            {pipelines.isPending ? (
              <div role="status" className="loading-panel">{t('common.loading')}</div>
            ) : pipelines.isError ? (
              <div role="alert" className="notice notice-error">{pipelines.error.message}</div>
            ) : pipelineItems.length === 0 ? (
              <div className="empty-panel">{t('pipelines.noPipelines')}</div>
            ) : (
              <div className="catalog-table-wrap">
                <table className="catalog-table">
                  <thead>
                    <tr>
                      <th>{t('common.name')}</th>
                      <th>{t('common.description')}</th>
                      <th>{t('quality.revision')}</th>
                      <th>{t('catalog.details')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {pipelineItems.map((pipeline) => (
                      <tr key={pipeline.id}>
                        <td>
                          <strong>{pipeline.name}</strong>
                          <code dir="ltr">{pipeline.id}</code>
                        </td>
                        <td>{pipeline.description || '—'}</td>
                        <td><bdi dir="ltr">{`r${pipeline.revision ?? pipeline.current_revision ?? 1}`}</bdi></td>
                        <td>
                          <div className="inline-actions">
                            <Button variant="secondary" size="sm" disabled={startRunMutation.isPending} onClick={() => startRunMutation.mutate(pipeline.id)}>
                              {t('pipelines.startRun')}
                            </Button>
                            <Button variant="ghost" size="sm" disabled={archiveMutation.isPending} onClick={() => setArchiveTarget(pipeline)}>
                              {t('common.archive')}
                            </Button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}

      {tab === 'runs' && (
        <section className="catalog-section">
          <h2>{t('pipelines.runsTab')}</h2>
          {runs.isPending ? (
            <div role="status" className="loading-panel">{t('common.loading')}</div>
          ) : runs.isError ? (
            <div role="alert" className="notice notice-error">{runs.error.message}</div>
          ) : runItems.length === 0 ? (
            <div className="empty-panel">{t('pipelines.noRuns')}</div>
          ) : (
            <div className="catalog-table-wrap">
              <table className="catalog-table">
                <thead>
                  <tr>
                    <th>{t('pipelines.pipelineId')}</th>
                    <th>{t('pipelines.runStatus')}</th>
                    <th>{t('operations.created')}</th>
                    <th>{t('catalog.details')}</th>
                  </tr>
                </thead>
                <tbody>
                  {runItems.map((run) => {
                    const id = runIdOf(run)
                    const status = run.status ?? 'unknown'
                    const terminal = status === 'succeeded' || status === 'failed' || status === 'cancelled'
                    return (
                      <tr key={id}>
                        <td>
                          <code dir="ltr">{id}</code>
                          {run.pipeline_id && <span className="muted-copy"><bdi dir="ltr">{run.pipeline_id}</bdi></span>}
                        </td>
                        <td>
                          <span className={`operation-status operation-status-${status}`}>
                            {status}
                          </span>
                        </td>
                        <td>{formatDateTime(run.created_at ?? null, i18n.language)}</td>
                        <td>
                          <div className="inline-actions">
                            {!terminal && (
                              <Button variant="ghost" size="sm" disabled={runActionMutation.isPending} onClick={() => setRunAction({ kind: 'cancel', run })}>
                                {t('pipelines.cancelRun')}
                              </Button>
                            )}
                            {status === 'failed' && (
                              <Button variant="secondary" size="sm" disabled={runActionMutation.isPending} onClick={() => setRunAction({ kind: 'retry', run })}>
                                {t('pipelines.retryRun')}
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      <ConfirmDialog
        open={archiveTarget !== null}
        title={t('pipelines.archiveTitle')}
        description={t('pipelines.archiveDesc', { name: archiveTarget?.name ?? '' })}
        confirmLabel={t('common.archive')}
        destructive
        pending={archiveMutation.isPending}
        onCancel={() => setArchiveTarget(null)}
        onConfirm={() => { if (archiveTarget) archiveMutation.mutate(archiveTarget.id) }}
      />
      <ConfirmDialog
        open={runAction !== null}
        title={runAction?.kind === 'cancel' ? t('pipelines.cancelRunTitle') : t('pipelines.retryRunTitle')}
        description={runAction?.kind === 'cancel'
          ? t('pipelines.cancelRunDesc', { id: runIdOf(runAction.run) })
          : t('pipelines.retryRunDesc', { id: runAction ? runIdOf(runAction.run) : '' })}
        confirmLabel={runAction?.kind === 'cancel' ? t('pipelines.cancelRun') : t('pipelines.retryRun')}
        destructive={runAction?.kind === 'cancel'}
        pending={runActionMutation.isPending}
        onCancel={() => setRunAction(null)}
        onConfirm={() => {
          if (runAction) runActionMutation.mutate({ kind: runAction.kind, runId: runIdOf(runAction.run) })
        }}
      />
    </div>
  )
}
