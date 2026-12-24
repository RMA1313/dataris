import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { TransformationPage } from '../transformations/TransformationPage'
import { formatBytes, formatCount, formatDateTime, formatPercent } from '../../shared/format'
import { catalogApi, type CatalogEntity } from './catalog-api'

type Discovery = {
  detected_format?: string
  outcome?: string
  provenance?: { completed_at?: string; coverage?: string[] }
  structures?: {
    name?: string
    kind?: string
    row_count?: { value?: number | null; status?: string }
    fields?: Record<string, unknown>[]
    profile?: Record<string, unknown>
  }[]
  inspection?: Record<string, unknown>
  warnings?: { message?: string }[]
}

const KNOWN_STATUS_KEYS = new Set([
  'exact',
  'sampled',
  'approximate',
  'unknown',
  'unsupported',
  'declared',
  'observed_nullable',
  'observed_non_null',
])

export function AssetEngineeringWorkspace({
  workspaceId,
  projectId,
  asset,
  canRead,
}: {
  workspaceId: string
  projectId: string
  asset: CatalogEntity
  canRead: boolean
}) {
  const { t, i18n } = useTranslation()
  const [tab, setTab] = useState<'overview' | 'schema' | 'profiling' | 'transformation'>('overview')
  const [search, setSearch] = useState('')
  const [selected, setSelected] = useState<Record<string, unknown> | null>(null)
  const [running, setRunning] = useState(false)
  const [message, setMessage] = useState('')
  const queryClient = useQueryClient()
  const queryKey = ['asset-profile', workspaceId, projectId, asset.id]

  const query = useQuery({
    queryKey,
    enabled: canRead,
    queryFn: () =>
      catalogApi<{
        discovery: Discovery | null
        execution_id: string | null
        completed_at: string | null
        is_current: boolean
      }>(`/workspaces/${workspaceId}/projects/${projectId}/catalog/assets/${asset.id}/profile`),
  })

  const discovery = query.data?.discovery
  const structures = Array.isArray(discovery?.structures) ? discovery.structures : []
  const fields = structures.flatMap((structure) => (Array.isArray(structure.fields) ? structure.fields : []))
  const shown = fields.filter((field) => String(field.name ?? '').toLocaleLowerCase().includes(search.toLocaleLowerCase()))

  const run = async () => {
    setRunning(true)
    setMessage('')
    try {
      await catalogApi<Discovery>(`/workspaces/${workspaceId}/projects/${projectId}/catalog/assets/${asset.id}/profile`, {
        method: 'POST',
      })
      await queryClient.invalidateQueries({ queryKey })
      setMessage(t('catalog.profilingCompleted'))
    } catch (error) {
      setMessage(error instanceof Error ? error.message : t('catalog.profilingFailed'))
    } finally {
      setRunning(false)
    }
  }

  const tabLabel = (value: typeof tab) => {
    if (value === 'overview') return t('catalog.tabOverview')
    if (value === 'schema') return t('catalog.evidenceSchema')
    if (value === 'profiling') return t('catalog.evidenceProfiling')
    return t('catalog.tabTransformation')
  }

  const statusText = (value: unknown) => {
    const key = String(value ?? 'unknown')
    return KNOWN_STATUS_KEYS.has(key) ? t(`catalog.profileStatus.${key}`) : key.replaceAll('_', ' ')
  }

  return (
    <section className="catalog-section asset-engineering">
      <div className="engineering-heading">
        <div>
          <span className="status-label">{t('catalog.engineeringLabel')}</span>
          <h2>{t('catalog.engineeringTitle')}</h2>
          <p>{t('catalog.engineeringCopy')}</p>
        </div>
        <button className="ui-button ui-button-default" disabled={!canRead || running} onClick={() => void run()}>
          {running ? t('catalog.profiling') : discovery ? t('catalog.rerunProfiling') : t('catalog.runProfiling')}
        </button>
      </div>

      <nav className="engineering-tabs" aria-label={t('catalog.engineeringViews')}>
        {(['overview', 'schema', 'profiling', 'transformation'] as const).map((value) => (
          <button
            key={value}
            className={`ui-button ${tab === value ? 'ui-button-default' : 'ui-button-ghost'}`}
            aria-current={tab === value ? 'page' : undefined}
            onClick={() => setTab(value)}
          >
            {tabLabel(value)}
          </button>
        ))}
      </nav>

      {!canRead ? (
        <p className="notice">{t('catalog.readPermissionRequired')}</p>
      ) : query.isPending ? (
        <p role="status">{t('catalog.retrievingResults')}</p>
      ) : query.isError ? (
        <p role="alert">{query.error.message}</p>
      ) : (
        <>
          {tab === 'overview' && (
            <div className="engineering-metrics">
              <article>
                <span>{t('catalog.metricFormat')}</span>
                <strong>{discovery?.detected_format ?? asset.format ?? '—'}</strong>
              </article>
              <article>
                <span>{t('catalog.metricSize')}</span>
                <strong>{asset.byte_size == null ? '—' : formatBytes(asset.byte_size, i18n.language)}</strong>
              </article>
              <article>
                <span>{t('catalog.metricRows')}</span>
                <strong>
                  {structures[0]?.row_count?.value == null
                    ? statusText(structures[0]?.row_count?.status)
                    : formatCount(structures[0].row_count.value, i18n.language)}
                </strong>
              </article>
              <article>
                <span>{t('catalog.metricColumns')}</span>
                <strong>{fields.length ? formatCount(fields.length, i18n.language) : '—'}</strong>
              </article>
              <article>
                <span>{t('catalog.metricCoverage')}</span>
                <strong>{discovery?.provenance?.coverage?.join(', ') || '—'}</strong>
              </article>
              <article>
                <span>{t('catalog.metricLastProfiled')}</span>
                <strong>{formatDateTime(discovery?.provenance?.completed_at, i18n.language)}</strong>
              </article>
            </div>
          )}

          {tab === 'transformation' ? (
            <TransformationPage
              assetId={asset.id}
              locationId={
                asset.locations?.find(
                  (location) => location.availability === 'available' && location.integrity_status === 'verified',
                )?.id ?? ''
              }
              schemaFields={fields}
            />
          ) : (
            tab !== 'overview' && (
              <>
                <div className="engineering-filter">
                  <input
                    aria-label={t('catalog.searchColumns')}
                    placeholder={t('catalog.searchColumnsPlaceholder')}
                    value={search}
                    onChange={(event) => setSearch(event.target.value)}
                  />
                  <span>
                    {fields.length
                      ? `${formatCount(shown.length, i18n.language)} / ${formatCount(fields.length, i18n.language)}`
                      : t('catalog.noSchemaYet')}
                  </span>
                </div>
                {shown.length > 0 && (
                  <div className="catalog-table-wrap">
                    <table className="catalog-table engineering-table">
                      <thead>
                        <tr>
                          {[
                            t('catalog.colColumn'),
                            t('catalog.colDetectedType'),
                            t('catalog.colNullability'),
                            t('catalog.colNulls'),
                            t('catalog.colCompleteness'),
                            t('catalog.colDistinct'),
                            t('catalog.colDetails'),
                          ].map((head) => (
                            <th key={head}>{head}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {shown.map((field, index) => {
                          const missing = field.missing as { value?: number; ratio?: number; status?: string } | undefined
                          const distinct = field.distinct as { value?: number; status?: string } | undefined
                          const types = field.observed_types as Record<string, number> | undefined
                          return (
                            <tr key={`${String(field.name ?? '')}-${index}`}>
                              <td>
                                <strong>
                                  <bdi dir="ltr">{String(field.name ?? '—')}</bdi>
                                </strong>
                              </td>
                              <td>
                                <bdi dir="ltr">{types ? Object.keys(types).join(', ') : String(field.declared_type ?? '—')}</bdi>
                              </td>
                              <td>{statusText(field.nullability ?? 'unknown')}</td>
                              <td>
                                {missing ? `${formatCount(missing.value ?? 0, i18n.language)} · ${statusText(missing.status)}` : statusText('unknown')}
                              </td>
                              <td>
                                {missing?.ratio == null
                                  ? '—'
                                  : `${formatPercent(1 - missing.ratio, i18n.language)} · ${statusText(missing.status)}`}
                              </td>
                              <td>
                                {distinct ? `${formatCount(distinct.value ?? 0, i18n.language)} · ${statusText(distinct.status)}` : '—'}
                              </td>
                              <td>
                                <button className="ui-button ui-button-ghost" onClick={() => setSelected(field)}>
                                  {t('catalog.inspect')}
                                </button>
                              </td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
                {discovery?.warnings?.map((warning, index) => (
                  <p key={index} className="notice">
                    {warning.message}
                  </p>
                ))}
              </>
            )
          )}

          {selected && (
            <div className="engineering-detail">
              <button className="ui-button ui-button-ghost" onClick={() => setSelected(null)}>
                {t('common.close')}
              </button>
              <h3>
                <bdi dir="ltr">{String(selected.name ?? '')}</bdi>
              </h3>
              <dl>
                {Object.entries(selected).map(([key, value]) => (
                  <div key={key}>
                    <dt>{key.replaceAll('_', ' ')}</dt>
                    <dd>
                      <code dir="ltr">{typeof value === 'string' ? value : JSON.stringify(value)}</code>
                    </dd>
                  </div>
                ))}
              </dl>
            </div>
          )}
        </>
      )}

      {message && <p role="status">{message}</p>}
      {query.data?.execution_id && (
        <p className="muted">
          {t('catalog.latestExecution')} <code dir="ltr">{query.data.execution_id}</code>
        </p>
      )}
    </section>
  )
}
