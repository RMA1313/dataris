import { useState } from 'react'
import { useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { apiRequest, isItemsEnvelope } from '../../shared/api/http'
import { formatCount } from '../../shared/format'
import { Button } from '../../shared/ui/Button'
import { ConfirmDialog } from '../../shared/ui/ConfirmDialog'
import { PageHeader } from '../../shared/ui/PageHeader'

type StorageLocation = {
  id: string
  type: string
  role: string
  selected_for: string | null
  capabilities: Record<string, boolean | string>
}
type StorageResponse = { items: StorageLocation[] }
type RegisteredStorageLocation = StorageLocation & { enabled: boolean }
type RegisteredStorageResponse = { items: RegisteredStorageLocation[] }
type Quota = {
  quota_bytes: number | null
  committed_bytes: number
  reserved_bytes: number
  available_bytes: number | null
  operation_limit_bytes: number | null
  temporary_limit_bytes: number | null
}

type PendingAction =
  | { kind: 'reconcile' }
  | { kind: 'removeAbandoned' }
  | { kind: 'deactivate'; root: RegisteredStorageLocation }
  | null

const PURPOSES = [
  'preserved_data',
  'bronze_outputs',
  'silver_outputs',
  'gold_outputs',
  'supporting_evidence',
  'temporary_workspace',
  'packages',
  'delivery',
] as const

const ALLOWED_ROLES: Record<string, string[]> = {
  preserved_data: ['preserved_data'],
  bronze_outputs: ['derived_outputs'],
  silver_outputs: ['derived_outputs'],
  gold_outputs: ['derived_outputs'],
  supporting_evidence: ['derived_outputs', 'archive'],
  temporary_workspace: ['temporary_workspace'],
  packages: ['archive', 'derived_outputs'],
  delivery: ['archive'],
}

export function ProjectStoragePage() {
  const { t, i18n } = useTranslation()
  const { workspaceId = '', projectId = '' } = useParams()
  const prefix = `/workspaces/${workspaceId}/projects/${projectId}/storage`
  const query = useQuery({
    queryKey: ['project-storage', workspaceId, projectId],
    queryFn: () =>
      apiRequest<StorageResponse>(prefix, {
        validate: isItemsEnvelope,
      }),
  })
  const registered = useQuery({
    queryKey: ['registered-storage', workspaceId],
    queryFn: () =>
      apiRequest<RegisteredStorageResponse>(`/workspaces/${workspaceId}/storage/registered`, {
        validate: isItemsEnvelope,
      }),
  })
  const quota = useQuery({
    queryKey: ['project-storage-quota', workspaceId, projectId],
    queryFn: () => apiRequest<Quota>(`${prefix}/quota`),
  })

  // Separate independent selection state for permitting new locations vs assigning destinations
  const [permitStorageId, setPermitStorageId] = useState('')
  const [destinationStorageId, setDestinationStorageId] = useState('')
  const [purpose, setPurpose] = useState<string>('preserved_data')
  const [message, setMessage] = useState('')
  const [validation, setValidation] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const [adminError, setAdminError] = useState('')
  const [recoveryReport, setRecoveryReport] = useState('')
  const [pendingAction, setPendingAction] = useState<PendingAction>(null)

  const scopeKey = `${workspaceId}:${projectId}`
  const [prevScopeKey, setPrevScopeKey] = useState(scopeKey)
  if (scopeKey !== prevScopeKey) {
    setPrevScopeKey(scopeKey)
    setPermitStorageId('')
    setDestinationStorageId('')
    setValidation({})
    setMessage('')
    setAdminError('')
    setRecoveryReport('')
    setPendingAction(null)
  }

  async function save(path: string, body: unknown, onSaved?: () => void) {
    if (busy) return
    setBusy(true)
    setMessage('')
    try {
      await apiRequest(path, {
        method: 'PUT',
        body: JSON.stringify(body),
      })
      onSaved?.()
      await query.refetch()
      setMessage(t('storage.saved'))
    } catch {
      setMessage(t('apiErrors.unavailable'))
    } finally {
      setBusy(false)
    }
  }

  async function validate(rootId: string) {
    if (busy) return
    setBusy(true)
    setMessage('')
    try {
      const result = await apiRequest<{ status: string; capacity: { state: string; free_bytes?: number } }>(
        `${prefix}/${rootId}/validate`,
        { method: 'POST' },
      )
      setValidation((current) => ({
        ...current,
        [rootId]:
          result.capacity.free_bytes === undefined
            ? t('storage.connectedUnknown')
            : t('storage.connectedFree', { bytes: formatCount(result.capacity.free_bytes, i18n.language) }),
      }))
    } catch {
      setValidation((current) => ({ ...current, [rootId]: t('apiErrors.unavailable') }))
    } finally {
      setBusy(false)
    }
  }

  async function recover(dryRun: boolean) {
    if (busy) return
    setBusy(true)
    try {
      const result = await apiRequest<unknown>(`${prefix}/recovery`, {
        method: 'POST',
        body: JSON.stringify({ dry_run: dryRun }),
      })
      setRecoveryReport(JSON.stringify(result, null, 2))
      setPendingAction(null)
      await quota.refetch()
    } catch {
      setPendingAction(null)
      setRecoveryReport(t('apiErrors.unavailable'))
    } finally {
      setBusy(false)
    }
  }

  async function recoverWorkspaces(dryRun: boolean) {
    if (busy) return
    setBusy(true)
    setAdminError('')
    try {
      const result = await apiRequest<unknown>(`/workspaces/${workspaceId}/storage/recovery/materializations`, {
        method: 'POST',
        body: JSON.stringify({ dry_run: dryRun }),
      })
      setRecoveryReport(JSON.stringify(result, null, 2))
      setPendingAction(null)
    } catch {
      setPendingAction(null)
      setAdminError(t('apiErrors.unavailable'))
    } finally {
      setBusy(false)
    }
  }

  async function toggleRoot(root: RegisteredStorageLocation, enabled: boolean) {
    if (busy) return
    setBusy(true)
    setAdminError('')
    try {
      await apiRequest(`/workspaces/${workspaceId}/storage/registered/${root.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ enabled }),
      })
      setPendingAction(null)
      await registered.refetch()
    } catch {
      setPendingAction(null)
      setAdminError(t('apiErrors.unavailable'))
    } finally {
      setBusy(false)
    }
  }

  async function saveQuota(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const data = new FormData(event.currentTarget)
    const payload = Object.fromEntries(
      ['quota_bytes', 'operation_limit_bytes', 'temporary_limit_bytes'].map((key) => [key, Number(data.get(key))]),
    )
    setBusy(true)
    setMessage('')
    try {
      await apiRequest(`${prefix}/quota`, {
        method: 'PUT',
        body: JSON.stringify(payload),
      })
      await quota.refetch()
      setMessage(t('storage.quotaSaved'))
    } catch {
      setMessage(t('apiErrors.unavailable'))
    } finally {
      setBusy(false)
    }
  }

  async function registerRoot(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const form = event.currentTarget
    const data = new FormData(form)
    const type = String(data.get('type'))
    const role = String(data.get('role'))
    const storage_id = crypto.randomUUID()
    const path = String(data.get('root'))
    const remote = String(data.get('remote'))
    const root =
      type === 'local_filesystem' || type === 'network_filesystem'
        ? { uri: path }
        : type === 'rclone_remote'
          ? { uri: `${remote}:destination`, remote }
          : { uri: `s3://${path}`, bucket: path, region: String(data.get('region')) }
    const configuration = {
      root,
      access: {
        read: 'allowed',
        write: type === 'object_storage' || type === 'rclone_remote' ? 'denied' : 'allowed',
      },
      capacity: { minimum_free_bytes: 0 },
      availability: 'required',
    }
    setBusy(true)
    setAdminError('')
    try {
      await apiRequest(`/workspaces/${workspaceId}/storage/registered`, {
        method: 'POST',
        body: JSON.stringify({ storage_id, type, role, configuration }),
      })
      form.reset()
      await registered.refetch()
    } catch {
      setAdminError(t('apiErrors.unavailable'))
    } finally {
      setBusy(false)
    }
  }

  const roots = Array.isArray(query.data?.items) ? query.data.items : []
  const registeredRoots = Array.isArray(registered.data?.items) ? registered.data.items : []
  const permittableRoots = registeredRoots.filter((item) => !roots.some((root) => root.id === item.id))
  const destinationRoots = roots.filter(
    (root) => ALLOWED_ROLES[purpose]?.includes(root.role) && root.capabilities.mode === 'direct' && !root.capabilities.read_only,
  )

  const confirmTitle =
    pendingAction?.kind === 'reconcile'
      ? t('storage.reconcileConfirmTitle')
      : pendingAction?.kind === 'removeAbandoned'
        ? t('storage.removeAbandonedConfirmTitle')
        : t('storage.deactivateConfirmTitle')
  const confirmDescription =
    pendingAction?.kind === 'reconcile'
      ? t('storage.reconcileConfirmDesc')
      : pendingAction?.kind === 'removeAbandoned'
        ? t('storage.removeAbandonedConfirmDesc')
        : t('storage.deactivateConfirmDesc')
  const confirmLabel =
    pendingAction?.kind === 'reconcile'
      ? t('storage.reconcileAbandoned')
      : pendingAction?.kind === 'removeAbandoned'
        ? t('storage.removeAbandoned')
        : t('storage.deactivate')

  const executePendingAction = () => {
    if (!pendingAction) return
    if (pendingAction.kind === 'reconcile') void recover(false)
    else if (pendingAction.kind === 'removeAbandoned') void recoverWorkspaces(false)
    else void toggleRoot(pendingAction.root, false)
  }

  return (
    <div className="page-canvas page-canvas-wide">
      <PageHeader
        breadcrumbs={[{ label: t('common.project'), to: `/workspaces/${workspaceId}/projects/${projectId}` }, { label: t('storage.title') }]}
        title={t('storage.title')}
        description={t('storage.intro')}
      />
      {query.isLoading && <p>{t('storage.loadingLocations')}</p>}
      {query.error && <p role="alert">{t('apiErrors.unavailable')}</p>}

      <section className="catalog-section">
        <h2>{t('storage.permittedLocations')}</h2>
        {roots.length ? (
          <ul>
            {roots.map((root) => (
              <li key={root.id}>
                <strong><bdi dir="ltr">{root.role}</bdi></strong> · <bdi dir="ltr">{root.type}</bdi> · <bdi dir="ltr">{root.id}</bdi>
                <br />
                {root.capabilities.read_only
                  ? t('storage.readOnly')
                  : root.capabilities.mode === 'transfer_only'
                    ? t('storage.transferOnly')
                    : t('storage.directAccess')}{' '}
                · {t('storage.directRead')} <bdi dir="ltr">{String(root.capabilities.direct_read)}</bdi>{' '}
                · {t('storage.rangeRead')} <bdi dir="ltr">{String(root.capabilities.range_read)}</bdi>{' '}
                · {t('storage.conditionalCreate')} <bdi dir="ltr">{String(root.capabilities.conditional_create)}</bdi>{' '}
                <Button variant="secondary" disabled={busy} onClick={() => void validate(root.id)}>
                  {t('storage.validateConnectivity')}
                </Button>
                {validation[root.id] && <span role="status"> {validation[root.id]}</span>}
              </li>
            ))}
          </ul>
        ) : (
          <p>{t('storage.noPermitted')}</p>
        )}
        <label>
          {t('storage.registeredLocation')}
          <select value={permitStorageId} onChange={(event) => setPermitStorageId(event.target.value)}>
            <option value="">{t('storage.chooseLocation')}</option>
            {permittableRoots.map((root) => (
              <option key={root.id} value={root.id}>
                {root.role} · {root.type} · {root.id}
              </option>
            ))}
          </select>
        </label>
        <Button
          disabled={busy || !permitStorageId}
          onClick={() =>
            void save(
              `${prefix}/locations`,
              { storage_ids: [...new Set([...roots.map((root) => root.id), permitStorageId])] },
              () => setPermitStorageId(''),
            )
          }
        >
          {t('storage.permitLocation')}
        </Button>
      </section>

      <section className="catalog-section">
        <h2>{t('storage.destinations')}</h2>
        <label>
          {t('storage.purpose')}
          <select
            value={purpose}
            onChange={(event) => {
              setPurpose(event.target.value)
              setDestinationStorageId('')
            }}
          >
            {PURPOSES.map((value) => (
              <option key={value} value={value}>{value}</option>
            ))}
          </select>
        </label>
        <label>
          {t('storage.permittedLocation')}
          <select value={destinationStorageId} onChange={(event) => setDestinationStorageId(event.target.value)}>
            <option value="">{t('storage.chooseLocation')}</option>
            {destinationRoots.map((root) => (
              <option key={root.id} value={root.id}>
                {root.role} · {root.type} · {root.id}
              </option>
            ))}
          </select>
        </label>
        <Button
          disabled={busy || !destinationStorageId}
          onClick={() =>
            void save(
              `${prefix}/policies`,
              { purpose, storage_id: destinationStorageId },
              () => setDestinationStorageId(''),
            )
          }
        >
          {t('storage.saveDestination')}
        </Button>
      </section>

      <section className="catalog-section">
        <h2>{t('storage.quotaTitle')}</h2>
        {quota.isLoading && <p>{t('storage.loadingQuota')}</p>}
        {quota.error && <p role="alert">{t('apiErrors.unavailable')}</p>}
        {quota.data && (
          <p>
            {t('storage.quotaSummary', {
              quota:
                quota.data.quota_bytes === null
                  ? t('storage.unlimited')
                  : `${formatCount(quota.data.quota_bytes, i18n.language)} ${t('common.bytes')}`,
              committed: `${formatCount(quota.data.committed_bytes, i18n.language)} ${t('common.bytes')}`,
              reserved: `${formatCount(quota.data.reserved_bytes, i18n.language)} ${t('common.bytes')}`,
              available:
                quota.data.available_bytes === null
                  ? t('storage.unlimited')
                  : `${formatCount(quota.data.available_bytes, i18n.language)} ${t('common.bytes')}`,
            })}
          </p>
        )}
        <form className="project-form" onSubmit={(event) => void saveQuota(event)}>
          <label>
            {t('storage.quotaBytesLabel')}
            <input name="quota_bytes" type="number" min="0" defaultValue={quota.data?.quota_bytes ?? 0} required />
          </label>
          <label>
            {t('storage.perOperationLabel')}
            <input name="operation_limit_bytes" type="number" min="0" defaultValue={quota.data?.operation_limit_bytes ?? 0} required />
          </label>
          <label>
            {t('storage.temporaryBytesLabel')}
            <input name="temporary_limit_bytes" type="number" min="0" defaultValue={quota.data?.temporary_limit_bytes ?? 0} required />
          </label>
          <div className="form-actions">
            <Button type="submit" disabled={busy}>{t('storage.saveQuota')}</Button>
          </div>
        </form>
      </section>

      <section className="catalog-section">
        <h2>{t('storage.recoveryTitle')}</h2>
        <p>{t('storage.recoveryCopy')}</p>
        <div className="inline-actions">
          <Button variant="secondary" disabled={busy} onClick={() => void recover(true)}>
            {t('storage.inspectRecovery')}
          </Button>
          <Button variant="destructive" disabled={busy} onClick={() => setPendingAction({ kind: 'reconcile' })}>
            {t('storage.reconcileAbandoned')}
          </Button>
        </div>
        {recoveryReport && <pre role="status" dir="ltr">{recoveryReport}</pre>}
      </section>

      <section className="catalog-section">
        <h2>{t('storage.roots')}</h2>
        {registered.isLoading && <p>{t('storage.loadingRoots')}</p>}
        {registered.error && <p role="alert">{t('apiErrors.unavailable')}</p>}
        {registeredRoots.length ? (
          <ul>
            {registeredRoots.map((root) => (
              <li key={root.id}>
                <bdi dir="ltr">{root.role}</bdi> · <bdi dir="ltr">{root.type}</bdi> · <bdi dir="ltr">{root.id}</bdi> · <bdi dir="ltr">{String(root.capabilities.mode)}</bdi> · {root.enabled ? t('common.enabled') : t('common.inactive')}{' '}
                <Button
                  variant="secondary"
                  disabled={busy}
                  onClick={() => {
                    if (root.enabled) setPendingAction({ kind: 'deactivate', root })
                    else void toggleRoot(root, true)
                  }}
                >
                  {root.enabled ? t('storage.deactivate') : t('storage.enable')}
                </Button>
              </li>
            ))}
          </ul>
        ) : (
          <p>{t('storage.empty')}</p>
        )}
        <form className="project-form" onSubmit={(event) => void registerRoot(event)}>
          <h3>{t('storage.register')}</h3>
          <label>
            {t('storage.backend')}
            <select name="type">
              <option value="local_filesystem">{t('storage.localFilesystem')}</option>
              <option value="network_filesystem">{t('storage.networkFilesystem')}</option>
              <option value="object_storage">{t('storage.objectStorage')}</option>
              <option value="rclone_remote">{t('storage.rcloneRemote')}</option>
            </select>
          </label>
          <label>
            {t('storage.role')}
            <select name="role">
              {['preserved_data', 'derived_outputs', 'temporary_workspace', 'archive'].map((value) => (
                <option key={value} value={value}>{value}</option>
              ))}
            </select>
          </label>
          <label>{t('storage.path')}<input name="root" required dir="ltr" /></label>
          <label>{t('storage.remote')}<input name="remote" dir="ltr" /></label>
          <label>{t('storage.region')}<input name="region" defaultValue="us-east-1" dir="ltr" /></label>
          <div className="form-actions">
            <Button type="submit" disabled={busy}>{t('storage.registerStorage')}</Button>
          </div>
        </form>
        <div className="inline-actions">
          <Button variant="secondary" disabled={busy} onClick={() => void recoverWorkspaces(true)}>
            {t('storage.inspect')}
          </Button>
          <Button variant="destructive" disabled={busy} onClick={() => setPendingAction({ kind: 'removeAbandoned' })}>
            {t('storage.removeAbandoned')}
          </Button>
        </div>
        {adminError && <p role="alert" className="notice notice-error">{adminError}</p>}
      </section>

      {message && <p role="status">{message}</p>}

      <ConfirmDialog
        open={pendingAction !== null}
        title={confirmTitle}
        description={confirmDescription}
        confirmLabel={confirmLabel}
        cancelLabel={t('common.cancel')}
        destructive
        pending={busy}
        onCancel={() => setPendingAction(null)}
        onConfirm={executePendingAction}
      />
    </div>
  )
}

