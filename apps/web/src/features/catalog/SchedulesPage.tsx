import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'

type Schedule = { id: string; name: string; kind: string; schedule_type: string; schedule_value: string; timezone: string; enabled: boolean; next_run_at: string | null; configuration: Record<string, unknown> }
function csrf() { return decodeURIComponent(document.cookie.split('; ').find((part) => part.startsWith('dataris_csrf='))?.split('=').slice(1).join('=') ?? '') }

export function SchedulesPage() {
  const { t } = useTranslation()
  const { workspaceId = '', projectId = '' } = useParams()
  const prefix = `/workspaces/${workspaceId}/projects/${projectId}`
  const query = useQuery({ queryKey: ['schedules', projectId], queryFn: async () => { const response = await fetch(`/api/v1${prefix}/schedules`, { credentials: 'same-origin' }); if (!response.ok) throw new Error(t('common.requestFailed')); return response.json() as Promise<{ items: Schedule[] }> } })
  const [name, setName] = useState('')
  const [kind, setKind] = useState('url')
  const [scheduleType, setScheduleType] = useState('interval')
  const [value, setValue] = useState('3600')
  const [timezone, setTimezone] = useState('UTC')
  const [configuration, setConfiguration] = useState('{}')
  const [message, setMessage] = useState('')
  async function save(event: React.FormEvent) {
    event.preventDefault()
    try {
      const response = await fetch(`/api/v1${prefix}/schedules`, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf() }, body: JSON.stringify({ name, kind, configuration: JSON.parse(configuration), schedule_type: scheduleType, schedule_value: value, timezone, enabled: true }) })
      if (!response.ok) throw new Error()
      setName(''); setMessage(t('schedules.saved')); await query.refetch()
    } catch { setMessage(t('schedules.failed')) }
  }
  async function update(item: Schedule, enabled: boolean) {
    await fetch(`/api/v1${prefix}/schedules/${item.id}`, { method: 'PUT', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf() }, body: JSON.stringify({ name: item.name, kind: item.kind, configuration: item.configuration, schedule_type: item.schedule_type, schedule_value: item.schedule_value, timezone: item.timezone, enabled }) })
    await query.refetch()
  }
  async function remove(item: Schedule) { await fetch(`/api/v1${prefix}/schedules/${item.id}`, { method: 'DELETE', credentials: 'same-origin', headers: { 'X-CSRF-Token': csrf() } }); await query.refetch() }
  return <main className="catalog-page"><header className="page-header"><div><h1>{t('schedules.title')}</h1><p>{t('schedules.intro')}</p></div><Link className="ui-button ui-button-secondary" to={`${prefix}/acquisitions`}>{t('schedules.acquisitions')}</Link></header>
    <section className="catalog-section"><h2>{t('schedules.create')}</h2><form className="project-form" onSubmit={save}><label>{t('common.name')}<input required value={name} onChange={(event) => setName(event.target.value)} /></label><label>{t('schedules.kind')}<select value={kind} onChange={(event) => setKind(event.target.value)}><option value="url">URL</option><option value="api">API</option><option value="crawl">Crawl</option></select></label><label>{t('schedules.configuration')}<textarea required value={configuration} onChange={(event) => setConfiguration(event.target.value)} /></label><label>{t('schedules.type')}<select value={scheduleType} onChange={(event) => setScheduleType(event.target.value)}><option value="once">{t('schedules.once')}</option><option value="interval">{t('schedules.interval')}</option><option value="cron">Cron</option></select></label><label>{t('schedules.value')}<input required value={value} onChange={(event) => setValue(event.target.value)} placeholder={scheduleType === 'cron' ? '0 * * * *' : '3600'} /></label><label>{t('schedules.timezone')}<input required value={timezone} onChange={(event) => setTimezone(event.target.value)} /></label><button className="ui-button ui-button-default">{t('schedules.create')}</button>{message && <p role="status">{message}</p>}</form></section>
    <section className="catalog-section"><h2>{t('schedules.list')}</h2>{query.data?.items.map((item) => <article className="catalog-record" key={item.id}><strong>{item.name} · {item.kind}</strong><p>{item.schedule_type}: {item.schedule_value} · {item.timezone} · {item.next_run_at ?? '—'}</p><button className="ui-button ui-button-secondary" onClick={() => void update(item, !item.enabled)}>{item.enabled ? t('schedules.disable') : t('schedules.enable')}</button><button className="ui-button ui-button-secondary" onClick={() => void remove(item)}>{t('common.cancel')}</button><ScheduleHistory prefix={prefix} scheduleId={item.id} /></article>)}</section>
  </main>
}

function ScheduleHistory({ prefix, scheduleId }: { prefix: string; scheduleId: string }) {
  const { t } = useTranslation()
  const history = useQuery({ queryKey: ['schedule-history', scheduleId], queryFn: async () => { const response = await fetch(`/api/v1${prefix}/schedules/${scheduleId}/history`, { credentials: 'same-origin' }); if (!response.ok) throw new Error(t('common.requestFailed')); return response.json() as Promise<{ items: { id: string; status: string; operation_status: string | null; scheduled_for: string; operation_id: string | null }[] }> } })
  return <div><h3>{t('schedules.history')}</h3>{history.data?.items.map((run) => <p key={run.id}>{new Date(run.scheduled_for).toLocaleString()} · {run.status}{run.operation_status ? ` · ${run.operation_status}` : ''} {run.operation_id && <Link to={`${prefix}/operations/${run.operation_id}`}>{t('schedules.operation')}</Link>}</p>)}</div>
}
