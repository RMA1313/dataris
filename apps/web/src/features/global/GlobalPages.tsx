import { useMemo, useRef, useState } from 'react'
import { useQueries, useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Eye, Pin, Search } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { apiRequest, isItemsEnvelope } from '../../shared/api/http'
import { useIdentity } from '../identity/identity-context'
import { isPreviewMode } from '../../shared/runtime'
import { matchesSearchQuery } from '../../shared/search/normalize'
import { isItemPinned, togglePinnedItem } from '../../shared/navigation/quickAccess'
import { formatCount } from '../../shared/format'
import { Button } from '../../shared/ui/Button'
import { InspectorPanel } from '../../shared/ui/InspectorPanel'
import { PageContainer } from '../../shared/ui/PageContainer'
import { PageHeader } from '../../shared/ui/PageHeader'
import { EmptyPlate, LoadingPlates, UnavailableState } from '../../shared/ui/StateViews'
import { Toast } from '../../shared/ui/Toast'

const IS_PREVIEW_BUILD =
  typeof __DATARIS_PREVIEW_MODE__ !== 'undefined' && __DATARIS_PREVIEW_MODE__ === true

type PreviewAssetRow = {
  id: string
  name: string
  description: string
  modality: string
  lifecycle_stage: string
  freshness_status: string
  quality_status: string
  reuse_status: string
  workspace_id: string
  project_ids: string[]
  metadata_complete: boolean
  logical_size_bytes: number
  updated_at: string
}

type PreviewSourceRow = {
  id: string
  name: string
  description: string
  publisher_name: string
  type: string
  status: string
  access_method: string
  update_cadence: string
  output_asset_count: number
  last_fetched_at: string | null
  schema_changed_at: string | null
}

type PreviewProjectRow = {
  id: string
  workspace_id: string
  workspace_name: string
  name: string
  description: string
  type: string
  phase: string
  execution_status: string
  schedule_status: string
  acceptance_status: string
  execution_progress: number | null
  asset_count: number
  target_end_at: string | null
}

type PreviewTaskRow = {
  id: string
  title: string
  project_id: string
  workspace_id: string
  project_name: string
  status: string
  priority: string
  due_at: string | null
}

async function fetchPreviewList<T>(endpoint: string): Promise<{ items: T[]; total: number }> {
  const res = await fetch(endpoint, { credentials: 'same-origin' })
  if (!res.ok) throw new Error('preview_endpoint_failed')
  return (await res.json()) as { items: T[]; total: number }
}

function notifyQuickAccessChanged() {
  window.dispatchEvent(new CustomEvent('dataris:quick-access-changed'))
}

export function GlobalProjectsPage() {
  const { t, i18n } = useTranslation()
  const { user } = useIdentity()
  const userId = user?.id ?? ''
  const preview = IS_PREVIEW_BUILD && isPreviewMode()
  const [query, setQuery] = useState('')
  const [inspected, setInspected] = useState<PreviewProjectRow | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const triggerRef = useRef<HTMLButtonElement | null>(null)

  const previewQuery = useQuery({
    queryKey: [IS_PREVIEW_BUILD ? 'preview-feed' : 'disabled', 'projects'],
    queryFn: () =>
      IS_PREVIEW_BUILD
        ? fetchPreviewList<PreviewProjectRow>('/api/v1/_preview/projects')
        : Promise.resolve({ items: [] as PreviewProjectRow[], total: 0 }),
    enabled: preview,
  })

  const workspacesQuery = useQuery({
    queryKey: ['workspaces'],
    queryFn: () => apiRequest<{ items: { id: string; name: string }[] }>('/workspaces', { validate: isItemsEnvelope }),
    enabled: !preview,
  })
  const wsList = Array.isArray(workspacesQuery.data?.items) ? workspacesQuery.data.items.slice(0, 6) : []
  const connectedProjQueries = useQueries({
    queries: wsList.map((ws) => ({
      queryKey: ['projects', ws.id],
      queryFn: () => apiRequest<{ items: { id: string; workspace_id: string; name: string; description: string | null; status?: string }[] }>(
        `/workspaces/${ws.id}/projects`,
        { validate: isItemsEnvelope },
      ),
      enabled: !preview && workspacesQuery.isSuccess,
    })),
  })

  const rows: PreviewProjectRow[] = useMemo(() => {
    if (preview) return previewQuery.data?.items ?? []
    return connectedProjQueries.flatMap((q, i) => {
      const ws = wsList[i]
      const items = Array.isArray(q.data?.items) ? q.data.items : []
      return items.map((p) => ({
        id: p.id,
        workspace_id: ws.id,
        workspace_name: ws.name,
        name: p.name,
        description: p.description ?? '',
        type: 'workspace_project',
        phase: 'active',
        execution_status: p.status ?? 'active',
        schedule_status: 'unavailable',
        acceptance_status: 'unavailable',
        execution_progress: null,
        asset_count: 0,
        target_end_at: null,
      }))
    })
  }, [preview, previewQuery.data, connectedProjQueries, wsList])

  const filtered = useMemo(
    () => rows.filter((r) => matchesSearchQuery(query, r.name, r.description, r.workspace_name)),
    [rows, query],
  )

  const handlePin = (row: PreviewProjectRow) => {
    togglePinnedItem(userId, {
      id: row.id,
      kind: 'project',
      title: row.name,
      subtitle: row.workspace_name,
      to: `/workspaces/${row.workspace_id}/projects/${row.id}`,
    })
    notifyQuickAccessChanged()
    setToast(isItemPinned(userId, 'project', row.id) ? t('quickAccess.pinnedDone') : t('quickAccess.unpinnedDone'))
  }

  return (
    <PageContainer family="dense">
      <PageHeader
        title={t('navigation.projects')}
        description={t('global.projectsIntro')}
        meta={filtered.length > 0 ? formatCount(filtered.length, i18n.language) : undefined}
      />

      <div className="toolbar-row">
        <div className="toolbar-search">
          <Search size={15} aria-hidden="true" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t('global.searchProjects')}
            aria-label={t('global.searchProjects')}
          />
        </div>
      </div>

      {preview && previewQuery.isPending ? (
        <LoadingPlates count={3} />
      ) : filtered.length === 0 ? (
        <EmptyPlate title={t('global.noProjects')} />
      ) : (
        <div className="entity-table-wrap">
          <table className="entity-table">
            <thead>
              <tr>
                <th>{t('common.name')}</th>
                <th>{t('common.workspace')}</th>
                <th>{t('common.status')}</th>
                {preview && <th>{t('global.progress')}</th>}
                <th className="table-actions-col">{t('common.actions')}</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((row) => {
                const pinned = isItemPinned(userId, 'project', row.id)
                return (
                  <tr key={row.id}>
                    <td>
                      <Link className="entity-primary-link" to={`/workspaces/${row.workspace_id}/projects/${row.id}`}>
                        <bdi>{row.name}</bdi>
                      </Link>
                      {row.description && <p className="entity-row-sub"><bdi>{row.description}</bdi></p>}
                    </td>
                    <td><bdi>{row.workspace_name}</bdi></td>
                    <td>
                      <span className="status-tag">{row.schedule_status !== 'unavailable' ? row.schedule_status : row.execution_status}</span>
                    </td>
                    {preview && (
                      <td className="tabular-nums">
                        {row.execution_progress !== null ? `${formatCount(row.execution_progress, i18n.language)}%` : t('common.unavailable')}
                      </td>
                    )}
                    <td className="table-actions-cell">
                      <button
                        type="button"
                        className="icon-button"
                        aria-label={`${t('inspector.inspect')} ${row.name}`}
                        onClick={(e) => {
                          triggerRef.current = e.currentTarget
                          setInspected(row)
                        }}
                      >
                        <Eye size={15} aria-hidden="true" />
                      </button>
                      <button
                        type="button"
                        className={`icon-button${pinned ? ' is-pinned' : ''}`}
                        aria-pressed={pinned}
                        aria-label={pinned ? t('quickAccess.unpin') : t('quickAccess.pin')}
                        onClick={() => handlePin(row)}
                      >
                        <Pin size={15} aria-hidden="true" />
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      <InspectorPanel
        open={Boolean(inspected)}
        title={inspected?.name ?? ''}
        subtitle={inspected?.workspace_name}
        fullPageTo={inspected ? `/workspaces/${inspected.workspace_id}/projects/${inspected.id}` : undefined}
        onClose={() => setInspected(null)}
        returnFocusRef={triggerRef}
      >
        {inspected && (
          <dl className="inspector-meta-list">
            <div><dt>{t('common.description')}</dt><dd>{inspected.description || t('common.unavailable')}</dd></div>
            <div><dt>{t('global.phase')}</dt><dd>{inspected.phase}</dd></div>
            <div><dt>{t('common.status')}</dt><dd>{inspected.execution_status}</dd></div>
            <div><dt>{t('global.schedule')}</dt><dd>{inspected.schedule_status}</dd></div>
            <div><dt>{t('global.acceptance')}</dt><dd>{inspected.acceptance_status}</dd></div>
            {preview && (
              <div>
                <dt>{t('global.progress')}</dt>
                <dd className="tabular-nums">
                  {inspected.execution_progress !== null ? `${formatCount(inspected.execution_progress, i18n.language)}%` : t('common.unavailable')}
                </dd>
              </div>
            )}
          </dl>
        )}
      </InspectorPanel>

      <Toast message={toast} onDismiss={() => setToast(null)} />
    </PageContainer>
  )
}

export function GlobalCatalogPage() {
  const { t, i18n } = useTranslation()
  const { user } = useIdentity()
  const userId = user?.id ?? ''
  const preview = IS_PREVIEW_BUILD && isPreviewMode()
  const [query, setQuery] = useState('')
  const [modalityFilter, setModalityFilter] = useState('')
  const [inspected, setInspected] = useState<PreviewAssetRow | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const triggerRef = useRef<HTMLButtonElement | null>(null)

  const assetsQuery = useQuery({
    queryKey: [IS_PREVIEW_BUILD ? 'preview-feed' : 'disabled', 'assets'],
    queryFn: () =>
      IS_PREVIEW_BUILD
        ? fetchPreviewList<PreviewAssetRow>('/api/v1/_preview/assets')
        : Promise.resolve({ items: [] as PreviewAssetRow[], total: 0 }),
    enabled: preview,
  })

  const filtered = useMemo(() => {
    const items = assetsQuery.data?.items ?? []
    return items.filter(
      (a) =>
        (!modalityFilter || a.modality === modalityFilter) &&
        matchesSearchQuery(query, a.name, a.description, a.modality),
    )
  }, [assetsQuery.data, query, modalityFilter])

  const modalities = useMemo(() => {
    const set = new Set((assetsQuery.data?.items ?? []).map((a) => a.modality))
    return [...set].sort()
  }, [assetsQuery.data])

  if (!preview) {
    return (
      <PageContainer family="dense">
        <PageHeader title={t('navigation.dataAssets')} />
        <UnavailableState
          title={t('global.catalogConnectedTitle')}
          description={t('global.catalogConnectedDesc')}
          action={
            <Link to="/workspaces" className="btn-secondary-link">
              {t('navigation.workspaces')}
            </Link>
          }
        />
      </PageContainer>
    )
  }

  return (
    <PageContainer family="dense">
      <PageHeader
        title={t('navigation.dataAssets')}
        description={t('global.catalogIntro')}
        meta={filtered.length > 0 ? formatCount(filtered.length, i18n.language) : undefined}
      />

      <div className="toolbar-row">
        <div className="toolbar-search">
          <Search size={15} aria-hidden="true" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t('global.searchAssets')}
            aria-label={t('global.searchAssets')}
          />
        </div>
        <select
          className="toolbar-select"
          value={modalityFilter}
          onChange={(e) => setModalityFilter(e.target.value)}
          aria-label={t('global.modality')}
        >
          <option value="">{t('global.allModalities')}</option>
          {modalities.map((m) => (
            <option key={m} value={m}>{m}</option>
          ))}
        </select>
      </div>

      {assetsQuery.isPending ? (
        <LoadingPlates count={3} />
      ) : filtered.length === 0 ? (
        <EmptyPlate title={t('global.noAssets')} />
      ) : (
        <div className="entity-table-wrap">
          <table className="entity-table">
            <thead>
              <tr>
                <th>{t('common.name')}</th>
                <th>{t('global.modality')}</th>
                <th>{t('global.freshness')}</th>
                <th>{t('global.quality')}</th>
                <th className="table-actions-col">{t('common.actions')}</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((asset) => {
                const pinned = isItemPinned(userId, 'asset', asset.id)
                const projectTarget = asset.project_ids[0]
                  ? `/workspaces/${asset.workspace_id}/projects/${asset.project_ids[0]}/catalog?from=catalog`
                  : '/workspaces'
                return (
                  <tr key={asset.id}>
                    <td>
                      <button
                        type="button"
                        className="entity-link-btn"
                        onClick={(e) => {
                          triggerRef.current = e.currentTarget
                          setInspected(asset)
                        }}
                      >
                        <bdi>{asset.name}</bdi>
                      </button>
                      <p className="entity-row-sub"><bdi>{asset.description}</bdi></p>
                    </td>
                    <td><span className="status-tag">{asset.modality}</span></td>
                    <td>{asset.freshness_status}</td>
                    <td>{asset.quality_status}</td>
                    <td className="table-actions-cell">
                      <button
                        type="button"
                        className="icon-button"
                        aria-label={`${t('inspector.inspect')} ${asset.name}`}
                        onClick={(e) => {
                          triggerRef.current = e.currentTarget
                          setInspected(asset)
                        }}
                      >
                        <Eye size={15} aria-hidden="true" />
                      </button>
                      <button
                        type="button"
                        className={`icon-button${pinned ? ' is-pinned' : ''}`}
                        aria-pressed={pinned}
                        aria-label={pinned ? t('quickAccess.unpin') : t('quickAccess.pin')}
                        onClick={() => {
                          togglePinnedItem(userId, {
                            id: asset.id,
                            kind: 'asset',
                            title: asset.name,
                            subtitle: asset.modality,
                            to: projectTarget,
                          })
                          notifyQuickAccessChanged()
                          setToast(isItemPinned(userId, 'asset', asset.id) ? t('quickAccess.pinnedDone') : t('quickAccess.unpinnedDone'))
                        }}
                      >
                        <Pin size={15} aria-hidden="true" />
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      <InspectorPanel
        open={Boolean(inspected)}
        title={inspected?.name ?? ''}
        subtitle={inspected?.modality}
        fullPageTo={
          inspected?.project_ids[0]
            ? `/workspaces/${inspected.workspace_id}/projects/${inspected.project_ids[0]}/catalog?from=catalog`
            : undefined
        }
        onClose={() => setInspected(null)}
        returnFocusRef={triggerRef}
      >
        {inspected && (
          <dl className="inspector-meta-list">
            <div><dt>{t('common.description')}</dt><dd>{inspected.description}</dd></div>
            <div><dt>{t('global.modality')}</dt><dd>{inspected.modality}</dd></div>
            <div><dt>{t('global.lifecycle')}</dt><dd>{inspected.lifecycle_stage}</dd></div>
            <div><dt>{t('global.freshness')}</dt><dd>{inspected.freshness_status}</dd></div>
            <div><dt>{t('global.quality')}</dt><dd>{inspected.quality_status}</dd></div>
            <div><dt>{t('global.reuse')}</dt><dd>{inspected.reuse_status}</dd></div>
            <div>
              <dt>{t('global.metadataComplete')}</dt>
              <dd>{inspected.metadata_complete ? t('common.yes') : t('common.no')}</dd>
            </div>
          </dl>
        )}
      </InspectorPanel>

      <Toast message={toast} onDismiss={() => setToast(null)} />
    </PageContainer>
  )
}

export function GlobalSourcesPage() {
  const { t, i18n } = useTranslation()
  const preview = IS_PREVIEW_BUILD && isPreviewMode()
  const [query, setQuery] = useState('')
  const [inspected, setInspected] = useState<PreviewSourceRow | null>(null)
  const triggerRef = useRef<HTMLButtonElement | null>(null)

  const sourcesQuery = useQuery({
    queryKey: [IS_PREVIEW_BUILD ? 'preview-feed' : 'disabled', 'sources'],
    queryFn: () =>
      IS_PREVIEW_BUILD
        ? fetchPreviewList<PreviewSourceRow>('/api/v1/_preview/sources')
        : Promise.resolve({ items: [] as PreviewSourceRow[], total: 0 }),
    enabled: preview,
  })

  const filtered = useMemo(
    () => (sourcesQuery.data?.items ?? []).filter((s) => matchesSearchQuery(query, s.name, s.publisher_name, s.type, s.status)),
    [sourcesQuery.data, query],
  )

  if (!preview) {
    return (
      <PageContainer family="dense">
        <PageHeader title={t('navigation.sourceAtlas')} />
        <UnavailableState
          title={t('global.sourcesConnectedTitle')}
          description={t('global.sourcesConnectedDesc')}
          action={<Button variant="secondary" type="button" onClick={() => window.history.back()}>{t('common.back')}</Button>}
        />
      </PageContainer>
    )
  }

  return (
    <PageContainer family="dense">
      <PageHeader
        title={t('navigation.sourceAtlas')}
        description={t('global.sourcesIntro')}
        meta={filtered.length > 0 ? formatCount(filtered.length, i18n.language) : undefined}
      />
      <div className="toolbar-row">
        <div className="toolbar-search">
          <Search size={15} aria-hidden="true" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t('global.searchSources')}
            aria-label={t('global.searchSources')}
          />
        </div>
      </div>

      {sourcesQuery.isPending ? (
        <LoadingPlates count={3} />
      ) : filtered.length === 0 ? (
        <EmptyPlate title={t('global.noSources')} />
      ) : (
        <div className="entity-table-wrap">
          <table className="entity-table">
            <thead>
              <tr>
                <th>{t('common.name')}</th>
                <th>{t('global.publisher')}</th>
                <th>{t('global.sourceType')}</th>
                <th>{t('common.status')}</th>
                <th className="table-actions-col">{t('common.actions')}</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((src) => (
                <tr key={src.id}>
                  <td>
                    <button
                      type="button"
                      className="entity-link-btn"
                      onClick={(e) => {
                        triggerRef.current = e.currentTarget
                        setInspected(src)
                      }}
                    >
                      <bdi>{src.name}</bdi>
                    </button>
                  </td>
                  <td><bdi>{src.publisher_name}</bdi></td>
                  <td>{src.type}</td>
                  <td><span className={`status-tag${src.status === 'schema_changed' ? ' is-warning' : ''}`}>{src.status}</span></td>
                  <td className="table-actions-cell">
                    <button
                      type="button"
                      className="icon-button"
                      aria-label={`${t('inspector.inspect')} ${src.name}`}
                      onClick={(e) => {
                        triggerRef.current = e.currentTarget
                        setInspected(src)
                      }}
                    >
                      <Eye size={15} aria-hidden="true" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <InspectorPanel
        open={Boolean(inspected)}
        title={inspected?.name ?? ''}
        subtitle={inspected?.publisher_name}
        onClose={() => setInspected(null)}
        returnFocusRef={triggerRef}
      >
        {inspected && (
          <dl className="inspector-meta-list">
            <div><dt>{t('common.description')}</dt><dd>{inspected.description}</dd></div>
            <div><dt>{t('global.sourceType')}</dt><dd>{inspected.type}</dd></div>
            <div><dt>{t('common.status')}</dt><dd>{inspected.status}</dd></div>
            <div><dt>{t('global.cadence')}</dt><dd>{inspected.update_cadence}</dd></div>
            <div><dt>{t('global.outputAssets')}</dt><dd className="tabular-nums">{formatCount(inspected.output_asset_count, i18n.language)}</dd></div>
          </dl>
        )}
      </InspectorPanel>
    </PageContainer>
  )
}

export function MyWorkPage() {
  const { t, i18n } = useTranslation()
  const preview = IS_PREVIEW_BUILD && isPreviewMode()
  const tasksQuery = useQuery({
    queryKey: [IS_PREVIEW_BUILD ? 'preview-feed' : 'disabled', 'tasks'],
    queryFn: () =>
      IS_PREVIEW_BUILD
        ? fetchPreviewList<PreviewTaskRow>('/api/v1/_preview/tasks')
        : Promise.resolve({ items: [] as PreviewTaskRow[], total: 0 }),
    enabled: preview,
  })

  if (!preview) {
    return (
      <PageContainer family="dense">
        <PageHeader title={t('navigation.myWork')} />
        <UnavailableState
          title={t('global.myWorkConnectedTitle')}
          description={t('global.myWorkConnectedDesc')}
        />
      </PageContainer>
    )
  }

  const items = tasksQuery.data?.items ?? []

  return (
    <PageContainer family="dense">
      <PageHeader
        title={t('navigation.myWork')}
        description={t('global.myWorkIntro')}
        meta={items.length > 0 ? formatCount(items.length, i18n.language) : undefined}
      />
      {tasksQuery.isPending ? (
        <LoadingPlates count={3} />
      ) : items.length === 0 ? (
        <EmptyPlate title={t('global.noTasks')} />
      ) : (
        <div className="entity-table-wrap">
          <table className="entity-table">
            <thead>
              <tr>
                <th>{t('common.name')}</th>
                <th>{t('common.project')}</th>
                <th>{t('common.status')}</th>
                <th>{t('global.dueDate')}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((task) => (
                <tr key={task.id}>
                  <td><bdi>{task.title}</bdi></td>
                  <td>
                    <Link className="entity-primary-link" to={`/workspaces/${task.workspace_id}/projects/${task.project_id}`}>
                      <bdi>{task.project_name}</bdi>
                    </Link>
                  </td>
                  <td><span className="status-tag">{task.status}</span></td>
                  <td className="tabular-nums">{task.due_at ? task.due_at.slice(0, 10) : t('common.unavailable')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </PageContainer>
  )
}
