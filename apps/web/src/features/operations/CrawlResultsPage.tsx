import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Search } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { isPaginatedEnvelope } from '../../shared/api/http'
import { safeExternalUrl } from '../../shared/security/url'
import { Button } from '../../shared/ui/Button'
import { OperationsSubNav } from '../../shared/ui/LifecycleSubNav'
import { PageHeader } from '../../shared/ui/PageHeader'
import { ErrorNotice, LoadingPlates } from '../../shared/ui/StateViews'
import { operationApi } from './operations-api'

type Candidate = {
  id: string
  url: string
  resource_type: string
  title: string | null
  status_code: number | null
  depth: number
  provenance: Record<string, unknown>
  selected: boolean
  operation_id: string
  run_status: string
  created_at: string
}
type Page = { items: Candidate[]; has_more: boolean; limit: number; offset: number }

export function CrawlResultsPage() {
  const { t } = useTranslation()
  const { workspaceId = '', projectId = '' } = useParams()
  const client = useQueryClient()
  const [search, setSearch] = useState('')
  const [applied, setApplied] = useState('')
  const [type, setType] = useState('')
  const [offset, setOffset] = useState(0)
  const [actionError, setActionError] = useState('')
  const base = `/workspaces/${workspaceId}/projects/${projectId}`
  const prefix = `${base}/crawls/candidates`
  const query = useQuery({
    queryKey: ['crawl-candidates', workspaceId, projectId, applied, type, offset],
    queryFn: () =>
      operationApi<Page>(
        `${prefix}?limit=25&offset=${offset}&search=${encodeURIComponent(applied)}${type ? `&resource_type=${encodeURIComponent(type)}` : ''}`,
        { validate: isPaginatedEnvelope },
      ),
    refetchInterval: 5000,
  })
  const [details, setDetails] = useState<Candidate | null>(null)
  const [datasetId, setDatasetId] = useState('')

  async function select(candidate: Candidate) {
    setActionError('')
    try {
      await operationApi(`${prefix}/select`, {
        method: 'POST',
        body: JSON.stringify({ candidate_ids: [candidate.id] }),
      })
      await client.invalidateQueries({ queryKey: ['crawl-candidates', workspaceId, projectId] })
    } catch (error) {
      setActionError(error instanceof Error ? error.message : t('common.requestFailed'))
    }
  }

  async function submitUrlAcquisition(event: React.FormEvent, candidate: Candidate) {
    event.preventDefault()
    setActionError('')
    try {
      await operationApi(`${prefix}/acquire-url`, {
        method: 'POST',
        body: JSON.stringify({ candidate_id: candidate.id, dataset_id: datasetId }),
      })
      await client.invalidateQueries({ queryKey: ['operations', workspaceId, projectId] })
    } catch (error) {
      setActionError(error instanceof Error ? error.message : t('common.requestFailed'))
    }
  }

  const items = Array.isArray(query.data?.items) ? query.data.items : []
  const safeDetailUrl = details ? safeExternalUrl(details.url) : null

  return (
    <div className="page-canvas page-canvas-wide">
      <PageHeader
        breadcrumbs={[
          { label: t('common.project'), to: base },
          { label: t('operations.title'), to: `${base}/operations` },
          { label: t('crawls.breadcrumb') },
        ]}
        title={t('crawls.title')}
        description={t('crawls.intro')}
      />

      <OperationsSubNav workspaceId={workspaceId} projectId={projectId} />

      <form
        className="toolbar-row"
        role="search"
        onSubmit={(event) => {
          event.preventDefault()
          setApplied(search)
          setOffset(0)
        }}
      >
        <div className="toolbar-search">
          <Search size={14} aria-hidden="true" />
          <input
            aria-label={t('crawls.searchUrl')}
            placeholder={t('crawls.searchUrl')}
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </div>
        <div className="toolbar-controls">
          <select
            aria-label={t('crawls.resourceType')}
            value={type}
            onChange={(event) => {
              setType(event.target.value)
              setOffset(0)
            }}
          >
            <option value="">{t('crawls.allTypes')}</option>
            <option value="download">download</option>
            <option value="page">page</option>
          </select>
          <Button type="submit" variant="secondary" size="sm">{t('operations.apply')}</Button>
        </div>
      </form>

      {actionError && <p role="alert" className="home-form-error">{actionError}</p>}

      {query.isPending ? (
        <LoadingPlates count={2} label={t('operations.loading')} />
      ) : query.isError ? (
        <ErrorNotice message={query.error.message} onRetry={() => void query.refetch()} />
      ) : (
        <>
          <div className="catalog-table-wrap">
            <table className="catalog-table">
              <thead>
                <tr>
                  <th>{t('crawls.colUrl')}</th>
                  <th>{t('crawls.colType')}</th>
                  <th>{t('crawls.colRun')}</th>
                  <th>{t('crawls.colStatus')}</th>
                  <th>{t('crawls.colSelection')}</th>
                  <th>{t('crawls.colDetails')}</th>
                </tr>
              </thead>
              <tbody>
                {items.map((row) => {
                  const safeHref = safeExternalUrl(row.url)
                  return (
                    <tr key={row.id}>
                      <td>
                        {safeHref ? (
                          <a href={safeHref} target="_blank" rel="noopener noreferrer">
                            <bdi dir="ltr">{row.url}</bdi>
                          </a>
                        ) : (
                          <span title={t('crawls.unsupportedUrl')}>
                            <bdi dir="ltr">{row.url}</bdi> ({t('crawls.unsupportedUrl')})
                          </span>
                        )}
                      </td>
                      <td><bdi dir="ltr">{row.resource_type}</bdi></td>
                      <td>
                        <Link to={`${base}/operations/${row.operation_id}`}>
                          <bdi dir="ltr">{row.operation_id.slice(0, 8)}</bdi>
                        </Link>
                      </td>
                      <td><bdi dir="ltr">{row.run_status}</bdi></td>
                      <td>
                        <Button variant="secondary" size="sm" disabled={row.selected} onClick={() => void select(row)}>
                          {row.selected ? t('crawls.selected') : t('crawls.select')}
                        </Button>
                      </td>
                      <td>
                        <Button variant="ghost" size="sm" onClick={() => setDetails(row)}>
                          {t('common.view')}
                        </Button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <nav className="catalog-pagination">
            <Button variant="secondary" size="sm" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 25))}>
              {t('common.previous')}
            </Button>
            <Button variant="secondary" size="sm" disabled={!query.data.has_more} onClick={() => setOffset(offset + 25)}>
              {t('common.next')}
            </Button>
          </nav>
        </>
      )}

      {details && (
        <section className="settings-section" aria-label={t('crawls.candidateDetails')}>
          <div className="settings-section-head">
            <h2>{details.title || <bdi dir="ltr">{details.url}</bdi>}</h2>
            <Button variant="ghost" size="sm" onClick={() => setDetails(null)}>
              {t('common.close')}
            </Button>
          </div>
          <dl className="project-details">
            <dt>{t('crawls.colUrl')}</dt>
            <dd>
              {safeDetailUrl ? (
                <a href={safeDetailUrl} target="_blank" rel="noopener noreferrer">
                  <bdi dir="ltr">{details.url}</bdi>
                </a>
              ) : (
                <>
                  <bdi dir="ltr">{details.url}</bdi> ({t('crawls.unsupportedUrl')})
                </>
              )}
            </dd>
            <dt>{t('crawls.statusCode')}</dt>
            <dd>{details.status_code ?? '—'}</dd>
            <dt>{t('crawls.depth')}</dt>
            <dd>{details.depth}</dd>
            <dt>{t('crawls.provenance')}</dt>
            <dd>
              <pre dir="ltr">{JSON.stringify(details.provenance, null, 2)}</pre>
            </dd>
          </dl>
          {details.resource_type === 'page' && safeDetailUrl && (
            <Link
              className="ui-button ui-button-secondary ui-button-sm"
              to={`${base}/acquisitions?candidate=${encodeURIComponent(details.id)}&endpoint=${encodeURIComponent(safeDetailUrl)}&provenance=${encodeURIComponent(JSON.stringify({ candidate_id: details.id, provenance: details.provenance }))}`}
            >
              {t('crawls.configureApi')}
            </Link>
          )}
          {details.selected && (
            <form className="inline-add-bar" onSubmit={(event) => void submitUrlAcquisition(event, details)}>
              <label className="inline-add-field">
                <span>{t('crawls.datasetId')}</span>
                <input required value={datasetId} onChange={(event) => setDatasetId(event.target.value)} />
              </label>
              <Button type="submit" size="sm">{t('crawls.submitUrl')}</Button>
            </form>
          )}
        </section>
      )}
    </div>
  )
}
