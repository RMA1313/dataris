import { useEffect, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { apiRequest, getCsrfToken, isItemsEnvelope } from '../../shared/api/http'
import { formatCount } from '../../shared/format'
import { Button } from '../../shared/ui/Button'
import { ConfirmDialog } from '../../shared/ui/ConfirmDialog'
import { PageHeader } from '../../shared/ui/PageHeader'

type Item = { id: string; name: string }
type RecordPage = { items: Item[] }
type UploadSession = {
  id: string
  offset: number
  expected_size: number
  status: string
  asset_id?: string | null
  sha256?: string | null
}

const CHUNK_BYTES = 4 * 1024 * 1024

function readStoredSession(projectId: string): UploadSession | null {
  try {
    return JSON.parse(sessionStorage.getItem(`upload:${projectId}`) ?? 'null') as UploadSession | null
  } catch {
    return null
  }
}

function clearStoredSession(projectId: string) {
  sessionStorage.removeItem(`upload:${projectId}`)
  sessionStorage.removeItem(`upload-name:${projectId}`)
  sessionStorage.removeItem(`upload-sha256:${projectId}`)
}

async function fileSha256(file: File, signal?: AbortSignal): Promise<string> {
  const constants = [
    0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
    0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
    0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
    0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
    0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
    0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
    0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
    0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2,
  ]
  const state = new Uint32Array([
    0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19,
  ])
  const buffer = new Uint8Array(64)
  let buffered = 0
  let length = 0
  const rotate = (value: number, bits: number) => (value >>> bits) | (value << (32 - bits))
  const compress = (block: Uint8Array) => {
    const words = new Uint32Array(64)
    const view = new DataView(block.buffer, block.byteOffset, 64)
    for (let i = 0; i < 16; i++) words[i] = view.getUint32(i * 4)
    for (let i = 16; i < 64; i++) {
      const x = words[i - 15]!
      const y = words[i - 2]!
      const a = rotate(x, 7) ^ rotate(x, 18) ^ (x >>> 3)
      const b = rotate(y, 17) ^ rotate(y, 19) ^ (y >>> 10)
      words[i] = (words[i - 16]! + a + words[i - 7]! + b) >>> 0
    }
    let [a, b, c, d, e, f, g, h] = state
    for (let i = 0; i < 64; i++) {
      const s1 = rotate(e!, 6) ^ rotate(e!, 11) ^ rotate(e!, 25)
      const choice = (e! & f!) ^ (~e! & g!)
      const t1 = (h! + s1 + choice + constants[i]! + words[i]!) >>> 0
      const s0 = rotate(a!, 2) ^ rotate(a!, 13) ^ rotate(a!, 22)
      const majority = (a! & b!) ^ (a! & c!) ^ (b! & c!)
      const t2 = (s0 + majority) >>> 0
      h = g; g = f; f = e; e = (d! + t1) >>> 0; d = c; c = b; b = a; a = (t1 + t2) >>> 0
    }
    const result = [a, b, c, d, e, f, g, h]
    for (let i = 0; i < 8; i++) state[i] = (state[i]! + result[i]!) >>> 0
  }
  const append = (bytes: Uint8Array) => {
    let offset = 0
    while (offset < bytes.length) {
      const count = Math.min(64 - buffered, bytes.length - offset)
      buffer.set(bytes.subarray(offset, offset + count), buffered)
      buffered += count
      offset += count
      if (buffered === 64) {
        compress(buffer)
        buffered = 0
      }
    }
  }
  const reader = file.stream().getReader()
  try {
    while (true) {
      if (signal?.aborted) {
        await reader.cancel().catch(() => undefined)
        throw new DOMException('Aborted', 'AbortError')
      }
      const { done, value } = await reader.read()
      if (done) break
      if (signal?.aborted) {
        throw new DOMException('Aborted', 'AbortError')
      }
      length += value.length
      append(value)
    }
  } finally {
    reader.releaseLock()
  }
  append(new Uint8Array([0x80]))
  if (buffered > 56) {
    buffer.fill(0, buffered)
    compress(buffer)
    buffered = 0
  }
  buffer.fill(0, buffered, 56)
  const bits = length * 8
  const view = new DataView(buffer.buffer)
  view.setUint32(56, Math.floor(bits / 0x100000000))
  view.setUint32(60, bits >>> 0)
  compress(buffer)
  return [...state].map((word) => word.toString(16).padStart(8, '0')).join('')
}

export function AcquisitionPage() {
  const { t, i18n } = useTranslation()
  const { workspaceId = '', projectId = '' } = useParams()
  const [searchParams] = useSearchParams()
  const candidateId = searchParams.get('candidate')
  const candidateEndpoint = searchParams.get('endpoint') ?? ''
  const candidateProvenance = searchParams.get('provenance')
  const prefix = `/workspaces/${workspaceId}/projects/${projectId}`

  const datasets = useQuery({
    queryKey: ['catalog', workspaceId, projectId, 'datasets'],
    queryFn: () =>
      apiRequest<RecordPage>(`${prefix}/catalog/datasets?limit=100`, {
        validate: isItemsEnvelope,
      }),
  })
  const sources = useQuery({
    queryKey: ['catalog', workspaceId, projectId, 'sources'],
    queryFn: () =>
      apiRequest<RecordPage>(`${prefix}/catalog/sources?limit=100`, {
        validate: isItemsEnvelope,
      }),
  })

  const [dataset, setDataset] = useState('')
  const [source, setSource] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [hashing, setHashing] = useState(false)
  const [progress, setProgress] = useState(0)
  const [confirmCancel, setConfirmCancel] = useState(false)
  const [url, setUrl] = useState('')
  const [urlBusy, setUrlBusy] = useState(false)
  const [urlResult, setUrlResult] = useState('')
  const [apiEndpoint, setApiEndpoint] = useState(candidateEndpoint)
  const [apiParams, setApiParams] = useState('{}')
  const [apiProvenance, setApiProvenance] = useState(candidateProvenance ?? '')
  const [recordPath, setRecordPath] = useState('')
  const [pagination, setPagination] = useState('none')
  const [credentialReference, setCredentialReference] = useState('')
  const [credentialKind, setCredentialKind] = useState('bearer')
  const [apiStatus, setApiStatus] = useState('')
  const [apiBusy, setApiBusy] = useState(false)
  const [crawlSeeds, setCrawlSeeds] = useState('')
  const [crawlDomains, setCrawlDomains] = useState('')
  const [crawlDepth, setCrawlDepth] = useState(2)
  const [crawlRequests, setCrawlRequests] = useState(20)
  const [crawlRobots, setCrawlRobots] = useState(true)
  const [crawlStatus, setCrawlStatus] = useState('')
  const [crawlBusy, setCrawlBusy] = useState(false)
  const [session, setSession] = useState<UploadSession | null>(() => readStoredSession(projectId))

  const uploadAbortRef = useRef<AbortController | null>(null)
  const generationRef = useRef(0)
  const activeProjectRef = useRef(projectId)

  const abortActiveUpload = () => {
    generationRef.current += 1
    uploadAbortRef.current?.abort()
    uploadAbortRef.current = null
  }

  // Abort in-flight hashing/uploads on unmount
  useEffect(() => {
    return () => {
      abortActiveUpload()
    }
  }, [])

  // Reset form/upload state and reload persisted session when switching projects
  useEffect(() => {
    if (activeProjectRef.current !== projectId) {
      abortActiveUpload()
      activeProjectRef.current = projectId
      setDataset('')
      setSource('')
      setFile(null)
      setMessage('')
      setBusy(false)
      setHashing(false)
      setProgress(0)
      setConfirmCancel(false)
      setSession(readStoredSession(projectId))
    }
  }, [projectId])

  const candidateKey = `${candidateEndpoint}\0${candidateProvenance ?? ''}`
  const [prevCandidateKey, setPrevCandidateKey] = useState(candidateKey)
  if (candidateKey !== prevCandidateKey) {
    setPrevCandidateKey(candidateKey)
    setApiEndpoint(candidateEndpoint)
    setApiProvenance(candidateProvenance ?? '')
  }

  useEffect(() => {
    if (session && activeProjectRef.current === projectId) {
      sessionStorage.setItem(`upload:${projectId}`, JSON.stringify(session))
    }
  }, [projectId, session])

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (!file || !dataset || busy) return
    abortActiveUpload()
    const generation = generationRef.current
    const controller = new AbortController()
    uploadAbortRef.current = controller
    const targetProjectId = projectId
    const targetPrefix = prefix
    const isCurrent = () =>
      generationRef.current === generation &&
      activeProjectRef.current === targetProjectId &&
      !controller.signal.aborted

    setMessage('')
    setBusy(true)
    setHashing(true)

    try {
      const call = async (path: string, init?: RequestInit) => {
        const response = await fetch(`/api/v1${targetPrefix}${path}`, {
          credentials: 'same-origin',
          signal: controller.signal,
          ...init,
          headers: { ...(init?.headers ?? {}), 'X-CSRF-Token': getCsrfToken() },
        })
        const result = (await response.json().catch(() => ({}))) as UploadSession & {
          asset_id?: string
          sha256?: string
          byte_size?: number
          detail?: string | { message?: string }
        }
        if (!response.ok) {
          const detailKey = typeof result.detail === 'string' ? result.detail : result.detail?.message ?? 'upload_failed'
          throw new Error(t(`apiErrors.${detailKey}`, { defaultValue: t('acquisition.error') }))
        }
        return result
      }

      let current = session
      const selectedSha256 = await fileSha256(file, controller.signal)
      if (!isCurrent()) return
      setHashing(false)

      if (
        session &&
        (file.name !== sessionStorage.getItem(`upload-name:${targetProjectId}`) ||
          file.size !== session.expected_size ||
          selectedSha256 !== sessionStorage.getItem(`upload-sha256:${targetProjectId}`))
      ) {
        setMessage(t('acquisition.mismatch'))
        return
      }

      if (!current) {
        const form = new FormData()
        form.set('dataset_id', dataset)
        form.set('filename', file.name)
        form.set('expected_size', String(file.size))
        form.set('expected_sha256', selectedSha256)
        const created = await call('/acquisitions/upload-sessions', { method: 'POST', body: form })
        if (!isCurrent()) return
        current = created
        setSession(created)
        sessionStorage.setItem(`upload:${targetProjectId}`, JSON.stringify(created))
        sessionStorage.setItem(`upload-name:${targetProjectId}`, file.name)
        sessionStorage.setItem(`upload-sha256:${targetProjectId}`, selectedSha256)
      } else {
        current = await call(`/acquisitions/upload-sessions/${current.id}`)
        if (!isCurrent()) return
      }

      setProgress(current.offset)

      while (current.offset < file.size) {
        const end = Math.min(file.size, current.offset + CHUNK_BYTES)
        const response = await fetch(`/api/v1${targetPrefix}/acquisitions/upload-sessions/${current.id}`, {
          method: 'PATCH',
          credentials: 'same-origin',
          signal: controller.signal,
          headers: {
            'X-CSRF-Token': getCsrfToken(),
            'Upload-Offset': String(current.offset),
            'Content-Length': String(end - current.offset),
          },
          body: file.slice(current.offset, end),
        })
        const next = (await response.json()) as UploadSession & { detail?: string }
        if (!isCurrent()) return
        if (!response.ok) {
          throw new Error(t(`apiErrors.${next.detail ?? 'upload_paused'}`, { defaultValue: t('acquisition.paused') }))
        }
        current = next
        setSession(current)
        setProgress(current.offset)
      }

      current = await call(`/acquisitions/upload-sessions/${current.id}`)
      if (!isCurrent()) return
      const result = await call(`/acquisitions/upload-sessions/${current.id}/finalize`, { method: 'POST' })
      if (!isCurrent()) return

      setMessage(
        t('acquisition.assetFinalized', {
          id: result.asset_id ?? '',
          bytes: formatCount(result.byte_size ?? 0, i18n.language),
          sha256: result.sha256 ?? '',
        }),
      )
      setFile(null)
      setSession(null)
      setProgress(0)
      clearStoredSession(targetProjectId)
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') return
      if (!isCurrent()) return
      setMessage(t('acquisition.failed'))
    } finally {
      if (generationRef.current === generation) {
        setHashing(false)
        setBusy(false)
        uploadAbortRef.current = null
      }
    }
  }

  async function confirmCancelSession() {
    if (!session) return
    abortActiveUpload()
    const targetProjectId = projectId
    const targetSessionId = session.id
    setBusy(true)
    try {
      await apiRequest(`${prefix}/acquisitions/upload-sessions/${targetSessionId}`, {
        method: 'DELETE',
        allowEmpty: true,
      })
      clearStoredSession(targetProjectId)
      setSession(null)
      setProgress(0)
      setConfirmCancel(false)
      setMessage(t('acquisition.canceled'))
    } catch {
      setConfirmCancel(false)
      setMessage(t('acquisition.cancelFailed'))
    } finally {
      setBusy(false)
    }
  }

  const datasetItems = Array.isArray(datasets.data?.items) ? datasets.data.items : []
  const sourceItems = Array.isArray(sources.data?.items) ? sources.data.items : []

  return (
    <div className="page-canvas page-canvas-wide">
      <PageHeader
        breadcrumbs={[{ label: t('catalog.title'), to: `${prefix}/catalog` }, { label: t('acquisition.title') }]}
        title={t('acquisition.title')}
        description={t('acquisition.intro')}
      />

      <section className="catalog-section">
        <h2>{t('acquisition.upload')}</h2>
        <form className="project-form" onSubmit={(event) => void submit(event)}>
          <label>
            {t('acquisition.dataset')}
            <select required value={dataset} onChange={(event) => setDataset(event.target.value)}>
              <option value="">{t('acquisition.chooseDataset')}</option>
              {datasetItems.map((item) => (
                <option key={item.id} value={item.id}>{item.name}</option>
              ))}
            </select>
          </label>
          <label>
            {t('acquisition.sourceOptional')}
            <select value={source} onChange={(event) => setSource(event.target.value)}>
              <option value="">{t('acquisition.noSource')}</option>
              {sourceItems.map((item) => (
                <option key={item.id} value={item.id}>{item.name}</option>
              ))}
            </select>
          </label>
          <label>
            {t('acquisition.file')}
            <input
              required
              type="file"
              onChange={(event) => {
                // Cancel stale hashing/upload work when user selects a different file
                abortActiveUpload()
                setBusy(false)
                setHashing(false)
                setFile(event.target.files?.[0] ?? null)
              }}
            />
          </label>
          <p>{t('acquisition.maxSize')}</p>
          {session && (
            <p>
              {t('acquisition.sessionSummary', {
                id: session.id,
                status: session.status,
                progress: formatCount(progress, i18n.language),
                total: formatCount(session.expected_size, i18n.language),
              })}
            </p>
          )}
          <div className="form-actions">
            <Button type="submit" disabled={busy || !file || !dataset}>
              {hashing
                ? t('acquisition.preparingHash')
                : busy
                  ? t('acquisition.uploadBytes', { bytes: formatCount(progress, i18n.language) })
                  : session
                    ? t('acquisition.resume')
                    : t('acquisition.uploadRegister')}
            </Button>
            {session && (
              <Button type="button" variant="destructive" disabled={busy} onClick={() => setConfirmCancel(true)}>
                {t('acquisition.cancel')}
              </Button>
            )}
          </div>
          {message && <p role="status" className="notice">{message}</p>}
        </form>
      </section>

      <section className="catalog-section">
        <h2>{t('acquisition.network')}</h2>
        <p>{t('acquisition.networkCopy')}</p>
        <form
          className="project-form"
          onSubmit={async (event) => {
            event.preventDefault()
            setUrlBusy(true)
            setUrlResult('')
            try {
              const result = await apiRequest<{ operation_id?: string }>(`${prefix}/operations/url`, {
                method: 'POST',
                body: JSON.stringify({ dataset_id: dataset, source_id: source, url }),
              })
              if (!result.operation_id) throw new Error('submit_failed')
              setUrlResult(t('acquisition.urlSubmitted', { id: result.operation_id }))
              setUrl('')
            } catch {
              setUrlResult(t('acquisition.urlFailed'))
            } finally {
              setUrlBusy(false)
            }
          }}
        >
          <label>
            {t('acquisition.dataset')}
            <select required value={dataset} onChange={(event) => setDataset(event.target.value)}>
              <option value="">{t('acquisition.chooseDataset')}</option>
              {datasetItems.map((item) => (
                <option key={item.id} value={item.id}>{item.name}</option>
              ))}
            </select>
          </label>
          <label>
            {t('acquisition.urlLabel')}
            <input type="url" required value={url} onChange={(event) => setUrl(event.target.value)} placeholder="https://example.org/data.csv" dir="ltr" />
          </label>
          <Button type="submit" disabled={urlBusy || !dataset || !source || !url}>
            {urlBusy ? t('acquisition.urlSubmitting') : t('acquisition.urlSubmit')}
          </Button>
          {urlResult && <p role="status">{urlResult}</p>}
          <Link to={`${prefix}/operations`}>{t('acquisition.viewOperations')}</Link>
        </form>
      </section>

      <section className="catalog-section">
        <h2>{t('acquisition.apiTitle')}</h2>
        <p>{t('acquisition.apiCopy')}</p>
        {candidateId && (
          <p role="status">
            {t('acquisition.candidateHandoff')} · <bdi dir="ltr">{candidateId}</bdi>
          </p>
        )}
        <form
          className="project-form"
          onSubmit={async (event) => {
            event.preventDefault()
            setApiBusy(true)
            setApiStatus('')
            try {
              const params = JSON.parse(apiParams) as Record<string, string | number | boolean>
              if (!params || Array.isArray(params) || typeof params !== 'object') throw new Error('params')
              let provenance: unknown = null
              if (apiProvenance) provenance = JSON.parse(apiProvenance)
              const result = await apiRequest<{ operation_id?: string }>(`${prefix}/operations/api`, {
                method: 'POST',
                body: JSON.stringify({
                  dataset_id: dataset,
                  source_id: source,
                  endpoint: apiEndpoint,
                  params,
                  record_path: recordPath || null,
                  pagination: { type: pagination },
                  credential_reference: credentialReference || null,
                  credential_kind: credentialKind,
                  provenance,
                }),
              })
              if (!result.operation_id) throw new Error('submit')
              setApiStatus(`${t('acquisition.operationQueued')} ${result.operation_id}`)
              setCredentialReference('')
            } catch {
              setApiStatus(t('acquisition.apiFailed'))
            } finally {
              setApiBusy(false)
            }
          }}
        >
          <label>
            {t('acquisition.dataset')}
            <select required value={dataset} onChange={(event) => setDataset(event.target.value)}>
              <option value="">{t('acquisition.chooseDataset')}</option>
              {datasetItems.map((item) => (
                <option key={item.id} value={item.id}>{item.name}</option>
              ))}
            </select>
          </label>
          <label>
            {t('acquisition.source')}
            <select required value={source} onChange={(event) => setSource(event.target.value)}>
              <option value="">{t('acquisition.chooseSource')}</option>
              {sourceItems.map((item) => (
                <option key={item.id} value={item.id}>{item.name}</option>
              ))}
            </select>
          </label>
          <label>
            {t('acquisition.endpoint')}
            <input type="url" required value={apiEndpoint} onChange={(event) => setApiEndpoint(event.target.value)} dir="ltr" />
          </label>
          <label>
            {t('acquisition.queryParams')}
            <textarea value={apiParams} onChange={(event) => setApiParams(event.target.value)} aria-label={t('acquisition.queryParams')} dir="ltr" />
          </label>
          <label>
            {t('acquisition.recordPath')}
            <input value={recordPath} onChange={(event) => setRecordPath(event.target.value)} placeholder="data.items" dir="ltr" />
          </label>
          <label>
            {t('acquisition.pagination')}
            <select value={pagination} onChange={(event) => setPagination(event.target.value)}>
              <option value="none">{t('acquisition.noPagination')}</option>
              <option value="page">{t('acquisition.pagePagination')}</option>
              <option value="offset">{t('acquisition.offsetPagination')}</option>
              <option value="cursor">{t('acquisition.cursorPagination')}</option>
              <option value="next_link">{t('acquisition.linkPagination')}</option>
            </select>
          </label>
          {candidateId && (
            <label>
              {t('acquisition.candidateProvenance')}
              <textarea value={apiProvenance} onChange={(event) => setApiProvenance(event.target.value)} dir="ltr" />
            </label>
          )}
          <label>
            {t('acquisition.credentialReference')}
            <input value={credentialReference} onChange={(event) => setCredentialReference(event.target.value)} placeholder="env://API_TOKEN" dir="ltr" />
          </label>
          <label>
            {t('acquisition.credentialType')}
            <select value={credentialKind} onChange={(event) => setCredentialKind(event.target.value)}>
              <option value="bearer">{t('acquisition.credentialBearer')}</option>
              <option value="api_key">{t('acquisition.credentialApiKey')}</option>
            </select>
          </label>
          <Button type="submit" disabled={apiBusy || !dataset || !source || !apiEndpoint}>
            {apiBusy ? t('acquisition.urlSubmitting') : t('acquisition.apiSubmit')}
          </Button>
          {apiStatus && <p role="status">{apiStatus}</p>}
          <Link to={`${prefix}/operations`}>{t('acquisition.viewOperations')}</Link>
        </form>
      </section>

      <section className="catalog-section">
        <h2>{t('acquisition.crawlTitle')}</h2>
        <p>{t('acquisition.crawlCopy')}</p>
        <form
          className="project-form"
          onSubmit={async (event) => {
            event.preventDefault()
            setCrawlBusy(true)
            setCrawlStatus('')
            try {
              const response = await fetch(`/api/v1${prefix}/operations/crawls`, {
                method: 'POST',
                credentials: 'same-origin',
                headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': getCsrfToken() },
                body: JSON.stringify({
                  source_id: source,
                  seed_urls: crawlSeeds.split(/\r?\n/).map((value) => value.trim()).filter(Boolean),
                  allowed_domains: crawlDomains.split(',').map((value) => value.trim()).filter(Boolean),
                  max_depth: crawlDepth,
                  max_requests: crawlRequests,
                  obey_robots_txt: crawlRobots,
                }),
              })
              const result = (await response.json()) as { detail?: { message?: string } }
              setCrawlStatus(result.detail?.message ?? t('acquisition.crawlUnavailable'))
            } catch {
              setCrawlStatus(t('acquisition.crawlUnavailable'))
            } finally {
              setCrawlBusy(false)
            }
          }}
        >
          <label>
            {t('acquisition.source')}
            <select required value={source} onChange={(event) => setSource(event.target.value)}>
              <option value="">{t('acquisition.chooseSource')}</option>
              {sourceItems.map((item) => (
                <option key={item.id} value={item.id}>{item.name}</option>
              ))}
            </select>
          </label>
          <label>
            {t('acquisition.crawlSeeds')}
            <textarea required value={crawlSeeds} onChange={(event) => setCrawlSeeds(event.target.value)} dir="ltr" />
          </label>
          <label>
            {t('acquisition.crawlDomains')}
            <input required value={crawlDomains} onChange={(event) => setCrawlDomains(event.target.value)} dir="ltr" />
          </label>
          <label>
            {t('acquisition.crawlDepth')}
            <input type="number" min="0" max="10" value={crawlDepth} onChange={(event) => setCrawlDepth(Number(event.target.value))} />
          </label>
          <label>
            {t('acquisition.crawlRequests')}
            <input type="number" min="1" max="1000" value={crawlRequests} onChange={(event) => setCrawlRequests(Number(event.target.value))} />
          </label>
          <label>
            <input type="checkbox" checked={crawlRobots} onChange={(event) => setCrawlRobots(event.target.checked)} />
            {t('acquisition.crawlRobots')}
          </label>
          <Button type="submit" disabled={crawlBusy || !source || !crawlSeeds || !crawlDomains}>
            {crawlBusy ? t('acquisition.urlSubmitting') : t('acquisition.crawlSubmit')}
          </Button>
          {crawlStatus && <p role="status">{crawlStatus}</p>}
        </form>
      </section>

      <ConfirmDialog
        open={confirmCancel}
        title={t('acquisition.cancelConfirmTitle')}
        description={t('acquisition.cancelConfirmDesc')}
        confirmLabel={t('acquisition.cancel')}
        cancelLabel={t('common.cancel')}
        destructive
        pending={busy}
        onCancel={() => setConfirmCancel(false)}
        onConfirm={() => void confirmCancelSession()}
      />
    </div>
  )
}

