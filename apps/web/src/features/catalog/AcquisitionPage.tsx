import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'

type Item = { id: string; name: string }
type RecordPage = { items: Item[] }

function csrf() { return decodeURIComponent(document.cookie.split('; ').find((part) => part.startsWith('dataris_csrf='))?.split('=').slice(1).join('=') ?? '') }
async function get<T>(path: string): Promise<T> { const response = await fetch(`/api/v1${path}`, { credentials: 'same-origin' }); if (!response.ok) throw new Error(response.status === 403 ? 'You do not have permission for this project.' : 'The project data could not be loaded.'); return response.json() as Promise<T> }

export function AcquisitionPage() {
  const { workspaceId = '', projectId = '' } = useParams()
  const prefix = `/workspaces/${workspaceId}/projects/${projectId}`
  const datasets = useQuery({ queryKey: ['catalog', workspaceId, projectId, 'datasets'], queryFn: () => get<RecordPage>(`${prefix}/catalog/datasets?limit=100`) })
  const sources = useQuery({ queryKey: ['catalog', workspaceId, projectId, 'sources'], queryFn: () => get<RecordPage>(`${prefix}/catalog/sources?limit=100`) })
  const [dataset, setDataset] = useState('')
  const [source, setSource] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(event: React.FormEvent) {
    event.preventDefault(); setMessage(''); if (!file || !dataset) return
    setBusy(true)
    const form = new FormData(); form.set('dataset_id', dataset); if (source) form.set('source_id', source); form.set('file', file)
    try {
      const response = await fetch(`/api/v1${prefix}/acquisitions/upload`, { method: 'POST', credentials: 'same-origin', headers: { 'X-CSRF-Token': csrf() }, body: form })
      const result = await response.json() as { asset_id?: string; sha256?: string; byte_size?: number; detail?: string | { message?: string } }
      if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : result.detail?.message ?? 'Upload could not be completed.')
      setMessage(`Asset ${result.asset_id} finalized · ${result.byte_size?.toLocaleString()} bytes · SHA-256 ${result.sha256}`); setFile(null)
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Upload failed.') } finally { setBusy(false) }
  }
  return <main className="page-stack">
    <div className="breadcrumbs"><Link to={`${prefix}/catalog`}>Data catalog</Link> / <strong>Add data</strong></div>
    <header className="overview-intro"><div><h1>Add data</h1><p>Upload an original file into managed project storage and register it with a dataset.</p></div></header>
    <section className="catalog-section"><h2>Upload a file</h2><form className="project-form" onSubmit={(event) => void submit(event)}>
      <label>Dataset<select required value={dataset} onChange={(event) => setDataset(event.target.value)}><option value="">Choose a dataset</option>{datasets.data?.items.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <label>Source (optional)<select value={source} onChange={(event) => setSource(event.target.value)}><option value="">No source association</option>{sources.data?.items.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <label>File<input required type="file" onChange={(event) => setFile(event.target.files?.[0] ?? null)} /></label>
      <p>Maximum file size: 100 MB. The server verifies SHA-256 and preserves the original bytes.</p>
      <button className="ui-button ui-button-default" disabled={busy || !file || !dataset}>{busy ? 'Uploading…' : 'Upload and register'}</button>
      {message && <p role="status">{message}</p>}
    </form></section>
    <section className="catalog-section"><h2>Network acquisitions</h2><p>URL, API and web discovery submissions are currently unavailable to ordinary users because the acquisition worker cannot guarantee DNS pinning and redirect destination revalidation. Registered source URLs remain usable by trusted operators through existing interfaces.</p></section>
  </main>
}
