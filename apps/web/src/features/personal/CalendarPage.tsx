import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ChevronLeft,
  ChevronRight,
  ExternalLink,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { isPreviewMode } from '../../shared/runtime'
import { useIdentity } from '../identity/identity-context'
import { PageContainer } from '../../shared/ui/PageContainer'
import { Button } from '../../shared/ui/Button'
import { EmptyPlate, PermissionDeniedState, UnavailableState } from '../../shared/ui/StateViews'
import { Toast } from '../../shared/ui/Toast'
import {
  WEEKDAY_KEYS,
  addDaysYmd,
  extractLocalYmdInTimezone,
  formatDateForCalendar,
  formatIsoTimestampInTimezone,
  formatMonthHeading,
  getMonthGridDays,
  getStartOfWeekYmd,
  shiftMonthYmd,
  toPersianDigits,
  weekdayKeyForYmd,
  type CalendarSystem,
  type CalendarWeekdayKey,
} from '../../shared/calendar/jalali'
import {
  IS_PREVIEW_BUILD,
  fetchPersonalCalendar,
  invalidatePersonalQueries,
  personalQueryKey,
  postWorkItemAction,
  type CalendarEventDTO,
} from './personal-api'

type CalendarViewMode = 'month' | 'week' | 'day' | 'agenda'

export function CalendarPage() {
  const { t, i18n } = useTranslation()
  const queryClient = useQueryClient()
  const identity = useIdentity()
  const userId = identity.user?.id ?? ''
  const isExternal = (identity.user as { audience?: string } | null)?.audience === 'external'
  const previewActive = IS_PREVIEW_BUILD && isPreviewMode()

  const [viewMode, setViewMode] = useState<CalendarViewMode>('month')
  const [calendarSystem, setCalendarSystem] = useState<CalendarSystem>(() =>
    i18n.language.startsWith('en') ? 'gregorian' : 'jalali',
  )
  const [timezone, setTimezone] = useState<'Asia/Tehran' | 'UTC'>('Asia/Tehran')
  const [anchorYmd, setAnchorYmd] = useState('2026-12-20')
  const [selectedYmd, setSelectedYmd] = useState('2026-12-20')
  const [filterKind, setFilterKind] = useState('')
  const [filterProject, setFilterProject] = useState('')
  const [rescheduleDrafts, setRescheduleDrafts] = useState<Record<string, string>>({})
  const [toast, setToast] = useState<string | null>(null)

  const calQuery = useQuery({
    queryKey: personalQueryKey('calendar', userId),
    queryFn: fetchPersonalCalendar,
    enabled: previewActive && !isExternal,
    staleTime: 0,
  })

  const rescheduleMutation = useMutation({
    mutationFn: (payload: { taskId: string; dueAt: string }) =>
      postWorkItemAction(payload.taskId, { action: 'update_deadline', dueAt: payload.dueAt }),
    onSuccess: () => {
      invalidatePersonalQueries(queryClient)
      setToast(t('personal.calendar.rescheduled'))
    },
    onError: () => {
      setToast(t('common.permissionDenied'))
    },
  })

  const todayYmd = calQuery.data?.today ?? '2026-12-20'
  const weekStartsOn: CalendarWeekdayKey = calQuery.data?.week_starts_on ?? 'sat'
  const workingDays = useMemo(
    () => new Set(calQuery.data?.working_days ?? ['sat', 'sun', 'mon', 'tue', 'wed']),
    [calQuery.data?.working_days],
  )

  const normalizedEvents = useMemo(() => {
    const raw = calQuery.data?.events ?? []
    return raw
      .filter((ev) => {
        if (filterKind && ev.kind !== filterKind) return false
        if (filterProject && ev.projectId !== filterProject) return false
        return true
      })
      .map((ev) => {
        const displayDate = ev.isDateOnly || !ev.timestamp
          ? ev.date.slice(0, 10)
          : extractLocalYmdInTimezone(ev.timestamp, timezone)
        return { ...ev, displayDate }
      })
  }, [calQuery.data?.events, filterKind, filterProject, timezone])

  const eventsByDate = useMemo(() => {
    const map = new Map<string, Array<CalendarEventDTO & { displayDate: string }>>()
    for (const ev of normalizedEvents) {
      const list = map.get(ev.displayDate) ?? []
      list.push(ev)
      map.set(ev.displayDate, list)
    }
    return map
  }, [normalizedEvents])

  const weekdayOrder = useMemo(() => {
    const startIdx = WEEKDAY_KEYS.indexOf(weekStartsOn)
    return Array.from({ length: 7 }, (_, i) => WEEKDAY_KEYS[(startIdx + i) % 7])
  }, [weekStartsOn])

  const monthCells = useMemo(
    () => getMonthGridDays(anchorYmd, calendarSystem, weekStartsOn),
    [anchorYmd, calendarSystem, weekStartsOn],
  )

  const weekDays = useMemo(() => {
    const start = getStartOfWeekYmd(anchorYmd, weekStartsOn)
    return Array.from({ length: 7 }, (_, i) => addDaysYmd(start, i))
  }, [anchorYmd, weekStartsOn])

  const agendaGroups = useMemo(() => {
    const sortedDates = Array.from(eventsByDate.keys()).sort()
    return sortedDates.map((date) => ({
      date,
      events: eventsByDate.get(date) ?? [],
    }))
  }, [eventsByDate])

  if (!previewActive) {
    return (
      <PageContainer family="editorial">
        <header className="fp-page-head"><h1>{t('navigation.calendar')}</h1></header>
        <UnavailableState
          title={t('personal.connectedUnavailableTitle')}
          description={t('personal.connectedUnavailableBody')}
        />
      </PageContainer>
    )
  }

  if (isExternal) {
    return (
      <PageContainer family="editorial">
        <PermissionDeniedState
          title={t('personal.externalDeniedTitle')}
          description={t('personal.externalDeniedBody')}
        />
      </PageContainer>
    )
  }

  const isFa = !i18n.language.startsWith('en')
  const formatNum = (n: number) => (isFa ? toPersianDigits(n) : String(n))

  const goPrev = () => {
    if (viewMode === 'month') setAnchorYmd(shiftMonthYmd(anchorYmd, -1, calendarSystem))
    else if (viewMode === 'week') setAnchorYmd(addDaysYmd(anchorYmd, -7))
    else setAnchorYmd(addDaysYmd(anchorYmd, -1))
  }

  const goNext = () => {
    if (viewMode === 'month') setAnchorYmd(shiftMonthYmd(anchorYmd, 1, calendarSystem))
    else if (viewMode === 'week') setAnchorYmd(addDaysYmd(anchorYmd, 7))
    else setAnchorYmd(addDaysYmd(anchorYmd, 1))
  }

  const goToday = () => {
    setAnchorYmd(todayYmd)
    setSelectedYmd(todayYmd)
  }

  const handleCellKeyDown = (e: React.KeyboardEvent, ymd: string) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      setSelectedYmd(ymd)
    } else if (e.key === 'ArrowRight') {
      e.preventDefault()
      setSelectedYmd(addDaysYmd(ymd, isFa ? -1 : 1))
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault()
      setSelectedYmd(addDaysYmd(ymd, isFa ? 1 : -1))
    } else if (e.key === 'ArrowDown') {
      e.preventDefault()
      setSelectedYmd(addDaysYmd(ymd, 7))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setSelectedYmd(addDaysYmd(ymd, -7))
    }
  }

  const selectedEvents = eventsByDate.get(selectedYmd) ?? []
  const headingLabel =
    viewMode === 'day'
      ? formatDateForCalendar(anchorYmd, calendarSystem, i18n.language, 'full')
      : formatMonthHeading(anchorYmd, calendarSystem, i18n.language)

  const eventKinds: CalendarEventDTO['kind'][] = [
    'task_deadline',
    'review_deadline',
    'milestone',
    'delivery',
    'operation',
    'absence',
    'holiday',
  ]

  const renderEventRow = (ev: CalendarEventDTO & { displayDate: string }) => {
    const timeLabel = ev.isDateOnly || !ev.timestamp
      ? t('personal.calendar.allDay')
      : formatIsoTimestampInTimezone(ev.timestamp, timezone, i18n.language)
    const draftDate = rescheduleDrafts[ev.id] ?? ev.displayDate
    return (
      <article key={ev.id} className={`fp-cal-event-card is-${ev.kind}`}>
        <div className="fp-cal-event-head">
          <span className="fp-cal-event-kind">{t(`personal.calendar.kinds.${ev.kind}`, { defaultValue: ev.kind })}</span>
          <span className="fp-cal-event-time">{timeLabel}</span>
        </div>
        <strong className="fp-cal-event-title">{ev.title}</strong>
        {ev.projectName && <span className="fp-cal-event-project">{ev.projectName}</span>}
        <div className="fp-cal-event-actions">
          <Link to={ev.targetRoute} className="fp-inline-link">
            <ExternalLink size={12} aria-hidden="true" />
            <span>{t('personal.work.openEntity')}</span>
          </Link>
        </div>
        {ev.canReschedule && (
          <div className="fp-cal-reschedule">
            <input
              type="date"
              aria-label={t('personal.work.reschedule')}
              value={draftDate}
              onChange={(e) => setRescheduleDrafts((prev) => ({ ...prev, [ev.id]: e.target.value }))}
            />
            <Button
              size="sm"
              variant="secondary"
              type="button"
              disabled={rescheduleMutation.isPending || !draftDate}
              onClick={() => rescheduleMutation.mutate({ taskId: ev.entityId, dueAt: draftDate })}
            >
              {t('personal.calendar.moveDeadline')}
            </Button>
          </div>
        )}
      </article>
    )
  }

  return (
    <PageContainer family="timeline" className="fp-page">
      <header className="fp-page-head">
        <div className="fp-page-head-copy">
          <div className="fp-eyebrow-line">
            <span>{headingLabel}</span>
            <span className="fp-meta-sep">·</span>
            <span dir="ltr">{timezone}</span>
          </div>
          <h1>{t('navigation.calendar')}</h1>
          <p className="fp-page-subtitle">{t('personal.calendar.subtitle')}</p>
        </div>
        <div className="fp-page-head-actions">
          <div className="fp-segmented" role="group" aria-label={t('personal.calendar.systemLabel')}>
            <button
              type="button"
              className={calendarSystem === 'jalali' ? 'is-active' : ''}
              onClick={() => setCalendarSystem('jalali')}
            >
              {t('personal.calendar.jalali')}
            </button>
            <button
              type="button"
              className={calendarSystem === 'gregorian' ? 'is-active' : ''}
              onClick={() => setCalendarSystem('gregorian')}
            >
              {t('personal.calendar.gregorian')}
            </button>
          </div>
          <select
            aria-label={t('personal.calendar.timezoneLabel')}
            className="fp-compact-select"
            value={timezone}
            onChange={(e) => setTimezone(e.target.value === 'UTC' ? 'UTC' : 'Asia/Tehran')}
          >
            <option value="Asia/Tehran">Asia/Tehran</option>
            <option value="UTC">UTC</option>
          </select>
        </div>
      </header>

      <div className="fp-cal-toolbar">
        <div className="fp-cal-nav">
          <Button variant="secondary" size="sm" type="button" onClick={goPrev} aria-label={t('common.previous')}>
            <ChevronRight size={15} className="directional-icon" aria-hidden="true" />
          </Button>
          <Button variant="secondary" size="sm" type="button" onClick={goToday}>
            {t('personal.calendar.today')}
          </Button>
          <Button variant="secondary" size="sm" type="button" onClick={goNext} aria-label={t('common.next')}>
            <ChevronLeft size={15} className="directional-icon" aria-hidden="true" />
          </Button>
          <strong className="fp-cal-heading">{headingLabel}</strong>
        </div>

        <div className="fp-cal-controls">
          <div className="fp-segmented-mini" role="tablist" aria-label={t('personal.calendar.viewLabel')}>
            {(['month', 'week', 'day', 'agenda'] as CalendarViewMode[]).map((mode) => (
              <button
                key={mode}
                type="button"
                role="tab"
                aria-selected={viewMode === mode}
                className={viewMode === mode ? 'is-active' : ''}
                onClick={() => setViewMode(mode)}
              >
                {t(`personal.calendar.views.${mode}`)}
              </button>
            ))}
          </div>
          <select
            aria-label={t('personal.calendar.kindFilter')}
            className="fp-compact-select"
            value={filterKind}
            onChange={(e) => setFilterKind(e.target.value)}
          >
            <option value="">{t('personal.calendar.allKinds')}</option>
            {eventKinds.map((k) => (
              <option key={k} value={k}>{t(`personal.calendar.kinds.${k}`)}</option>
            ))}
          </select>
          <select
            aria-label={t('common.project')}
            className="fp-compact-select"
            value={filterProject}
            onChange={(e) => setFilterProject(e.target.value)}
          >
            <option value="">{t('common.project')}: {t('common.all')}</option>
            {(calQuery.data?.projects ?? []).map((p) => (
              <option key={p.id} value={p.id}>{p.name}</option>
            ))}
          </select>
        </div>
      </div>

      <div className="fp-cal-layout">
        <div className="fp-cal-main">
          {calQuery.isLoading ? (
            <p className="fp-muted-line">{t('common.loading')}</p>
          ) : viewMode === 'month' ? (
            <div className="fp-cal-grid-wrap">
              <div className="fp-cal-weekdays">
                {weekdayOrder.map((wk) => (
                  <div key={wk} className={`fp-cal-weekday ${!workingDays.has(wk) ? 'is-nonworking' : ''}`}>
                    {t(`personal.calendar.weekdays.${wk}`)}
                  </div>
                ))}
              </div>
              <div className="fp-cal-month-grid" role="grid" aria-label={headingLabel}>
                {monthCells.map((cell) => {
                  const dayEvents = eventsByDate.get(cell.ymd) ?? []
                  const wk = weekdayKeyForYmd(cell.ymd)
                  const isToday = cell.ymd === todayYmd
                  const isSelected = cell.ymd === selectedYmd
                  const isOff = !workingDays.has(wk) || dayEvents.some((ev) => ev.kind === 'holiday')
                  const overflow = Math.max(0, dayEvents.length - 3)
                  return (
                    <button
                      key={cell.ymd}
                      type="button"
                      className={`fp-cal-cell ${cell.inMonth ? '' : 'is-outside'} ${isToday ? 'is-today' : ''} ${isSelected ? 'is-selected' : ''} ${isOff ? 'is-off' : ''}`}
                      onClick={() => setSelectedYmd(cell.ymd)}
                      onKeyDown={(e) => handleCellKeyDown(e, cell.ymd)}
                    >
                      <span className="fp-cal-day-num">{formatNum(cell.displayDay)}</span>
                      <div className="fp-cal-cell-events">
                        {dayEvents.slice(0, 3).map((ev) => (
                          <span key={ev.id} className={`fp-cal-chip is-${ev.kind}`}>
                            {ev.title}
                          </span>
                        ))}
                        {overflow > 0 && (
                          <span className="fp-cal-overflow">+{formatNum(overflow)}</span>
                        )}
                      </div>
                    </button>
                  )
                })}
              </div>
            </div>
          ) : viewMode === 'week' ? (
            <div className="fp-cal-week-grid">
              {weekDays.map((ymd) => {
                const dayEvents = eventsByDate.get(ymd) ?? []
                const wk = weekdayKeyForYmd(ymd)
                const isToday = ymd === todayYmd
                const isSelected = ymd === selectedYmd
                return (
                  <div
                    key={ymd}
                    className={`fp-cal-week-col ${isToday ? 'is-today' : ''} ${isSelected ? 'is-selected' : ''} ${!workingDays.has(wk) ? 'is-off' : ''}`}
                  >
                    <button type="button" className="fp-cal-week-head" onClick={() => setSelectedYmd(ymd)}>
                      <span>{t(`personal.calendar.weekdays.${wk}`)}</span>
                      <strong>{formatDateForCalendar(ymd, calendarSystem, i18n.language, 'short')}</strong>
                    </button>
                    <div className="fp-cal-week-body">
                      {dayEvents.length === 0 ? (
                        <span className="fp-cal-empty-dot">—</span>
                      ) : (
                        dayEvents.map((ev) => (
                          <button
                            key={ev.id}
                            type="button"
                            className={`fp-cal-chip is-${ev.kind}`}
                            onClick={() => setSelectedYmd(ymd)}
                          >
                            {ev.title}
                          </button>
                        ))
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          ) : viewMode === 'day' ? (
            <div className="fp-cal-day-view">
              <h2>{formatDateForCalendar(anchorYmd, calendarSystem, i18n.language, 'full')}</h2>
              {(eventsByDate.get(anchorYmd) ?? []).length === 0 ? (
                <EmptyPlate
                  title={t('personal.calendar.emptyDayTitle')}
                  description={t('personal.calendar.emptyDayBody')}
                />
              ) : (
                <div className="fp-cal-event-stack">
                  {(eventsByDate.get(anchorYmd) ?? []).map(renderEventRow)}
                </div>
              )}
            </div>
          ) : (
            <div className="fp-cal-agenda">
              {agendaGroups.length === 0 ? (
                <EmptyPlate
                  title={t('personal.calendar.emptyDayTitle')}
                  description={t('personal.calendar.emptyDayBody')}
                />
              ) : (
                agendaGroups.map((group) => (
                  <section key={group.date} className="fp-cal-agenda-group">
                    <h3>{formatDateForCalendar(group.date, calendarSystem, i18n.language, 'full')}</h3>
                    <div className="fp-cal-event-stack">
                      {group.events.map(renderEventRow)}
                    </div>
                  </section>
                ))
              )}
            </div>
          )}
        </div>

        <aside className="fp-cal-rail" aria-label={t('personal.calendar.selectedDayTitle')}>
          <header className="fp-cal-rail-head">
            <h2>{formatDateForCalendar(selectedYmd, calendarSystem, i18n.language, 'full')}</h2>
            <span>{formatDateForCalendar(selectedYmd, calendarSystem === 'jalali' ? 'gregorian' : 'jalali', i18n.language, 'short')}</span>
          </header>
          {selectedEvents.length === 0 ? (
            <p className="fp-muted-line">{t('personal.calendar.emptyDayBody')}</p>
          ) : (
            <div className="fp-cal-event-stack">
              {selectedEvents.map(renderEventRow)}
            </div>
          )}
        </aside>
      </div>

      <Toast message={toast} onDismiss={() => setToast(null)} />
    </PageContainer>
  )
}
