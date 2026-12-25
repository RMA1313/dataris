import { useMemo, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { toPersianDigits } from '../../shared/calendar/jalali'
import { Button } from '../../shared/ui/Button'
import { invalidatePlanningQueries, reassignResource, type PlanningBundleDTO } from './planning-api'
import './planning.css'

export interface ProjectResourcesViewProps {
  bundle: PlanningBundleDTO
  windowDays: number
  onChangeWindowDays: (days: number) => void
  onToast: (msg: string) => void
}

export function ProjectResourcesView({
  bundle,
  windowDays,
  onChangeWindowDays,
  onToast,
}: ProjectResourcesViewProps) {
  const { i18n } = useTranslation()
  const isFa = !i18n.language.startsWith('en')
  const qc = useQueryClient()
  const fmt = (n: number | string) => (isFa ? toPersianDigits(n) : String(n))

  const [teamFilter, setTeamFilter] = useState('all')
  const [skillFilter, setSkillFilter] = useState('all')
  const [reassignTaskId, setReassignTaskId] = useState('')
  const [reassignTargetUserId, setReassignTargetUserId] = useState('')

  const teams = useMemo(() => {
    const map = new Map<string, string>()
    bundle.resources.forEach((r) => r.teamIds.forEach((tid, i) => map.set(tid, r.teamNames[i] ?? tid)))
    return [...map.entries()]
  }, [bundle.resources])

  const skills = useMemo(() => {
    const set = new Set<string>()
    bundle.resources.forEach((r) => r.skillNames.forEach((s) => set.add(s)))
    return [...set]
  }, [bundle.resources])

  const filtered = useMemo(
    () =>
      bundle.resources.filter((r) => {
        if (teamFilter !== 'all' && !r.teamIds.includes(teamFilter)) return false
        if (skillFilter !== 'all' && !r.skillNames.includes(skillFilter)) return false
        return true
      }),
    [bundle.resources, teamFilter, skillFilter],
  )

  const assignableTasks = useMemo(
    () => bundle.timelineRows.filter((t) => !t.isSummaryRow && t.status !== 'completed' && t.status !== 'cancelled'),
    [bundle.timelineRows],
  )

  const handleReassign = async () => {
    if (!reassignTaskId || !reassignTargetUserId) return
    try {
      await reassignResource(bundle.projectId, { taskId: reassignTaskId, newAssigneeUserId: reassignTargetUserId })
      invalidatePlanningQueries(qc, bundle.projectId)
      setReassignTaskId('')
      setReassignTargetUserId('')
      onToast(isFa ? 'بازتخصیص انجام شد و ظرفیت FP-03 بازمحاسبه شد.' : 'Reassigned and FP-03 capacity recalculated.')
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Error')
    }
  }

  return (
    <div className="pl-stack">
      <div className="pl-toolbar" style={{ justifyContent: 'space-between' }}>
        <div className="pl-toolbar">
          <div className="pl-seg-group" role="group" aria-label={isFa ? 'بازه ظرفیت' : 'Capacity window'}>
            {[7, 14, 30].map((d) => (
              <button
                key={d}
                type="button"
                className={`pl-seg-btn ${windowDays === d ? 'is-active' : ''}`}
                onClick={() => onChangeWindowDays(d)}
              >
                {d === 7 ? (isFa ? 'هفتگی' : '1w') : d === 14 ? (isFa ? 'دو هفته' : '2w') : isFa ? 'ماهانه' : '30d'}
              </button>
            ))}
          </div>
          <select className="pl-select" value={teamFilter} onChange={(e) => setTeamFilter(e.target.value)}>
            <option value="all">{isFa ? 'همه تیم‌ها' : 'All teams'}</option>
            {teams.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select>
          <select className="pl-select" value={skillFilter} onChange={(e) => setSkillFilter(e.target.value)}>
            <option value="all">{isFa ? 'همه مهارت‌ها' : 'All skills'}</option>
            {skills.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>

        {bundle.unassignedTasksCount > 0 && (
          <span className="pl-tag is-warn">
            {isFa ? `${fmt(bundle.unassignedTasksCount)} فعالیت بدون مسئول` : `${bundle.unassignedTasksCount} unassigned`}
          </span>
        )}
      </div>

      <div className="pl-banner">
        <span>
          {isFa
            ? 'ظرفیت مستقیماً از تقویم و مدل FP-03 خوانده می‌شود؛ عضویت در چند تیم دوبار شمرده نمی‌شود و نام پروژه‌های غیرمجاز مخفی می‌ماند.'
            : 'Capacity is sourced directly from FP-03 working calendars. Multi-team membership is never double-counted and unauthorized project names remain hidden.'}
        </span>
      </div>

      {bundle.canEdit && assignableTasks.length > 0 && (
        <div className="pl-form-grid">
          <label className="pl-field">
            <span>{isFa ? 'فعالیت برای بازتخصیص' : 'Task to reassign'}</span>
            <select className="pl-select" value={reassignTaskId} onChange={(e) => setReassignTaskId(e.target.value)}>
              <option value="">{isFa ? 'انتخاب فعالیت…' : 'Select task…'}</option>
              {assignableTasks.map((t) => <option key={t.taskId} value={t.taskId}>{t.code} — {t.title}</option>)}
            </select>
          </label>
          <label className="pl-field">
            <span>{isFa ? 'متخصص جایگزین' : 'Target specialist'}</span>
            <select className="pl-select" value={reassignTargetUserId} onChange={(e) => setReassignTargetUserId(e.target.value)}>
              <option value="">{isFa ? 'انتخاب عضو…' : 'Select member…'}</option>
              {bundle.resources.map((r) => (
                <option key={r.userId} value={r.userId}>
                  {r.displayName} ({isFa ? `باقی‌مانده: ${fmt(r.remainingCapacityHours)} س` : `${r.remainingCapacityHours}h left`})
                </option>
              ))}
            </select>
          </label>
          <div style={{ display: 'flex', alignItems: 'flex-end' }}>
            <Button type="button" variant="default" size="sm" disabled={!reassignTaskId || !reassignTargetUserId} onClick={() => void handleReassign()}>
              {isFa ? 'اعمال بازتخصیص' : 'Reassign'}
            </Button>
          </div>
        </div>
      )}

      <div className="pl-table-wrap">
        <table className="pl-table">
          <thead>
            <tr>
              <th>{isFa ? 'متخصص و تیم' : 'Specialist & team'}</th>
              <th>{isFa ? 'در دسترس' : 'Available'}</th>
              <th>{isFa ? 'این پروژه' : 'This project'}</th>
              <th>{isFa ? 'سایر پروژه‌ها' : 'Other projects'}</th>
              <th>{isFa ? 'باقی‌مانده' : 'Remaining'}</th>
              <th>{isFa ? 'بهره‌گیری' : 'Load'}</th>
              <th>{isFa ? 'کار بی‌برآورد' : 'Unknown effort'}</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((r) => {
              const ratioPct = r.utilizationRatio !== null ? Math.min(100, Math.round(r.utilizationRatio * 100)) : 0
              return (
                <tr key={r.userId}>
                  <td>
                    <div style={{ fontWeight: 600 }}>{r.displayName}</div>
                    <div className="pl-dim-note">{r.title} · {r.teamNames.join('، ')}</div>
                    {r.skillNames.length > 0 && (
                      <div className="pl-dim-note">{r.skillNames.slice(0, 3).join(' · ')}</div>
                    )}
                  </td>
                  <td className="pl-num">
                    {fmt(r.availableCapacityHours)} {isFa ? 'س' : 'h'}
                    {r.unavailableHours > 0 && (
                      <div className="pl-dim-note">{isFa ? `عدم دسترس: ${fmt(r.unavailableHours)} س` : `Unavail: ${r.unavailableHours}h`}</div>
                    )}
                  </td>
                  <td className="pl-num">{fmt(r.currentProjectHours)} {isFa ? 'س' : 'h'}</td>
                  <td className="pl-num">
                    {fmt(r.otherAuthorizedProjectHours)} {isFa ? 'س' : 'h'}
                    {r.restrictedOtherHours > 0 && (
                      <div className="pl-dim-note">{isFa ? `پروژه‌های محدود: ${fmt(r.restrictedOtherHours)} س` : `Restricted: ${r.restrictedOtherHours}h`}</div>
                    )}
                  </td>
                  <td className="pl-num">
                    <span className={r.remainingCapacityHours < 0 ? 'pl-tag is-bad' : 'pl-tag is-ok'}>
                      {fmt(r.remainingCapacityHours)} {isFa ? 'س' : 'h'}
                    </span>
                  </td>
                  <td>
                    <div className="pl-cap-bar" title={r.utilizationRatio !== null ? `${Math.round(r.utilizationRatio * 100)}%` : 'N/A'}>
                      <div className={`pl-cap-fill ${r.overAllocationHours > 0 ? 'is-over' : ''}`} style={{ width: `${ratioPct}%` }} />
                    </div>
                  </td>
                  <td className="pl-num">
                    {r.unknownEffortTaskCount > 0 ? (
                      <span className="pl-tag is-warn">{fmt(r.unknownEffortTaskCount)} {isFa ? 'فعالیت' : 'task(s)'}</span>
                    ) : (
                      <span className="pl-dim-note">—</span>
                    )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}
