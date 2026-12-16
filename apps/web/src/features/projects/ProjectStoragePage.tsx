import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'

type StorageLocation = {
  id: string
  type: string
  role: string
  selected_for: string | null
  capabilities: Record<string, boolean | string>
}
type StorageResponse = { items: StorageLocation[] }

function csrf() {
  return decodeURIComponent(document.cookie.split('; ').find((part) => part.startsWith('dataris_csrf='))?.split('=').slice(1).join('=') ?? '')
}

export function ProjectStoragePage() {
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
    return response.json() as Promise<StorageResponse>
  } })
  const [storageId, setStorageId] = useState('')
  const [purpose, setPurpose] = useState('preserved_data')
  const [message, setMessage] = useState('')
  const [validation, setValidation] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)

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

  const roots = query.data?.items ?? []
  return <main className="page-stack">
    <div className="breadcrumbs"><Link to={`/workspaces/${workspaceId}/projects/${projectId}`}>Project</Link> / <strong>Storage</strong></div>
    <header className="overview-intro"><div><h1>Project storage</h1><p>Choose from storage locations explicitly permitted for this project.</p></div></header>
    {query.isLoading && <p>Loading storage locations…</p>}
    {query.error && <p role="alert">{query.error.message}</p>}
    <section className="catalog-section"><h2>Permitted locations</h2>
      {roots.length ? <ul>{roots.map((root) => <li key={root.id}><strong>{root.role}</strong> · {root.type} · {root.id}<br />{root.capabilities.read_only ? 'Read only' : root.capabilities.mode === 'transfer_only' ? 'Transfer only' : 'Direct access'} · direct read: {String(root.capabilities.direct_read)} · range read: {String(root.capabilities.range_read)} · conditional create: {String(root.capabilities.conditional_create)} <button className="ui-button ui-button-secondary" disabled={busy} onClick={() => void validate(root.id)}>Validate connectivity</button>{validation[root.id] && <span role="status"> {validation[root.id]}</span>}</li>)}</ul> : <p>No locations have been permitted by a workspace administrator.</p>}
      <label>Registered storage location<select value={storageId} onChange={(event) => setStorageId(event.target.value)}><option value="">Choose a location</option>{registered.data?.items.filter((item) => !roots.some((root) => root.id === item.id)).map((root) => <option key={root.id} value={root.id}>{root.role} · {root.type} · {root.id}</option>)}</select></label>
      <button className="ui-button ui-button-default" disabled={busy || !storageId} onClick={() => void save(`${prefix}/locations`, { storage_ids: [...new Set([...roots.map((root) => root.id), storageId])] })}>Permit location</button>
    </section>
    <section className="catalog-section"><h2>Project destinations</h2>
      <label>Purpose<select value={purpose} onChange={(event) => setPurpose(event.target.value)}>{['preserved_data', 'derived_outputs', 'temporary_workspace', 'archive'].map((value) => <option key={value}>{value}</option>)}</select></label>
      <label>Permitted location<select value={storageId} onChange={(event) => setStorageId(event.target.value)}><option value="">Choose a location</option>{roots.filter((root) => root.role === purpose).map((root) => <option key={root.id} value={root.id}>{root.id}</option>)}</select></label>
      <button className="ui-button ui-button-default" disabled={busy || !storageId} onClick={() => void save(`${prefix}/policies`, { purpose, storage_id: storageId })}>Save destination</button>
    </section>
    {message && <p role="status">{message}</p>}
  </main>
}
