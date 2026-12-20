import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'

type StorageLocation = {
  id: string
  type: string
  role: string
  selected_for: string | null
  capabilities: Record<string, boolean | string>
}
type StorageResponse = { items: StorageLocation[] }
type RegisteredStorageResponse = { items: (StorageLocation & { enabled: boolean })[] }
type Quota = { quota_bytes: number | null; committed_bytes: number; reserved_bytes: number; available_bytes: number | null; operation_limit_bytes: number | null; temporary_limit_bytes: number | null }

function csrf() {
  return decodeURIComponent(document.cookie.split('; ').find((part) => part.startsWith('dataris_csrf='))?.split('=').slice(1).join('=') ?? '')
}

export function ProjectStoragePage() {
  const { t, i18n } = useTranslation()
  const fa = i18n.language.startsWith('fa')
  const { workspaceId = '', projectId = '' } = useParams()
  const prefix = `/workspaces/${workspaceId}/projects/${projectId}/storage`
  const query = useQuery({ queryKey: ['project-storage', workspaceId, projectId], queryFn: async () => {
    const response = await fetch(`/api/v1${prefix}`, { credentials: 'same-origin' })
    if (!response.ok) throw new Error('Storage settings could not be loaded for this project.')
    return response.json() as Promise<StorageResponse>
  } })
  const registered = useQuery({ queryKey: ['registered-storage', workspaceId], queryFn: async () => {
    const response = await fetch(`/api/v1/workspaces/${workspaceId}/storage/registered`, { credentials: 'same-origin' })
    if (!response.ok) throw new Error('Registered storage locations are visible only to workspace administrators.')
    return response.json() as Promise<RegisteredStorageResponse>
  } })
  const quota = useQuery({ queryKey: ['project-storage-quota', workspaceId, projectId], queryFn: async () => {
    const response = await fetch(`/api/v1${prefix}/quota`, { credentials: 'same-origin' })
    if (!response.ok) throw new Error('Project quota could not be loaded.')
    return response.json() as Promise<Quota>
  } })
  const [storageId, setStorageId] = useState('')
  const [purpose, setPurpose] = useState('preserved_data')
  const [message, setMessage] = useState('')
  const [validation, setValidation] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const [adminError, setAdminError] = useState('')
  const [recoveryReport, setRecoveryReport] = useState('')

  async function save(path: string, body: unknown) {
    setBusy(true); setMessage('')
    try {
      const response = await fetch(`/api/v1${path}`, {
        method: 'PUT', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf() }, body: JSON.stringify(body),
      })
      if (!response.ok) throw new Error(response.status === 404 ? 'You are not authorized to change this project storage setting.' : 'The storage setting could not be saved.')
      await query.refetch(); setMessage('Storage settings saved.')
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Storage settings could not be saved.') } finally { setBusy(false) }
  }

  async function validate(rootId: string) {
    setBusy(true); setMessage('')
    try {
      const response = await fetch(`/api/v1${prefix}/${rootId}/validate`, {
        method: 'POST', credentials: 'same-origin', headers: { 'X-CSRF-Token': csrf() },
      })
      if (!response.ok) throw new Error('Storage connectivity validation failed or is not authorized.')
      const result = await response.json() as { status: string; capacity: { state: string; free_bytes?: number } }
      setValidation((current) => ({ ...current, [rootId]: result.capacity.free_bytes === undefined ? 'Connected · capacity unknown' : `Connected · ${result.capacity.free_bytes.toLocaleString()} bytes free` }))
    } catch (error) { setValidation((current) => ({ ...current, [rootId]: error instanceof Error ? error.message : 'Connectivity validation failed.' })) } finally { setBusy(false) }
  }

  async function recover(dryRun: boolean) {
    setBusy(true)
    try {
      const response = await fetch(`/api/v1${prefix}/recovery`, {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf() },
        body: JSON.stringify({ dry_run: dryRun }),
      })
      if (!response.ok) throw new Error('Storage recovery inspection failed or is not authorized.')
      setRecoveryReport(JSON.stringify(await response.json(), null, 2))
      await quota.refetch()
    } catch (error) { setRecoveryReport(error instanceof Error ? error.message : 'Recovery failed.') } finally { setBusy(false) }
  }

  async function recoverWorkspaces(dryRun: boolean) {
    setBusy(true)
    try {
      const response = await fetch(`/api/v1/workspaces/${workspaceId}/storage/recovery/materializations`, {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf() },
        body: JSON.stringify({ dry_run: dryRun }),
      })
      if (!response.ok) throw new Error('Materialization recovery requires workspace administration.')
      setRecoveryReport(JSON.stringify(await response.json(), null, 2))
    } catch (error) { setAdminError(error instanceof Error ? error.message : 'Materialization recovery failed.') } finally { setBusy(false) }
  }

  const roots = query.data?.items ?? []
  return <main className="page-stack">
    <div className="breadcrumbs"><Link to={`/workspaces/${workspaceId}/projects/${projectId}`}>{t('common.project')}</Link> / <strong>{t('storage.title')}</strong></div>
    <header className="overview-intro"><div><h1>{t('storage.title')}</h1><p>{fa ? 'از میان مکان‌های ذخیره‌سازی مجاز برای این پروژه انتخاب کنید.' : 'Choose from storage locations explicitly permitted for this project.'}</p></div></header>
    {query.isLoading && <p>{fa ? 'در حال بارگذاری مکان‌های ذخیره‌سازی…' : 'Loading storage locations…'}</p>}
    {query.error && <p role="alert">{query.error.message}</p>}
    <section className="catalog-section"><h2>{fa ? 'مکان‌های مجاز' : 'Permitted locations'}</h2>
      {roots.length ? <ul>{roots.map((root) => <li key={root.id}><strong>{root.role}</strong> · {root.type} · {root.id}<br />{root.capabilities.read_only ? (fa ? 'فقط‌خواندنی' : 'Read only') : root.capabilities.mode === 'transfer_only' ? (fa ? 'فقط انتقال' : 'Transfer only') : (fa ? 'دسترسی مستقیم' : 'Direct access')} · {fa ? 'خواندن مستقیم:' : 'direct read:'} {String(root.capabilities.direct_read)} · {fa ? 'خواندن بازه‌ای:' : 'range read:'} {String(root.capabilities.range_read)} · {fa ? 'ایجاد شرطی:' : 'conditional create:'} {String(root.capabilities.conditional_create)} <button className="ui-button ui-button-secondary" disabled={busy} onClick={() => void validate(root.id)}>{fa ? 'آزمون اتصال' : 'Validate connectivity'}</button>{validation[root.id] && <span role="status"> {validation[root.id]}</span>}</li>)}</ul> : <p>{fa ? 'مدیر فضای کاری مکانی را مجاز نکرده است.' : 'No locations have been permitted by a workspace administrator.'}</p>}
      <label>{fa ? 'مکان ذخیره‌سازی ثبت‌شده' : 'Registered storage location'}<select value={storageId} onChange={(event) => setStorageId(event.target.value)}><option value="">{fa ? 'انتخاب مکان' : 'Choose a location'}</option>{registered.data?.items.filter((item) => !roots.some((root) => root.id === item.id)).map((root) => <option key={root.id} value={root.id}>{root.role} · {root.type} · {root.id}</option>)}</select></label>
      <button className="ui-button ui-button-default" disabled={busy || !storageId} onClick={() => void save(`${prefix}/locations`, { storage_ids: [...new Set([...roots.map((root) => root.id), storageId])] })}>{fa ? 'مجاز کردن مکان' : 'Permit location'}</button>
    </section>
    <section className="catalog-section"><h2>{fa ? 'مقصدهای پروژه' : 'Project destinations'}</h2>
      <label>{fa ? 'کاربری' : 'Purpose'}<select value={purpose} onChange={(event) => setPurpose(event.target.value)}>{['preserved_data', 'bronze_outputs', 'silver_outputs', 'gold_outputs', 'supporting_evidence', 'temporary_workspace', 'packages', 'delivery'].map((value) => <option key={value}>{value}</option>)}</select></label>
      <label>{fa ? 'مکان مجاز' : 'Permitted location'}<select value={storageId} onChange={(event) => setStorageId(event.target.value)}><option value="">{fa ? 'انتخاب مکان' : 'Choose a location'}</option>{roots.filter((root) => { const allowedRoles: Record<string, string[]> = { preserved_data: ['preserved_data'], bronze_outputs: ['derived_outputs'], silver_outputs: ['derived_outputs'], gold_outputs: ['derived_outputs'], supporting_evidence: ['derived_outputs', 'archive'], temporary_workspace: ['temporary_workspace'], packages: ['archive', 'derived_outputs'], delivery: ['archive'] }; return allowedRoles[purpose]?.includes(root.role) && root.capabilities.mode === 'direct' && !root.capabilities.read_only }).map((root) => <option key={root.id} value={root.id}>{root.role} · {root.type} · {root.id}</option>)}</select></label>
      <button className="ui-button ui-button-default" disabled={busy || !storageId} onClick={() => void save(`${prefix}/policies`, { purpose, storage_id: storageId })}>{fa ? 'ذخیره مقصد' : 'Save destination'}</button>
    </section>
    <section className="catalog-section"><h2>{fa ? 'سهمیه پروژه' : 'Project quota'}</h2>
      {quota.isLoading && <p>{fa ? 'در حال بارگذاری سهمیه…' : 'Loading quota…'}</p>}{quota.error && <p role="alert">{quota.error.message}</p>}
      {quota.data && <p>{fa ? 'سهمیه' : 'Quota'} {quota.data.quota_bytes?.toLocaleString() ?? (fa ? 'نامحدود' : 'unlimited')} {fa ? 'بایت' : 'bytes'} · {fa ? 'مصرف‌شده' : 'committed'} {quota.data.committed_bytes.toLocaleString()} {fa ? 'بایت' : 'bytes'} · {fa ? 'رزروشده' : 'reserved'} {quota.data.reserved_bytes.toLocaleString()} {fa ? 'بایت' : 'bytes'} · {fa ? 'در دسترس' : 'available'} {quota.data.available_bytes === null ? (fa ? 'نامحدود' : 'unlimited') : `${quota.data.available_bytes.toLocaleString()} ${fa ? 'بایت' : 'bytes'}`}</p>}
      <form onSubmit={(event) => { event.preventDefault(); const data = new FormData(event.currentTarget); const payload = Object.fromEntries(['quota_bytes','operation_limit_bytes','temporary_limit_bytes'].map((key) => [key, Number(data.get(key))])); void fetch(`/api/v1${prefix}/quota`, { method: 'PUT', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf() }, body: JSON.stringify(payload) }).then(async (response) => { if (!response.ok) throw new Error('Quota could not be saved.'); await quota.refetch(); setMessage('Project quota saved.') }).catch((error: unknown) => setMessage(error instanceof Error ? error.message : 'Quota could not be saved.')) }}>
        <label>{fa ? 'سهمیه پروژه (بایت)' : 'Project quota bytes'}<input name="quota_bytes" type="number" min="0" defaultValue={quota.data?.quota_bytes ?? 0} required /></label>
        <label>{fa ? 'سهمیه هر عملیات (بایت)' : 'Per operation bytes'}<input name="operation_limit_bytes" type="number" min="0" defaultValue={quota.data?.operation_limit_bytes ?? 0} required /></label>
        <label>{fa ? 'سهمیه موقت (بایت)' : 'Temporary bytes'}<input name="temporary_limit_bytes" type="number" min="0" defaultValue={quota.data?.temporary_limit_bytes ?? 0} required /></label>
        <button className="ui-button ui-button-default">{fa ? 'ذخیره سهمیه' : 'Save quota'}</button>
      </form>
    </section>
    <section className="catalog-section"><h2>{fa ? 'گزارش بازیابی' : 'Recovery diagnostics'}</h2><p>{fa ? 'بررسی، عملیات فعالی را که توقف فرایند مالک آن تأیید شده شناسایی می‌کند. فرایندهای فعال یا نامشخص دست‌نخورده می‌مانند. تلاش دوباره کار انتقال را از نو آغاز می‌کند و ادامه جریان بایت نیست.' : 'Inspection identifies active operations with confirmed stopped owner processes. Unknown or active owners remain untouched. Retries restart transfer work and are not resumable byte streams.'}</p><button className="ui-button ui-button-secondary" disabled={busy} onClick={() => void recover(true)}>{fa ? 'بررسی بازیابی پروژه' : 'Inspect project recovery'}</button><button className="ui-button ui-button-secondary" disabled={busy} onClick={() => void recover(false)}>{fa ? 'سامان‌دهی عملیات رهاشده تأییدشده' : 'Reconcile confirmed abandoned operations'}</button>{recoveryReport && <pre role="status">{recoveryReport}</pre>}</section>
    <section className="catalog-section"><h2>{fa ? 'ریشه‌های ذخیره‌سازی ثبت‌شده' : 'Registered storage roots'}</h2>
      {registered.isLoading && <p>{fa ? 'در حال بارگذاری ریشه‌های ثبت‌شده…' : 'Loading registered roots…'}</p>}{registered.error && <p role="alert">{registered.error.message}</p>}
      {registered.data?.items.length ? <ul>{registered.data.items.map((root) => <li key={root.id}>{root.role} · {root.type} · {root.id} · {root.capabilities.mode} · {root.enabled ? (fa ? 'فعال' : 'enabled') : (fa ? 'غیرفعال' : 'inactive')} <button className="ui-button ui-button-secondary" disabled={busy} onClick={() => void fetch(`/api/v1/workspaces/${workspaceId}/storage/registered/${root.id}`, { method: 'PATCH', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf() }, body: JSON.stringify({ enabled: !root.enabled }) }).then((response) => { if (!response.ok) throw new Error('Storage root could not be updated.'); return registered.refetch() }).catch((error: unknown) => setAdminError(error instanceof Error ? error.message : 'Storage update failed.'))}>{root.enabled ? t('storage.deactivate') : t('storage.enable')}</button></li>)}</ul> : <p>{t('storage.empty')}</p>}
      <form onSubmit={(event) => { event.preventDefault(); const data = new FormData(event.currentTarget); const type = String(data.get('type')); const role = String(data.get('role')); const storage_id = crypto.randomUUID(); const path = String(data.get('root')); const remote = String(data.get('remote')); const root = type === 'local_filesystem' || type === 'network_filesystem' ? { uri: path } : type === 'rclone_remote' ? { uri: `${remote}:destination`, remote } : { uri: `s3://${path}`, bucket: path, region: String(data.get('region')) }; const configuration = { root, access: { read: 'allowed', write: type === 'object_storage' || type === 'rclone_remote' ? 'denied' : 'allowed' }, capacity: { minimum_free_bytes: 0 }, availability: 'required' }; void fetch(`/api/v1/workspaces/${workspaceId}/storage/registered`, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf() }, body: JSON.stringify({ storage_id, type, role, configuration }) }).then(async (response) => { if (!response.ok) throw new Error('Storage root registration failed.'); await registered.refetch() }).catch((error: unknown) => setAdminError(error instanceof Error ? error.message : 'Registration failed.')) }}>
        <h3>{t('storage.register')}</h3><label>{t('storage.backend')}<select name="type"><option value="local_filesystem">{fa ? 'سامانه فایل محلی' : 'Local filesystem'}</option><option value="network_filesystem">{fa ? 'سامانه فایل متصل‌شده' : 'Mounted filesystem'}</option><option value="object_storage">{fa ? 'ذخیره‌سازی سازگار با S3' : 'S3 compatible object storage'}</option><option value="rclone_remote">{fa ? 'فقط انتقال rclone' : 'rclone transfer only'}</option></select></label>
        <label>{t('storage.role')}<select name="role">{['preserved_data','derived_outputs','temporary_workspace','archive'].map((value) => <option key={value}>{value}</option>)}</select></label>
        <label>{t('storage.path')}<input name="root" required /></label><label>{t('storage.remote')}<input name="remote" /></label><label>{t('storage.region')}<input name="region" defaultValue="us-east-1" /></label><button className="ui-button ui-button-default">{t('storage.registerStorage')}</button>
      </form><button className="ui-button ui-button-secondary" disabled={busy} onClick={() => void recoverWorkspaces(true)}>{t('storage.inspect')}</button><button className="ui-button ui-button-secondary" disabled={busy} onClick={() => void recoverWorkspaces(false)}>{t('storage.removeAbandoned')}</button>{adminError && <p role="alert">{adminError}</p>}
    </section>
    {message && <p role="status">{message}</p>}
  </main>
}
