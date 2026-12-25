import { useMemo, useRef, useState, type DragEvent, type FormEvent } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ChevronLeft, ChevronRight, Link2, Plus } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Button } from '../../shared/ui/Button'
import { formatCount } from '../../shared/format'
import { formatDateForCalendar } from '../../shared/calendar/jalali'
import {
  createProjectTask,
  invalidateProjectAndPersonalQueries,
  transitionProjectTask,
  type ProjectTaskDTO,
} from './project-api'
import { getLabel, KANBAN_COLUMNS, PRIORITY_LABELS, TASK_STATUS_LABELS } from './projectLabels'

type SwimlaneKey = 'none' | 'assignee' | 'phase' | 'team' | 'workPackage'

interface ProjectKanbanViewProps {
  projectId: string
  tasks: ProjectTaskDTO[]
  canEdit: boolean
  onSelectTask: (taskId: string) => void
  onToast: (msg: string) => void
}

export function ProjectKanbanView({
  projectId,
  tasks,
  canEdit,
  onSelectTask,
  onToast,
}: ProjectKanbanViewProps) {
  const { i18n } = useTranslation()
  const isFa = !i18n.language.startsWith('en')
  const cal = isFa ? 'jalali' : 'gregorian'
  const queryClient = useQueryClient()
  const scrollRef = useRef<HTMLDivElement>(null)

  const [swimlane, setSwimlane] = useState<SwimlaneKey>('none')
  const [onlyBlocked, setOnlyBlocked] = useState(false)
  const [collapsedCols, setCollapsedCols] = useState<Set<string>>(() => new Set())
  const [draggingId, setDraggingId] = useState<string | null>(null)
  const [dropCol, setDropCol] = useState<string | null>(null)
  const [optimisticStatus, setOptimisticStatus] = useState<Record<string, string>>({})
  const [boardError, setBoardError] = useState<string | null>(null)
  const [quickCol, setQuickCol] = useState<string | null>(null)
  const [quickTitle, setQuickTitle] = useState('')

  const effectiveTasks = useMemo(
    () =>
      tasks
        .filter((t) => t.status !== 'cancelled')
        .filter((t) => !onlyBlocked || t.status === 'blocked' || t.blockerState === 'open')
        .map((t) => ({
          ...t,
          status: (optimisticStatus[t.id] ?? t.status) as ProjectTaskDTO['status'],
        })),
    [tasks, onlyBlocked, optimisticStatus],
  )

  const lanes = useMemo(() => {
    if (swimlane === 'none') return [{ key: 'all', label: '', items: effectiveTasks }]
    const map = new Map<string, ProjectTaskDTO[]>()
    for (const t of effectiveTasks) {
      let label: string
      if (swimlane === 'assignee') label = t.assigneeNames[0] ?? (isFa ? 'بدون مسئول' : 'Unassigned')
      else if (swimlane === 'phase') label = t.phaseTitle ?? (isFa ? 'بدون فاز' : 'No phase')
      else if (swimlane === 'team') label = t.teamName ?? (isFa ? 'بدون تیم' : 'No team')
      else label = t.workPackageTitle ?? (isFa ? 'بدون بسته کاری' : 'No work package')
      const arr = map.get(label) ?? []
      arr.push(t)
      map.set(label, arr)
    }
    return [...map.entries()].map(([label, items]) => ({ key: label, label, items }))
  }, [effectiveTasks, swimlane, isFa])

  const moveMut = useMutation({
    mutationFn: ({ taskId, status }: { taskId: string; status: string }) =>
      transitionProjectTask(taskId, { status }),
    onMutate: ({ taskId, status }) => {
      setBoardError(null)
      setOptimisticStatus((prev) => ({ ...prev, [taskId]: status }))
    },
    onSuccess: () => {
      invalidateProjectAndPersonalQueries(queryClient)
      onToast(isFa ? 'فعالیت جابه‌جا شد.' : 'Task moved.')
    },
    onError: (err: unknown, vars) => {
      // Optimistic rollback on failed command
      setOptimisticStatus((prev) => {
        const next = { ...prev }
        delete next[vars.taskId]
        return next
      })
      setBoardError(
        err instanceof Error
          ? err.message
          : isFa ? 'این جابه‌جایی مجاز نبود و وضعیت قبلی بازیابی شد.' : 'Move rejected; previous state restored.',
      )
    },
    onSettled: (_d, _e, vars) => {
      setOptimisticStatus((prev) => {
        const next = { ...prev }
        delete next[vars.taskId]
        return next
      })
    },
  })

  const createMut = useMutation({
    mutationFn: ({ col, title }: { col: string; title: string }) =>
      createProjectTask(projectId, { title, status: col }),
    onSuccess: () => {
      setQuickCol(null)
      setQuickTitle('')
      invalidateProjectAndPersonalQueries(queryClient)
      onToast(isFa ? 'فعالیت ایجاد شد.' : 'Task created.')
    },
    onError: (err: unknown) => setBoardError(err instanceof Error ? err.message : 'Error'),
  })

  const handleDragStart = (e: DragEvent, task: ProjectTaskDTO) => {
    setDraggingId(task.id)
    e.dataTransfer.effectAllowed = 'move'
    e.dataTransfer.setData('text/plain', task.id)
  }

  const handleDragOverCol = (e: DragEvent, col: string) => {
    e.preventDefault()
    e.dataTransfer.dropEffect = 'move'
    if (dropCol !== col) setDropCol(col)

    // Gentle edge auto-scroll
    const container = scrollRef.current
    if (container) {
      const rect = container.getBoundingClientRect()
      if (e.clientX < rect.left + 64) container.scrollLeft -= 12
      else if (e.clientX > rect.right - 64) container.scrollLeft += 12
    }
  }

  const handleDropCol = (e: DragEvent, col: string) => {
    e.preventDefault()
    const taskId = e.dataTransfer.getData('text/plain') || draggingId
    setDraggingId(null)
    setDropCol(null)
    if (!taskId) return
    const task = tasks.find((t) => t.id === taskId)
    if (!task || task.status === col) return
    moveMut.mutate({ taskId, status: col })
  }

  const toggleCol = (col: string) => {
    setCollapsedCols((prev) => {
      const next = new Set(prev)
      if (next.has(col)) next.delete(col)
      else next.add(col)
      return next
    })
  }

  const handleQuickSubmit = (e: FormEvent, col: string) => {
    e.preventDefault()
    if (!quickTitle.trim() || createMut.isPending) return
    createMut.mutate({ col, title: quickTitle.trim() })
  }

  const allCols = [...KANBAN_COLUMNS, 'blocked'] as const

  return (
    <div className="pv2-kanban-shell">
      <div className="pv2-view-bar">
        <div className="pv2-inline-actions">
          <select aria-label={isFa ? 'تفکیک ردیف‌ها (Swimlane)' : 'Swimlane'} value={swimlane} onChange={(e) => setSwimlane(e.target.value as SwimlaneKey)}>
            <option value="none">{isFa ? 'بدون تفکیک ردیف' : 'No swimlanes'}</option>
            <option value="assignee">{isFa ? 'ردیف: مسئول' : 'Lane: Assignee'}</option>
            <option value="phase">{isFa ? 'ردیف: فاز' : 'Lane: Phase'}</option>
            <option value="team">{isFa ? 'ردیف: تیم' : 'Lane: Team'}</option>
            <option value="workPackage">{isFa ? 'ردیف: بسته کاری' : 'Lane: Work package'}</option>
          </select>

          <label className="pv2-check-item">
            <input type="checkbox" checked={onlyBlocked} onChange={(e) => setOnlyBlocked(e.target.checked)} />
            <span>{isFa ? 'فقط موارد مسدود' : 'Blocked only'}</span>
          </label>
        </div>

        <span className="pv2-subtext">
          {isFa ? 'کشیدن و رها کردن یا استفاده از منوی «انتقال» در هر کارت فعال است.' : 'Drag cards or use each card’s Move menu.'}
        </span>
      </div>

      {boardError && (
        <div className="pv2-inline-error" role="alert">
          {boardError}
        </div>
      )}

      <div ref={scrollRef} className="pv2-kanban-scroll">
        {lanes.map((lane) => (
          <section key={lane.key} className="pv2-kanban-lane">
            {swimlane !== 'none' && <h3 className="pv2-lane-title">{lane.label}</h3>}
            <div className="pv2-kanban-grid">
              {allCols.map((col) => {
                const colItems = lane.items.filter((t) => t.status === col)
                const isCollapsed = collapsedCols.has(col)
                return (
                  <div
                    key={col}
                    className={`pv2-kanban-col ${isCollapsed ? 'is-collapsed' : ''} ${dropCol === col ? 'is-drop-target' : ''}`}
                    onDragOver={(e) => handleDragOverCol(e, col)}
                    onDragLeave={() => setDropCol(null)}
                    onDrop={(e) => handleDropCol(e, col)}
                    data-testid={`kanban-col-${col}`}
                  >
                    <header className="pv2-kanban-col-head">
                      <button type="button" className="pv2-disclosure-btn" onClick={() => toggleCol(col)} aria-label={getLabel(TASK_STATUS_LABELS, col, i18n.language)}>
                        {isCollapsed ? (isFa ? <ChevronLeft size={14} /> : <ChevronRight size={14} />) : null}
                        <span className="pv2-kanban-col-title">{getLabel(TASK_STATUS_LABELS, col, i18n.language)}</span>
                      </button>
                      <span className="pv2-subtext">{formatCount(colItems.length, i18n.language)}</span>
                      {canEdit && !isCollapsed && col !== 'blocked' && (
                        <button
                          type="button"
                          className="pv2-col-add-btn"
                          onClick={() => {
                            setQuickCol(col)
                            setQuickTitle('')
                          }}
                          title={isFa ? 'افزودن کارت' : 'Add card'}
                        >
                          <Plus size={14} />
                        </button>
                      )}
                    </header>

                    {!isCollapsed && (
                      <div className="pv2-kanban-cards">
                        {quickCol === col && lane.key === lanes[0].key && (
                          <form onSubmit={(e) => handleQuickSubmit(e, col)} className="pv2-kanban-quick">
                            <input
                              type="text"
                              autoFocus
                              value={quickTitle}
                              onChange={(e) => setQuickTitle(e.target.value)}
                              placeholder={isFa ? 'عنوان فعالیت…' : 'Task title…'}
                            />
                            <div className="pv2-inline-actions">
                              <Button type="submit" variant="default" size="sm">{isFa ? 'ثبت' : 'Add'}</Button>
                              <Button type="button" variant="ghost" size="sm" onClick={() => setQuickCol(null)}>{isFa ? 'لغو' : 'Cancel'}</Button>
                            </div>
                          </form>
                        )}

                        {colItems.map((card) => (
                          <article
                            key={card.id}
                            className={`pv2-kanban-card ${draggingId === card.id ? 'is-dragging' : ''} ${card.blockerState === 'open' ? 'is-blocked' : ''}`}
                            draggable={card.canEdit}
                            onDragStart={(e) => handleDragStart(e, card)}
                            onDragEnd={() => {
                              setDraggingId(null)
                              setDropCol(null)
                            }}
                          >
                            <div className="pv2-card-top">
                              <span className="pv2-code">{card.code}</span>
                              <span className="pv2-subtext">{getLabel(PRIORITY_LABELS, card.priority, i18n.language)}</span>
                            </div>
                            <button type="button" className="pv2-card-title" onClick={() => onSelectTask(card.id)}>
                              {card.title}
                            </button>
                            <div className="pv2-card-meta">
                              <span>{card.assigneeNames[0] ?? (isFa ? 'بدون مسئول' : 'Unassigned')}</span>
                              {card.dueAt && (
                                <span className={card.isOverdue ? 'pv2-attn-text' : undefined}>
                                  {formatDateForCalendar(card.dueAt.slice(0, 10), cal, i18n.language, 'short')}
                                </span>
                              )}
                            </div>
                            {(card.blockerState === 'open' || card.entityRefs.length > 0 || card.canEdit) && (
                              <div className="pv2-card-foot">
                                <span className="pv2-inline-actions">
                                  {card.blockerState === 'open' && <AlertTriangle size={13} className="pv2-attn-text" />}
                                  {card.entityRefs.length > 0 && (
                                    <span className="pv2-subtext">
                                      <Link2 size={12} /> {formatCount(card.entityRefs.length, i18n.language)}
                                    </span>
                                  )}
                                </span>
                                {card.canEdit && (
                                  <select
                                    aria-label={isFa ? `انتقال ${card.code}` : `Move ${card.code}`}
                                    className="pv2-move-select"
                                    value={card.status}
                                    onChange={(e) => {
                                      if (e.target.value !== card.status) {
                                        moveMut.mutate({ taskId: card.id, status: e.target.value })
                                      }
                                    }}
                                  >
                                    {allCols.map((target) => (
                                      <option key={target} value={target}>
                                        {getLabel(TASK_STATUS_LABELS, target, i18n.language)}
                                      </option>
                                    ))}
                                  </select>
                                )}
                              </div>
                            )}
                          </article>
                        ))}
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          </section>
        ))}
      </div>
    </div>
  )
}
