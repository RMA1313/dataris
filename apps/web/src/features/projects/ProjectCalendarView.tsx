import { useMemo, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import {
  formatDateForCalendar,
  formatMonthHeading,
  getMonthGridDays,
  shiftMonthYmd,
  toPersianDigits,
  type CalendarSystem,
} from '../../shared/calendar/jalali'
import { Button } from '../../shared/ui/Button'
import { commitScheduleMove, invalidatePlanningQueries, type PlanningBundleDTO } from './planning-api'
import './planning.css'

export interface ProjectCalendarViewProps {
  bundle: PlanningBundleDTO
  onOpenTask: (taskId: string) => void
  onToast: (msg: string) => void
}

const WEEKDAYS_FA = ['ش', 'ی', 'د', 'س', 'چ', 'پ', 'ج']
const WEEKDAYS_EN = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

export function ProjectCalendarView({ bundle, onOpenTask, onToast }: ProjectCalendarViewProps) {
  const { i18n } = useTranslation()
  const isFa = !i18n.language.startsWith('en')
  const qc = useQueryClient()

  const [calendar, setCalendar] = useState<CalendarSystem>(isFa ? 'jalali' : 'gregorian')
  const [viewMode, setViewMode] = useState<'month' | 'agenda'>('month')
  const [anchorYmd, setAnchorYmd] = useState(bundle.simulationToday)
  const [kindFilter, setKindFilter] = useState('all')
  const [editing, setEditing] = useState<{ taskId: string; title: string; start: string; end: string } | null>(null)

  const filteredEvents = useMemo(
    () => bundle.calendarEvents.filter((ev) => kindFilter === 'all' || ev.kind === kindFilter),
    [bundle.calendarEvents, kindFilter],
  )

  const weekStartsOn = (bundle.orgCalendar.weekStartsOn === 'sat' ? 'sat' : 'sun') as 'sat' | 'sun'
  const gridDays = useMemo(
    () => getMonthGridDays(anchorYmd, calendar, weekStartsOn),
    [anchorYmd, calendar, weekStartsOn],
  )

  const handleSaveReschedule = async () => {
    if (!editing) return
    if (editing.end < editing.start) {
      onToast(isFa ? 'تاریخ پایان باید بعد از شروع باشد.' : 'End date must be on or after start.')
      return
    }
    try {
      await commitScheduleMove(bundle.projectId, editing.taskId, {
        plannedStart: editing.start,
        plannedEnd: editing.end,
        applyDownstreamShifts: false,
      })
      invalidatePlanningQueries(qc, bundle.projectId)
      setEditing(null)
      onToast(isFa ? 'تاریخ در تقویم پروژه، خط زمانی و تقویم شخصی همگام شد.' : 'Date synced across project, timeline, and personal calendar.')
    } catch (err) {
      onToast(err instanceof Error ? err.message : isFa ? 'تغییر تاریخ انجام نشد.' : 'Could not reschedule.')
    }
  }

  return (
    <div className="pl-stack">
      <div className="pl-toolbar" style={{ justifyContent: 'space-between' }}>
        <div className="pl-toolbar">
          <Button type="button" variant="ghost" size="sm" onClick={() => setAnchorYmd(shiftMonthYmd(anchorYmd, -1, calendar))} aria-label={isFa ? 'ماه قبل' : 'Previous month'}>
            <ChevronRight size={15} />
          </Button>
          <strong style={{ minWidth: 140, textAlign: 'center' }}>{formatMonthHeading(anchorYmd, calendar, i18n.language)}</strong>
          <Button type="button" variant="ghost" size="sm" onClick={() => setAnchorYmd(shiftMonthYmd(anchorYmd, 1, calendar))} aria-label={isFa ? 'ماه بعد' : 'Next month'}>
            <ChevronLeft size={15} />
          </Button>
          <Button type="button" variant="secondary" size="sm" onClick={() => setAnchorYmd(bundle.simulationToday)}>
            {isFa ? 'امروز' : 'Today'}
          </Button>
        </div>

        <div className="pl-toolbar">
          <select className="pl-select" value={kindFilter} onChange={(e) => setKindFilter(e.target.value)} aria-label={isFa ? 'فیلتر رویداد' : 'Filter events'}>
            <option value="all">{isFa ? 'همه رویدادها' : 'All events'}</option>
            <option value="task_span">{isFa ? 'فعالیت‌های زمان‌بندی‌شده' : 'Scheduled tasks'}</option>
            <option value="milestone">{isFa ? 'نقاط عطف' : 'Milestones'}</option>
            <option value="deliverable">{isFa ? 'خروجی‌ها' : 'Deliverables'}</option>
            <option value="absence">{isFa ? 'عدم دسترس اعضا' : 'Member absences'}</option>
          </select>
          <div className="pl-seg-group">
            <button type="button" className={`pl-seg-btn ${viewMode === 'month' ? 'is-active' : ''}`} onClick={() => setViewMode('month')}>
              {isFa ? 'ماهانه' : 'Month'}
            </button>
            <button type="button" className={`pl-seg-btn ${viewMode === 'agenda' ? 'is-active' : ''}`} onClick={() => setViewMode('agenda')}>
              {isFa ? 'فهرست زمانی' : 'Agenda'}
            </button>
          </div>
          <button type="button" className="pl-seg-btn is-active" onClick={() => setCalendar((c) => (c === 'jalali' ? 'gregorian' : 'jalali'))}>
            {calendar === 'jalali' ? (isFa ? 'شمسی' : 'Jalali') : isFa ? 'میلادی' : 'Gregorian'}
          </button>
        </div>
      </div>

      {editing && (
        <div className="pl-banner">
          <div className="pl-toolbar">
            <strong>{editing.title}</strong>
            <input type="date" className="pl-input" value={editing.start} onChange={(e) => setEditing({ ...editing, start: e.target.value })} />
            <input type="date" className="pl-input" value={editing.end} onChange={(e) => setEditing({ ...editing, end: e.target.value })} />
          </div>
          <div className="pl-toolbar">
            <Button type="button" variant="ghost" size="sm" onClick={() => setEditing(null)}>{isFa ? 'انصراف' : 'Cancel'}</Button>
            <Button type="button" variant="default" size="sm" onClick={() => void handleSaveReschedule()}>{isFa ? 'ذخیره تاریخ' : 'Save date'}</Button>
          </div>
        </div>
      )}

      {viewMode === 'month' ? (
        <div className="pl-cal-grid">
          {(calendar === 'jalali' ? WEEKDAYS_FA : WEEKDAYS_EN).map((wd) => (
            <div key={wd} className="pl-cal-head">{wd}</div>
          ))}
          {gridDays.map((cell) => {
            const evts = filteredEvents.filter((ev) => ev.date === cell.ymd)
            return (
              <div
                key={cell.ymd}
                className={`pl-cal-day ${cell.inMonth ? '' : 'is-out'} ${cell.ymd === bundle.simulationToday ? 'is-today' : ''}`}
              >
                <div className="pl-num" style={{ fontSize: '0.72rem', color: 'var(--ink-secondary)' }}>
                  {isFa ? toPersianDigits(cell.displayDay) : cell.displayDay}
                </div>
                {evts.slice(0, 3).map((ev) => (
                  <button
                    key={ev.id}
                    type="button"
                    className={`pl-cal-evt ${ev.kind === 'milestone' ? 'is-milestone' : ev.kind === 'absence' ? 'is-absence' : ''}`}
                    title={ev.title}
                    onClick={() => {
                      if (ev.entityKind === 'task') {
                        onOpenTask(ev.entityId)
                      }
                    }}
                  >
                    {ev.title}
                  </button>
                ))}
                {evts.length > 3 && (
                  <span style={{ fontSize: '0.68rem', color: 'var(--ink-muted)' }}>
                    +{isFa ? toPersianDigits(evts.length - 3) : evts.length - 3}
                  </span>
                )}
              </div>
            )
          })}
        </div>
      ) : (
        <div className="pl-table-wrap">
          <table className="pl-table">
            <thead>
              <tr>
                <th>{isFa ? 'تاریخ' : 'Date'}</th>
                <th>{isFa ? 'رویداد' : 'Event'}</th>
                <th>{isFa ? 'نوع' : 'Kind'}</th>
                <th>{isFa ? 'مسئول' : 'Owner'}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {[...filteredEvents]
                .sort((a, b) => (a.date < b.date ? -1 : 1))
                .slice(0, 60)
                .map((ev) => (
                  <tr key={ev.id}>
                    <td className="pl-num">{formatDateForCalendar(ev.date, calendar, i18n.language, 'full')}</td>
                    <td>{ev.title}</td>
                    <td>
                      <span className="pl-tag">
                        {ev.kind === 'milestone' ? (isFa ? 'نقطه عطف' : 'Milestone') : ev.kind === 'deliverable' ? (isFa ? 'خروجی' : 'Deliverable') : ev.kind === 'absence' ? (isFa ? 'عدم دسترس' : 'Absence') : isFa ? 'فعالیت' : 'Task'}
                      </span>
                    </td>
                    <td>{ev.assigneeNames.join('، ') || '—'}</td>
                    <td>
                      {ev.entityKind === 'task' && ev.canReschedule && (
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          onClick={() =>
                            setEditing({
                              taskId: ev.entityId,
                              title: ev.title,
                              start: ev.date,
                              end: ev.endDate ?? ev.date,
                            })
                          }
                        >
                          {isFa ? 'تغییر تاریخ' : 'Reschedule'}
                        </Button>
                      )}
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
