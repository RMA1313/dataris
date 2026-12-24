import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { CalendarClock, Plus } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { apiRequest, isItemsEnvelope } from '../../shared/api/http'
import { formatDateTime } from '../../shared/format'
import { Button } from '../../shared/ui/Button'
import { ConfirmDialog } from '../../shared/ui/ConfirmDialog'
import { Dialog } from '../../shared/ui/Dialog'
import { ProcessingSubNav } from '../../shared/ui/LifecycleSubNav'
import { PageHeader } from '../../shared/ui/PageHeader'
import { EmptyPlate, ErrorNotice, LoadingPlates } from '../../shared/ui/StateViews'

type Schedule = {
  id: string
  name: string
  kind: string
  schedule_type: string
  schedule_value: string
  timezone: string
  enabled: boolean
  next_run_at: string | null
  configuration: Record<string, unknown>
}

export function SchedulesPage() {
  const { t, i18n } = useTranslation()
  const { workspaceId = '', projectId = '' } = useParams()
  const prefix = `/workspaces/${workspaceId}/projects/${projectId}`
  const query = useQuery({
    queryKey: ['schedules', workspaceId, projectId],
    queryFn: () =>
      apiRequest<{ items: Schedule[] }>(`${prefix}/schedules`, {
        validate: isItemsEnvelope,
      }),
  })
  const [createOpen, setCreateOpen] = useState(false)
  const [name, setName] = useState('')
  const [kind, setKind] = useState('url')
  const [scheduleType, setScheduleType] = useState('interval')
  const [value, setValue] = useState('3600')
  const [timezone, setTimezone] = useState('UTC')
  const [configuration, setConfiguration] = useState('{}')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<Schedule | null>(null)

  async function save(event: React.FormEvent) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    try {
      await apiRequest(`${prefix}/schedules`, {
        method: 'POST',
        body: JSON.stringify({
          name,
          kind,
          configuration: JSON.parse(configuration),
          schedule_type: scheduleType,
          schedule_value: value,
          timezone,
          enabled: true,
        }),
      })
      setName('')
      setConfiguration('{}')
      setCreateOpen(false)
      setMessage(t('schedules.saved'))
      await query.refetch()
    } catch {
      setMessage(t('schedules.failed'))
    } finally {
      setBusy(false)
    }
  }

  async function update(item: Schedule, enabled: boolean) {
    if (busy) return
    setBusy(true)
    try {
      await apiRequest(`${prefix}/schedules/${item.id}`, {
        method: 'PUT',
        body: JSON.stringify({
          name: item.name,
          kind: item.kind,
          configuration: item.configuration,
          schedule_type: item.schedule_type,
          schedule_value: item.schedule_value,
          timezone: item.timezone,
          enabled,
        }),
      })
      setMessage('')
      await query.refetch()
    } catch {
      setMessage(t('schedules.updateFailed'))
    } finally {
      setBusy(false)
    }
  }

  async function confirmRemove() {
    if (!deleteTarget || busy) return
    setBusy(true)
    try {
      await apiRequest(`${prefix}/schedules/${deleteTarget.id}`, {
        method: 'DELETE',
        allowEmpty: true,
      })
      setDeleteTarget(null)
      setMessage('')
      await query.refetch()
    } catch {
      setMessage(t('schedules.deleteFailed'))
    } finally {
      setBusy(false)
    }
  }

  const items = Array.isArray(query.data?.items) ? query.data.items : []

  return (
    <div className="page-canvas page-canvas-wide">
      <PageHeader
        breadcrumbs={[
          { label: t('common.project'), to: prefix },
          { label: t('navigation.processing'), to: `${prefix}/pipelines` },
          { label: t('schedules.title') },
        ]}
        title={t('schedules.title')}
        description={t('schedules.intro')}
        actions={
          <>
            <Link className="ui-button ui-button-secondary ui-button-sm" to={`${prefix}/acquisitions`}>
              {t('schedules.acquisitions')}
            </Link>
            <Button type="button" size="sm" onClick={() => setCreateOpen(true)}>
              <Plus size={14} aria-hidden="true" />
              <span>{t('schedules.create')}</span>
            </Button>
          </>
        }
      />

      <ProcessingSubNav workspaceId={workspaceId} projectId={projectId} />

      {message && <p role="status" className="editorial-note">{message}</p>}

      <section className="tab-panel" aria-label={t('schedules.list')}>
        {query.isPending ? (
          <LoadingPlates count={2} />
        ) : query.isError ? (
          <ErrorNotice message={query.error.message} onRetry={() => void query.refetch()} />
        ) : items.length === 0 ? (
          <EmptyPlate
            title={t('schedules.list')}
            description={t('schedules.intro')}
            glyph={<CalendarClock size={32} strokeWidth={1.35} />}
            action={
              <Button type="button" variant="secondary" size="sm" onClick={() => setCreateOpen(true)}>
                <Plus size={14} aria-hidden="true" />
                <span>{t('schedules.create')}</span>
              </Button>
            }
          />
        ) : (
          <div className="record-stack">
            {items.map((item) => (
              <article className="record-plate" key={item.id}>
                <div className="record-plate-head">
                  <div className="record-plate-title-group">
                    <strong><bdi>{item.name}</bdi></strong>
                    <span className="subtle-state-tag"><bdi dir="ltr">{item.kind}</bdi></span>
                    <span className={item.enabled ? 'subtle-tone tone-healthy' : 'subtle-state-tag'}>
                      {item.enabled ? t('common.enabled') : t('common.inactive')}
                    </span>
                  </div>
                  <div className="inline-actions">
                    <Button variant="secondary" size="sm" disabled={busy} onClick={() => void update(item, !item.enabled)}>
                      {item.enabled ? t('schedules.disable') : t('schedules.enable')}
                    </Button>
                    <Button variant="destructive" size="sm" disabled={busy} onClick={() => setDeleteTarget(item)}>
                      {t('schedules.deleteSchedule')}
                    </Button>
                  </div>
                </div>
                <p className="record-plate-meta">
                  <bdi dir="ltr">{item.schedule_type}: {item.schedule_value}</bdi>
                  <span className="home-meta-sep" aria-hidden="true">·</span>
                  <bdi dir="ltr">{item.timezone}</bdi>
                  <span className="home-meta-sep" aria-hidden="true">·</span>
                  {formatDateTime(item.next_run_at, i18n.language)}
                </p>
                <ScheduleHistory workspaceId={workspaceId} projectId={projectId} prefix={prefix} scheduleId={item.id} />
              </article>
            ))}
          </div>
        )}
      </section>

      <Dialog
        open={createOpen}
        title={t('schedules.create')}
        description={t('schedules.intro')}
        busy={busy}
        onClose={() => setCreateOpen(false)}
      >
        <form className="home-create-form" onSubmit={(event) => void save(event)}>
          <label className="home-field">
            <span>{t('common.name')}</span>
            <input required value={name} onChange={(event) => setName(event.target.value)} />
          </label>
          <div className="form-grid-two">
            <label className="home-field">
              <span>{t('schedules.kind')}</span>
              <select value={kind} onChange={(event) => setKind(event.target.value)}>
                <option value="url">URL</option>
                <option value="api">API</option>
                <option value="crawl">Crawl</option>
              </select>
            </label>
            <label className="home-field">
              <span>{t('schedules.type')}</span>
              <select value={scheduleType} onChange={(event) => setScheduleType(event.target.value)}>
                <option value="once">{t('schedules.once')}</option>
                <option value="interval">{t('schedules.interval')}</option>
                <option value="cron">Cron</option>
              </select>
            </label>
          </div>
          <div className="form-grid-two">
            <label className="home-field">
              <span>{t('schedules.value')}</span>
              <input required value={value} onChange={(event) => setValue(event.target.value)} placeholder={scheduleType === 'cron' ? '0 * * * *' : '3600'} dir="ltr" />
            </label>
            <label className="home-field">
              <span>{t('schedules.timezone')}</span>
              <input required value={timezone} onChange={(event) => setTimezone(event.target.value)} dir="ltr" />
            </label>
          </div>
          <label className="home-field">
            <span>{t('schedules.configuration')}</span>
            <textarea required value={configuration} onChange={(event) => setConfiguration(event.target.value)} dir="ltr" rows={3} />
          </label>
          <div className="confirm-actions">
            <Button type="button" variant="ghost" disabled={busy} onClick={() => setCreateOpen(false)}>
              {t('common.cancel')}
            </Button>
            <Button type="submit" disabled={busy}>{t('schedules.create')}</Button>
          </div>
        </form>
      </Dialog>

      <ConfirmDialog
        open={deleteTarget !== null}
        title={t('schedules.deleteConfirmTitle')}
        description={deleteTarget ? t('schedules.deleteConfirmDesc', { name: deleteTarget.name }) : ''}
        confirmLabel={t('schedules.deleteSchedule')}
        cancelLabel={t('common.cancel')}
        destructive
        pending={busy}
        onCancel={() => setDeleteTarget(null)}
        onConfirm={() => void confirmRemove()}
      />
    </div>
  )
}

function ScheduleHistory({
  workspaceId,
  projectId,
  prefix,
  scheduleId,
}: {
  workspaceId: string
  projectId: string
  prefix: string
  scheduleId: string
}) {
  const { t, i18n } = useTranslation()
  const history = useQuery({
    queryKey: ['schedule-history', workspaceId, projectId, scheduleId],
    queryFn: () =>
      apiRequest<{
        items: {
          id: string
          status: string
          operation_status: string | null
          scheduled_for: string
          operation_id: string | null
        }[]
      }>(`${prefix}/schedules/${scheduleId}/history`, {
        validate: isItemsEnvelope,
      }),
  })
  const runs = Array.isArray(history.data?.items) ? history.data.items : []
  if (runs.length === 0) return null
  return (
    <div className="schedule-history-block">
      <h3>{t('schedules.history')}</h3>
      <ul className="schedule-history-list">
        {runs.map((run) => (
          <li key={run.id}>
            <span>{formatDateTime(run.scheduled_for, i18n.language)}</span>
            <span className="home-meta-sep" aria-hidden="true">·</span>
            <bdi dir="ltr">{run.status}</bdi>
            {run.operation_status && (
              <>
                <span className="home-meta-sep" aria-hidden="true">·</span>
                <bdi dir="ltr">{run.operation_status}</bdi>
              </>
            )}
            {run.operation_id && (
              <Link className="schedule-op-link" to={`${prefix}/operations/${run.operation_id}`}>
                {t('schedules.operation')}
              </Link>
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}
