import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { isItemsEnvelope } from '../../shared/api/http'
import { ConfirmDialog } from '../../shared/ui/ConfirmDialog'
import { formatCount } from '../../shared/format'
import { catalogApi, type CatalogLocation } from './catalog-api'

type StorageRoot = {
  id: string
  type: string
  capabilities: { direct_write: boolean }
  active: boolean
}

export function AssetStorageManagement({
  workspaceId,
  projectId,
  assetId,
  filename,
  locations,
  canManage,
}: {
  workspaceId: string
  projectId: string
  assetId: string
  filename: string
  locations: CatalogLocation[]
  canManage: boolean
}) {
  const { t, i18n } = useTranslation()
  const [sourceId, setSourceId] = useState('')
  const [destinationId, setDestinationId] = useState('')
  const [path, setPath] = useState(filename)
  const [message, setMessage] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [confirmRelocate, setConfirmRelocate] = useState(false)
  const client = useQueryClient()

  const roots = useQuery({
    queryKey: ['project-storage-roots', workspaceId, projectId],
    queryFn: async () => {
      const payload = await catalogApi<unknown>(`/workspaces/${workspaceId}/projects/${projectId}/storage`)
      if (!isItemsEnvelope<StorageRoot>(payload)) throw new Error(t('apiErrors.invalid_response'))
      return payload
    },
  })
  const transfers = useQuery({
    queryKey: ['storage-transfers', workspaceId, projectId],
    queryFn: async () => {
      const payload = await catalogApi<unknown>(`/workspaces/${workspaceId}/projects/${projectId}/storage/transfers`)
      return Array.isArray(payload) ? (payload as Record<string, unknown>[]) : []
    },
  })

  const verified = locations.filter(
    (location) => location.availability === 'available' && location.integrity_status === 'verified',
  )
  const rootItems = Array.isArray(roots.data?.items) ? roots.data.items : []
  const destinations = rootItems.filter((root) => root.active && root.capabilities?.direct_write)

  async function submit(relocate: boolean) {
    if (submitting) return
    setSubmitting(true)
    setMessage('')
    try {
      const result = await catalogApi<{ id: string; status: string; integrity: Record<string, unknown> }>(
        `/workspaces/${workspaceId}/projects/${projectId}/storage/assets/${assetId}/transfers`,
        {
          method: 'POST',
          body: JSON.stringify({
            source_location_id: sourceId,
            destination_storage_id: destinationId,
            destination_path: path,
            operation_id: crypto.randomUUID(),
            relocate,
          }),
        },
      )
      setMessage(`${result.id} · ${result.status} · ${JSON.stringify(result.integrity)}`)
      setConfirmRelocate(false)
      await Promise.all([
        client.invalidateQueries({ queryKey: ['catalog-entity', workspaceId, projectId, 'assets', assetId] }),
        client.invalidateQueries({ queryKey: ['storage-transfers', workspaceId, projectId] }),
      ])
    } catch (error) {
      setMessage(error instanceof Error ? error.message : t('catalog.transferFailed'))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <section className="catalog-section">
      <h3>{t('catalog.replicationTitle')}</h3>
      {canManage ? (
        <>
          <label>
            {t('catalog.verifiedSource')}
            <select value={sourceId} onChange={(event) => setSourceId(event.target.value)}>
              <option value="">{t('catalog.chooseVerified')}</option>
              {verified.map((location) => (
                <option key={location.id} value={location.id}>
                  {location.storage_id} · {location.id}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t('catalog.authorizedDestination')}
            <select value={destinationId} onChange={(event) => setDestinationId(event.target.value)}>
              <option value="">{t('catalog.chooseWritable')}</option>
              {destinations.map((root) => (
                <option key={root.id} value={root.id}>
                  {root.type} · {root.id}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t('catalog.destinationPath')}
            <input value={path} dir="ltr" onChange={(event) => setPath(event.target.value)} />
          </label>
          <button
            className="ui-button ui-button-secondary"
            disabled={!sourceId || !destinationId || !path.trim() || submitting}
            onClick={() => void submit(false)}
          >
            {t('catalog.replicate')}
          </button>
          <button
            className="ui-button ui-button-secondary"
            disabled={!sourceId || !destinationId || !path.trim() || submitting}
            onClick={() => setConfirmRelocate(true)}
          >
            {t('catalog.relocate')}
          </button>
        </>
      ) : (
        <p>{t('catalog.storagePermissionRequired')}</p>
      )}
      {message && <p role="status">{message}</p>}

      <h3>{t('catalog.recentTransfers')}</h3>
      {transfers.isError ? (
        <p role="alert">{transfers.error.message}</p>
      ) : (
        (transfers.data ?? [])
          .filter((transfer) => transfer.asset_id === assetId)
          .map((transfer) => (
            <article className="catalog-location" key={String(transfer.id)}>
              <strong>
                {String(transfer.kind)} · {String(transfer.status)}
              </strong>
              <code dir="ltr">{String(transfer.id)}</code>
              <p>
                {t('catalog.attemptsLabel')} {formatCount(Number(transfer.attempts ?? 0), i18n.language)} ·{' '}
                {t('catalog.integrityLabel')} <bdi dir="ltr">{JSON.stringify(transfer.integrity)}</bdi>
              </p>
              {transfer.status === 'failed' && (
                <p role="status">
                  {t('catalog.recoveryLabel')} <bdi dir="ltr">{JSON.stringify(transfer.recovery)}</bdi>
                </p>
              )}
            </article>
          ))
      )}

      <ConfirmDialog
        open={confirmRelocate}
        title={t('catalog.relocateConfirmTitle')}
        description={t('catalog.relocateConfirmDesc')}
        confirmLabel={t('catalog.relocate')}
        destructive
        pending={submitting}
        onCancel={() => setConfirmRelocate(false)}
        onConfirm={() => void submit(true)}
      />
    </section>
  )
}
