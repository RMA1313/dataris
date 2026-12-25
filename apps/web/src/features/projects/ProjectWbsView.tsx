import { useState, type FormEvent } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Archive,
  ArrowDown,
  ArrowUp,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  FolderPlus,
  Layers,
  Plus,
  Search,
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Button } from '../../shared/ui/Button'
import { EmptyPlate } from '../../shared/ui/StateViews'
import { formatCount } from '../../shared/format'
import {
  archiveProjectPhase,
  archiveProjectWorkPackage,
  createProjectPhase,
  createProjectTask,
  createProjectWorkPackage,
  invalidateProjectAndPersonalQueries,
  matchesMultiWordSearch,
  reorderProjectTasks,
  updateProjectPhase,
  updateProjectTask,
  type ProjectTaskDTO,
  type ProjectTaskWithSubsDTO,
  type ProjectWbsDTO,
} from './project-api'
import { getLabel, PRIORITY_LABELS, TASK_STATUS_LABELS } from './projectLabels'

interface ProjectWbsViewProps {
  projectId: string
  wbs: ProjectWbsDTO
  canEdit: boolean
  onSelectTask: (taskId: string) => void
  onToast: (msg: string) => void
}

export function ProjectWbsView({
  projectId,
  wbs,
  canEdit,
  onSelectTask,
  onToast,
}: ProjectWbsViewProps) {
  const { i18n } = useTranslation()
  const isFa = !i18n.language.startsWith('en')
  const queryClient = useQueryClient()

  const [collapsed, setCollapsed] = useState<Set<string>>(() => new Set())
  const [search, setSearch] = useState('')
  const [newPhaseTitle, setNewPhaseTitle] = useState('')
  const [newWpPhaseId, setNewWpPhaseId] = useState<string | null>(null)
  const [newWpTitle, setNewWpTitle] = useState('')
  const [quickTaskTarget, setQuickTaskTarget] = useState<{
    phaseId: string | null
    workPackageId: string | null
    parentTaskId: string | null
  } | null>(null)
  const [quickTaskTitle, setQuickTaskTitle] = useState('')
  const [wbsError, setWbsError] = useState<string | null>(null)

  const toggle = (key: string) => {
    setCollapsed((prev) => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }

  const refresh = () => {
    invalidateProjectAndPersonalQueries(queryClient)
    setWbsError(null)
  }

  const phaseCreate = useMutation({
    mutationFn: (title: string) => createProjectPhase(projectId, { title }),
    onSuccess: () => {
      setNewPhaseTitle('')
      refresh()
      onToast(isFa ? 'فاز جدید اضافه شد.' : 'Phase added.')
    },
    onError: (err: unknown) => setWbsError(err instanceof Error ? err.message : 'Error'),
  })

  const wpCreate = useMutation({
    mutationFn: (payload: { title: string; phaseId: string | null }) =>
      createProjectWorkPackage(projectId, payload),
    onSuccess: () => {
      setNewWpTitle('')
      setNewWpPhaseId(null)
      refresh()
      onToast(isFa ? 'بسته کاری ایجاد شد.' : 'Work package added.')
    },
    onError: (err: unknown) => setWbsError(err instanceof Error ? err.message : 'Error'),
  })

  const taskCreate = useMutation({
    mutationFn: (payload: Record<string, unknown>) => createProjectTask(projectId, payload),
    onSuccess: () => {
      setQuickTaskTitle('')
      setQuickTaskTarget(null)
      refresh()
      onToast(isFa ? 'فعالیت جدید ثبت شد.' : 'Task added.')
    },
    onError: (err: unknown) => setWbsError(err instanceof Error ? err.message : 'Error'),
  })

  const movePhase = useMutation({
    mutationFn: async ({ idx, dir }: { idx: number; dir: -1 | 1 }) => {
      const targetIdx = idx + dir
      if (targetIdx < 0 || targetIdx >= wbs.phases.length) return
      const a = wbs.phases[idx]
      const b = wbs.phases[targetIdx]
      await updateProjectPhase(a.id, { sortOrder: b.sortOrder })
      await updateProjectPhase(b.id, { sortOrder: a.sortOrder })
    },
    onSuccess: refresh,
    onError: (err: unknown) => setWbsError(err instanceof Error ? err.message : 'Error'),
  })

  const moveTaskSibling = useMutation({
    mutationFn: async ({ list, idx, dir }: { list: ProjectTaskDTO[]; idx: number; dir: -1 | 1 }) => {
      const targetIdx = idx + dir
      if (targetIdx < 0 || targetIdx >= list.length) return
      const next = [...list]
      const [item] = next.splice(idx, 1)
      next.splice(targetIdx, 0, item)
      await reorderProjectTasks(projectId, next.map((t) => t.id))
    },
    onSuccess: refresh,
    onError: (err: unknown) => setWbsError(err instanceof Error ? err.message : 'Error'),
  })

  const reassignTask = useMutation({
    mutationFn: ({ taskId, phaseId, workPackageId }: { taskId: string; phaseId: string | null; workPackageId: string | null }) =>
      updateProjectTask(taskId, { phaseId, workPackageId }),
    onSuccess: () => {
      refresh()
      onToast(isFa ? 'فعالیت منتقل شد.' : 'Task moved.')
    },
    onError: (err: unknown) => setWbsError(err instanceof Error ? err.message : 'Error'),
  })

  const archivePhaseMut = useMutation({
    mutationFn: (phaseId: string) => archiveProjectPhase(phaseId),
    onSuccess: () => {
      refresh()
      onToast(isFa ? 'فاز آرشیو شد.' : 'Phase archived.')
    },
    onError: (err: unknown) => setWbsError(err instanceof Error ? err.message : 'Error'),
  })

  const archiveWpMut = useMutation({
    mutationFn: (wpId: string) => archiveProjectWorkPackage(wpId),
    onSuccess: () => {
      refresh()
      onToast(isFa ? 'بسته کاری آرشیو شد.' : 'Work package archived.')
    },
    onError: (err: unknown) => setWbsError(err instanceof Error ? err.message : 'Error'),
  })

  const matches = (t: ProjectTaskDTO) =>
    !search.trim() || matchesMultiWordSearch(`${t.code} ${t.title} ${t.assigneeNames.join(' ')}`, search)

  const filterTaskList = (tasks: ProjectTaskWithSubsDTO[]) =>
    tasks.filter((t) => matches(t) || t.subtasks.some(matches))

  const handlePhaseSubmit = (e: FormEvent) => {
    e.preventDefault()
    if (!newPhaseTitle.trim() || phaseCreate.isPending) return
    phaseCreate.mutate(newPhaseTitle.trim())
  }

  const handleTaskSubmit = (e: FormEvent) => {
    e.preventDefault()
    if (!quickTaskTarget || !quickTaskTitle.trim() || taskCreate.isPending) return
    taskCreate.mutate({
      title: quickTaskTitle.trim(),
      phaseId: quickTaskTarget.phaseId,
      workPackageId: quickTaskTarget.workPackageId,
      parentTaskId: quickTaskTarget.parentTaskId,
    })
  }

  const renderTaskRow = (
    task: ProjectTaskWithSubsDTO,
    siblings: ProjectTaskWithSubsDTO[],
    idx: number,
  ) => {
    const subKey = `sub:${task.id}`
    const subOpen = !collapsed.has(subKey)
    const hasSubs = task.subtasks.length > 0
    return (
      <div key={task.id} className="pv2-wbs-task-group">
        <div className="pv2-wbs-row pv2-wbs-task">
          <div className="pv2-wbs-cell-main">
            {hasSubs ? (
              <button
                type="button"
                className="pv2-disclosure-btn"
                onClick={() => toggle(subKey)}
                aria-expanded={subOpen}
                aria-label={isFa ? 'نمایش زیرفعالیت‌ها' : 'Toggle subtasks'}
              >
                {subOpen ? <ChevronDown size={14} /> : isFa ? <ChevronLeft size={14} /> : <ChevronRight size={14} />}
              </button>
            ) : (
              <span className="pv2-disclosure-spacer" />
            )}
            <span className="pv2-code">{task.code}</span>
            <button type="button" className="pv2-wbs-task-title" onClick={() => onSelectTask(task.id)}>
              {task.title}
            </button>
            {hasSubs && (
              <span className="pv2-subtext">
                ({formatCount(task.completedSubtaskCount, i18n.language)}/{formatCount(task.subtaskCount, i18n.language)})
              </span>
            )}
          </div>
          <div className="pv2-wbs-cell-meta">
            <span className={`pv2-status-text pv2-st-${task.status}`}>
              {getLabel(TASK_STATUS_LABELS, task.status, i18n.language)}
            </span>
            <span className="pv2-muted-inline">{getLabel(PRIORITY_LABELS, task.priority, i18n.language)}</span>
            <span className="pv2-muted-inline">{task.assigneeNames[0] ?? '—'}</span>
            {canEdit && (
              <div className="pv2-row-controls">
                <button
                  type="button"
                  title={isFa ? 'افزودن زیرفعالیت' : 'Add subtask'}
                  onClick={() =>
                    setQuickTaskTarget({
                      phaseId: task.phaseId,
                      workPackageId: task.workPackageId,
                      parentTaskId: task.id,
                    })
                  }
                >
                  <Plus size={13} />
                </button>
                <button
                  type="button"
                  disabled={idx === 0}
                  title={isFa ? 'انتقال به بالا' : 'Move up'}
                  onClick={() => moveTaskSibling.mutate({ list: siblings, idx, dir: -1 })}
                >
                  <ArrowUp size={13} />
                </button>
                <button
                  type="button"
                  disabled={idx === siblings.length - 1}
                  title={isFa ? 'انتقال به پایین' : 'Move down'}
                  onClick={() => moveTaskSibling.mutate({ list: siblings, idx, dir: 1 })}
                >
                  <ArrowDown size={13} />
                </button>
                <select
                  aria-label={isFa ? 'انتقال به بسته کاری' : 'Move to work package'}
                  value={task.workPackageId ?? ''}
                  onChange={(e) => {
                    const nextWpId = e.target.value || null
                    const owningPhase = wbs.phases.find((p) => p.workPackages.some((w) => w.id === nextWpId))
                    reassignTask.mutate({
                      taskId: task.id,
                      phaseId: owningPhase?.id ?? task.phaseId,
                      workPackageId: nextWpId,
                    })
                  }}
                >
                  <option value="">{isFa ? 'بدون بسته' : 'No WP'}</option>
                  {wbs.phases.flatMap((ph) =>
                    ph.workPackages.map((wp) => (
                      <option key={wp.id} value={wp.id}>{wp.title}</option>
                    )),
                  )}
                </select>
              </div>
            )}
          </div>
        </div>

        {subOpen && hasSubs && (
          <div className="pv2-wbs-subtasks">
            {task.subtasks.filter(matches).map((sub) => (
              <div key={sub.id} className="pv2-wbs-row pv2-wbs-subtask">
                <div className="pv2-wbs-cell-main">
                  <span className="pv2-tree-dot" aria-hidden="true" />
                  <span className="pv2-code">{sub.code}</span>
                  <button type="button" className="pv2-wbs-task-title" onClick={() => onSelectTask(sub.id)}>
                    {sub.title}
                  </button>
                </div>
                <div className="pv2-wbs-cell-meta">
                  <span className={`pv2-status-text pv2-st-${sub.status}`}>
                    {getLabel(TASK_STATUS_LABELS, sub.status, i18n.language)}
                  </span>
                  <span className="pv2-muted-inline">{sub.assigneeNames[0] ?? '—'}</span>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    )
  }

  return (
    <div className="pv2-wbs">
      <div className="pv2-toolbar">
        <div className="pv2-search-box">
          <Search size={15} aria-hidden="true" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={isFa ? 'جستجو در ساختار شکست کار (کد، عنوان، مسئول)…' : 'Search WBS…'}
          />
        </div>

        {canEdit && (
          <form onSubmit={handlePhaseSubmit} className="pv2-inline-create">
            <input
              type="text"
              value={newPhaseTitle}
              onChange={(e) => setNewPhaseTitle(e.target.value)}
              placeholder={isFa ? 'نام فاز جدید…' : 'New phase title…'}
            />
            <Button type="submit" variant="secondary" size="sm" disabled={phaseCreate.isPending || !newPhaseTitle.trim()}>
              <Layers size={14} />
              <span>{isFa ? 'افزودن فاز' : 'Add phase'}</span>
            </Button>
          </form>
        )}
      </div>

      {wbsError && <p className="pv2-inline-error" role="alert">{wbsError}</p>}

      {quickTaskTarget && (
        <form onSubmit={handleTaskSubmit} className="pv2-quick-bar">
          <span className="pv2-muted-inline">
            {quickTaskTarget.parentTaskId
              ? isFa ? 'افزودن زیرفعالیت:' : 'Add subtask:'
              : isFa ? 'افزودن فعالیت جدید:' : 'Add task:'}
          </span>
          <input
            type="text"
            autoFocus
            value={quickTaskTitle}
            onChange={(e) => setQuickTaskTitle(e.target.value)}
            placeholder={isFa ? 'عنوان فعالیت…' : 'Task title…'}
          />
          <Button type="submit" variant="default" size="sm" disabled={taskCreate.isPending || !quickTaskTitle.trim()}>
            {isFa ? 'ثبت' : 'Add'}
          </Button>
          <Button type="button" variant="ghost" size="sm" onClick={() => setQuickTaskTarget(null)}>
            {isFa ? 'انصراف' : 'Cancel'}
          </Button>
        </form>
      )}

      {wbs.phases.length === 0 && wbs.unassignedTasks.length === 0 ? (
        <EmptyPlate
          title={isFa ? 'ساختار کار هنوز تعریف نشده است' : 'No work breakdown yet'}
          description={isFa ? 'برای سازمان‌دهی فعالیت‌ها یک فاز یا بسته کاری اضافه کنید.' : 'Add a phase or work package to organize work.'}
        />
      ) : (
        <div className="pv2-wbs-tree">
          {wbs.phases.map((phase, pIdx) => {
            const phKey = `ph:${phase.id}`
            const phOpen = !collapsed.has(phKey)
            return (
              <section key={phase.id} className="pv2-wbs-phase">
                <header className="pv2-wbs-row pv2-wbs-phase-head">
                  <div className="pv2-wbs-cell-main">
                    <button
                      type="button"
                      className="pv2-disclosure-btn"
                      onClick={() => toggle(phKey)}
                      aria-expanded={phOpen}
                    >
                      {phOpen ? <ChevronDown size={15} /> : isFa ? <ChevronLeft size={15} /> : <ChevronRight size={15} />}
                    </button>
                    <span className="pv2-wbs-phase-title">{phase.title}</span>
                    <span className="pv2-subtext">
                      {formatCount(
                        phase.workPackages.reduce((acc, w) => acc + w.tasks.length, 0) + phase.unassignedTasks.length,
                        i18n.language,
                      )}{' '}
                      {isFa ? 'فعالیت' : 'tasks'}
                    </span>
                  </div>
                  {canEdit && (
                    <div className="pv2-row-controls">
                      <button
                        type="button"
                        title={isFa ? 'افزودن بسته کاری' : 'Add work package'}
                        onClick={() => setNewWpPhaseId(phase.id)}
                      >
                        <FolderPlus size={14} />
                      </button>
                      <button
                        type="button"
                        title={isFa ? 'افزودن فعالیت در این فاز' : 'Add task in phase'}
                        onClick={() => setQuickTaskTarget({ phaseId: phase.id, workPackageId: null, parentTaskId: null })}
                      >
                        <Plus size={14} />
                      </button>
                      <button
                        type="button"
                        disabled={pIdx === 0}
                        title={isFa ? 'جابه‌جایی فاز به بالا' : 'Move phase up'}
                        onClick={() => movePhase.mutate({ idx: pIdx, dir: -1 })}
                      >
                        <ArrowUp size={14} />
                      </button>
                      <button
                        type="button"
                        disabled={pIdx === wbs.phases.length - 1}
                        title={isFa ? 'جابه‌جایی فاز به پایین' : 'Move phase down'}
                        onClick={() => movePhase.mutate({ idx: pIdx, dir: 1 })}
                      >
                        <ArrowDown size={14} />
                      </button>
                      <button
                        type="button"
                        title={isFa ? 'آرشیو فاز (فقط اگر خالی باشد)' : 'Archive phase'}
                        onClick={() => archivePhaseMut.mutate(phase.id)}
                      >
                        <Archive size={14} />
                      </button>
                    </div>
                  )}
                </header>

                {newWpPhaseId === phase.id && (
                  <form
                    className="pv2-quick-bar"
                    onSubmit={(e) => {
                      e.preventDefault()
                      if (newWpTitle.trim()) wpCreate.mutate({ title: newWpTitle.trim(), phaseId: phase.id })
                    }}
                  >
                    <input
                      type="text"
                      autoFocus
                      value={newWpTitle}
                      onChange={(e) => setNewWpTitle(e.target.value)}
                      placeholder={isFa ? 'عنوان بسته کاری جدید…' : 'New work package title…'}
                    />
                    <Button type="submit" variant="default" size="sm">{isFa ? 'ثبت' : 'Add'}</Button>
                    <Button type="button" variant="ghost" size="sm" onClick={() => setNewWpPhaseId(null)}>{isFa ? 'انصراف' : 'Cancel'}</Button>
                  </form>
                )}

                {phOpen && (
                  <div className="pv2-wbs-children">
                    {phase.workPackages.map((wp) => {
                      const wpKey = `wp:${wp.id}`
                      const wpOpen = !collapsed.has(wpKey)
                      const wpTasks = filterTaskList(wp.tasks)
                      return (
                        <div key={wp.id} className="pv2-wbs-wp">
                          <div className="pv2-wbs-row pv2-wbs-wp-head">
                            <div className="pv2-wbs-cell-main">
                              <button
                                type="button"
                                className="pv2-disclosure-btn"
                                onClick={() => toggle(wpKey)}
                                aria-expanded={wpOpen}
                              >
                                {wpOpen ? <ChevronDown size={14} /> : isFa ? <ChevronLeft size={14} /> : <ChevronRight size={14} />}
                              </button>
                              <span className="pv2-wbs-wp-title">{wp.title}</span>
                              <span className="pv2-subtext">({formatCount(wp.tasks.length, i18n.language)})</span>
                            </div>
                            {canEdit && (
                              <div className="pv2-row-controls">
                                <button
                                  type="button"
                                  title={isFa ? 'افزودن فعالیت' : 'Add task'}
                                  onClick={() => setQuickTaskTarget({ phaseId: phase.id, workPackageId: wp.id, parentTaskId: null })}
                                >
                                  <Plus size={13} />
                                </button>
                                <button
                                  type="button"
                                  title={isFa ? 'آرشیو بسته کاری' : 'Archive work package'}
                                  onClick={() => archiveWpMut.mutate(wp.id)}
                                >
                                  <Archive size={13} />
                                </button>
                              </div>
                            )}
                          </div>
                          {wpOpen && wpTasks.map((t, idx) => renderTaskRow(t, wpTasks, idx))}
                        </div>
                      )
                    })}

                    {filterTaskList(phase.unassignedTasks).map((t, idx, arr) => renderTaskRow(t, arr, idx))}
                  </div>
                )}
              </section>
            )
          })}

          {wbs.unassignedTasks.length > 0 && (
            <section className="pv2-wbs-phase">
              <header className="pv2-wbs-row pv2-wbs-phase-head">
                <span className="pv2-wbs-phase-title">{isFa ? 'فعالیت‌های بدون فاز' : 'Unassigned tasks'}</span>
              </header>
              <div className="pv2-wbs-children">
                {filterTaskList(wbs.unassignedTasks).map((t, idx, arr) => renderTaskRow(t, arr, idx))}
              </div>
            </section>
          )}
        </div>
      )}
    </div>
  )
}
