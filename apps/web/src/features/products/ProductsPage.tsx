import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { apiRequest } from '../../shared/api/http'
import { formatCount, formatDateTime } from '../../shared/format'
import { Button } from '../../shared/ui/Button'
import { ConfirmDialog } from '../../shared/ui/ConfirmDialog'
import { PageHeader } from '../../shared/ui/PageHeader'
import {
  getProductCapabilities,
  listProductVersions,
  listProducts,
  listPublications,
  productsPrefix,
  type DataProduct,
} from './products-api'

type Tab = 'products' | 'packages' | 'publications'

function parseJsonObject(text: string): Record<string, unknown> | null {
  try {
    const parsed: unknown = JSON.parse(text)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return null
    return parsed as Record<string, unknown>
  } catch {
    return null
  }
}

export function ProductsPage() {
  const { workspaceId = '', projectId = '' } = useParams()
  const { t, i18n } = useTranslation()
  const client = useQueryClient()
  const base = productsPrefix(workspaceId, projectId)
  const [tab, setTab] = useState<Tab>('products')

  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [license, setLicense] = useState('')
  const [metadataText, setMetadataText] = useState('{}')
  const [selectedProductId, setSelectedProductId] = useState('')
  const [archiveTarget, setArchiveTarget] = useState<DataProduct | null>(null)

  const [assetId, setAssetId] = useState('')
  const [acceptanceId, setAcceptanceId] = useState('')
  const [descriptorText, setDescriptorText] = useState('{}')

  const [packageVersion, setPackageVersion] = useState('')
  const [lookupPackageId, setLookupPackageId] = useState('')
  const [packageResult, setPackageResult] = useState<Record<string, unknown> | null>(null)

  const [pubPackageId, setPubPackageId] = useState('')
  const [pubDestinationId, setPubDestinationId] = useState('')

  const [feedback, setFeedback] = useState('')
  const [error, setError] = useState('')

  const capabilities = useQuery({
    queryKey: ['product-capabilities', workspaceId, projectId],
    queryFn: () => getProductCapabilities(workspaceId, projectId),
  })
  const products = useQuery({
    queryKey: ['products', workspaceId, projectId],
    queryFn: () => listProducts(workspaceId, projectId),
  })
  const versions = useQuery({
    queryKey: ['product-versions', workspaceId, projectId, selectedProductId],
    enabled: Boolean(selectedProductId),
    queryFn: () => listProductVersions(workspaceId, projectId, selectedProductId),
  })
  const publications = useQuery({
    queryKey: ['publications', workspaceId, projectId],
    queryFn: () => listPublications(workspaceId, projectId),
  })

  const createProduct = useMutation({
    mutationFn: () => {
      const metadata = parseJsonObject(metadataText)
      if (!metadata) throw new Error(t('products.invalidJson'))
      return apiRequest<DataProduct>(`${base}/products`, {
        method: 'POST',
        body: JSON.stringify({
          name: name.trim(),
          description,
          license: license.trim() || null,
          metadata,
        }),
      })
    },
    onSuccess: async (res) => {
      setName('')
      setDescription('')
      setLicense('')
      setError('')
      setFeedback(`${t('common.saved')} · ${res.name}`)
      await client.invalidateQueries({ queryKey: ['products', workspaceId, projectId] })
    },
    onError: (err) => {
      setFeedback('')
      setError(err.message)
    },
  })

  const archiveProduct = useMutation({
    mutationFn: (productId: string) => apiRequest(`${base}/products/${productId}`, { method: 'DELETE', allowEmpty: true }),
    onSuccess: async () => {
      setArchiveTarget(null)
      await client.invalidateQueries({ queryKey: ['products', workspaceId, projectId] })
    },
    onError: (err) => {
      setArchiveTarget(null)
      setError(err.message)
    },
  })

  const createVersion = useMutation({
    mutationFn: () => {
      const descriptor = parseJsonObject(descriptorText)
      if (!descriptor) throw new Error(t('products.invalidJson'))
      return apiRequest(`${base}/products/${selectedProductId}/versions`, {
        method: 'POST',
        body: JSON.stringify({
          asset_id: assetId.trim(),
          acceptance_id: acceptanceId.trim(),
          descriptor,
        }),
      })
    },
    onSuccess: async () => {
      setAssetId('')
      setAcceptanceId('')
      setError('')
      setFeedback(t('common.saved'))
      await client.invalidateQueries({ queryKey: ['product-versions', workspaceId, projectId, selectedProductId] })
    },
    onError: (err) => {
      setFeedback('')
      setError(err.message)
    },
  })

  const submitPackage = useMutation({
    mutationFn: () =>
      apiRequest<{ operation_id?: string; id?: string }>(`${base}/packages`, {
        method: 'POST',
        body: JSON.stringify({ version: packageVersion.trim() }),
      }),
    onSuccess: (res) => {
      setError('')
      setFeedback(t('products.packageQueued', { id: res.operation_id ?? res.id ?? '—' }))
    },
    onError: (err) => {
      setFeedback('')
      setError(err.message)
    },
  })

  const lookupPackage = useMutation({
    mutationFn: () => apiRequest<Record<string, unknown>>(`${base}/packages/${encodeURIComponent(lookupPackageId.trim())}`),
    onSuccess: (res) => {
      setError('')
      setPackageResult(res)
    },
    onError: (err) => {
      setPackageResult(null)
      setError(err.message)
    },
  })

  const submitPublication = useMutation({
    mutationFn: () =>
      apiRequest<{ operation_id?: string; id?: string }>(`${base}/publications`, {
        method: 'POST',
        body: JSON.stringify({
          package_id: pubPackageId.trim(),
          destination_id: pubDestinationId.trim(),
        }),
      }),
    onSuccess: async (res) => {
      setError('')
      setFeedback(t('products.publicationQueued', { id: res.operation_id ?? res.id ?? '—' }))
      await client.invalidateQueries({ queryKey: ['publications', workspaceId, projectId] })
    },
    onError: (err) => {
      setFeedback('')
      setError(err.message)
    },
  })

  const productItems = Array.isArray(products.data?.items) ? products.data.items : []
  const versionItems = Array.isArray(versions.data?.items) ? versions.data.items : []
  const publicationItems = Array.isArray(publications.data?.items) ? publications.data.items : []

  const onCreateProduct = (event: FormEvent) => {
    event.preventDefault()
    createProduct.mutate()
  }

  return (
    <div className="page-canvas page-canvas-wide">
      <PageHeader
        breadcrumbs={[{ label: t('common.project'), to: base }, { label: t('products.title') }]}
        title={t('products.title')}
        description={t('products.intro')}
      />

      {capabilities.data && (
        <section className="draft-banner">
          <strong>{t('products.capabilitiesTitle')}:</strong>{' '}
          {t('products.formats')}: <bdi dir="ltr">{capabilities.data.formats.join(', ')}</bdi> ·{' '}
          {t('products.publicationModes')}: <bdi dir="ltr">{capabilities.data.publication.join(', ')}</bdi>
          {!capabilities.data.s3_publication && <> · {t('products.s3Gated')}</>}
        </section>
      )}

      <nav className="dataset-tabs" aria-label={t('products.title')}>
        <button type="button" className={tab === 'products' ? 'selected' : ''} aria-current={tab === 'products' ? 'page' : undefined} onClick={() => setTab('products')}>
          {t('products.productsTab')} ({formatCount(productItems.length, i18n.language)})
        </button>
        <button type="button" className={tab === 'packages' ? 'selected' : ''} aria-current={tab === 'packages' ? 'page' : undefined} onClick={() => setTab('packages')}>
          {t('products.packagesTab')}
        </button>
        <button type="button" className={tab === 'publications' ? 'selected' : ''} aria-current={tab === 'publications' ? 'page' : undefined} onClick={() => setTab('publications')}>
          {t('products.publicationsTab')} ({formatCount(publicationItems.length, i18n.language)})
        </button>
      </nav>

      {feedback && <p role="status" className="notice">{feedback}</p>}
      {error && <p role="alert" className="notice notice-error">{error}</p>}

      {tab === 'products' && (
        <>
          <form className="project-form" onSubmit={onCreateProduct}>
            <h2>{t('products.createProduct')}</h2>
            <div className="form-grid-two">
              <label>
                {t('products.productName')}
                <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={255} />
              </label>
              <label>
                {t('products.license')}
                <input value={license} onChange={(e) => setLicense(e.target.value)} maxLength={255} dir="ltr" placeholder="CC-BY-4.0" />
              </label>
            </div>
            <label>
              {t('common.description')}
              <input value={description} onChange={(e) => setDescription(e.target.value)} maxLength={4000} />
            </label>
            <label>
              {t('products.metadataJson')}
              <textarea value={metadataText} onChange={(e) => setMetadataText(e.target.value)} dir="ltr" />
            </label>
            <div className="form-actions">
              <Button type="submit" disabled={createProduct.isPending || !name.trim()}>{t('products.createProduct')}</Button>
            </div>
          </form>

          <section className="catalog-section">
            <h2>{t('products.productsTab')}</h2>
            {products.isPending ? (
              <div role="status" className="loading-panel">{t('common.loading')}</div>
            ) : products.isError ? (
              <div role="alert" className="notice notice-error">{products.error.message}</div>
            ) : productItems.length === 0 ? (
              <div className="empty-panel">{t('products.noProducts')}</div>
            ) : (
              <div className="catalog-table-wrap">
                <table className="catalog-table">
                  <thead>
                    <tr>
                      <th>{t('common.name')}</th>
                      <th>{t('products.license')}</th>
                      <th>{t('operations.status')}</th>
                      <th>{t('catalog.details')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {productItems.map((product) => (
                      <tr key={product.id}>
                        <td>
                          <strong>{product.name}</strong>
                          <code dir="ltr">{product.id}</code>
                        </td>
                        <td><bdi dir="ltr">{product.license ?? '—'}</bdi></td>
                        <td>
                          <span className={`operation-status ${product.status === 'archived' ? 'operation-status-cancelled' : 'operation-status-succeeded'}`}>
                            {product.status ?? 'active'}
                          </span>
                        </td>
                        <td>
                          <div className="inline-actions">
                            <Button variant="secondary" size="sm" onClick={() => setSelectedProductId(product.id)}>
                              {t('products.versionsTitle')}
                            </Button>
                            {product.status !== 'archived' && (
                              <Button variant="ghost" size="sm" disabled={archiveProduct.isPending} onClick={() => setArchiveTarget(product)}>
                                {t('common.archive')}
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {selectedProductId && (
            <section className="catalog-section">
              <div className="inline-actions">
                <h2>{t('products.versionsTitle')} · <code dir="ltr">{selectedProductId}</code></h2>
                <Button variant="ghost" size="sm" onClick={() => setSelectedProductId('')}>{t('common.close')}</Button>
              </div>
              {versions.isPending ? (
                <p role="status">{t('common.loading')}</p>
              ) : versions.isError ? (
                <p role="alert" className="notice notice-error">{versions.error.message}</p>
              ) : versionItems.length === 0 ? (
                <p className="muted-copy">{t('products.noVersions')}</p>
              ) : (
                <pre dir="ltr">{JSON.stringify(versionItems, null, 2)}</pre>
              )}
              <form
                className="project-form"
                onSubmit={(e) => {
                  e.preventDefault()
                  createVersion.mutate()
                }}
              >
                <h3>{t('products.createVersion')}</h3>
                <div className="form-grid-two">
                  <label>
                    {t('products.assetId')}
                    <input value={assetId} onChange={(e) => setAssetId(e.target.value)} required dir="ltr" placeholder="uuid" />
                  </label>
                  <label>
                    {t('products.acceptanceId')}
                    <input value={acceptanceId} onChange={(e) => setAcceptanceId(e.target.value)} required dir="ltr" placeholder="uuid" />
                  </label>
                </div>
                <label>
                  {t('products.descriptorJson')}
                  <textarea value={descriptorText} onChange={(e) => setDescriptorText(e.target.value)} dir="ltr" />
                </label>
                <div className="form-actions">
                  <Button type="submit" disabled={createVersion.isPending || !assetId.trim() || !acceptanceId.trim()}>
                    {t('products.createVersion')}
                  </Button>
                </div>
              </form>
            </section>
          )}
        </>
      )}

      {tab === 'packages' && (
        <>
          <form
            className="project-form"
            onSubmit={(e) => {
              e.preventDefault()
              submitPackage.mutate()
            }}
          >
            <h2>{t('products.submitPackage')}</h2>
            <label>
              {t('products.versionRef')}
              <input value={packageVersion} onChange={(e) => setPackageVersion(e.target.value)} required dir="ltr" />
            </label>
            <div className="form-actions">
              <Button type="submit" disabled={submitPackage.isPending || !packageVersion.trim()}>{t('products.submitPackage')}</Button>
            </div>
          </form>

          <form
            className="project-form"
            onSubmit={(e) => {
              e.preventDefault()
              lookupPackage.mutate()
            }}
          >
            <h2>{t('products.lookupPackage')}</h2>
            <label>
              {t('products.packageId')}
              <input value={lookupPackageId} onChange={(e) => setLookupPackageId(e.target.value)} required dir="ltr" placeholder="uuid" />
            </label>
            <div className="form-actions">
              <Button type="submit" variant="secondary" disabled={lookupPackage.isPending || !lookupPackageId.trim()}>{t('products.lookupPackage')}</Button>
            </div>
            {packageResult && <pre dir="ltr">{JSON.stringify(packageResult, null, 2)}</pre>}
          </form>
        </>
      )}

      {tab === 'publications' && (
        <>
          <p className="notice notice-warning">{t('products.publicationNotice')}</p>
          <form
            className="project-form"
            onSubmit={(e) => {
              e.preventDefault()
              submitPublication.mutate()
            }}
          >
            <h2>{t('products.submitPublication')}</h2>
            <div className="form-grid-two">
              <label>
                {t('products.packageId')}
                <input value={pubPackageId} onChange={(e) => setPubPackageId(e.target.value)} required dir="ltr" placeholder="uuid" />
              </label>
              <label>
                {t('products.destinationId')}
                <input value={pubDestinationId} onChange={(e) => setPubDestinationId(e.target.value)} required dir="ltr" placeholder="uuid" />
              </label>
            </div>
            <div className="form-actions">
              <Button type="submit" disabled={submitPublication.isPending || !pubPackageId.trim() || !pubDestinationId.trim()}>
                {t('products.submitPublication')}
              </Button>
            </div>
          </form>

          <section className="catalog-section">
            <h2>{t('products.publicationsTitle')}</h2>
            {publications.isPending ? (
              <div role="status" className="loading-panel">{t('common.loading')}</div>
            ) : publications.isError ? (
              <div role="alert" className="notice notice-error">{publications.error.message}</div>
            ) : publicationItems.length === 0 ? (
              <div className="empty-panel">{t('products.noPublications')}</div>
            ) : (
              <div className="catalog-table-wrap">
                <table className="catalog-table">
                  <thead>
                    <tr>
                      <th>{t('products.packageId')}</th>
                      <th>{t('operations.status')}</th>
                      <th>{t('operations.updated')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {publicationItems.map((pub) => (
                      <tr key={pub.id}>
                        <td><code dir="ltr">{pub.id}</code></td>
                        <td>
                          <span className={`operation-status ${pub.outcome === 'succeeded' ? 'operation-status-succeeded' : pub.outcome === 'failed' ? 'operation-status-failed' : 'operation-status-queued'}`}>
                            {pub.outcome ?? pub.status ?? '—'}
                          </span>
                        </td>
                        <td>{formatDateTime(pub.updated_at ?? null, i18n.language)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}

      <ConfirmDialog
        open={archiveTarget !== null}
        title={t('products.archiveTitle')}
        description={t('products.archiveDesc', { name: archiveTarget?.name ?? '' })}
        confirmLabel={t('common.archive')}
        destructive
        pending={archiveProduct.isPending}
        onCancel={() => setArchiveTarget(null)}
        onConfirm={() => { if (archiveTarget) archiveProduct.mutate(archiveTarget.id) }}
      />
    </div>
  )
}
