import { useMemo, useState, type FormEvent } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ChevronDown, ChevronLeft, ChevronRight, Columns3, Plus, Search, SlidersHorizontal, X } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Button } from '../../shared/ui/Button'
import { EmptyPlate } from '../../shared/ui/StateViews'
import { formatCount } from '../../shared/format'
import { formatDateForCalendar } from '../../shared/calendar/jalali'
import {
  bulkUpdateProjectTasks,
  createProjectTask,
  invalidateProjectAndPersonalQueries,
  matchesMultiWordSearch,
  transitionProjectTask,
  updateProjectTask,
  type ProjectTaskDTO,
  type ProjectWbsDTO,
} from './project-api'
import {
  DATA_TASK_TYPE_LABELS,
  getLabel,
  PRIORITY_LABELS,
  TASK_STATUS_LABELS,
  TASK_STATUS_ORDER,
} from './projectLabels'

type ListGroupBy =
  | 'none'
  | 'status'
  | 'priority'
  | 'assignee'
  | 'reviewer'
  | 'team'
  | 'phase'
  | 'workPackage'
  | 'taskType'

interface ProjectListViewProps {
  projectId: string
  tasks: ProjectTaskDTO[]
  wbs: ProjectWbsDTO | null
  users: Array<{ id: string; displayName: string }>
  teams: Array<{ id: string; name: string }>
  canEdit: boolean
  onSelectTask: (taskId: string) => void
  onToast: (msg: string) => void
}

export function ProjectListView({
  projectId,
  tasks,
  wbs,
  users,
  teams,
  canEdit,
  onSelectTask,
  onToast,
}: ProjectListViewProps) {
  const { i18n } = useTranslation()
  const isFa = !i18n.language.startsWith('en')
  const cal = isFa ? 'jalali' : 'gregorian'
  const queryClient = useQueryClient()

  const [query, setQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')
  const [priorityFilter, setPriorityFilter] = useState('all')
  const [assigneeFilter, setAssigneeFilter] = useState('all')
  const [teamFilter, setTeamFilter] = useState('all')
  const [typeFilter, setTypeFilter] = useState('all')
  const [onlyBlocked, setOnlyBlocked] = useState(false)
  const [sortBy, setSortBy] = useState<'order' | 'due' | 'priority' | 'updated' | 'title'>('order')
  const [groupBy, setGroupBy] = useState<ListGroupBy>('none')
  const [density, setDensity] = useState<'comfortable' | 'compact'>('comfortable')
  const [collapsedGroups, setCollapsedGroups] = useState<Set<string>>(() => new Set())
  const [showCols, setShowCols] = useState(false)
  const [cols, setCols] = useState({
    type: true,
    assignee: true,
    reviewer: false,
    team: false,
    workPackage: true,
    estimate: true,
    due: true,
    refs: true,
  })
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set())
  const [bulkStatus, setBulkStatus] = useState('in_progress')
  const [bulkResult, setBulkResult] = useState<string | null>(null)
  const [quickTitle, setQuickTitle] = useState('')
  const [actionError, setActionError] = useState<string | null>(null)

  const filtered = useMemo(() => {
    const out = tasks.filter((t) => {
      if (statusFilter !== 'all' && t.status !== statusFilter) return false
      if (priorityFilter !== 'all' && t.priority !== priorityFilter) return false
      if (assigneeFilter !== 'all' && !t.assigneeIds.includes(assigneeFilter)) return false
      if (teamFilter !== 'all' && t.teamId !== teamFilter) return false
      if (typeFilter !== 'all' && t.taskType !== typeFilter) return false
      if (onlyBlocked && t.status !== 'blocked' && t.blockerState !== 'open') return false
      if (query.trim()) {
        const hay = `${t.code} ${t.title} ${t.assigneeNames.join(' ')} ${t.workPackageTitle ?? ''} ${t.phaseTitle ?? ''}`
        if (!matchesMultiWordSearch(hay, query)) return false
      }
      return true
    })

    const prioRank: Record<string, number> = { high: 0, medium: 1, low: 2 }
    return out.sort((a, b) => {
      if (sortBy === 'title') return a.title.localeCompare(b.title, 'fa')
      if (sortBy === 'due') return (a.dueAt ?? '9999').localeCompare(b.dueAt ?? '9999')
      if (sortBy === 'priority') return (prioRank[a.priority] ?? 9) - (prioRank[b.priority] ?? 9)
      if (sortBy === 'updated') return b.updatedAt.localeCompare(a.updatedAt)
      return a.sortOrder - b.sortOrder
    })
  }, [tasks, statusFilter, priorityFilter, assigneeFilter, teamFilter, typeFilter, onlyBlocked, query, sortBy])

  const grouped = useMemo(() => {
    if (groupBy === 'none') return [{ key: 'all', label: '', items: filtered }]
    const map = new Map<string, ProjectTaskDTO[]>()
    for (const t of filtered) {
      let label: string
      if (groupBy === 'status') label = getLabel(TASK_STATUS_LABELS, t.status, i18n.language)
      else if (groupBy === 'priority') label = getLabel(PRIORITY_LABELS, t.priority, i18n.language)
      else if (groupBy === 'assignee') label = t.assigneeNames[0] ?? (isFa ? 'بدون مسئول' : 'Unassigned')
      else if (groupBy === 'reviewer') label = t.reviewerName ?? (isFa ? 'بدون بازبین' : 'No reviewer')
      else if (groupBy === 'team') label = t.teamName ?? (isFa ? 'بدون تیم' : 'No team')
      else if (groupBy === 'phase') label = t.phaseTitle ?? (isFa ? 'بدون فاز' : 'No phase')
      else if (groupBy === 'workPackage') label = t.workPackageTitle ?? (isFa ? 'بدون بسته کاری' : 'No work package')
      else label = getLabel(DATA_TASK_TYPE_LABELS, t.taskType, i18n.language)
      const list = map.get(label) ?? []
      list.push(t)
      map.set(label, list)
    }
    return [...map.entries()].map(([label, items]) => ({ key: label, label, items }))
  }, [filtered, groupBy, i18n.language, isFa])

  const refresh = () => {
    invalidateProjectAndPersonalQueries(queryClient)
    setActionError(null)
  }

  const createMut = useMutation({
    mutationFn: (title: string) =>
      createProjectTask(projectId, {
        title,
        phaseId: wbs?.phases[0]?.id ?? null,
      }),
    onSuccess: () => {
      setQuickTitle('')
      refresh()
      onToast(isFa ? 'فعالیت جدید ثبت شد.' : 'Task created.')
    },
    onError: (err: unknown) => setActionError(err instanceof Error ? err.message : 'Error'),
  })

  const inlineStatusMut = useMutation({
    mutationFn: ({ taskId, status }: { taskId: string; status: string }) =>
      transitionProjectTask(taskId, { status }),
    onSuccess: () => {
      refresh()
      onToast(isFa ? 'وضعیت به‌روزرسانی شد.' : 'Status updated.')
    },
    onError: (err: unknown) => setActionError(err instanceof Error ? err.message : 'Error'),
  })

  const inlinePriorityMut = useMutation({
    mutationFn: ({ taskId, priority }: { taskId: string; priority: string }) =>
      updateProjectTask(taskId, { priority }),
    onSuccess: refresh,
    onError: (err: unknown) => setActionError(err instanceof Error ? err.message : 'Error'),
  })

  const bulkMut = useMutation({
    mutationFn: () =>
      bulkUpdateProjectTasks([...selectedIds], { kind: 'status', status: bulkStatus }),
    onSuccess: (res) => {
      refresh()
      setSelectedIds(new Set())
      setBulkResult(
        isFa
          ? `${formatCount(res.succeeded.length, i18n.language)} مورد به‌روزرسانی شد${res.rejected.length > 0 ? ` و ${formatCount(res.rejected.length, i18n.language)} مورد به دلیل قواعد چرخه کار رد شد.` : '.'}`
          : `${res.succeeded.length} updated${res.rejected.length > 0 ? `, ${res.rejected.length} rejected by lifecycle rules.` : '.'}`,
      )
    },
    onError: (err: unknown) => setActionError(err instanceof Error ? err.message : 'Error'),
  })

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const toggleAllVisible = () => {
    if (selectedIds.size === filtered.length && filtered.length > 0) setSelectedIds(new Set())
    else setSelectedIds(new Set(filtered.map((t) => t.id)))
  }

  const toggleGroup = (key: string) => {
    setCollapsedGroups((prev) => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }

  const hasFilters = Boolean(
    query || statusFilter !== 'all' || priorityFilter !== 'all' || assigneeFilter !== 'all' || teamFilter !== 'all' || typeFilter !== 'all' || onlyBlocked,
  )

  const handleQuickAdd = (e: FormEvent) => {
    e.preventDefault()
    if (!quickTitle.trim() || createMut.isPending) return
    createMut.mutate(quickTitle.trim())
  }

  return (
    <div className="pv2-list">
      <div className="pv2-toolbar">
        <div className="pv2-search-box">
          <Search size={15} aria-hidden="true" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={isFa ? 'جستجو در کد، عنوان، مسئول یا بسته کاری…' : 'Search tasks…'}
          />
        </div>

        <select aria-label={isFa ? 'فیلتر وضعیت' : 'Status filter'} value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
          <option value="all">{isFa ? 'همه وضعیت‌ها' : 'All statuses'}</option>
          {TASK_STATUS_ORDER.map((st) => (
            <option key={st} value={st}>{getLabel(TASK_STATUS_LABELS, st, i18n.language)}</option>
          ))}
        </select>

        <select aria-label={isFa ? 'فیلتر اولویت' : 'Priority filter'} value={priorityFilter} onChange={(e) => setPriorityFilter(e.target.value)}>
          <option value="all">{isFa ? 'همه اولویت‌ها' : 'All priorities'}</option>
          <option value="high">{getLabel(PRIORITY_LABELS, 'high', i18n.language)}</option>
          <option value="medium">{getLabel(PRIORITY_LABELS, 'medium', i18n.language)}</option>
          <option value="low">{getLabel(PRIORITY_LABELS, 'low', i18n.language)}</option>
        </select>

        <select aria-label={isFa ? 'فیلتر مسئول' : 'Assignee filter'} value={assigneeFilter} onChange={(e) => setAssigneeFilter(e.target.value)}>
          <option value="all">{isFa ? 'همه مسئولین' : 'All assignees'}</option>
          {users.map((u) => (
            <option key={u.id} value={u.id}>{u.displayName}</option>
          ))}
        </select>

        <select aria-label={isFa ? 'فیلتر تیم' : 'Team filter'} value={teamFilter} onChange={(e) => setTeamFilter(e.target.value)}>
          <option value="all">{isFa ? 'همه تیم‌ها' : 'All teams'}</option>
          {teams.map((tm) => (
            <option key={tm.id} value={tm.id}>{tm.name}</option>
          ))}
        </select>

        <select aria-label={isFa ? 'فیلتر نوع' : 'Type filter'} value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)}>
          <option value="all">{isFa ? 'همه انواع' : 'All types'}</option>
          {Object.keys(DATA_TASK_TYPE_LABELS).map((k) => (
            <option key={k} value={k}>{getLabel(DATA_TASK_TYPE_LABELS, k, i18n.language)}</option>
          ))}
        </select>

        <label className="pv2-check-item">
          <input type="checkbox" checked={onlyBlocked} onChange={(e) => setOnlyBlocked(e.target.checked)} />
          <span>{isFa ? 'فقط مسدود' : 'Blocked only'}</span>
        </label>

        {hasFilters && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => {
              setQuery('')
              setStatusFilter('all')
              setPriorityFilter('all')
              setAssigneeFilter('all')
              setTeamFilter('all')
              setTypeFilter('all')
              setOnlyBlocked(false)
            }}
          >
            <X size={14} />
            <span>{isFa ? 'پاک‌سازی' : 'Clear'}</span>
          </Button>
        )}
      </div>

      <div className="pv2-view-bar">
        <div className="pv2-inline-actions">
          <select aria-label={isFa ? 'گروه‌بندی' : 'Group by'} value={groupBy} onChange={(e) => setGroupBy(e.target.value as ListGroupBy)}>
            <option value="none">{isFa ? 'بدون گروه‌بندی' : 'No grouping'}</option>
            <option value="status">{isFa ? 'گروه: وضعیت' : 'Group: Status'}</option>
            <option value="priority">{isFa ? 'گروه: اولویت' : 'Group: Priority'}</option>
            <option value="assignee">{isFa ? 'گروه: مسئول' : 'Group: Assignee'}</option>
            <option value="reviewer">{isFa ? 'گروه: بازبین' : 'Group: Reviewer'}</option>
            <option value="team">{isFa ? 'گروه: تیم' : 'Group: Team'}</option>
            <option value="phase">{isFa ? 'گروه: فاز' : 'Group: Phase'}</option>
            <option value="workPackage">{isFa ? 'گروه: بسته کاری' : 'Group: Work package'}</option>
            <option value="taskType">{isFa ? 'گروه: نوع فعالیت' : 'Group: Task type'}</option>
          </select>

          <select aria-label={isFa ? 'مرتب‌سازی' : 'Sort by'} value={sortBy} onChange={(e) => setSortBy(e.target.value as typeof sortBy)}>
            <option value="order">{isFa ? 'ترتیب ساختاری' : 'WBS order'}</option>
            <option value="due">{isFa ? 'موعد' : 'Due date'}</option>
            <option value="priority">{isFa ? 'اولویت' : 'Priority'}</option>
            <option value="updated">{isFa ? 'آخرین تغییر' : 'Updated'}</option>
            <option value="title">{isFa ? 'عنوان' : 'Title'}</option>
          </select>

          <button type="button" className="pv2-icon-btn" onClick={() => setDensity((d) => (d === 'compact' ? 'comfortable' : 'compact'))}>
            <SlidersHorizontal size={14} />
            <span>{density === 'compact' ? (isFa ? 'فشرده' : 'Compact') : (isFa ? 'معمولی' : 'Comfort')}</span>
          </button>

          <div className="pv2-col-menu-wrap">
            <button type="button" className="pv2-icon-btn" onClick={() => setShowCols((v) => !v)}>
              <Columns3 size={14} />
              <span>{isFa ? 'ستون‌ها' : 'Columns'}</span>
            </button>
            {showCols && (
              <div className="pv2-col-popover">
                {Object.entries(cols).map(([k, val]) => (
                  <label key={k} className="pv2-check-item">
                    <input
                      type="checkbox"
                      checked={val}
                      onChange={() => setCols((prev) => ({ ...prev, [k]: !prev[k as keyof typeof prev] }))}
                    />
                    <span>{k}</span>
                  </label>
                ))}
              </div>
            )}
          </div>
        </div>

        <span className="pv2-count-text">
          {formatCount(filtered.length, i18n.language)} / {formatCount(tasks.length, i18n.language)}
        </span>
      </div>

      {canEdit && (
        <form onSubmit={handleQuickAdd} className="pv2-quick-bar">
          <input
            type="text"
            value={quickTitle}
            onChange={(e) => setQuickTitle(e.target.value)}
            placeholder={isFa ? 'افزودن سریع فعالیت جدید به پروژه…' : 'Quick-add a task…'}
          />
          <Button type="submit" variant="secondary" size="sm" disabled={createMut.isPending || !quickTitle.trim()}>
            <Plus size={14} />
            <span>{isFa ? 'ثبت سریع' : 'Add'}</span>
          </Button>
        </form>
      )}

      {selectedIds.size > 0 && canEdit && (
        <div className="pv2-bulk-bar" role="region" aria-label={isFa ? 'عملیات گروهی' : 'Bulk actions'}>
          <span>
            {isFa
              ? `${formatCount(selectedIds.size, i18n.language)} فعالیت انتخاب شده`
              : `${selectedIds.size} selected`}
          </span>
          <select value={bulkStatus} onChange={(e) => setBulkStatus(e.target.value)}>
            {TASK_STATUS_ORDER.map((st) => (
              <option key={st} value={st}>{getLabel(TASK_STATUS_LABELS, st, i18n.language)}</option>
            ))}
          </select>
          <Button type="button" variant="default" size="sm" disabled={bulkMut.isPending} onClick={() => bulkMut.mutate()}>
            {isFa ? 'تغییر وضعیت گروهی' : 'Apply status'}
          </Button>
          <Button type="button" variant="ghost" size="sm" onClick={() => setSelectedIds(new Set())}>
            {isFa ? 'لغو انتخاب' : 'Clear'}
          </Button>
        </div>
      )}

      {bulkResult && <p className="pv2-info-banner" role="status">{bulkResult}</p>}
      {actionError && <p className="pv2-inline-error" role="alert">{actionError}</p>}

      {filtered.length === 0 ? (
        <EmptyPlate
          title={hasFilters ? (isFa ? 'فعالیتی با فیلتر فعلی پیدا نشد' : 'No tasks match filters') : (isFa ? 'هنوز فعالیتی در این پروژه ثبت نشده است' : 'No tasks in this project yet')}
          description={hasFilters ? (isFa ? 'فیلترها را پاک کنید تا همه فعالیت‌ها دیده شوند.' : 'Clear filters to view all tasks.') : (isFa ? 'از نوار بالا نخستین فعالیت را بسازید.' : 'Use the quick-add bar above to create one.')}
        />
      ) : (
        <div className={`pv2-table-wrap ${density === 'compact' ? 'is-compact' : ''}`}>
          <table className="entity-table pv2-table">
            <thead>
              <tr>
                {canEdit && (
                  <th className="pv2-col-check">
                    <input
                      type="checkbox"
                      checked={filtered.length > 0 && selectedIds.size === filtered.length}
                      onChange={toggleAllVisible}
                      aria-label={isFa ? 'انتخاب همه' : 'Select all'}
                    />
                  </th>
                )}
                <th>{isFa ? 'کد و عنوان' : 'Code & title'}</th>
                <th>{isFa ? 'وضعیت' : 'Status'}</th>
                <th>{isFa ? 'اولویت' : 'Priority'}</th>
                {cols.type && <th>{isFa ? 'نوع' : 'Type'}</th>}
                {cols.assignee && <th>{isFa ? 'مسئول' : 'Assignee'}</th>}
                {cols.reviewer && <th>{isFa ? 'بازبین' : 'Reviewer'}</th>}
                {cols.team && <th>{isFa ? 'تیم' : 'Team'}</th>}
                {cols.workPackage && <th>{isFa ? 'بسته کاری' : 'Work package'}</th>}
                {cols.estimate && <th>{isFa ? 'برآورد (ساعت)' : 'Est. (h)'}</th>}
                {cols.due && <th>{isFa ? 'موعد' : 'Due'}</th>}
                {cols.refs && <th>{isFa ? 'ارجاع' : 'Refs'}</th>}
              </tr>
            </thead>
            {grouped.map((g) => {
              const isOpen = !collapsedGroups.has(g.key)
              return (
                <tbody key={g.key}>
                  {groupBy !== 'none' && (
                    <tr className="pv2-table-group-row">
                      <td colSpan={12}>
                        <button type="button" className="pv2-disclosure-btn" onClick={() => toggleGroup(g.key)}>
                          {isOpen ? <ChevronDown size={14} /> : isFa ? <ChevronLeft size={14} /> : <ChevronRight size={14} />}
                          <strong>{g.label}</strong>
                          <span className="pv2-subtext">({formatCount(g.items.length, i18n.language)})</span>
                        </button>
                      </td>
                    </tr>
                  )}
                  {isOpen &&
                    g.items.map((t) => (
                      <tr key={t.id} className={t.isOverdue ? 'pv2-row-overdue' : undefined}>
                        {canEdit && (
                          <td className="pv2-col-check">
                            <input
                              type="checkbox"
                              checked={selectedIds.has(t.id)}
                              onChange={() => toggleSelect(t.id)}
                              aria-label={t.code}
                            />
                          </td>
                        )}
                        <td>
                          <button type="button" className="pv2-task-row-btn" onClick={() => onSelectTask(t.id)}>
                            <span className="pv2-code">{t.code}</span>
                            <span className="pv2-task-title-cell">{t.title}</span>
                          </button>
                          {t.blockerState === 'open' && (
                            <span className="pv2-attn-text"> · {isFa ? 'مسدود' : 'Blocked'}</span>
                          )}
                        </td>
                        <td>
                          {t.canEdit ? (
                            <select
                              aria-label={`${t.code} status`}
                              className={`pv2-inline-select pv2-st-${t.status}`}
                              value={t.status}
                              onChange={(e) => inlineStatusMut.mutate({ taskId: t.id, status: e.target.value })}
                            >
                              {TASK_STATUS_ORDER.map((st) => (
                                <option key={st} value={st}>{getLabel(TASK_STATUS_LABELS, st, i18n.language)}</option>
                              ))}
                            </select>
                          ) : (
                            <span className={`pv2-status-text pv2-st-${t.status}`}>
                              {getLabel(TASK_STATUS_LABELS, t.status, i18n.language)}
                            </span>
                          )}
                        </td>
                        <td>
                          {t.canEdit ? (
                            <select
                              aria-label={`${t.code} priority`}
                              className="pv2-inline-select"
                              value={t.priority}
                              onChange={(e) => inlinePriorityMut.mutate({ taskId: t.id, priority: e.target.value })}
                            >
                              <option value="low">{getLabel(PRIORITY_LABELS, 'low', i18n.language)}</option>
                              <option value="medium">{getLabel(PRIORITY_LABELS, 'medium', i18n.language)}</option>
                              <option value="high">{getLabel(PRIORITY_LABELS, 'high', i18n.language)}</option>
                            </select>
                          ) : (
                            getLabel(PRIORITY_LABELS, t.priority, i18n.language)
                          )}
                        </td>
                        {cols.type && <td className="pv2-subtext">{getLabel(DATA_TASK_TYPE_LABELS, t.taskType, i18n.language)}</td>}
                        {cols.assignee && <td>{t.assigneeNames.join('، ') || '—'}</td>}
                        {cols.reviewer && <td>{t.reviewerName ?? '—'}</td>}
                        {cols.team && <td>{t.teamName ?? '—'}</td>}
                        {cols.workPackage && <td className="pv2-subtext">{t.workPackageTitle ?? '—'}</td>}
                        {cols.estimate && (
                          <td className="pv2-num">
                            {t.estimatedHours === null ? '—' : formatCount(t.estimatedHours, i18n.language)}
                          </td>
                        )}
                        {cols.due && (
                          <td className={`pv2-num ${t.isOverdue ? 'pv2-attn-text' : ''}`}>
                            {t.dueAt ? formatDateForCalendar(t.dueAt.slice(0, 10), cal, i18n.language, 'short') : '—'}
                          </td>
                        )}
                        {cols.refs && (
                          <td className="pv2-num">
                            {t.entityRefs.length > 0 ? formatCount(t.entityRefs.length, i18n.language) : '—'}
                          </td>
                        )}
                      </tr>
                    ))}
                </tbody>
              )
            })}
          </table>
        </div>
      )}
    </div>
  )
}
