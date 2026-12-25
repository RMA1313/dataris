import { useMemo, useState, type FormEvent } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, Trash2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { formatDateForCalendar, toPersianDigits } from '../../shared/calendar/jalali'
import { Button } from '../../shared/ui/Button'
import {
  achieveProjectMilestone,
  addProjectDependency,
  createProjectMilestone,
  invalidatePlanningQueries,
  removeProjectDependency,
  type PlanningBundleDTO,
} from './planning-api'
import { DEP_TYPE_LABELS, pLabel } from './planningLabels'
import './planning.css'

export interface ProjectDependenciesViewProps {
  bundle: PlanningBundleDTO
  onOpenTask: (taskId: string) => void
  onToast: (msg: string) => void
}

export function ProjectDependenciesView({ bundle, onOpenTask, onToast }: ProjectDependenciesViewProps) {
  const { i18n } = useTranslation()
  const isFa = !i18n.language.startsWith('en')
  const cal = isFa ? 'jalali' : 'gregorian'
  const qc = useQueryClient()
  const fmtNum = (n: number | string) => (isFa ? toPersianDigits(n) : String(n))

  const nonSummaryTasks = useMemo(() => bundle.timelineRows.filter((r) => !r.isSummaryRow), [bundle.timelineRows])
  const taskMap = useMemo(() => new Map(bundle.timelineRows.map((t) => [t.taskId, t])), [bundle.timelineRows])

  const [focusTaskId, setFocusTaskId] = useState<string>(nonSummaryTasks[2]?.taskId ?? nonSummaryTasks[0]?.taskId ?? '')
  const [predId, setPredId] = useState(nonSummaryTasks[0]?.taskId ?? '')
  const [succId, setSuccId] = useState(nonSummaryTasks[1]?.taskId ?? '')
  const [depType, setDepType] = useState<'FS' | 'SS' | 'FF'>('FS')
  const [lagDays, setLagDays] = useState('0')
  const [depError, setDepError] = useState<string | null>(null)

  const [msTitle, setMsTitle] = useState('')
  const [msDue, setMsDue] = useState(bundle.simulationToday)
  const [msOutput, setMsOutput] = useState('')

  const predsOfFocus = useMemo(
    () => bundle.dependencies.filter((d) => d.successorTaskId === focusTaskId),
    [bundle.dependencies, focusTaskId],
  )
  const succsOfFocus = useMemo(
    () => bundle.dependencies.filter((d) => d.predecessorTaskId === focusTaskId),
    [bundle.dependencies, focusTaskId],
  )

  const handleAddDep = async (e: FormEvent) => {
    e.preventDefault()
    setDepError(null)
    try {
      await addProjectDependency(bundle.projectId, {
        predecessorTaskId: predId,
        successorTaskId: succId,
        type: depType,
        lagWorkingDays: Number(lagDays) || 0,
      })
      invalidatePlanningQueries(qc, bundle.projectId)
      onToast(isFa ? 'وابستگی زمان‌بندی ثبت شد.' : 'Dependency added.')
    } catch (err) {
      setDepError(err instanceof Error ? err.message : isFa ? 'ثبت وابستگی انجام نشد.' : 'Could not add dependency.')
    }
  }

  const handleDeleteDep = async (depId: string) => {
    try {
      await removeProjectDependency(bundle.projectId, depId)
      invalidatePlanningQueries(qc, bundle.projectId)
      onToast(isFa ? 'وابستگی حذف شد.' : 'Dependency removed.')
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Error')
    }
  }

  const handleAddMilestone = async (e: FormEvent) => {
    e.preventDefault()
    if (!msTitle.trim()) return
    try {
      await createProjectMilestone(bundle.projectId, {
        title: msTitle.trim(),
        dueAt: msDue,
        expectedOutput: msOutput.trim(),
      })
      setMsTitle('')
      setMsOutput('')
      invalidatePlanningQueries(qc, bundle.projectId)
      onToast(isFa ? 'نقطه عطف جدید ثبت شد.' : 'Milestone created.')
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Error')
    }
  }

  const handleAchieveMilestone = async (msId: string) => {
    try {
      await achieveProjectMilestone(bundle.projectId, msId)
      invalidatePlanningQueries(qc, bundle.projectId)
      onToast(isFa ? 'تحقق نقطه عطف ثبت شد (مجزا از پذیرش رسمی کارفرما).' : 'Milestone marked achieved.')
    } catch (err) {
      onToast(err instanceof Error ? err.message : isFa ? 'پیش‌نیازهای نقطه عطف کامل نیستند.' : 'Prerequisites incomplete.')
    }
  }

  const focusedTask = taskMap.get(focusTaskId)

  return (
    <div className="pl-stack">
      {/* Honest CPM / Conflicts Summary */}
      <div className={`pl-banner ${bundle.cpm.conflicts.length > 0 ? 'is-warn' : ''}`}>
        <span>
          {bundle.cpm.available
            ? isFa
              ? `شبکه بدون چرخه · ${fmtNum(bundle.dependencies.length)} وابستگی · ${fmtNum(bundle.cpm.criticalPathTaskIds.length)} فعالیت روی مسیر بحرانی (با فرض منابع نامحدود).`
              : `Acyclic network · ${bundle.dependencies.length} dependencies · ${bundle.cpm.criticalPathTaskIds.length} critical activities (assumes unlimited resources).`
            : bundle.cpm.reason}
        </span>
        {bundle.cpm.conflicts.length > 0 && (
          <span className="pl-tag is-warn">
            <AlertTriangle size={12} />
            {isFa ? `${fmtNum(bundle.cpm.conflicts.length)} تعارض` : `${bundle.cpm.conflicts.length} conflict(s)`}
          </span>
        )}
      </div>

      {/* Focused Relationship Explorer (progressive disclosure, never dumps unreadable spaghetti graph) */}
      <section className="pl-stack" style={{ gap: '0.6rem' }}>
        <div className="pl-toolbar" style={{ justifyContent: 'space-between' }}>
          <h3 style={{ margin: 0, fontSize: '0.95rem' }}>{isFa ? 'کاوشگر متمرکز وابستگی‌ها' : 'Focused dependency explorer'}</h3>
          <select className="pl-select" value={focusTaskId} onChange={(e) => setFocusTaskId(e.target.value)} aria-label={isFa ? 'انتخاب فعالیت کانونی' : 'Select focus task'}>
            {nonSummaryTasks.map((t) => (
              <option key={t.taskId} value={t.taskId}>{t.code} — {t.title}</option>
            ))}
          </select>
        </div>

        <div className="pl-dep-graph">
          <div className="pl-graph-col">
            <span className="pl-dim-label">{isFa ? `پیش‌نیازهای مستقیم (${fmtNum(predsOfFocus.length)})` : `Predecessors (${predsOfFocus.length})`}</span>
            {predsOfFocus.length === 0 ? (
              <span className="pl-dim-note">{isFa ? 'پیش‌نیازی ثبت نشده است.' : 'None'}</span>
            ) : (
              predsOfFocus.map((d) => {
                const t = taskMap.get(d.predecessorTaskId)
                return (
                  <button
                    key={d.id}
                    type="button"
                    className={`pl-graph-node ${t?.isCritical ? 'is-critical' : ''}`}
                    onClick={() => setFocusTaskId(d.predecessorTaskId)}
                  >
                    <div><strong>{t?.code}</strong> · {d.type}{d.lagWorkingDays ? ` (${d.lagWorkingDays > 0 ? '+' : ''}${d.lagWorkingDays}d)` : ''}</div>
                    <div>{t?.title}</div>
                  </button>
                )
              })
            )}
          </div>

          <div className="pl-graph-col">
            <span className="pl-dim-label">{isFa ? 'فعالیت انتخاب‌شده' : 'Focused activity'}</span>
            {focusedTask && (
              <button
                type="button"
                className={`pl-graph-node is-focus ${focusedTask.isCritical ? 'is-critical' : ''}`}
                onClick={() => onOpenTask(focusedTask.taskId)}
              >
                <div>{focusedTask.code} {focusedTask.isCritical && <span className="pl-tag is-warn">{isFa ? 'بحرانی' : 'Critical'}</span>}</div>
                <div>{focusedTask.title}</div>
                {focusedTask.totalFloat !== null && (
                  <div className="pl-dim-note">{isFa ? `شناوری کل: ${fmtNum(focusedTask.totalFloat)} روز کاری` : `Total float: ${focusedTask.totalFloat} wd`}</div>
                )}
              </button>
            )}
          </div>

          <div className="pl-graph-col">
            <span className="pl-dim-label">{isFa ? `پس‌نیازهای مستقیم (${fmtNum(succsOfFocus.length)})` : `Successors (${succsOfFocus.length})`}</span>
            {succsOfFocus.length === 0 ? (
              <span className="pl-dim-note">{isFa ? 'فعالیت وابسته‌ای ثبت نشده است.' : 'None'}</span>
            ) : (
              succsOfFocus.map((d) => {
                const t = taskMap.get(d.successorTaskId)
                return (
                  <button
                    key={d.id}
                    type="button"
                    className={`pl-graph-node ${t?.isCritical ? 'is-critical' : ''}`}
                    onClick={() => setFocusTaskId(d.successorTaskId)}
                  >
                    <div><strong>{t?.code}</strong> · {d.type}{d.lagWorkingDays ? ` (${d.lagWorkingDays > 0 ? '+' : ''}${d.lagWorkingDays}d)` : ''}</div>
                    <div>{t?.title}</div>
                  </button>
                )
              })
            )}
          </div>
        </div>
      </section>

      {/* Add dependency form */}
      {bundle.canEdit && (
        <form className="pl-form-grid" onSubmit={handleAddDep}>
          <label className="pl-field">
            <span>{isFa ? 'پیش‌نیاز' : 'Predecessor'}</span>
            <select className="pl-select" value={predId} onChange={(e) => setPredId(e.target.value)}>
              {nonSummaryTasks.map((t) => <option key={t.taskId} value={t.taskId}>{t.code} — {t.title}</option>)}
            </select>
          </label>
          <label className="pl-field">
            <span>{isFa ? 'پس‌نیاز' : 'Successor'}</span>
            <select className="pl-select" value={succId} onChange={(e) => setSuccId(e.target.value)}>
              {nonSummaryTasks.map((t) => <option key={t.taskId} value={t.taskId}>{t.code} — {t.title}</option>)}
            </select>
          </label>
          <label className="pl-field">
            <span>{isFa ? 'نوع قید' : 'Constraint type'}</span>
            <select className="pl-select" value={depType} onChange={(e) => setDepType(e.target.value as 'FS' | 'SS' | 'FF')}>
              {Object.keys(DEP_TYPE_LABELS).map((k) => <option key={k} value={k}>{pLabel(DEP_TYPE_LABELS, k, i18n.language)}</option>)}
            </select>
          </label>
          <label className="pl-field">
            <span>{isFa ? 'فاصله (روز کاری)' : 'Lag (working days)'}</span>
            <input type="number" className="pl-input" value={lagDays} onChange={(e) => setLagDays(e.target.value)} />
          </label>
          <div style={{ display: 'flex', alignItems: 'flex-end' }}>
            <Button type="submit" variant="default" size="sm">{isFa ? 'افزودن وابستگی' : 'Add dependency'}</Button>
          </div>
          {depError && <div style={{ gridColumn: '1 / -1', color: '#b91c1c', fontSize: '0.8rem' }} role="alert">{depError}</div>}
        </form>
      )}

      {/* Conflicts table */}
      {bundle.cpm.conflicts.length > 0 && (
        <div className="pl-table-wrap">
          <table className="pl-table">
            <thead>
              <tr>
                <th>{isFa ? 'تعارض شناسایی‌شده' : 'Detected conflict'}</th>
                <th>{isFa ? 'نوع' : 'Type'}</th>
                <th>{isFa ? 'میزان نقض' : 'Violation'}</th>
              </tr>
            </thead>
            <tbody>
              {bundle.cpm.conflicts.map((c) => (
                <tr key={c.dependencyId}>
                  <td>{c.message}</td>
                  <td><span className="pl-tag is-warn">{c.type}</span></td>
                  <td className="pl-num">{fmtNum(c.violationWorkingDays)} {isFa ? 'روز کاری' : 'wd'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* All Dependencies table */}
      <div className="pl-table-wrap">
        <table className="pl-table">
          <thead>
            <tr>
              <th>{isFa ? 'پیش‌نیاز' : 'Predecessor'}</th>
              <th>{isFa ? 'پس‌نیاز' : 'Successor'}</th>
              <th>{isFa ? 'نوع' : 'Type'}</th>
              <th>{isFa ? 'تأخیر/پیش‌افت' : 'Lag'}</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {bundle.dependencies.length === 0 ? (
              <tr><td colSpan={5} className="pl-dim-note">{isFa ? 'هنوز وابستگی ثبت نشده است.' : 'No dependencies yet.'}</td></tr>
            ) : (
              bundle.dependencies.map((d) => (
                <tr key={d.id}>
                  <td>{taskMap.get(d.predecessorTaskId)?.title ?? d.predecessorTaskId}</td>
                  <td>{taskMap.get(d.successorTaskId)?.title ?? d.successorTaskId}</td>
                  <td><span className="pl-tag">{d.type}</span></td>
                  <td className="pl-num">{fmtNum(d.lagWorkingDays)} {isFa ? 'روز کاری' : 'wd'}</td>
                  <td>
                    {bundle.canEdit && (
                      <Button type="button" variant="ghost" size="sm" onClick={() => void handleDeleteDep(d.id)} aria-label={isFa ? 'حذف وابستگی' : 'Remove dependency'}>
                        <Trash2 size={14} />
                      </Button>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* Milestones Section */}
      <section className="pl-stack" style={{ gap: '0.65rem' }}>
        <h3 style={{ margin: 0, fontSize: '0.95rem' }}>{isFa ? 'نقاط عطف پروژه (رویداد صفر‌روزه)' : 'Project milestones (zero-duration)'}</h3>

        {bundle.canEdit && (
          <form className="pl-form-grid" onSubmit={handleAddMilestone}>
            <label className="pl-field">
              <span>{isFa ? 'عنوان نقطه عطف' : 'Milestone title'}</span>
              <input className="pl-input" value={msTitle} onChange={(e) => setMsTitle(e.target.value)} placeholder={isFa ? 'تأیید پوشش استانی' : 'Coverage gate'} />
            </label>
            <label className="pl-field">
              <span>{isFa ? 'تاریخ برنامه‌ریزی' : 'Planned date'}</span>
              <input type="date" className="pl-input" value={msDue} onChange={(e) => setMsDue(e.target.value)} />
            </label>
            <label className="pl-field">
              <span>{isFa ? 'خروجی مورد انتظار' : 'Expected output'}</span>
              <input className="pl-input" value={msOutput} onChange={(e) => setMsOutput(e.target.value)} />
            </label>
            <div style={{ display: 'flex', alignItems: 'flex-end' }}>
              <Button type="submit" variant="secondary" size="sm">{isFa ? 'ثبت نقطه عطف' : 'Add milestone'}</Button>
            </div>
          </form>
        )}

        <div className="pl-table-wrap">
          <table className="pl-table">
            <thead>
              <tr>
                <th>{isFa ? 'نقطه عطف' : 'Milestone'}</th>
                <th>{isFa ? 'موعد' : 'Due'}</th>
                <th>{isFa ? 'مسئول' : 'Owner'}</th>
                <th>{isFa ? 'شرط‌های الزامی' : 'Prerequisites'}</th>
                <th>{isFa ? 'وضعیت' : 'State'}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {bundle.milestones.length === 0 ? (
                <tr><td colSpan={6} className="pl-dim-note">{isFa ? 'نقطه عطفی تعریف نشده است.' : 'No milestones defined.'}</td></tr>
              ) : (
                bundle.milestones.map((ms) => (
                  <tr key={ms.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{ms.title}</div>
                      {ms.expectedOutput && <div className="pl-dim-note">{ms.expectedOutput}</div>}
                      {ms.acceptanceNote && <div className="pl-dim-note">{ms.acceptanceNote}</div>}
                    </td>
                    <td className="pl-num">{formatDateForCalendar(ms.dueAt, cal, i18n.language, 'full')}</td>
                    <td>{ms.ownerName}</td>
                    <td>
                      {ms.requiredTasks.length === 0
                        ? <span className="pl-dim-note">{isFa ? 'شرط وابسته ندارد' : 'None'}</span>
                        : `${fmtNum(ms.requiredTasks.filter((t) => t.completed).length)} / ${fmtNum(ms.requiredTasks.length)} ${isFa ? 'تکمیل' : 'done'}`}
                    </td>
                    <td>
                      {ms.completedAt ? (
                        <span className="pl-tag is-ok"><CheckCircle2 size={12} /> {isFa ? 'محقق‌شده' : 'Achieved'}</span>
                      ) : ms.isAtRisk ? (
                        <span className="pl-tag is-bad">{isFa ? 'در معرض خطر' : 'At risk'}</span>
                      ) : (
                        <span className="pl-tag">{isFa ? 'برنامه‌ریزی‌شده' : 'Planned'}</span>
                      )}
                    </td>
                    <td>
                      {!ms.completedAt && bundle.canApprove && (
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          disabled={!ms.canMarkAchieved}
                          title={!ms.canMarkAchieved ? (isFa ? 'تا تکمیل تمام پیش‌نیازها قابل تأیید نیست.' : 'Complete prerequisites first.') : undefined}
                          onClick={() => void handleAchieveMilestone(ms.id)}
                        >
                          {isFa ? 'ثبت تحقق' : 'Mark achieved'}
                        </Button>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
