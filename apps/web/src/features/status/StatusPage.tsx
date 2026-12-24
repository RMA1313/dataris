import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  CircleAlert,
  Info,
  Plus,
  RefreshCw,
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { apiRequest, isItemsEnvelope } from '../../shared/api/http'
import { useSystemStatus } from '../../shared/api/useSystemStatus'
import { formatCount, formatDateTime } from '../../shared/format'
import { isPreviewMode } from '../../shared/runtime'
import { Button } from '../../shared/ui/Button'
import { WorkspaceMark } from '../../shared/ui/WorkspaceMark'

type WorkspaceSummary = {
  id: string
  name: string
  description: string | null
  status?: string
}

type ProjectSummary = {
  id: string
  workspace_id: string
  name: string
  description: string | null
  status?: string
}

type StatusTone = 'healthy' | 'warning' | 'error' | 'neutral'

const MAX_HOME_WORKSPACES = 6

export function StatusPage() {
  const { t, i18n } = useTranslation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const status = useSystemStatus()
  const preview = isPreviewMode()
  const [detailsOpen, setDetailsOpen] = useState(false)
  const [createOpen, setCreateOpen] = useState(false)
  const detailsId = useId()

  const workspacesQuery = useQuery({
    queryKey: ['workspaces'],
    queryFn: () =>
      apiRequest<{ items: WorkspaceSummary[] }>('/workspaces', {
        validate: isItemsEnvelope,
      }),
  })

  const activeWorkspaces = Array.isArray(workspacesQuery.data?.items)
    ? workspacesQuery.data.items.filter((ws) => ws.status !== 'archived')
    : []

  const visibleWorkspaces = activeWorkspaces.slice(0, MAX_HOME_WORKSPACES)
  const hasMoreWorkspaces = activeWorkspaces.length > MAX_HOME_WORKSPACES
  const isSingleWorkspace = visibleWorkspaces.length === 1

  // Bound project lookups to at most 3 accessible workspaces to avoid request floods
  const workspacesForProjects = activeWorkspaces.slice(0, 3)
  const projectQueries = useQueries({
    queries: workspacesForProjects.map((ws) => ({
      queryKey: ['projects', ws.id],
      queryFn: () =>
        apiRequest<{ items: ProjectSummary[] }>(`/workspaces/${ws.id}/projects`, {
          validate: isItemsEnvelope,
        }),
      enabled: workspacesQuery.isSuccess,
      staleTime: 30_000,
    })),
  })

  const activeProjects = projectQueries.flatMap((query, index) => {
    const ws = workspacesForProjects[index]
    const items = Array.isArray(query.data?.items) ? query.data.items : []
    return items
      .filter((proj) => proj.status !== 'archived')
      .map((proj) => ({ ...proj, workspaceName: ws.name }))
  })

  const hasSplitLayout = activeProjects.length > 0

  const statusData = status.data
  const appAvailable = statusData?.application.status === 'available'
  const databaseReady = statusData?.database.status === 'ready'
  const identityNeedsConfig = statusData?.capabilities.identity_provider === 'configuration_required'

  let summaryTone: StatusTone = 'neutral'
  let summaryLabel = t('home.statusChecking')
  let summaryNote = ''

  if (preview) {
    summaryTone = 'warning'
    summaryLabel = t('home.statusPreviewSummary')
    summaryNote = t('home.statusPreviewDetail')
  } else if (status.isPending) {
    summaryTone = 'neutral'
    summaryLabel = t('home.statusChecking')
  } else if (status.isError && !statusData) {
    summaryTone = 'error'
    summaryLabel = t('home.statusDisconnected')
    summaryNote = t('status.apiHelp')
  } else if (status.isError && statusData) {
    summaryTone = 'warning'
    summaryLabel = t('home.statusReview')
    summaryNote = t('status.refreshFailed')
  } else if (statusData) {
    const allOperational = appAvailable && databaseReady && !identityNeedsConfig
    if (allOperational) {
      summaryTone = 'healthy'
      summaryLabel = t('home.statusAvailable')
    } else {
      summaryTone = 'warning'
      summaryLabel = t('home.statusReview')
      summaryNote = t('home.degradedNote')
    }
  }

  const lastUpdatedText =
    !preview && status.dataUpdatedAt > 0
      ? formatDateTime(new Date(status.dataUpdatedAt).toISOString(), i18n.language)
      : null

  const StatusIcon =
    summaryTone === 'healthy'
      ? CheckCircle2
      : summaryTone === 'error'
        ? CircleAlert
        : summaryTone === 'warning'
          ? AlertTriangle
          : Info

  const workspaceCountCaption =
    workspacesQuery.isSuccess && activeWorkspaces.length > 0
      ? t(activeWorkspaces.length === 1 ? 'home.workspaceCountOne' : 'home.workspaceCountMany', {
          count: formatCount(activeWorkspaces.length, i18n.language),
        })
      : null

  return (
    <div className={`home-canvas ${hasSplitLayout ? 'home-canvas-split' : 'home-canvas-solo'}`}>
      <header className="home-masthead">
        <div className="home-masthead-title">
          <h1 id="home-title">{t('home.title')}</h1>
          {workspaceCountCaption && (
            <span className="home-masthead-meta">{workspaceCountCaption}</span>
          )}
        </div>
        <Button type="button" size="sm" className="home-create-trigger" onClick={() => setCreateOpen(true)}>
          <Plus size={15} aria-hidden="true" />
          <span>{t('home.createWorkspace')}</span>
        </Button>
      </header>

      <div className={hasSplitLayout ? 'home-composition is-split' : 'home-composition'}>
        <section className="home-spaces" aria-labelledby="home-workspaces-title">
          <div className="home-region-head">
            <h2 id="home-workspaces-title">{t('home.workspaces')}</h2>
            {activeWorkspaces.length > 0 && !hasMoreWorkspaces && (
              <Link to="/workspaces" className="home-region-link">
                {t('home.allWorkspaces')}
              </Link>
            )}
          </div>

          {workspacesQuery.isPending ? (
            <div className="home-spaces-grid" role="status" aria-label={t('home.loadingWorkspaces')}>
              <div className="home-plate-skeleton" />
              <div className="home-plate-skeleton" />
            </div>
          ) : workspacesQuery.isError ? (
            <div className="notice notice-error home-inline-notice" role="alert">
              <CircleAlert size={17} aria-hidden="true" />
              <span className="notice-copy">{t('home.workspacesUnavailable')}</span>
              <Button
                variant="secondary"
                size="sm"
                type="button"
                onClick={() => void workspacesQuery.refetch()}
              >
                <RefreshCw size={14} aria-hidden="true" />
                <span>{t('common.retry')}</span>
              </Button>
            </div>
          ) : activeWorkspaces.length === 0 ? (
            <div className="home-empty-plate">
              <div className="home-empty-glyph" aria-hidden="true">
                <svg width="40" height="40" viewBox="0 0 40 40" fill="none">
                  <rect x="6" y="10" width="16" height="16" rx="2.5" stroke="currentColor" strokeWidth="1.4" />
                  <rect x="18" y="14" width="16" height="16" rx="2.5" stroke="currentColor" strokeWidth="1.4" strokeDasharray="3 3" />
                </svg>
              </div>
              <div className="home-empty-body">
                <p className="home-empty-title">{t('home.emptyWorkspacesTitle')}</p>
                <p className="home-empty-copy">{t('home.emptyWorkspacesCopy')}</p>
              </div>
              <Button type="button" variant="secondary" size="sm" onClick={() => setCreateOpen(true)}>
                <Plus size={14} aria-hidden="true" />
                <span>{t('home.createWorkspace')}</span>
              </Button>
            </div>
          ) : (
            <>
              <ul className={`home-spaces-grid ${isSingleWorkspace ? 'is-single' : ''}`}>
                {visibleWorkspaces.map((workspace) => (
                  <li key={workspace.id}>
                    <Link
                      to={`/workspaces/${workspace.id}`}
                      className={`home-plate ${isSingleWorkspace ? 'is-featured' : ''}`}
                    >
                      <div className="home-plate-top">
                        <WorkspaceMark
                          seed={`${workspace.id}:${workspace.name}`}
                          size={isSingleWorkspace ? 38 : 32}
                          className="home-plate-mark"
                        />
                        <span className="home-plate-arrow" aria-hidden="true">
                          <ArrowRight size={15} className="directional-icon" />
                        </span>
                      </div>
                      <div className="home-plate-copy">
                        <strong className="home-plate-title">
                          <bdi>{workspace.name}</bdi>
                        </strong>
                        {workspace.description && (
                          <span className="home-plate-desc">{workspace.description}</span>
                        )}
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>

              {hasMoreWorkspaces && (
                <Link to="/workspaces" className="home-more-link">
                  <span>
                    {t('home.viewAllCount', {
                      count: formatCount(activeWorkspaces.length, i18n.language),
                    })}
                  </span>
                  <ArrowRight size={14} className="directional-icon" aria-hidden="true" />
                </Link>
              )}
            </>
          )}
        </section>

        {hasSplitLayout && (
          <aside className="home-projects" aria-labelledby="home-projects-title">
            <div className="home-region-head">
              <h2 id="home-projects-title">{t('home.continueWork')}</h2>
              <span className="home-region-count">
                {formatCount(activeProjects.length, i18n.language)}
              </span>
            </div>
            <ul className="home-project-list">
              {activeProjects.map((project) => (
                <li key={project.id}>
                  <Link
                    to={`/workspaces/${project.workspace_id}/projects/${project.id}`}
                    className="home-project-item"
                  >
                    <div className="home-project-head">
                      <strong className="home-project-title">
                        <bdi>{project.name}</bdi>
                      </strong>
                      <ArrowRight size={14} className="home-project-arrow directional-icon" aria-hidden="true" />
                    </div>
                    <span className="home-project-parent">
                      <WorkspaceMark
                        seed={`${project.workspace_id}:${project.workspaceName}`}
                        size={14}
                        className="home-project-mark"
                      />
                      <span><bdi>{project.workspaceName}</bdi></span>
                    </span>
                    {project.description && (
                      <span className="home-project-desc">{project.description}</span>
                    )}
                  </Link>
                </li>
              ))}
            </ul>
          </aside>
        )}
      </div>

      <section className="home-env" aria-labelledby="home-status-title">
        <div className="home-env-bar">
          <div className="home-env-summary">
            <h2 id="home-status-title" className="home-env-label">{t('home.systemStatus')}</h2>
            <span className={`home-env-state tone-${summaryTone}`}>
              <StatusIcon size={14} aria-hidden="true" />
              <span>{summaryLabel}</span>
            </span>
            {summaryNote && <span className="home-env-note">{summaryNote}</span>}
          </div>

          <div className="home-env-controls">
            {!preview && status.isError && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => void status.refetch()}
              >
                <RefreshCw size={13} aria-hidden="true" />
                <span>{t('status.retry')}</span>
              </Button>
            )}
            <button
              type="button"
              className="home-details-toggle"
              aria-expanded={detailsOpen}
              aria-controls={detailsId}
              onClick={() => setDetailsOpen((open) => !open)}
            >
              <span>{detailsOpen ? t('home.hideDetails') : t('home.systemDetails')}</span>
              <ChevronDown
                size={14}
                aria-hidden="true"
                className={detailsOpen ? 'home-chevron-open' : undefined}
              />
            </button>
          </div>
        </div>

        {detailsOpen && (
          <div id={detailsId} className="home-details-panel">
            {status.isPending ? (
              <p className="home-details-loading" role="status">{t('status.reading')}</p>
            ) : !statusData ? (
              <div className="home-details-empty">
                <p>{t('status.apiHelp')}</p>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => void status.refetch()}
                >
                  <RefreshCw size={13} aria-hidden="true" />
                  <span>{t('status.retry')}</span>
                </Button>
              </div>
            ) : (
              <>
                <dl className="home-details-grid">
                  <div className="home-detail-item">
                    <dt>{t('status.application')}</dt>
                    <dd>
                      <span className={appAvailable ? 'tone-healthy' : 'tone-warning'}>
                        {appAvailable ? t('status.available') : t('status.degraded')}
                      </span>
                      <span className="home-meta-sep" aria-hidden="true">·</span>
                      <span className="technical-value">{statusData.application.version}</span>
                    </dd>
                  </div>

                  <div className="home-detail-item">
                    <dt>{t('status.engine')}</dt>
                    <dd>
                      <span className="technical-value">{statusData.engine.version}</span>
                      <span className="home-meta-sep" aria-hidden="true">·</span>
                      <span className="technical-value">{statusData.engine.runtime}</span>
                    </dd>
                  </div>

                  <div className="home-detail-item">
                    <dt>{t('status.database')}</dt>
                    <dd className={databaseReady ? 'tone-healthy' : 'tone-warning'}>
                      {databaseReady ? t('status.ready') : t('home.databaseUnavailable')}
                    </dd>
                  </div>

                  <div className="home-detail-item">
                    <dt>{t('status.identityProvider')}</dt>
                    <dd className={identityNeedsConfig ? 'tone-warning' : 'tone-healthy'}>
                      {identityNeedsConfig
                        ? t('status.configurationRequired')
                        : t('status.configured')}
                    </dd>
                  </div>

                  <div className="home-detail-item">
                    <dt>{t('status.projectDataApi')}</dt>
                    <dd className={statusData.capabilities.project_data_api ? 'tone-healthy' : undefined}>
                      {statusData.capabilities.project_data_api
                        ? t('status.available')
                        : t('status.notExposed')}
                    </dd>
                  </div>

                  <div className="home-detail-item">
                    <dt>{t('status.registryApi')}</dt>
                    <dd className={statusData.capabilities.registry_api ? 'tone-healthy' : undefined}>
                      {statusData.capabilities.registry_api
                        ? t('status.available')
                        : t('status.notExposed')}
                    </dd>
                  </div>
                </dl>

                <div className="home-details-footer">
                  <p className="home-boundary-note">{t('status.boundaryCopy')}</p>
                  <div className="home-details-meta">
                    {lastUpdatedText && (
                      <span>
                        {t('home.lastUpdated')}:{' '}
                        <span className="technical-value">{lastUpdatedText}</span>
                      </span>
                    )}
                    <button
                      type="button"
                      className="home-refresh-link"
                      disabled={status.isFetching}
                      onClick={() => void status.refetch()}
                    >
                      <RefreshCw size={13} aria-hidden="true" />
                      <span>{status.isFetching ? t('home.refreshing') : t('home.refresh')}</span>
                    </button>
                  </div>
                </div>
              </>
            )}
          </div>
        )}
      </section>

      {createOpen && (
        <CreateWorkspaceDialog
          onClose={() => setCreateOpen(false)}
          onCreated={async (workspace) => {
            setCreateOpen(false)
            await queryClient.invalidateQueries({ queryKey: ['workspaces'] })
            navigate(`/workspaces/${workspace.id}`)
          }}
        />
      )}
    </div>
  )
}

function CreateWorkspaceDialog({
  onClose,
  onCreated,
}: {
  onClose: () => void
  onCreated: (workspace: WorkspaceSummary) => Promise<void>
}) {
  const { t } = useTranslation()
  const titleId = useId()
  const descId = useId()
  const inputRef = useRef<HTMLInputElement | null>(null)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [error, setError] = useState('')

  const createMutation = useMutation({
    mutationFn: () =>
      apiRequest<WorkspaceSummary>('/workspaces', {
        method: 'POST',
        body: JSON.stringify({
          name: name.trim(),
          description: description.trim(),
        }),
      }),
    onSuccess: async (created) => {
      setName('')
      setDescription('')
      setError('')
      await onCreated(created)
    },
    onError: (cause) => {
      setError(cause instanceof Error && cause.message ? cause.message : t('home.createWorkspaceError'))
    },
  })

  useEffect(() => {
    const timer = window.setTimeout(() => inputRef.current?.focus(), 0)
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !createMutation.isPending) {
        event.preventDefault()
        onClose()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => {
      window.clearTimeout(timer)
      window.removeEventListener('keydown', handleKeyDown)
    }
  }, [onClose, createMutation.isPending])

  const trimmedName = name.trim()

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault()
    if (!trimmedName || createMutation.isPending) return
    setError('')
    createMutation.mutate()
  }

  return (
    <div
      className="confirm-backdrop"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget && !createMutation.isPending) onClose()
      }}
    >
      <div
        className="confirm-dialog home-create-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={descId}
      >
        <div>
          <h2 id={titleId} className="confirm-title">{t('home.createWorkspace')}</h2>
          <p id={descId} className="confirm-description">{t('home.createDialogDescription')}</p>
        </div>

        <form className="home-create-form" onSubmit={handleSubmit}>
          <label className="home-field">
            <span>{t('workspace.workspaceName')}</span>
            <input
              ref={inputRef}
              value={name}
              onChange={(event) => setName(event.target.value)}
              required
              maxLength={160}
              autoComplete="off"
            />
          </label>

          <label className="home-field">
            <span>{t('home.optionalDescription')}</span>
            <textarea
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              maxLength={4000}
              rows={2}
            />
          </label>

          {error && (
            <p role="alert" className="home-form-error">
              {error}
            </p>
          )}

          <div className="confirm-actions">
            <Button
              type="button"
              variant="ghost"
              disabled={createMutation.isPending}
              onClick={onClose}
            >
              {t('common.cancel')}
            </Button>
            <Button
              type="submit"
              disabled={createMutation.isPending || !trimmedName}
            >
              {createMutation.isPending ? t('home.creating') : t('home.createWorkspace')}
            </Button>
          </div>
        </form>
      </div>
    </div>
  )
}
