import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { isItemsEnvelope } from '../../shared/api/http'
import { ConfirmDialog } from '../../shared/ui/ConfirmDialog'
import { formatCount } from '../../shared/format'
import { catalogApi, catalogRoot, labelOf, type CatalogEntity, type EntityKind } from './catalog-api'

export function RegistrationPanel({
  workspaceId,
  projectId,
  onSaved,
}: {
  workspaceId: string
  projectId: string
  onSaved: () => void
}) {
  const { t } = useTranslation()
  const [kind, setKind] = useState<'datasets' | 'sources' | 'publishers'>('datasets')
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [message, setMessage] = useState('')
  const [accessLocation, setAccessLocation] = useState('')
  const [accessMethod, setAccessMethod] = useState('manual')
  const [publisherName, setPublisherName] = useState('')
  const [pending, setPending] = useState(false)

  return (
    <details className="catalog-register">
      <summary>{t('catalog.registerSummary')}</summary>
      <form
        className="project-form"
        onSubmit={async (event) => {
          event.preventDefault()
          if (pending) return
          setPending(true)
          setMessage('')
          const document = {
            contract_version: '1.0',
            id: crypto.randomUUID(),
            kind: kind === 'datasets' ? 'dataset' : kind === 'sources' ? 'source' : 'publisher',
            name,
            ...(description ? { description } : {}),
            ...(kind === 'sources'
              ? {
                  access_locations: [accessLocation],
                  access_method: accessMethod,
                  refresh: { policy: 'manual' },
                  acquisition_strategy: 'full',
                  enabled: false,
                  ...(publisherName
                    ? { publisher: { contract_version: '1.0', id: crypto.randomUUID(), kind: 'publisher', name: publisherName } }
                    : {}),
                }
              : {}),
          }
          try {
            const created = await catalogApi<{ id: string }>(`/workspaces/${workspaceId}/projects/${projectId}/catalog/${kind}`, {
              method: 'POST',
              body: JSON.stringify({ document }),
            })
            setMessage(t('catalog.registeredCanonical', { id: created.id }))
            setName('')
            setDescription('')
            setAccessLocation('')
            setPublisherName('')
            onSaved()
          } catch (error) {
            setMessage(error instanceof Error ? error.message : t('catalog.registrationFailed'))
          } finally {
            setPending(false)
          }
        }}
      >
        <label>
          {t('catalog.recordType')}
          <select value={kind} onChange={(event) => setKind(event.target.value as typeof kind)}>
            <option value="datasets">{t('catalog.dataset')}</option>
            <option value="sources">{t('catalog.source')}</option>
            <option value="publishers">{t('catalog.publisher')}</option>
          </select>
        </label>
        <label>
          {t('common.name')}
          <input required minLength={1} maxLength={255} value={name} onChange={(event) => setName(event.target.value)} />
        </label>
        <label>
          {t('common.description')}
          <textarea maxLength={4000} value={description} onChange={(event) => setDescription(event.target.value)} />
        </label>
        {kind === 'sources' && (
          <>
            <label>
              {t('catalog.accessLocation')}
              <input required type="url" dir="ltr" value={accessLocation} onChange={(event) => setAccessLocation(event.target.value)} />
            </label>
            <label>
              {t('catalog.accessMethod')}
              <input required dir="ltr" value={accessMethod} onChange={(event) => setAccessMethod(event.target.value)} />
            </label>
            <label>
              {t('catalog.newPublisher')}
              <input value={publisherName} onChange={(event) => setPublisherName(event.target.value)} />
            </label>
          </>
        )}
        <button className="ui-button ui-button-secondary" disabled={pending}>
          {t('catalog.registerRecord')}
        </button>
        {message && <p role="status">{message}</p>}
      </form>
    </details>
  )
}

export function BronzeOperations({
  workspaceId,
  projectId,
  assetId,
  items,
  onSubmitted,
}: {
  workspaceId: string
  projectId: string
  assetId: string
  items: {
    operation_id: string
    status: string
    attempt: number
    execution_id: string | null
    output_asset_ids: string[]
    failure: Record<string, unknown>
    status_label?: string
    cancellation_requested?: boolean
  }[]
  onSubmitted: () => void
}) {
  const { t, i18n } = useTranslation()
  const [message, setMessage] = useState('')
  const [pending, setPending] = useState(false)

  return (
    <section className="catalog-section">
      <h2>{t('catalog.bronzeTitle')}</h2>
      <button
        className="ui-button ui-button-default"
        disabled={pending}
        onClick={async () => {
          setPending(true)
          try {
            const result = await catalogApi<{ operation_id: string }>(
              `/workspaces/${workspaceId}/projects/${projectId}/operations/bronze`,
              { method: 'POST', body: JSON.stringify({ asset_id: assetId }) },
            )
            setMessage(`${t('catalog.queuedOperation')} ${result.operation_id}`)
            onSubmitted()
          } catch (error) {
            setMessage(error instanceof Error ? error.message : t('catalog.bronzeFailed'))
          } finally {
            setPending(false)
          }
        }}
      >
        {pending
          ? t('catalog.submittingOperation')
          : message
            ? t('catalog.submitAnotherBronze')
            : t('catalog.submitBronze')}
      </button>
      {message && <p role="status">{message}</p>}
      {items.map((item) => (
        <article key={item.operation_id}>
          <h3>
            {item.status_label ?? item.status} · {t('operations.attempt')} {formatCount(item.attempt, i18n.language)}
            {item.cancellation_requested && item.status !== 'cancelled' ? ` · ${t('operations.cancellationRequested')}` : ''}
          </h3>
          <p>
            <Link to={`/workspaces/${workspaceId}/projects/${projectId}/operations/${item.operation_id}`}>
              {t('catalog.viewOperationDetails')}
            </Link>
          </p>
          <code dir="ltr">{item.operation_id}</code>
          {item.execution_id && (
            <p>
              {t('catalog.executionLabel')} <code dir="ltr">{item.execution_id}</code>
            </p>
          )}
          {item.output_asset_ids.map((output) => (
            <p key={output}>
              {t('catalog.outputAsset')}{' '}
              <Link to={`${catalogRoot(workspaceId, projectId)}/assets/${output}`}>
                <bdi dir="ltr">{output}</bdi>
              </Link>
            </p>
          ))}
          {Object.keys(item.failure).length > 0 && (
            <p role="alert">{t('catalog.processingReported', { category: String(item.failure.category ?? t('common.unknown')) })}</p>
          )}
        </article>
      ))}
    </section>
  )
}

export function Evidence({ data }: { data: Record<string, unknown> }) {
  const { t } = useTranslation()
  const labels: Record<string, string> = {
    schema: t('catalog.evidenceSchema'),
    profiling: t('catalog.evidenceProfiling'),
    quality: t('catalog.evidenceQuality'),
    acceptance: t('catalog.evidenceAcceptance'),
  }
  return (
    <div className="catalog-evidence-grid">
      {['schema', 'profiling', 'quality', 'acceptance'].map((key) => {
        const section = data[key] as { state?: string; items?: unknown[] } | undefined
        return (
          <article className="catalog-evidence" key={key}>
            <h3>{labels[key]}</h3>
            <span className="status-label">{section?.state ?? t('common.unknown')}</span>
            {Array.isArray(section?.items) && section.items.length ? (
              <pre dir="ltr">{JSON.stringify(section.items, null, 2)}</pre>
            ) : (
              <p>{t('catalog.noEvidence')}</p>
            )}
          </article>
        )
      })}
    </div>
  )
}

export function Related({ base, records }: { base: string; records: CatalogEntity[] }) {
  const { t } = useTranslation()
  if (!records.length) return <p>{t('catalog.noRelated')}</p>
  return (
    <div className="catalog-related">
      {records.map((item) => {
        const kind =
          (item.kind as EntityKind | undefined) ??
          (item.byte_size !== undefined
            ? 'assets'
            : item.version !== undefined
              ? 'releases'
              : item.access_url !== undefined
                ? 'distributions'
                : 'sources')
        return (
          <Link key={`${kind}-${item.id}`} to={`${base}/${kind}/${item.id}`}>
            <strong>{labelOf(item, kind)}</strong>
            <code dir="ltr">{item.id}</code>
          </Link>
        )
      })}
    </div>
  )
}

export function AssociationPanel({ workspaceId, projectId }: { workspaceId: string; projectId: string }) {
  const { t } = useTranslation()
  const [search, setSearch] = useState('')
  const [message, setMessage] = useState('')
  const [kind, setKind] = useState<'datasets' | 'sources'>('datasets')
  const [pendingId, setPendingId] = useState('')

  const candidates = useQuery({
    queryKey: ['catalog-discovery', workspaceId, projectId, kind, search],
    enabled: search.trim().length > 0,
    queryFn: async () => {
      const payload = await catalogApi<unknown>(
        `/workspaces/${workspaceId}/projects/${projectId}/catalog/discovery/${kind}/candidates?q=${encodeURIComponent(search)}`,
      )
      if (!isItemsEnvelope<CatalogEntity>(payload)) throw new Error(t('apiErrors.invalid_response'))
      return payload
    },
  })

  const candidateItems = Array.isArray(candidates.data?.items) ? candidates.data.items : []

  return (
    <section className="catalog-section">
      <h2>{t('catalog.associateTitle')}</h2>
      <p>{t('catalog.associateCopy')}</p>
      <label>
        {t('catalog.recordType')}
        <select value={kind} onChange={(event) => setKind(event.target.value as typeof kind)}>
          <option value="datasets">{t('catalog.dataset')}</option>
          <option value="sources">{t('catalog.source')}</option>
        </select>
      </label>
      <label htmlFor="catalog-associate-search">{t('catalog.findShared')}</label>
      <input
        id="catalog-associate-search"
        value={search}
        onChange={(event) => setSearch(event.target.value)}
        placeholder={t('catalog.searchByName')}
      />
      {candidates.isError && <p role="alert">{candidates.error.message}</p>}
      {candidateItems.map((candidate) => (
        <div className="catalog-candidate" key={candidate.id}>
          <span>
            <strong>{candidate.name}</strong>
            <code dir="ltr">{candidate.id}</code>
          </span>
          <button
            className="ui-button ui-button-secondary"
            disabled={pendingId === candidate.id}
            onClick={async () => {
              setPendingId(candidate.id)
              try {
                await catalogApi(`/workspaces/${workspaceId}/projects/${projectId}/catalog/associations`, {
                  method: 'POST',
                  body: JSON.stringify({ entity_kind: kind.slice(0, -1), entity_id: candidate.id }),
                })
                setMessage(t('catalog.associatedRecord', { kind: kind.slice(0, -1), id: candidate.id }))
              } catch (error) {
                setMessage(error instanceof Error ? error.message : t('catalog.associateFailed'))
              } finally {
                setPendingId('')
              }
            }}
          >
            {t('catalog.associate')}
          </button>
        </div>
      ))}
      {message && <p role="status">{message}</p>}
    </section>
  )
}

export function MetadataEditor({
  workspaceId,
  projectId,
  kind,
  item,
  onSaved,
}: {
  workspaceId: string
  projectId: string
  kind: 'datasets' | 'sources' | 'publishers'
  item: CatalogEntity
  onSaved: () => void
}) {
  const { t } = useTranslation()
  const [name, setName] = useState(item.name ?? '')
  const [description, setDescription] = useState(item.description ?? '')
  const [message, setMessage] = useState('')
  const [pending, setPending] = useState(false)

  return (
    <details className="catalog-register">
      <summary>{t('catalog.editMetadata')}</summary>
      <form
        className="project-form"
        onSubmit={async (event) => {
          event.preventDefault()
          if (pending) return
          setPending(true)
          try {
            await catalogApi(`/workspaces/${workspaceId}/projects/${projectId}/catalog/${kind}/${item.id}`, {
              method: 'PATCH',
              body: JSON.stringify({ name, description }),
            })
            setMessage(t('catalog.metadataUpdated'))
            onSaved()
          } catch (error) {
            setMessage(error instanceof Error ? error.message : t('catalog.updateFailed'))
          } finally {
            setPending(false)
          }
        }}
      >
        <label>
          {t('common.name')}
          <input required value={name} onChange={(event) => setName(event.target.value)} />
        </label>
        <label>
          {t('common.description')}
          <textarea value={description} onChange={(event) => setDescription(event.target.value)} />
        </label>
        <button className="ui-button ui-button-secondary" disabled={pending}>
          {t('catalog.saveMetadata')}
        </button>
        {message && <p role="status">{message}</p>}
      </form>
    </details>
  )
}

export function IdentityResolver({
  workspaceId,
  projectId,
  kind,
  item,
}: {
  workspaceId: string
  projectId: string
  kind: 'datasets' | 'sources'
  item: CatalogEntity
}) {
  const { t } = useTranslation()
  const [scheme, setScheme] = useState('https://example.org/identifier')
  const [value, setValue] = useState('')
  const [name, setName] = useState('')
  const [resolveBy, setResolveBy] = useState<'name' | 'identifier'>('name')
  const [message, setMessage] = useState('')
  const [resolution, setResolution] = useState<{
    outcome: string
    entity?: { id: string; name: string } | null
    candidates?: { id: string; name: string; reasons: string[] }[]
  } | null>(null)

  return (
    <section className="catalog-section">
      <h2>{t('catalog.identityTitle')}</h2>
      <p>{t('catalog.identityCopy')}</p>
      <form
        className="project-form"
        onSubmit={async (event) => {
          event.preventDefault()
          try {
            const result = await catalogApi<{ verified: boolean }>(
              `/workspaces/${workspaceId}/projects/${projectId}/catalog/identity/${kind}/${item.id}`,
              { method: 'POST', body: JSON.stringify({ scheme, value }) },
            )
            setMessage(result.verified ? t('catalog.linkedVerified') : t('catalog.linkedUnverified'))
          } catch (error) {
            setMessage(error instanceof Error ? error.message : t('catalog.linkFailed'))
          }
        }}
      >
        <label>
          {t('catalog.schemeUrl')}
          <input required type="url" dir="ltr" value={scheme} onChange={(event) => setScheme(event.target.value)} />
        </label>
        <label>
          {t('catalog.externalId')}
          <input required dir="ltr" value={value} onChange={(event) => setValue(event.target.value)} />
        </label>
        <button className="ui-button ui-button-secondary">{t('catalog.linkUnverified')}</button>
      </form>

      <form
        className="project-form"
        onSubmit={async (event) => {
          event.preventDefault()
          const query = new URLSearchParams(resolveBy === 'name' ? { name } : { scheme, value })
          try {
            setResolution(
              await catalogApi(`/workspaces/${workspaceId}/projects/${projectId}/catalog/identity/resolve/${kind}?${query}`),
            )
          } catch (error) {
            setMessage(error instanceof Error ? error.message : t('catalog.resolutionFailed'))
          }
        }}
      >
        <label htmlFor="identity-resolution-mode">{t('catalog.resolveBy')}</label>
        <select
          id="identity-resolution-mode"
          value={resolveBy}
          onChange={(event) => setResolveBy(event.target.value as typeof resolveBy)}
        >
          <option value="name">{t('common.name')}</option>
          <option value="identifier">{t('catalog.externalId')}</option>
        </select>
        {resolveBy === 'identifier' && (
          <label>
            {t('catalog.schemeUrl')}
            <input required type="url" dir="ltr" value={scheme} onChange={(event) => setScheme(event.target.value)} />
          </label>
        )}
        <label>
          {resolveBy === 'name' ? t('catalog.nameToResolve') : t('catalog.externalId')}
          <input
            required
            dir={resolveBy === 'identifier' ? 'ltr' : undefined}
            value={resolveBy === 'name' ? name : value}
            onChange={(event) => (resolveBy === 'name' ? setName(event.target.value) : setValue(event.target.value))}
          />
        </label>
        <button className="ui-button ui-button-secondary">{t('catalog.resolveVisible')}</button>
      </form>
      {message && <p role="status">{message}</p>}
      {resolution && (
        <div role="status">
          <strong>
            {t('catalog.resolutionLabel')} {resolution.outcome}
          </strong>
          {resolution.entity && (
            <p>
              {resolution.entity.name} · <bdi dir="ltr">{resolution.entity.id}</bdi>
            </p>
          )}
          {resolution.candidates?.map((candidate) => (
            <p key={candidate.id}>
              {candidate.name} · <bdi dir="ltr">{candidate.id}</bdi> ({candidate.reasons.join(', ')})
            </p>
          ))}
        </div>
      )}
    </section>
  )
}

export function AssociationControls({
  workspaceId,
  projectId,
  kind,
  item,
}: {
  workspaceId: string
  projectId: string
  kind: 'datasets' | 'sources'
  item: CatalogEntity
}) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [message, setMessage] = useState('')
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [pending, setPending] = useState(false)

  async function deactivate() {
    if (pending) return
    setPending(true)
    try {
      await catalogApi(`/workspaces/${workspaceId}/projects/${projectId}/catalog/associations/${kind}/${item.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ enabled: false }),
      })
      setConfirmOpen(false)
      setMessage(t('catalog.associationUpdated'))
      navigate(`/workspaces/${workspaceId}/projects/${projectId}/catalog/${kind}`)
    } catch (error) {
      setMessage(error instanceof Error ? error.message : t('catalog.associationUpdateFailed'))
    } finally {
      setPending(false)
    }
  }

  return (
    <section className="catalog-section">
      <h2>{t('catalog.projectAssociation')}</h2>
      <p>{t('catalog.associationCopy')}</p>
      <button className="ui-button ui-button-secondary" disabled={pending} onClick={() => setConfirmOpen(true)}>
        {message ? t('catalog.associationUpdated') : t('catalog.deactivateAssociation')}
      </button>
      {message && <p role="status">{message}</p>}
      <ConfirmDialog
        open={confirmOpen}
        title={t('catalog.deactivateConfirmTitle')}
        description={t('catalog.deactivateConfirmDesc')}
        confirmLabel={t('catalog.deactivateAssociation')}
        destructive
        pending={pending}
        onCancel={() => setConfirmOpen(false)}
        onConfirm={() => void deactivate()}
      />
    </section>
  )
}

export function AssetPreview({
  workspaceId,
  projectId,
  assetId,
  location,
}: {
  workspaceId: string
  projectId: string
  assetId: string
  location: { id: string; availability: string; integrity_status: string }
}) {
  const { t } = useTranslation()
  const [enabled, setEnabled] = useState(false)
  const preview = useQuery({
    queryKey: ['asset-preview', assetId, location.id],
    enabled,
    queryFn: () =>
      catalogApi<{
        state: string
        reason?: string
        columns?: string[]
        rows?: Record<string, unknown>[]
        truncated?: boolean
      }>(`/workspaces/${workspaceId}/projects/${projectId}/catalog/assets/${assetId}/preview?location_id=${location.id}`),
  })

  return (
    <article className="catalog-location">
      <div>
        <strong>
          {location.availability} · {location.integrity_status}
        </strong>
        <code dir="ltr">{location.id}</code>
      </div>
      <button className="ui-button ui-button-secondary" onClick={() => setEnabled(true)}>
        {t('catalog.previewRegisteredData')}
      </button>
      {preview.isPending && enabled && <p role="status">{t('catalog.readingPreview')}</p>}
      {preview.isError && <p role="alert">{preview.error.message}</p>}
      {preview.data?.state === 'unavailable' && (
        <p role="status">
          {t('catalog.previewUnavailable')} {preview.data.reason}
        </p>
      )}
      {preview.data?.state === 'available' && (
        <div className="catalog-table-wrap">
          <table className="catalog-table">
            <thead>
              <tr>
                {preview.data.columns?.map((column) => (
                  <th key={column}>
                    <bdi dir="ltr">{column}</bdi>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {preview.data.rows?.map((row, index) => (
                <tr key={index}>
                  {preview.data?.columns?.map((column) => (
                    <td key={column}>{String(row[column] ?? '')}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </article>
  )
}
