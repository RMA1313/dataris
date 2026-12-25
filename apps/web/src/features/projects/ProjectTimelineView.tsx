import { useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Calendar, ChevronDown, ChevronRight, ZoomIn, ZoomOut } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import {
  addDaysYmd,
  diffDaysYmd,
  formatDateForCalendar,
  toPersianDigits,
  weekdayKeyForYmd,
  type CalendarSystem,
} from '../../shared/calendar/jalali'
import { Button } from '../../shared/ui/Button'
import {
  commitScheduleMove,
  invalidatePlanningQueries,
  previewScheduleMove,
  type PlanningBundleDTO,
  type ProposedShiftDTO,
  type TimelineRowDTO,
} from './planning-api'
import './planning.css'

type ScaleMode = 'day' | 'week' | 'month' | 'quarter'

const SCALE_PX: Record<ScaleMode, number> = {
  day: 36,
  week: 18,
  month: 9,
  quarter: 4,
}

export interface ProjectTimelineViewProps {
  bundle: PlanningBundleDTO
  onOpenTask: (taskId: string) => void
  onToast: (msg: string) => void
}

interface DragState {
  taskId: string
  mode: 'move' | 'resize'
  startX: number
  origStart: string
  origEnd: string
  deltaDays: number
}

export function ProjectTimelineView({ bundle, onOpenTask, onToast }: ProjectTimelineViewProps) {
  const { i18n } = useTranslation()
  const isFa = !i18n.language.startsWith('en')
  const qc = useQueryClient()

  const [scale, setScale] = useState<ScaleMode>('week')
  const [calendar, setCalendar] = useState<CalendarSystem>(isFa ? 'jalali' : 'gregorian')
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')
  const [showCompleted, setShowCompleted] = useState(true)
  const [showBaseline, setShowBaseline] = useState(true)
  const [showDeps, setShowDeps] = useState(true)
  const [collapsedGroups, setCollapsedGroups] = useState<Set<string>>(new Set())
  const [treeWidth, setTreeWidth] = useState(290)
  const [drag, setDrag] = useState<DragState | null>(null)
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null)
  const [scheduleDraft, setScheduleDraft] = useState<{ taskId: string; title: string; start: string; end: string } | null>(null)
  const [pendingImpact, setPendingImpact] = useState<{
    taskId: string
    newStart: string
    newEnd: string
    shifts: ProposedShiftDTO[]
    conflictCount: number
  } | null>(null)
  const [busy, setBusy] = useState(false)

  const treeRef = useRef<HTMLDivElement | null>(null)
  const scrollRef = useRef<HTMLDivElement | null>(null)
  const syncingRef = useRef(false)

  const pxPerDay = SCALE_PX[scale]
  const workingDaySet = useMemo(() => new Set(bundle.orgCalendar.workingDays), [bundle.orgCalendar.workingDays])
  const holidaySet = useMemo(() => new Set(bundle.orgCalendar.holidays.map((h) => h.date)), [bundle.orgCalendar.holidays])

  const filteredRows = useMemo(() => {
    const q = search.trim().toLowerCase()
    return bundle.timelineRows.filter((r) => {
      if (!showCompleted && r.status === 'completed') return false
      if (statusFilter !== 'all' && r.status !== statusFilter) return false
      if (q && !`${r.title} ${r.code} ${r.assigneeNames.join(' ')}`.toLowerCase().includes(q)) return false
      return true
    })
  }, [bundle.timelineRows, search, showCompleted, statusFilter])

  const scheduledRows = useMemo(() => filteredRows.filter((r) => !r.isUnscheduled), [filteredRows])
  const unscheduledRows = useMemo(() => filteredRows.filter((r) => r.isUnscheduled), [filteredRows])

  // Chronological coordinate system (strictly LTR left->right so ordering & connectors never invert)
  const { rangeStart, totalDays } = useMemo(() => {
    const dates: string[] = [bundle.simulationToday]
    for (const r of scheduledRows) {
      if (r.plannedStart) dates.push(r.plannedStart)
      if (r.plannedEnd) dates.push(r.plannedEnd)
      if (r.baselineStart) dates.push(r.baselineStart)
      if (r.baselineEnd) dates.push(r.baselineEnd)
    }
    for (const ms of bundle.milestones) dates.push(ms.dueAt)
    dates.sort()
    const minD = addDaysYmd(dates[0], -7)
    const maxD = addDaysYmd(dates[dates.length - 1], 14)
    const span = Math.max(42, Math.min(260, diffDaysYmd(minD, maxD) + 1))
    return { rangeStart: minD, totalDays: span }
  }, [scheduledRows, bundle.milestones, bundle.simulationToday])

  const canvasWidth = totalDays * pxPerDay

  // Group scheduled rows by phase (optional hierarchy preserved!)
  const groupedItems = useMemo(() => {
    const groups = new Map<string, { key: string; title: string; rows: TimelineRowDTO[] }>()
    for (const row of scheduledRows) {
      const key = row.phaseId ?? '__direct__'
      const title = row.phaseTitle ?? (isFa ? 'فعالیت‌های مستقیم' : 'Direct activities')
      const g = groups.get(key) ?? { key, title, rows: [] }
      g.rows.push(row)
      groups.set(key, g)
    }
    const flat: Array<{ kind: 'group'; key: string; title: string; count: number } | { kind: 'task'; key: string; row: TimelineRowDTO }> = []
    for (const g of groups.values()) {
      flat.push({ kind: 'group', key: g.key, title: g.title, count: g.rows.length })
      if (!collapsedGroups.has(g.key)) {
        for (const r of g.rows) flat.push({ kind: 'task', key: r.taskId, row: r })
      }
    }
    return flat
  }, [scheduledRows, collapsedGroups, isFa])

  const rowYMap = useMemo(() => {
    const map = new Map<string, number>()
    groupedItems.forEach((item, idx) => {
      if (item.kind === 'task') map.set(item.row.taskId, idx * 40 + 19)
    })
    return map
  }, [groupedItems])

  const xForYmd = (ymd: string) => diffDaysYmd(rangeStart, ymd) * pxPerDay
  const ticks = useMemo(() => {
    const step = scale === 'day' ? 1 : scale === 'week' ? 7 : scale === 'month' ? 14 : 30
    const out: Array<{ ymd: string; width: number; label: string; nonWork: boolean }> = []
    for (let i = 0; i < totalDays; i += step) {
      const ymd = addDaysYmd(rangeStart, i)
      const wk = weekdayKeyForYmd(ymd)
      const nonWork = scale === 'day' && (!workingDaySet.has(wk) || holidaySet.has(ymd))
      out.push({
        ymd,
        width: Math.min(step, totalDays - i) * pxPerDay,
        label: formatDateForCalendar(ymd, calendar, i18n.language, 'short'),
        nonWork,
      })
    }
    return out
  }, [scale, totalDays, rangeStart, pxPerDay, calendar, i18n.language, workingDaySet, holidaySet])

  const syncScroll = (source: 'tree' | 'scroll') => {
    if (syncingRef.current) return
    syncingRef.current = true
    if (source === 'tree' && treeRef.current && scrollRef.current) {
      scrollRef.current.scrollTop = treeRef.current.scrollTop
    } else if (source === 'scroll' && treeRef.current && scrollRef.current) {
      treeRef.current.scrollTop = scrollRef.current.scrollTop
    }
    requestAnimationFrame(() => {
      syncingRef.current = false
    })
  }

  const toggleGroup = (key: string) => {
    setCollapsedGroups((prev) => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }

  const scrollToToday = () => {
    if (!scrollRef.current) return
    scrollRef.current.scrollLeft = Math.max(0, xForYmd(bundle.simulationToday) - 180)
  }

  const proposeScheduleChange = async (taskId: string, newStart: string, newEnd: string) => {
    if (newEnd < newStart) {
      onToast(isFa ? 'تاریخ پایان نمی‌تواند پیش از شروع باشد.' : 'End date cannot precede start date.')
      return
    }
    try {
      const impact = await previewScheduleMove(bundle.projectId, { taskId, plannedStart: newStart, plannedEnd: newEnd })
      if (impact.shifts.length > 1 || impact.conflicts.length > 0) {
        setPendingImpact({
          taskId,
          newStart,
          newEnd,
          shifts: impact.shifts,
          conflictCount: impact.conflicts.length,
        })
      } else {
        await applyMove(taskId, newStart, newEnd, false)
      }
    } catch (err) {
      onToast(err instanceof Error ? err.message : isFa ? 'خطا در بررسی اثر زمان‌بندی.' : 'Failed to preview schedule impact.')
    }
  }

  const applyMove = async (taskId: string, newStart: string, newEnd: string, applyDownstream: boolean) => {
    setBusy(true)
    try {
      await commitScheduleMove(bundle.projectId, taskId, {
        plannedStart: newStart,
        plannedEnd: newEnd,
        applyDownstreamShifts: applyDownstream,
      })
      setPendingImpact(null)
      setScheduleDraft(null)
      invalidatePlanningQueries(qc, bundle.projectId)
      onToast(isFa ? 'زمان‌بندی با موفقیت به‌روزرسانی شد.' : 'Schedule updated.')
    } catch (err) {
      onToast(err instanceof Error ? err.message : isFa ? 'تغییر زمان‌بندی انجام نشد.' : 'Could not update schedule.')
    } finally {
      setBusy(false)
    }
  }

  const handleBarPointerDown = (e: ReactPointerEvent, row: TimelineRowDTO, mode: 'move' | 'resize') => {
    if (!bundle.canEdit || !row.plannedStart || !row.plannedEnd) return
    e.stopPropagation()
    ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
    setDrag({
      taskId: row.taskId,
      mode,
      startX: e.clientX,
      origStart: row.plannedStart,
      origEnd: row.plannedEnd,
      deltaDays: 0,
    })
  }

  const handleBarPointerMove = (e: ReactPointerEvent) => {
    if (!drag) return
    const deltaDays = Math.round((e.clientX - drag.startX) / pxPerDay)
    if (deltaDays !== drag.deltaDays) {
      setDrag({ ...drag, deltaDays })
    }
  }

  const handleBarPointerUp = () => {
    if (!drag) return
    const cur = drag
    setDrag(null)
    if (cur.deltaDays === 0) return
    const newStart = cur.mode === 'move' ? addDaysYmd(cur.origStart, cur.deltaDays) : cur.origStart
    const candidateEnd = addDaysYmd(cur.origEnd, cur.deltaDays)
    const newEnd = candidateEnd < newStart ? newStart : candidateEnd
    void proposeScheduleChange(cur.taskId, newStart, newEnd)
  }

  const startResizer = (e: ReactPointerEvent) => {
    const startX = e.clientX
    const startW = treeWidth
    const onMove = (ev: PointerEvent) => {
      const sign = document.documentElement.dir === 'rtl' ? -1 : 1
      const nextW = Math.min(460, Math.max(200, startW + (ev.clientX - startX) * sign))
      setTreeWidth(nextW)
    }
    const onUp = () => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
  }

  const zoomStep = (dir: 1 | -1) => {
    const order: ScaleMode[] = ['quarter', 'month', 'week', 'day']
    const idx = order.indexOf(scale)
    const next = order[Math.max(0, Math.min(order.length - 1, idx + dir))]
    setScale(next)
  }

  const fmtNum = (n: number | string) => (isFa ? toPersianDigits(n) : String(n))

  return (
    <div className="pl-stack">
      <div className="pl-toolbar">
        <input
          type="search"
          className="pl-input"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder={isFa ? 'جست‌وجو در خط زمانی…' : 'Search timeline…'}
          aria-label={isFa ? 'جست‌وجو در خط زمانی' : 'Search timeline'}
        />
        <select
          className="pl-select"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          aria-label={isFa ? 'فیلتر وضعیت' : 'Filter status'}
        >
          <option value="all">{isFa ? 'همه وضعیت‌ها' : 'All statuses'}</option>
          <option value="backlog">{isFa ? 'در انتظار' : 'Backlog'}</option>
          <option value="in_progress">{isFa ? 'در حال انجام' : 'In progress'}</option>
          <option value="in_review">{isFa ? 'در بازبینی' : 'In review'}</option>
          <option value="blocked">{isFa ? 'مسدود' : 'Blocked'}</option>
          <option value="completed">{isFa ? 'تکمیل‌شده' : 'Completed'}</option>
        </select>

        <div className="pl-seg-group" role="group" aria-label={isFa ? 'مقیاس زمانی' : 'Timeline scale'}>
          {(['day', 'week', 'month', 'quarter'] as ScaleMode[]).map((m) => (
            <button
              key={m}
              type="button"
              className={`pl-seg-btn ${scale === m ? 'is-active' : ''}`}
              onClick={() => setScale(m)}
            >
              {m === 'day' ? (isFa ? 'روز' : 'Day') : m === 'week' ? (isFa ? 'هفته' : 'Week') : m === 'month' ? (isFa ? 'ماه' : 'Month') : isFa ? 'فصل' : 'Quarter'}
            </button>
          ))}
        </div>

        <Button type="button" variant="ghost" size="sm" onClick={() => zoomStep(-1)} aria-label={isFa ? 'کوچک‌نمایی' : 'Zoom out'}>
          <ZoomOut size={14} />
        </Button>
        <Button type="button" variant="ghost" size="sm" onClick={() => zoomStep(1)} aria-label={isFa ? 'بزرگ‌نمایی' : 'Zoom in'}>
          <ZoomIn size={14} />
        </Button>
        <Button type="button" variant="secondary" size="sm" onClick={scrollToToday}>
          <Calendar size={14} />
          <span>{isFa ? 'امروز' : 'Today'}</span>
        </Button>

        <button
          type="button"
          className="pl-seg-btn is-active"
          onClick={() => setCalendar((c) => (c === 'jalali' ? 'gregorian' : 'jalali'))}
        >
          {calendar === 'jalali' ? (isFa ? 'شمسی' : 'Jalali') : isFa ? 'میلادی' : 'Gregorian'}
        </button>

        <label className="pv2-check-item">
          <input type="checkbox" checked={showBaseline} onChange={(e) => setShowBaseline(e.target.checked)} />
          <span>{isFa ? 'خط مبنا' : 'Baseline'}</span>
        </label>
        <label className="pv2-check-item">
          <input type="checkbox" checked={showDeps} onChange={(e) => setShowDeps(e.target.checked)} />
          <span>{isFa ? 'وابستگی‌ها' : 'Dependencies'}</span>
        </label>
        <label className="pv2-check-item">
          <input type="checkbox" checked={showCompleted} onChange={(e) => setShowCompleted(e.target.checked)} />
          <span>{isFa ? 'تکمیل‌شده‌ها' : 'Completed'}</span>
        </label>
      </div>

      {/* Honest CPM status banner */}
      <div className={`pl-banner ${bundle.cpm.conflicts.length > 0 ? 'is-warn' : ''}`}>
        <div>
          {bundle.cpm.available ? (
            <span>
              {isFa
                ? `مسیر بحرانی (${fmtNum(bundle.cpm.criticalPathTaskIds.length)} فعالیت، مدت کل شبکه: ${fmtNum(bundle.cpm.projectDurationWorkingDays ?? 0)} روز کاری) — محاسبه با فرض منابع نامحدود.`
                : `Critical path (${bundle.cpm.criticalPathTaskIds.length} activities, ${bundle.cpm.projectDurationWorkingDays} working days) — assumes unlimited resources.`}
            </span>
          ) : (
            <span>{bundle.cpm.reason}</span>
          )}
        </div>
        {bundle.cpm.conflicts.length > 0 && (
          <span className="pl-tag is-warn">
            <AlertTriangle size={12} />
            {isFa ? `${fmtNum(bundle.cpm.conflicts.length)} تعارض وابستگی` : `${bundle.cpm.conflicts.length} conflict(s)`}
          </span>
        )}
      </div>

      {/* Impact preview confirmation (NEVER silently shifts downstream activities!) */}
      {pendingImpact && (
        <div className="pl-banner is-warn" role="region" aria-label={isFa ? 'پیش‌نمایش اثر تغییر زمان‌بندی' : 'Schedule impact preview'}>
          <div style={{ flex: 1 }}>
            <strong>
              {isFa
                ? `پیش‌نمایش اثر تغییر زمان‌بندی (${fmtNum(pendingImpact.shifts.length)} فعالیت تحت تأثیر):`
                : `Schedule change impact (${pendingImpact.shifts.length} affected tasks):`}
            </strong>
            <ul style={{ margin: '0.35rem 0 0', paddingInlineStart: '1.2rem' }}>
              {pendingImpact.shifts.map((s) => (
                <li key={s.taskId}>
                  {s.title}: {formatDateForCalendar(s.newStart, calendar, i18n.language)} تا {formatDateForCalendar(s.newEnd, calendar, i18n.language)}
                  {!s.isPrimary && s.shiftWorkingDays !== 0 && ` (${s.shiftWorkingDays > 0 ? '+' : ''}${fmtNum(s.shiftWorkingDays)} ${isFa ? 'روز کاری' : 'wd'})`}
                </li>
              ))}
            </ul>
          </div>
          <div className="pl-toolbar">
            <Button type="button" variant="ghost" size="sm" onClick={() => setPendingImpact(null)} disabled={busy}>
              {isFa ? 'انصراف بدون تغییر' : 'Cancel'}
            </Button>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={busy}
              onClick={() => void applyMove(pendingImpact.taskId, pendingImpact.newStart, pendingImpact.newEnd, false)}
            >
              {isFa ? 'فقط همین فعالیت' : 'This task only'}
            </Button>
            <Button
              type="button"
              variant="default"
              size="sm"
              disabled={busy}
              onClick={() => void applyMove(pendingImpact.taskId, pendingImpact.newStart, pendingImpact.newEnd, true)}
            >
              {isFa ? 'تأیید و جابه‌جایی وابسته‌ها' : 'Confirm & shift dependents'}
            </Button>
          </div>
        </div>
      )}

      {/* Accessible keyboard/input schedule editor */}
      {scheduleDraft && (
        <div className="pl-banner" role="region" aria-label={isFa ? 'ویرایش دستی تاریخ' : 'Edit dates'}>
          <div className="pl-toolbar">
            <strong>{scheduleDraft.title}</strong>
            <label className="pl-field">
              <span>{isFa ? 'شروع' : 'Start'}</span>
              <input
                type="date"
                className="pl-input"
                value={scheduleDraft.start}
                onChange={(e) => setScheduleDraft({ ...scheduleDraft, start: e.target.value })}
              />
            </label>
            <label className="pl-field">
              <span>{isFa ? 'پایان' : 'End'}</span>
              <input
                type="date"
                className="pl-input"
                value={scheduleDraft.end}
                onChange={(e) => setScheduleDraft({ ...scheduleDraft, end: e.target.value })}
              />
            </label>
          </div>
          <div className="pl-toolbar">
            <Button type="button" variant="ghost" size="sm" onClick={() => setScheduleDraft(null)}>
              {isFa ? 'انصراف' : 'Cancel'}
            </Button>
            <Button
              type="button"
              variant="default"
              size="sm"
              onClick={() => void proposeScheduleChange(scheduleDraft.taskId, scheduleDraft.start, scheduleDraft.end)}
            >
              {isFa ? 'بررسی اثر و ذخیره' : 'Preview & save'}
            </Button>
          </div>
        </div>
      )}

      <div className="pl-gantt-shell" style={{ ['--pl-tree-w' as string]: `${treeWidth}px` }}>
        <div className="pl-gantt-tree" ref={treeRef} onScroll={() => syncScroll('tree')}>
          <div className="pl-gantt-header pl-gantt-tree-head">
            <span>{isFa ? 'فعالیت / فاز' : 'Activity / Phase'}</span>
            <span className="pl-num">{fmtNum(scheduledRows.length)}</span>
          </div>
          {groupedItems.map((item) =>
            item.kind === 'group' ? (
              <div key={item.key} className="pl-gantt-row is-group">
                <button type="button" className="pl-tree-cell pl-tree-title" onClick={() => toggleGroup(item.key)}>
                  {collapsedGroups.has(item.key) ? <ChevronRight size={14} /> : <ChevronDown size={14} />}
                  <span style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis' }}>{item.title}</span>
                  <span className="pl-tree-code">{fmtNum(item.count)}</span>
                </button>
              </div>
            ) : (
              <div
                key={item.key}
                className={`pl-gantt-row ${selectedTaskId === item.row.taskId ? 'is-selected' : ''}`}
                onClick={() => setSelectedTaskId(item.row.taskId)}
              >
                <div className="pl-tree-cell" style={{ paddingInlineStart: item.row.parentTaskId ? '1.6rem' : '0.65rem' }}>
                  <span className="pl-tree-code">{item.row.code}</span>
                  <button type="button" className="pl-tree-title" onClick={() => onOpenTask(item.row.taskId)} title={item.row.title}>
                    {item.row.title}
                  </button>
                  {bundle.canEdit && item.row.status !== 'completed' && (
                    <button
                      type="button"
                      className="pl-seg-btn"
                      style={{ padding: '0.1rem 0.35rem', fontSize: '0.7rem' }}
                      aria-label={isFa ? `ویرایش تاریخ ${item.row.title}` : `Edit dates ${item.row.title}`}
                      onClick={(e) => {
                        e.stopPropagation()
                        setScheduleDraft({
                          taskId: item.row.taskId,
                          title: item.row.title,
                          start: item.row.plannedStart ?? bundle.simulationToday,
                          end: item.row.plannedEnd ?? bundle.simulationToday,
                        })
                      }}
                    >
                      {isFa ? 'تاریخ' : 'Date'}
                    </button>
                  )}
                </div>
              </div>
            ),
          )}
        </div>

        <div className="pl-gantt-resizer" role="separator" aria-orientation="vertical" aria-label={isFa ? 'تغییر عرض ستون فعالیت‌ها' : 'Resize activity column'} onPointerDown={startResizer} />

        {/* Strictly LTR chronological canvas so drag deltas & dependency arrows remain mathematically consistent */}
        <div className="pl-gantt-scroll" ref={scrollRef} dir="ltr" onScroll={() => syncScroll('scroll')}>
          <div style={{ width: `${canvasWidth}px`, position: 'relative' }}>
            <div className="pl-gantt-header" style={{ width: `${canvasWidth}px` }}>
              {ticks.map((tk) => (
                <div key={tk.ymd} className={`pl-gantt-tick ${tk.nonWork ? 'is-nonwork' : ''}`} style={{ width: `${tk.width}px` }}>
                  {tk.label}
                </div>
              ))}
            </div>

            <div style={{ position: 'relative', height: `${Math.max(groupedItems.length * 40, 120)}px` }}>
              {/* Today indicator */}
              <div className="pl-today-line" style={{ left: `${xForYmd(bundle.simulationToday)}px` }} title={isFa ? 'امروز' : 'Today'} />

              {/* Dependency SVG connectors */}
              {showDeps && (
                <svg className="pl-dep-svg" width={canvasWidth} height={Math.max(groupedItems.length * 40, 120)}>
                  <defs>
                    <marker id="pl-arrow" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto">
                      <path d="M0,0 L6,3 L0,6 Z" fill="var(--ink-muted)" />
                    </marker>
                  </defs>
                  {bundle.dependencies.map((dep) => {
                    const y1 = rowYMap.get(dep.predecessorTaskId)
                    const y2 = rowYMap.get(dep.successorTaskId)
                    const pred = bundle.timelineRows.find((r) => r.taskId === dep.predecessorTaskId)
                    const succ = bundle.timelineRows.find((r) => r.taskId === dep.successorTaskId)
                    if (y1 === undefined || y2 === undefined || !pred?.plannedStart || !pred?.plannedEnd || !succ?.plannedStart || !succ?.plannedEnd) return null
                    const x1 = dep.type === 'SS' ? xForYmd(pred.plannedStart) : xForYmd(pred.plannedEnd) + pxPerDay
                    const x2 = dep.type === 'FF' ? xForYmd(succ.plannedEnd) + pxPerDay : xForYmd(succ.plannedStart)
                    const midX = x1 + (x2 >= x1 ? 10 : -10)
                    return (
                      <path
                        key={dep.id}
                        d={`M ${x1} ${y1} L ${midX} ${y1} L ${midX} ${y2} L ${x2} ${y2}`}
                        fill="none"
                        stroke="var(--ink-muted)"
                        strokeWidth={1.25}
                        opacity={0.7}
                        markerEnd="url(#pl-arrow)"
                      />
                    )
                  })}
                </svg>
              )}

              {/* Milestones diamonds on header rail */}
              {bundle.milestones.map((ms) => (
                <div
                  key={ms.id}
                  className={`pl-milestone-diamond ${ms.completedAt ? 'is-done' : ms.isAtRisk ? 'is-risk' : ''}`}
                  style={{ left: `${xForYmd(ms.dueAt) - 7}px`, top: '-29px' }}
                  title={`${ms.title} — ${formatDateForCalendar(ms.dueAt, calendar, i18n.language)}`}
                />
              ))}

              {groupedItems.map((item) => {
                if (item.kind === 'group') {
                  return <div key={item.key} className="pl-gantt-row is-group" />
                }
                const row = item.row
                const isDragging = drag?.taskId === row.taskId
                const effStart = isDragging && drag.mode === 'move' ? addDaysYmd(drag.origStart, drag.deltaDays) : row.plannedStart!
                const effEndRaw = isDragging ? addDaysYmd(drag.origEnd, drag.deltaDays) : row.plannedEnd!
                const effEnd = effEndRaw < effStart ? effStart : effEndRaw
                const left = xForYmd(effStart)
                const width = Math.max(pxPerDay, (diffDaysYmd(effStart, effEnd) + 1) * pxPerDay)
                const barCls =
                  row.status === 'completed'
                    ? 'is-completed'
                    : row.status === 'blocked'
                      ? 'is-blocked'
                      : row.isCritical
                        ? 'is-critical'
                        : row.isOverdue
                          ? 'is-overdue'
                          : ''
                return (
                  <div key={item.key} className={`pl-gantt-row ${selectedTaskId === row.taskId ? 'is-selected' : ''}`}>
                    {showBaseline && row.baselineStart && row.baselineEnd && (
                      <div
                        className="pl-baseline-bar"
                        style={{
                          left: `${xForYmd(row.baselineStart)}px`,
                          width: `${Math.max(pxPerDay, (diffDaysYmd(row.baselineStart, row.baselineEnd) + 1) * pxPerDay)}px`,
                        }}
                        title={isFa ? 'برنامه خط مبنا' : 'Baseline'}
                      />
                    )}
                    <div
                      className={`pl-task-bar ${barCls}`}
                      style={{ left: `${left}px`, width: `${width}px` }}
                      onPointerDown={(e) => handleBarPointerDown(e, row, 'move')}
                      onPointerMove={handleBarPointerMove}
                      onPointerUp={handleBarPointerUp}
                      onDoubleClick={() => onOpenTask(row.taskId)}
                      title={`${row.title} (${formatDateForCalendar(effStart, calendar, i18n.language)} – ${formatDateForCalendar(effEnd, calendar, i18n.language)})`}
                    >
                      <span>{row.durationWorkingDays ? `${fmtNum(row.durationWorkingDays)} ${isFa ? 'ر' : 'd'}` : row.code}</span>
                      {bundle.canEdit && row.status !== 'completed' && (
                        <span
                          className="pl-resize-handle"
                          onPointerDown={(e) => handleBarPointerDown(e, row, 'resize')}
                          aria-label={isFa ? 'تغییر مدت فعالیت' : 'Resize duration'}
                        />
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        </div>
      </div>

      {/* Unscheduled activities accessible tray (never dropped!) */}
      {unscheduledRows.length > 0 && (
        <section className="pl-unscheduled-tray" aria-label={isFa ? 'فعالیت‌های زمان‌بندی‌نشده' : 'Unscheduled activities'}>
          <div style={{ fontSize: '0.8125rem', fontWeight: 600 }}>
            {isFa
              ? `فعالیت‌های زمان‌بندی‌نشده (${fmtNum(unscheduledRows.length)})`
              : `Unscheduled activities (${unscheduledRows.length})`}
          </div>
          <div className="pl-unscheduled-list">
            {unscheduledRows.map((row) => (
              <div key={row.taskId} className="pl-tag" style={{ gap: '0.4rem' }}>
                <button type="button" className="pl-tree-title" onClick={() => onOpenTask(row.taskId)}>
                  {row.code} — {row.title}
                </button>
                {bundle.canEdit && (
                  <button
                    type="button"
                    className="pl-seg-btn is-active"
                    style={{ padding: '0.1rem 0.4rem', fontSize: '0.7rem' }}
                    onClick={() =>
                      setScheduleDraft({
                        taskId: row.taskId,
                        title: row.title,
                        start: bundle.simulationToday,
                        end: addDaysYmd(bundle.simulationToday, 3),
                      })
                    }
                  >
                    {isFa ? 'زمان‌بندی' : 'Schedule'}
                  </button>
                )}
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  )
}
