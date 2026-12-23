import { useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { isItemsEnvelope, isTotalPaginatedEnvelope } from '../../shared/api/http'
import { formatBytes, formatCount } from '../../shared/format'
import { PageHeader } from '../../shared/ui/PageHeader'
import {
  catalogApi,
  catalogRoot,
  catalogSections,
  labelOf,
  type CatalogCapabilities,
  type CatalogEntity,
  type EntityKind,
} from './catalog-api'
import { AssetEngineeringWorkspace } from './AssetEngineeringWorkspace'
import { AssetStorageManagement } from './AssetStorageManagement'
import {
  AssetPreview,
  AssociationControls,
  AssociationPanel,
  BronzeOperations,
  Evidence,
  IdentityResolver,
  MetadataEditor,
  RegistrationPanel,
  Related,
} from './CatalogRecordControls'

export function CatalogPage() {
  const { t, i18n } = useTranslation()
  const { workspaceId = '', projectId = '', kind: routeKind } = useParams()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const [search, setSearch] = useState(params.get('q') ?? '')
  const kind = (routeKind as EntityKind | undefined) || (params.get('view') as EntityKind) || 'datasets'
  const q = params.get('q') ?? ''
  const offset = Number(params.get('offset') ?? 0)
  const sort = params.get('sort') ?? 'name'
  const base = catalogRoot(workspaceId, projectId)

  const result = useQuery({
    queryKey: ['catalog', workspaceId, projectId, kind, q, offset, sort],
    queryFn: async () => {
      const payload = await catalogApi<unknown>(
        `/workspaces/${workspaceId}/projects/${projectId}/catalog/${kind}?q=${encodeURIComponent(q)}&limit=50&offset=${offset}&sort=${sort}`,
      )
      if (!isTotalPaginatedEnvelope<CatalogEntity>(payload)) {
        throw new Error(t('apiErrors.invalid_response'))
      }
      return payload
    },
  })
  const capabilities = useQuery({
    queryKey: ['catalog-capabilities', workspaceId, projectId],
    queryFn: () =>
      catalogApi<CatalogCapabilities>(`/workspaces/${workspaceId}/projects/${projectId}/catalog/capabilities`),
  })

  const updateQuery = (changes: Record<string, string>) => {
    const next = new URLSearchParams(params)
    Object.entries(changes).forEach(([key, value]) => (value ? next.set(key, value) : next.delete(key)))
    setParams(next)
  }

  const rows = Array.isArray(result.data?.items) ? result.data.items : []
  const total = result.data?.total ?? 0

  return (
    <div className="page-canvas page-canvas-wide">
      <PageHeader
        breadcrumbs={[{ label: t('common.project'), to: `/workspaces/${workspaceId}/projects/${projectId}` }, { label: t('catalog.title') }]}
        title={t('catalog.title')}
        description={t('catalog.summary')}
        actions={
          <Link className="ui-button ui-button-default" to={`/workspaces/${workspaceId}/projects/${projectId}/acquisitions`}>
            {t('catalog.addData')}
          </Link>
        }
      />
      <nav className="catalog-tabs" aria-label={t('catalog.title')}>
        {catalogSections.map((item) => (
          <button
            key={item.kind}
            className={`ui-button ${kind === item.kind ? 'ui-button-default' : 'ui-button-ghost'}`}
            aria-current={kind === item.kind ? 'page' : undefined}
            onClick={() => {
              const next = new URLSearchParams(params)
              next.delete('view')
              next.delete('offset')
              navigate(`${base}/${item.kind}${next.size ? `?${next}` : ''}`)
            }}
          >
            {t(`catalog.${item.kind}`)}
          </button>
        ))}
      </nav>
      <form
        className="project-form catalog-search"
        role="search"
        onSubmit={(event) => {
          event.preventDefault()
          updateQuery({ q: search, offset: '' })
        }}
      >
        <label htmlFor="catalog-search">{t('catalog.search')}</label>
        <div>
          <input
            id="catalog-search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder={t('catalog.searchPlaceholder')}
          />
          <button className="ui-button ui-button-default">{t('catalog.search')}</button>
        </div>
        <label htmlFor="catalog-sort">{t('catalog.sortBy')}</label>
        <select id="catalog-sort" value={sort} onChange={(event) => updateQuery({ sort: event.target.value, offset: '' })}>
          <option value="name">{t('common.name')}</option>
          <option value="version">{t('catalog.sortVersion')}</option>
          <option value="published_at">{t('catalog.sortPublished')}</option>
          <option value="format">{t('catalog.sortFormat')}</option>
          <option value="original_filename">{t('catalog.sortFilename')}</option>
          <option value="media_type">{t('catalog.sortMediaType')}</option>
          <option value="updated_at">{t('catalog.sortUpdated')}</option>
          <option value="created_at">{t('catalog.sortCreated')}</option>
          <option value="registered_at">{t('catalog.sortRegistered')}</option>
          <option value="observed_at">{t('catalog.sortObserved')}</option>
          <option value="byte_size">{t('catalog.sortByteSize')}</option>
        </select>
      </form>

      {result.isPending ? (
        <div role="status">{t('catalog.loading')}</div>
      ) : result.isError ? (
        <div role="alert" className="notice notice-error">
          {result.error.message}
        </div>
      ) : rows.length ? (
        <>
          <div className="catalog-table-wrap">
            <table className="catalog-table">
              <thead>
                <tr>
                  <th>{t(`catalog.${kind}`)}</th>
                  <th>{t('catalog.descriptionFormat')}</th>
                  <th>{t('catalog.canonicalId')}</th>
                  <th>{t('catalog.details')}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <strong>{labelOf(item, kind)}</strong>
                    </td>
                    <td>
                      {item.description ||
                        item.format ||
                        item.media_type ||
                        (item.byte_size != null ? formatBytes(item.byte_size, i18n.language) : '—')}
                    </td>
                    <td>
                      <code dir="ltr">{item.id}</code>
                    </td>
                    <td>
                      <Link to={`${base}/${kind}/${item.id}`}>{t('catalog.open')}</Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="catalog-pagination">
            <span>
              {t('catalog.recordRange', {
                total: formatCount(total, i18n.language),
                from: formatCount(offset + 1, i18n.language),
                to: formatCount(Math.min(offset + rows.length, total), i18n.language),
              })}
            </span>
            <div>
              <button
                className="ui-button ui-button-secondary"
                disabled={!offset}
                onClick={() => updateQuery({ offset: String(Math.max(0, offset - 50)) })}
              >
                {t('common.previous')}
              </button>
              <button
                className="ui-button ui-button-secondary"
                disabled={offset + rows.length >= total}
                onClick={() => updateQuery({ offset: String(offset + 50) })}
              >
                {t('common.next')}
              </button>
            </div>
          </div>
        </>
      ) : (
        <div className="empty-panel">{t('catalog.empty')}</div>
      )}
      {capabilities.data?.can_associate && (
        <RegistrationPanel workspaceId={workspaceId} projectId={projectId} onSaved={() => void result.refetch()} />
      )}
    </div>
  )
}

export function DatasetPage() {
  return <DatasetWorkspace />
}

function DatasetWorkspace() {
  const { t, i18n } = useTranslation()
  const { workspaceId = '', projectId = '', datasetId = '' } = useParams()
  const base = catalogRoot(workspaceId, projectId)
  const query = useQuery({
    queryKey: ['catalog-entity', workspaceId, projectId, 'datasets', datasetId],
    queryFn: () =>
      catalogApi<
        CatalogEntity & {
          sources?: CatalogEntity[]
          publishers?: CatalogEntity[]
          collectors?: CatalogEntity[]
          releases?: CatalogEntity[]
          snapshots?: CatalogEntity[]
          distributions?: CatalogEntity[]
          assets?: CatalogEntity[]
        }
      >(`/workspaces/${workspaceId}/projects/${projectId}/catalog/datasets/${datasetId}`),
  })
  const evidence = useQuery({
    queryKey: ['catalog-evidence', workspaceId, projectId, datasetId],
    queryFn: () =>
      catalogApi<Record<string, unknown>>(
        `/workspaces/${workspaceId}/projects/${projectId}/catalog/datasets/${datasetId}/evidence`,
      ),
  })
  const [tab, setTab] = useState('overview')

  if (query.isPending) return <div className="page-canvas page-canvas-wide"><div role="status">{t('catalog.loading')}</div></div>
  if (query.isError) return <div className="page-canvas page-canvas-wide"><div role="alert" className="notice notice-error">{query.error.message}</div></div>

  const item = query.data
  const tabs = [
    ['overview', t('catalog.tabOverview')],
    ['metadata', t('catalog.tabMetadata')],
    ['files', t('catalog.tabFiles')],
    ['versions', t('catalog.tabVersions')],
    ['evidence', t('catalog.tabEvidence')],
  ]
  const related: CatalogEntity[] = [
    ...(item.sources ?? []),
    ...(item.publishers ?? []),
    ...(item.collectors ?? []),
    ...(item.releases ?? []),
    ...(item.snapshots ?? []),
    ...(item.distributions ?? []),
    ...(item.assets ?? []),
  ]
  const grouped: Record<string, CatalogEntity[]> = {
    files: [...(item.distributions ?? []), ...(item.assets ?? [])],
    versions: [...(item.releases ?? []), ...(item.snapshots ?? [])],
  }

  return (
    <div className="page-canvas page-canvas-wide">
      <PageHeader
        breadcrumbs={[{ label: t('catalog.title'), to: base }, { label: labelOf(item, 'datasets') }]}
        eyebrow={t('catalog.dataset')}
        title={labelOf(item, 'datasets')}
        description={item.description || t('catalog.noDescriptionRecorded')}
        actions={
          <Link className="ui-button ui-button-secondary" to={`${base}/datasets`}>
            {t('common.backToCatalog')}
          </Link>
        }
      />
      <nav className="dataset-tabs" aria-label={t('catalog.datasetViews')}>
        {tabs.map(([key, label]) => (
          <button
            key={key}
            className={tab === key ? 'selected' : ''}
            aria-current={tab === key ? 'page' : undefined}
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
      </nav>
      {tab === 'overview' && (
        <>
          <section className="dataset-summary">
            <div>
              <span>{t('catalog.canonicalId')}</span>
              <code dir="ltr">{item.id}</code>
            </div>
            <div>
              <span>{t('catalog.relatedRecords')}</span>
              <strong>{formatCount(related.length, i18n.language)}</strong>
            </div>
            <div>
              <span>{t('catalog.assets')}</span>
              <strong>{formatCount(item.assets?.length ?? 0, i18n.language)}</strong>
            </div>
            <div>
              <span>{t('catalog.persistedEvidence')}</span>
              <strong>
                {evidence.isPending ? '…' : evidence.isError ? t('common.notAvailable') : t('common.available')}
              </strong>
            </div>
          </section>
          <section className="catalog-section">
            <h2>{t('catalog.relatedRecords')}</h2>
            <Related base={base} records={related} />
          </section>
          <p className="capability-note">{t('catalog.evidenceCapabilityNote')}</p>
        </>
      )}
      {tab === 'metadata' && (
        <dl className="project-details">
          <dt>{t('catalog.canonicalId')}</dt>
          <dd>
            <code dir="ltr">{item.id}</code>
          </dd>
          <dt>{t('common.description')}</dt>
          <dd>{item.description || '—'}</dd>
          <dt>{t('catalog.tabMetadata')}</dt>
          <dd>
            <pre dir="ltr">{JSON.stringify(item.metadata ?? {}, null, 2)}</pre>
          </dd>
        </dl>
      )}
      {(tab === 'files' || tab === 'versions') && (
        <section className="catalog-section">
          <h2>{tabs.find(([key]) => key === tab)?.[1]}</h2>
          <Related base={base} records={grouped[tab] ?? []} />
        </section>
      )}
      {tab === 'evidence' && (
        <section className="catalog-section">
          <h2>{t('catalog.persistedEvidence')}</h2>
          {evidence.isPending ? (
            <p role="status">{t('catalog.loading')}</p>
          ) : evidence.isError ? (
            <p role="alert">{evidence.error.message}</p>
          ) : (
            <Evidence data={evidence.data ?? {}} />
          )}
        </section>
      )}
    </div>
  )
}

type AssetOperationSummary = {
  operation_id: string
  status: string
  attempt: number
  execution_id: string | null
  output_asset_ids: string[]
  failure: Record<string, unknown>
}

export function EntityPage() {
  const { t, i18n } = useTranslation()
  const { workspaceId = '', projectId = '', datasetId, kind: routeKind, entityId } = useParams()
  const kind = (routeKind || 'datasets') as EntityKind
  const id = entityId || datasetId || ''
  const base = catalogRoot(workspaceId, projectId)
  const queryClient = useQueryClient()

  const query = useQuery({
    queryKey: ['catalog-entity', workspaceId, projectId, kind, id],
    queryFn: () =>
      catalogApi<
        CatalogEntity & {
          sources?: CatalogEntity[]
          publishers?: CatalogEntity[]
          datasets?: CatalogEntity[]
          collectors?: CatalogEntity[]
          releases?: CatalogEntity[]
          snapshots?: CatalogEntity[]
          distributions?: CatalogEntity[]
          assets?: CatalogEntity[]
          locations?: { id: string; storage_id: string; availability: string; integrity_status: string }[]
        }
      >(`/workspaces/${workspaceId}/projects/${projectId}/catalog/${kind}/${id}`),
  })
  const capabilities = useQuery({
    queryKey: ['catalog-capabilities', workspaceId, projectId],
    queryFn: () =>
      catalogApi<CatalogCapabilities>(`/workspaces/${workspaceId}/projects/${projectId}/catalog/capabilities`),
  })
  const evidence = useQuery({
    queryKey: ['catalog-evidence', workspaceId, projectId, id],
    enabled: kind === 'datasets',
    queryFn: () =>
      catalogApi<Record<string, unknown>>(
        `/workspaces/${workspaceId}/projects/${projectId}/catalog/datasets/${id}/evidence`,
      ),
  })
  const operations = useQuery({
    queryKey: ['asset-operations', workspaceId, projectId, id],
    enabled: kind === 'assets',
    refetchInterval: (q) =>
      Array.isArray(q.state.data?.items) && q.state.data.items.some((item) => item.status === 'queued' || item.status === 'running')
        ? 2000
        : false,
    queryFn: async () => {
      const payload = await catalogApi<unknown>(
        `/workspaces/${workspaceId}/projects/${projectId}/operations?asset_id=${id}`,
      )
      if (!isItemsEnvelope<AssetOperationSummary>(payload)) {
        throw new Error(t('apiErrors.invalid_response'))
      }
      return payload
    },
  })

  const heading = query.data ? labelOf(query.data, kind) : t('catalog.details')
  const related = useMemo(
    () =>
      query.data
        ? [
            ...(query.data.dataset ? [query.data.dataset as CatalogEntity] : []),
            ...(query.data.sources ?? []),
            ...(query.data.publishers ?? []),
            ...(query.data.collectors ?? []),
            ...(query.data.releases ?? []),
            ...(query.data.snapshots ?? []),
            ...(query.data.distributions ?? []),
            ...(query.data.assets ?? []),
          ]
        : [],
    [query.data],
  )

  if (query.isPending) return <div className="page-canvas page-canvas-wide"><div role="status">{t('catalog.loading')}</div></div>
  if (query.isError) return <div className="page-canvas page-canvas-wide"><div role="alert" className="notice notice-error">{query.error.message}</div></div>

  const item = query.data
  const opItems = Array.isArray(operations.data?.items) ? operations.data.items : []

  return (
    <div className="page-canvas page-canvas-wide">
      <PageHeader
        breadcrumbs={[{ label: t('catalog.title'), to: base }, { label: heading }]}
        eyebrow={t(`catalog.${kind}`)}
        title={heading}
        description={item.description || item.media_type || item.format || t('catalog.descriptionUnavailable')}
      />
      <dl className="project-details">
        <dt>{t('catalog.canonicalId')}</dt>
        <dd>
          <code dir="ltr">{item.id}</code>
        </dd>
        {item.dataset_id && (
          <>
            <dt>{t('catalog.datasetId')}</dt>
            <dd>
              <code dir="ltr">{item.dataset_id}</code>
            </dd>
          </>
        )}
        {item.byte_size != null && (
          <>
            <dt>{t('catalog.registeredSize')}</dt>
            <dd>{formatBytes(item.byte_size, i18n.language)}</dd>
          </>
        )}
        {item.metadata && (
          <>
            <dt>{t('catalog.descriptiveMetadata')}</dt>
            <dd>
              <pre dir="ltr">{JSON.stringify(item.metadata, null, 2)}</pre>
            </dd>
          </>
        )}
      </dl>

      {kind === 'datasets' && (
        <>
          <section className="catalog-section">
            <h2>{t('catalog.evidenceSummaryTitle')}</h2>
            {evidence.isPending ? (
              <p role="status">{t('catalog.loadingEvidence')}</p>
            ) : evidence.isError ? (
              <p role="alert">{evidence.error.message}</p>
            ) : (
              <Evidence data={evidence.data ?? {}} />
            )}
          </section>
          <section className="catalog-section">
            <h2>{t('catalog.relatedAndVersions')}</h2>
            <Related base={base} records={related} />
          </section>
        </>
      )}

      {kind !== 'datasets' && kind !== 'sources' && kind !== 'publishers' && related.length > 0 && (
        <section className="catalog-section">
          <h2>{t('catalog.relatedRecords')}</h2>
          <Related base={base} records={related} />
        </section>
      )}

      {kind === 'datasets' && capabilities.data?.can_associate && (
        <AssociationPanel workspaceId={workspaceId} projectId={projectId} />
      )}
      {capabilities.data?.can_update && (kind === 'datasets' || kind === 'sources' || kind === 'publishers') && (
        <MetadataEditor
          workspaceId={workspaceId}
          projectId={projectId}
          kind={kind}
          item={item}
          onSaved={() => void queryClient.invalidateQueries({ queryKey: ['catalog-entity', workspaceId, projectId, kind, id] })}
        />
      )}
      {capabilities.data?.can_update && (kind === 'datasets' || kind === 'sources') && (
        <IdentityResolver workspaceId={workspaceId} projectId={projectId} kind={kind} item={item} />
      )}
      {capabilities.data?.can_associate && (kind === 'datasets' || kind === 'sources') && (
        <AssociationControls workspaceId={workspaceId} projectId={projectId} kind={kind} item={item} />
      )}

      {kind === 'assets' && (
        <>
          <AssetEngineeringWorkspace
            workspaceId={workspaceId}
            projectId={projectId}
            asset={item}
            canRead={capabilities.data?.can_read_asset_content ?? false}
          />
          <BronzeOperations
            workspaceId={workspaceId}
            projectId={projectId}
            assetId={id}
            items={opItems}
            onSubmitted={() => void operations.refetch()}
          />
          <section className="catalog-section">
            <h2>{t('catalog.locationsAndPreview')}</h2>
            {item.locations?.length ? (
              item.locations.map((location) => (
                <AssetPreview key={location.id} workspaceId={workspaceId} projectId={projectId} assetId={id} location={location} />
              ))
            ) : (
              <p>{t('catalog.noLocations')}</p>
            )}
            <AssetStorageManagement
              workspaceId={workspaceId}
              projectId={projectId}
              assetId={id}
              filename={item.original_filename ?? 'asset'}
              locations={item.locations ?? []}
              canManage={capabilities.data?.can_update ?? false}
            />
          </section>
          <section className="catalog-section">
            <h2>{t('catalog.provenanceTitle')}</h2>
            <pre dir="ltr">
              {JSON.stringify({ provenance: item.provenance_refs ?? [], relationships: item.relationships ?? [] }, null, 2)}
            </pre>
          </section>
        </>
      )}

      {kind === 'sources' && (
        <section className="catalog-section">
          <h2>{t('catalog.collectorRefsTitle')}</h2>
          <Related base={base} records={[...(item.publishers ?? []), ...(item.datasets ?? []), ...(item.collectors ?? [])]} />
          <p>{t('catalog.collectorRefs')}</p>
          <pre dir="ltr">{JSON.stringify(item.collectors ?? [], null, 2)}</pre>
        </section>
      )}

      {kind === 'publishers' && (
        <section className="catalog-section">
          <h2>{t('catalog.publisherRefsTitle')}</h2>
          <Related base={base} records={[...(item.sources ?? []), ...(item.datasets ?? [])]} />
        </section>
      )}
    </div>
  )
}
