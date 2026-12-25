import { useState, type FormEvent } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { formatDateForCalendar, toPersianDigits } from '../../shared/calendar/jalali'
import { Button } from '../../shared/ui/Button'
import {
  createProjectBaseline,
  decideScopeChange,
  invalidatePlanningQueries,
  proposeScopeChange,
  saveProjectAsTemplate,
  updateProjectLifecycle,
  type PlanningBundleDTO,
} from './planning-api'
import {
  ACCEPTANCE_DIM_LABELS,
  LIFECYCLE_LABELS,
  pLabel,
  SCHEDULE_STATE_LABELS,
  SCOPE_CHANGE_LABELS,
  WEIGHT_METHOD_LABELS,
} from './planningLabels'
import './planning.css'

export interface ProjectControlViewProps {
  bundle: PlanningBundleDTO
  mode: 'overview' | 'changes' | 'history' | 'lifecycle'
  onToast: (msg: string) => void
}

export function ProjectControlDimensions({ bundle }: { bundle: PlanningBundleDTO }) {
  const { i18n } = useTranslation()
  const isFa = !i18n.language.startsWith('en')
  const fmt = (n: number | string) => (isFa ? toPersianDigits(n) : String(n))
  const dims = bundle.controlDimensions
  const execPct = dims.executionProgress.measurableRatio !== null ? Math.round(dims.executionProgress.measurableRatio * 100) : null

  return (
    <section className="pl-dim-strip" aria-label={isFa ? 'ابعاد مستقل کنترل پروژه' : 'Independent project control dimensions'}>
      <div className="pl-dim-cell">
        <span className="pl-dim-label">{isFa ? '۱. پیشرفت اجرا (وزنی)' : '1. Execution progress'}</span>
        <span className="pl-dim-value">
          {execPct !== null ? `${fmt(execPct)}٪` : isFa ? 'نامشخص' : 'Unavailable'}
        </span>
        <span className="pl-dim-note">{dims.executionProgress.summary}</span>
      </div>

      <div className="pl-dim-cell">
        <span className="pl-dim-label">{isFa ? '۲. پوشش نیازمندی‌ها' : '2. Requirement coverage'}</span>
        <span className="pl-dim-value">
          {dims.requirementCoverage.available && dims.requirementCoverage.currentRatio !== null
            ? `${fmt(Math.round(dims.requirementCoverage.currentRatio * 100))}٪`
            : isFa ? 'ارزیابی‌نشده' : 'Unassessed'}
        </span>
        <span className="pl-dim-note">
          {dims.requirementCoverage.available
            ? isFa
              ? `${fmt(dims.requirementCoverage.coveredElements)} از ${fmt(dims.requirementCoverage.totalElements)} عنصر`
              : `${dims.requirementCoverage.coveredElements}/${dims.requirementCoverage.totalElements} elements`
            : isFa ? 'مدل‌سازی کامل در FP-08' : 'Full modeling in FP-08'}
        </span>
      </div>

      <div className="pl-dim-cell">
        <span className="pl-dim-label">{isFa ? '۳. آمادگی خروجی‌ها' : '3. Output readiness'}</span>
        <span className="pl-dim-value">
          {fmt(dims.outputReadiness.ready)} / {fmt(dims.outputReadiness.total)}
        </span>
        <span className="pl-dim-note">
          {isFa
            ? `${fmt(dims.outputReadiness.notReady)} غیرآماده · ${fmt(dims.outputReadiness.unknown)} نامشخص`
            : `${dims.outputReadiness.notReady} not ready · ${dims.outputReadiness.unknown} unknown`}
        </span>
      </div>

      <div className="pl-dim-cell">
        <span className="pl-dim-label">{isFa ? '۴. پذیرش رسمی' : '4. Formal acceptance'}</span>
        <span className="pl-dim-value">{pLabel(ACCEPTANCE_DIM_LABELS, dims.formalAcceptance.state, i18n.language)}</span>
        <span className="pl-dim-note">
          {dims.formalAcceptance.applicable
            ? isFa ? 'چرخه کامل پذیرش در FP-14' : 'Full acceptance in FP-14'
            : isFa ? 'پروژه داخلی فاقد پذیرش کارفرماست' : 'Not applicable for internal project'}
        </span>
      </div>

      <div className="pl-dim-cell">
        <span className="pl-dim-label">{isFa ? '۵. انحراف زمان‌بندی' : '5. Schedule variance'}</span>
        <span className="pl-dim-value">{pLabel(SCHEDULE_STATE_LABELS, dims.scheduleVariance.state, i18n.language)}</span>
        <span className="pl-dim-note">
          {dims.scheduleVariance.varianceWorkingDays !== null
            ? isFa
              ? `${dims.scheduleVariance.varianceWorkingDays > 0 ? '+' : ''}${fmt(dims.scheduleVariance.varianceWorkingDays)} روز کاری نسبت به خط مبنا`
              : `${dims.scheduleVariance.varianceWorkingDays} wd vs baseline`
            : bundle.isContinuous
              ? isFa ? `نگهداری دوره‌ای (${bundle.cadenceLabel ?? 'پیوسته'})` : 'Continuous maintenance'
              : isFa ? 'فاقد خط مبنا یا موعد نهایی' : 'No baseline/end date'}
        </span>
      </div>
    </section>
  )
}

export function ProjectControlView({ bundle, mode, onToast }: ProjectControlViewProps) {
  const { i18n } = useTranslation()
  const isFa = !i18n.language.startsWith('en')
  const cal = isFa ? 'jalali' : 'gregorian'
  const qc = useQueryClient()
  const fmt = (n: number | string) => (isFa ? toPersianDigits(n) : String(n))

  const [bslLabel, setBslLabel] = useState('')
  const [bslMethod, setBslMethod] = useState('approved_task_weight')
  const [bslReason, setBslReason] = useState('')

  const [scpTitle, setScpTitle] = useState('')
  const [scpBody, setScpBody] = useState('')
  const [scpReason, setScpReason] = useState('')
  const [scpDays, setScpDays] = useState('0')

  const [tplName, setTplName] = useState('')
  const [lifecycleReason, setLifecycleReason] = useState('')

  const handleCreateBaseline = async (e: FormEvent) => {
    e.preventDefault()
    try {
      await createProjectBaseline(bundle.projectId, {
        label: bslLabel.trim() || `خط مبنای نسخه ${bundle.baselines.length + 1}`,
        weightMethod: bslMethod,
        replacementReason: bslReason.trim() || undefined,
      })
      setBslLabel('')
      setBslReason('')
      invalidatePlanningQueries(qc, bundle.projectId)
      onToast(isFa ? 'خط مبنای جدید تصویب شد؛ نسخه‌های قبلی بدون تغییر حفظ شدند.' : 'New baseline approved; history preserved.')
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Error')
    }
  }

  const handleProposeScope = async (e: FormEvent) => {
    e.preventDefault()
    if (!scpTitle.trim() || !scpBody.trim()) return
    try {
      await proposeScopeChange(bundle.projectId, {
        title: scpTitle.trim(),
        proposedChange: scpBody.trim(),
        reason: scpReason.trim(),
        scheduleImpactDays: Number(scpDays) || 0,
      })
      setScpTitle('')
      setScpBody('')
      setScpReason('')
      invalidatePlanningQueries(qc, bundle.projectId)
      onToast(isFa ? 'پیشنهاد تغییر دامنه ثبت شد (پیش از تصویب اعمال نمی‌شود).' : 'Scope change proposed.')
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Error')
    }
  }

  const handleDecideScope = async (proposalId: string, decision: 'approved' | 'rejected') => {
    try {
      await decideScopeChange(bundle.projectId, proposalId, decision)
      invalidatePlanningQueries(qc, bundle.projectId)
      onToast(isFa ? 'تصمیم تغییر دامنه ثبت شد.' : 'Scope change decision recorded.')
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Error')
    }
  }

  const handleLifecycle = async (status: string) => {
    try {
      await updateProjectLifecycle(bundle.projectId, status, lifecycleReason.trim() || undefined)
      setLifecycleReason('')
      invalidatePlanningQueries(qc, bundle.projectId)
      onToast(isFa ? 'وضعیت چرخه عمر پروژه به‌روزرسانی شد.' : 'Project lifecycle updated.')
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Error')
    }
  }

  const handleSaveTemplate = async (e: FormEvent) => {
    e.preventDefault()
    if (!tplName.trim()) return
    try {
      await saveProjectAsTemplate(bundle.projectId, { name: tplName.trim(), scope: 'org' })
      setTplName('')
      invalidatePlanningQueries(qc, bundle.projectId)
      onToast(isFa ? 'ساختار پروژه به‌عنوان الگو ذخیره شد (بدون سوابق یا اطلاعات کارفرما).' : 'Saved as reusable template.')
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Error')
    }
  }

  if (mode === 'history') {
    return (
      <div className="pl-table-wrap">
        <table className="pl-table">
          <thead>
            <tr>
              <th>{isFa ? 'زمان' : 'Time'}</th>
              <th>{isFa ? 'اقدام‌کننده' : 'Actor'}</th>
              <th>{isFa ? 'شرح رویداد' : 'Event summary'}</th>
              <th>{isFa ? 'تغییر' : 'Delta'}</th>
            </tr>
          </thead>
          <tbody>
            {bundle.events.length === 0 ? (
              <tr><td colSpan={4} className="pl-dim-note">{isFa ? 'رویدادی ثبت نشده است.' : 'No events recorded.'}</td></tr>
            ) : (
              bundle.events.map((ev) => (
                <tr key={ev.id}>
                  <td className="pl-num">{formatDateForCalendar(ev.createdAt.slice(0, 10), cal, i18n.language, 'full')}</td>
                  <td>{ev.actorName}</td>
                  <td>
                    <div>{ev.summary}</div>
                    {ev.reason && <div className="pl-dim-note">{isFa ? 'دلیل: ' : 'Reason: '}{ev.reason}</div>}
                  </td>
                  <td className="pl-dim-note">
                    {ev.previousValue || ev.newValue ? `${ev.previousValue ?? '—'} ← ${ev.newValue ?? '—'}` : '—'}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    )
  }

  if (mode === 'lifecycle') {
    const pre = bundle.archivePreflight
    return (
      <div className="pl-stack">
        <div className="pl-banner">
          <span>
            {isFa
              ? `وضعیت فعلی: ${pLabel(LIFECYCLE_LABELS, bundle.lifecycleStatus, i18n.language)} — بایگانی پروژه هیچ دارایی مشترک سازمانی را حذف نمی‌کند.`
              : `Current lifecycle: ${pLabel(LIFECYCLE_LABELS, bundle.lifecycleStatus, i18n.language)} — archiving preserves all shared organizational assets.`}
          </span>
        </div>

        <section className="pl-dim-strip">
          <div className="pl-dim-cell"><span className="pl-dim-label">{isFa ? 'فعالیت‌های باز' : 'Active tasks'}</span><span className="pl-dim-value">{fmt(pre.activeTasksCount)}</span></div>
          <div className="pl-dim-cell"><span className="pl-dim-label">{isFa ? 'در انتظار بازبینی' : 'Pending reviews'}</span><span className="pl-dim-value">{fmt(pre.pendingReviewsCount)}</span></div>
          <div className="pl-dim-cell"><span className="pl-dim-label">{isFa ? 'خروجی‌های ناتمام' : 'Open deliverables'}</span><span className="pl-dim-value">{fmt(pre.openDeliverablesCount)}</span></div>
          <div className="pl-dim-cell"><span className="pl-dim-label">{isFa ? 'دارایی‌های مشترک متصل' : 'Linked shared assets'}</span><span className="pl-dim-value">{fmt(pre.linkedAssetsCount)}</span></div>
        </section>

        {bundle.canApprove && (
          <div className="pl-form-grid">
            <label className="pl-field" style={{ gridColumn: '1 / -1' }}>
              <span>{isFa ? 'دلیل تغییر وضعیت (در صورت تکمیل با فعالیت باز الزامی است)' : 'Reason for lifecycle change'}</span>
              <input className="pl-input" value={lifecycleReason} onChange={(e) => setLifecycleReason(e.target.value)} />
            </label>
            <div className="pl-toolbar" style={{ gridColumn: '1 / -1' }}>
              {['planning', 'active', 'paused', 'completed', 'archived'].map((st) => (
                <Button key={st} type="button" variant={st === 'archived' ? 'destructive' : 'secondary'} size="sm" onClick={() => void handleLifecycle(st)}>
                  {pLabel(LIFECYCLE_LABELS, st, i18n.language)}
                </Button>
              ))}
            </div>
          </div>
        )}

        {bundle.canApprove && (
          <form className="pl-form-grid" onSubmit={handleSaveTemplate}>
            <label className="pl-field">
              <span>{isFa ? 'ذخیره ساختار پروژه به‌عنوان الگو' : 'Save project structure as template'}</span>
              <input className="pl-input" value={tplName} onChange={(e) => setTplName(e.target.value)} placeholder={isFa ? 'نام الگو…' : 'Template name…'} />
            </label>
            <div style={{ display: 'flex', alignItems: 'flex-end' }}>
              <Button type="submit" variant="secondary" size="sm">{isFa ? 'ذخیره الگو (بدون سوابق)' : 'Save template'}</Button>
            </div>
          </form>
        )}
      </div>
    )
  }

  // 'changes' & 'overview' mode: baselines + scope change proposals
  return (
    <div className="pl-stack">
      <ProjectControlDimensions bundle={bundle} />

      <section className="pl-stack" style={{ gap: '0.5rem' }}>
        <h3 style={{ margin: 0, fontSize: '0.95rem' }}>{isFa ? 'خطوط مبنای تغییرناپذیر پروژه' : 'Immutable project baselines'}</h3>
        {bundle.canApprove && (
          <form className="pl-form-grid" onSubmit={handleCreateBaseline}>
            <label className="pl-field">
              <span>{isFa ? 'عنوان خط مبنای جدید' : 'Baseline label'}</span>
              <input className="pl-input" value={bslLabel} onChange={(e) => setBslLabel(e.target.value)} placeholder={isFa ? 'نسخه ۲ مصوب' : 'Approved v2'} />
            </label>
            <label className="pl-field">
              <span>{isFa ? 'روش وزن‌دهی' : 'Weight method'}</span>
              <select className="pl-select" value={bslMethod} onChange={(e) => setBslMethod(e.target.value)}>
                {Object.keys(WEIGHT_METHOD_LABELS).map((k) => <option key={k} value={k}>{pLabel(WEIGHT_METHOD_LABELS, k, i18n.language)}</option>)}
              </select>
            </label>
            <label className="pl-field">
              <span>{isFa ? 'دلیل بازنگری (در صورت وجود نسخه قبلی)' : 'Replacement reason'}</span>
              <input className="pl-input" value={bslReason} onChange={(e) => setBslReason(e.target.value)} />
            </label>
            <div style={{ display: 'flex', alignItems: 'flex-end' }}>
              <Button type="submit" variant="default" size="sm">{isFa ? 'تصویب خط مبنای جدید' : 'Approve baseline'}</Button>
            </div>
          </form>
        )}

        <div className="pl-table-wrap">
          <table className="pl-table">
            <thead>
              <tr>
                <th>{isFa ? 'نسخه' : 'Version'}</th>
                <th>{isFa ? 'روش وزن‌دهی' : 'Weight method'}</th>
                <th>{isFa ? 'بازه خط مبنا' : 'Baseline span'}</th>
                <th>{isFa ? 'وضعیت' : 'Status'}</th>
              </tr>
            </thead>
            <tbody>
              {bundle.baselines.length === 0 ? (
                <tr><td colSpan={4} className="pl-dim-note">{isFa ? 'خط مبنایی تصویب نشده است.' : 'No baselines yet.'}</td></tr>
              ) : (
                bundle.baselines.map((b) => (
                  <tr key={b.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{b.label}</div>
                      {b.replacementReason && <div className="pl-dim-note">{b.replacementReason}</div>}
                    </td>
                    <td>{pLabel(WEIGHT_METHOD_LABELS, b.weightMethod, i18n.language)}</td>
                    <td className="pl-num">
                      {b.baselineStartDate ? formatDateForCalendar(b.baselineStartDate, cal, i18n.language) : '—'} – {b.baselineEndDate ? formatDateForCalendar(b.baselineEndDate, cal, i18n.language) : '—'}
                    </td>
                    <td>
                      <span className={`pl-tag ${b.status === 'approved' ? 'is-ok' : ''}`}>
                        {b.status === 'approved' ? (isFa ? 'مصوب فعلی' : 'Active') : isFa ? 'تاریخی (جایگزین‌شده)' : 'Superseded'}
                      </span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section className="pl-stack" style={{ gap: '0.5rem' }}>
        <h3 style={{ margin: 0, fontSize: '0.95rem' }}>{isFa ? 'پیشنهادهای تغییر دامنه و زمان‌بندی' : 'Scope change proposals'}</h3>
        {bundle.canEdit && (
          <form className="pl-form-grid" onSubmit={handleProposeScope}>
            <label className="pl-field">
              <span>{isFa ? 'عنوان پیشنهاد' : 'Title'}</span>
              <input className="pl-input" value={scpTitle} onChange={(e) => setScpTitle(e.target.value)} />
            </label>
            <label className="pl-field">
              <span>{isFa ? 'تغییر پیشنهادی' : 'Proposed change'}</span>
              <input className="pl-input" value={scpBody} onChange={(e) => setScpBody(e.target.value)} />
            </label>
            <label className="pl-field">
              <span>{isFa ? 'دلیل' : 'Reason'}</span>
              <input className="pl-input" value={scpReason} onChange={(e) => setScpReason(e.target.value)} />
            </label>
            <label className="pl-field">
              <span>{isFa ? 'اثر زمانی (روز کاری)' : 'Schedule impact (wd)'}</span>
              <input type="number" className="pl-input" value={scpDays} onChange={(e) => setScpDays(e.target.value)} />
            </label>
            <div style={{ display: 'flex', alignItems: 'flex-end' }}>
              <Button type="submit" variant="secondary" size="sm">{isFa ? 'ثبت پیشنهاد' : 'Propose change'}</Button>
            </div>
          </form>
        )}

        <div className="pl-table-wrap">
          <table className="pl-table">
            <thead>
              <tr>
                <th>{isFa ? 'پیشنهاد' : 'Proposal'}</th>
                <th>{isFa ? 'اثر زمانی' : 'Impact'}</th>
                <th>{isFa ? 'وضعیت' : 'Status'}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {bundle.scopeChanges.length === 0 ? (
                <tr><td colSpan={4} className="pl-dim-note">{isFa ? 'پیشنهاد تغییری ثبت نشده است.' : 'No scope changes.'}</td></tr>
              ) : (
                bundle.scopeChanges.map((sc) => (
                  <tr key={sc.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{sc.title}</div>
                      <div className="pl-dim-note">{sc.proposedChange}</div>
                      {sc.reason && <div className="pl-dim-note">{isFa ? 'دلیل: ' : 'Reason: '}{sc.reason}</div>}
                    </td>
                    <td className="pl-num">{sc.scheduleImpactDays !== null ? `${sc.scheduleImpactDays > 0 ? '+' : ''}${fmt(sc.scheduleImpactDays)} ${isFa ? 'روز کاری' : 'wd'}` : '—'}</td>
                    <td><span className={`pl-tag ${sc.status === 'approved' ? 'is-ok' : sc.status === 'rejected' ? 'is-bad' : 'is-warn'}`}>{pLabel(SCOPE_CHANGE_LABELS, sc.status, i18n.language)}</span></td>
                    <td>
                      {bundle.canApprove && sc.status === 'proposed' && (
                        <div className="pl-toolbar">
                          <Button type="button" variant="secondary" size="sm" onClick={() => void handleDecideScope(sc.id, 'approved')}>{isFa ? 'تصویب' : 'Approve'}</Button>
                          <Button type="button" variant="ghost" size="sm" onClick={() => void handleDecideScope(sc.id, 'rejected')}>{isFa ? 'رد' : 'Reject'}</Button>
                        </div>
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
