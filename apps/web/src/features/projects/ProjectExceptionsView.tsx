import { useState, type FormEvent } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { toPersianDigits } from '../../shared/calendar/jalali'
import { Button } from '../../shared/ui/Button'
import {
  addTaskBlocker,
  convertRiskToIssue,
  createProjectIssue,
  createProjectRisk,
  invalidatePlanningQueries,
  resolveTaskBlocker,
  updateIssueStatus,
  type PlanningBundleDTO,
} from './planning-api'
import {
  BLOCKER_CAUSE_LABELS,
  ISSUE_STATUS_LABELS,
  pLabel,
  RISK_IMPACT_LABELS,
  RISK_PROB_LABELS,
  RISK_STATUS_LABELS,
} from './planningLabels'
import './planning.css'

export interface ProjectExceptionsViewProps {
  bundle: PlanningBundleDTO
  onToast: (msg: string) => void
}

export function ProjectExceptionsView({ bundle, onToast }: ProjectExceptionsViewProps) {
  const { i18n } = useTranslation()
  const isFa = !i18n.language.startsWith('en')
  const qc = useQueryClient()
  const fmt = (n: number) => (isFa ? toPersianDigits(n) : String(n))

  const [riskTitle, setRiskTitle] = useState('')
  const [riskProb, setRiskProb] = useState<'low' | 'medium' | 'high'>('medium')
  const [riskImpact, setRiskImpact] = useState<'low' | 'medium' | 'high' | 'critical'>('high')
  const [riskMit, setRiskMit] = useState('')

  const [issueTitle, setIssueTitle] = useState('')
  const [issueSev, setIssueSev] = useState<'low' | 'medium' | 'high' | 'critical'>('medium')

  const [blkTaskId, setBlkTaskId] = useState(bundle.timelineRows[0]?.taskId ?? '')
  const [blkCause, setBlkCause] = useState('missing_input')
  const [blkTitle, setBlkTitle] = useState('')

  const handleAddRisk = async (e: FormEvent) => {
    e.preventDefault()
    if (!riskTitle.trim()) return
    try {
      await createProjectRisk(bundle.projectId, {
        title: riskTitle.trim(),
        probability: riskProb,
        impact: riskImpact,
        mitigation: riskMit.trim(),
      })
      setRiskTitle('')
      setRiskMit('')
      invalidatePlanningQueries(qc, bundle.projectId)
      onToast(isFa ? 'ریسک ثبت شد.' : 'Risk added.')
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Error')
    }
  }

  const handleConvert = async (riskId: string) => {
    try {
      await convertRiskToIssue(bundle.projectId, riskId)
      invalidatePlanningQueries(qc, bundle.projectId)
      onToast(isFa ? 'ریسک با حفظ سابقه به مسئله تبدیل شد.' : 'Risk converted to issue with history preserved.')
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Error')
    }
  }

  const handleAddIssue = async (e: FormEvent) => {
    e.preventDefault()
    if (!issueTitle.trim()) return
    try {
      await createProjectIssue(bundle.projectId, { title: issueTitle.trim(), severity: issueSev })
      setIssueTitle('')
      invalidatePlanningQueries(qc, bundle.projectId)
      onToast(isFa ? 'مسئله ثبت شد.' : 'Issue added.')
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Error')
    }
  }

  const handleIssueStatus = async (issueId: string, status: string) => {
    try {
      await updateIssueStatus(bundle.projectId, issueId, status)
      invalidatePlanningQueries(qc, bundle.projectId)
      onToast(isFa ? 'وضعیت مسئله به‌روزرسانی شد.' : 'Issue updated.')
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Error')
    }
  }

  const handleAddBlocker = async (e: FormEvent) => {
    e.preventDefault()
    if (!blkTitle.trim() || !blkTaskId) return
    try {
      await addTaskBlocker(bundle.projectId, { taskId: blkTaskId, cause: blkCause, title: blkTitle.trim() })
      setBlkTitle('')
      invalidatePlanningQueries(qc, bundle.projectId)
      onToast(isFa ? 'مانع جدید ثبت شد.' : 'Blocker added.')
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Error')
    }
  }

  const handleResolveBlocker = async (blockerId: string) => {
    try {
      await resolveTaskBlocker(bundle.projectId, blockerId, isFa ? 'برطرف‌شده در مدیریت استثناها' : 'Resolved')
      invalidatePlanningQueries(qc, bundle.projectId)
      onToast(isFa ? 'این مانع برطرف شد؛ سایر موانع باز دست‌نخورده ماندند.' : 'Blocker resolved; unrelated blockers preserved.')
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Error')
    }
  }

  const probs: Array<'high' | 'medium' | 'low'> = ['high', 'medium', 'low']
  const impacts: Array<'low' | 'medium' | 'high' | 'critical'> = ['low', 'medium', 'high', 'critical']

  return (
    <div className="pl-stack">
      {/* Probability × Impact ordinal matrix (no fabricated financial precision) */}
      <section className="pl-stack" style={{ gap: '0.5rem' }}>
        <h3 style={{ margin: 0, fontSize: '0.95rem' }}>{isFa ? 'دفتر ریسک‌ها (احتمال × اثر رتبه‌ای)' : 'Risk register (ordinal probability × impact)'}</h3>
        <div className="pl-matrix" aria-label={isFa ? 'ماتریس احتمال و اثر' : 'Risk matrix'}>
          <div />
          {impacts.map((imp) => (
            <div key={imp} className="pl-dim-label" style={{ textAlign: 'center' }}>{pLabel(RISK_IMPACT_LABELS, imp, i18n.language)}</div>
          ))}
          {probs.map((pr) => (
            <div key={pr} style={{ display: 'contents' }}>
              <div className="pl-dim-label" style={{ display: 'flex', alignItems: 'center' }}>{pLabel(RISK_PROB_LABELS, pr, i18n.language)}</div>
              {impacts.map((imp) => {
                const count = bundle.risks.filter((r) => r.status !== 'closed' && r.status !== 'converted_to_issue' && r.probability === pr && r.impact === imp).length
                const isHigh = (pr === 'high' && (imp === 'high' || imp === 'critical')) || (pr === 'medium' && imp === 'critical')
                const isMid = !isHigh && (pr === 'high' || imp === 'high' || imp === 'critical')
                return (
                  <div key={`${pr}-${imp}`} className={`pl-matrix-cell ${isHigh ? 'is-high' : isMid ? 'is-mid' : ''}`}>
                    {count > 0 ? fmt(count) : '·'}
                  </div>
                )
              })}
            </div>
          ))}
        </div>

        {bundle.canEdit && (
          <form className="pl-form-grid" onSubmit={handleAddRisk}>
            <label className="pl-field">
              <span>{isFa ? 'عنوان ریسک' : 'Risk title'}</span>
              <input className="pl-input" value={riskTitle} onChange={(e) => setRiskTitle(e.target.value)} />
            </label>
            <label className="pl-field">
              <span>{isFa ? 'احتمال' : 'Probability'}</span>
              <select className="pl-select" value={riskProb} onChange={(e) => setRiskProb(e.target.value as 'low' | 'medium' | 'high')}>
                {Object.keys(RISK_PROB_LABELS).map((k) => <option key={k} value={k}>{pLabel(RISK_PROB_LABELS, k, i18n.language)}</option>)}
              </select>
            </label>
            <label className="pl-field">
              <span>{isFa ? 'اثر' : 'Impact'}</span>
              <select className="pl-select" value={riskImpact} onChange={(e) => setRiskImpact(e.target.value as 'low' | 'medium' | 'high' | 'critical')}>
                {Object.keys(RISK_IMPACT_LABELS).map((k) => <option key={k} value={k}>{pLabel(RISK_IMPACT_LABELS, k, i18n.language)}</option>)}
              </select>
            </label>
            <label className="pl-field">
              <span>{isFa ? 'راهکار کاهش' : 'Mitigation'}</span>
              <input className="pl-input" value={riskMit} onChange={(e) => setRiskMit(e.target.value)} />
            </label>
            <div style={{ display: 'flex', alignItems: 'flex-end' }}>
              <Button type="submit" variant="secondary" size="sm">{isFa ? 'ثبت ریسک' : 'Add risk'}</Button>
            </div>
          </form>
        )}

        <div className="pl-table-wrap">
          <table className="pl-table">
            <thead>
              <tr>
                <th>{isFa ? 'ریسک' : 'Risk'}</th>
                <th>{isFa ? 'احتمال / اثر' : 'Prob / Impact'}</th>
                <th>{isFa ? 'مسئول' : 'Owner'}</th>
                <th>{isFa ? 'وضعیت' : 'Status'}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {bundle.risks.length === 0 ? (
                <tr><td colSpan={5} className="pl-dim-note">{isFa ? 'ریسکی ثبت نشده است.' : 'No risks recorded.'}</td></tr>
              ) : (
                bundle.risks.map((r) => (
                  <tr key={r.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{r.title}</div>
                      {r.mitigation && <div className="pl-dim-note">{isFa ? 'کاهش: ' : 'Mitigation: '}{r.mitigation}</div>}
                    </td>
                    <td>{pLabel(RISK_PROB_LABELS, r.probability, i18n.language)} / {pLabel(RISK_IMPACT_LABELS, r.impact, i18n.language)}</td>
                    <td>{r.ownerName}</td>
                    <td><span className={`pl-tag ${r.status === 'converted_to_issue' ? 'is-warn' : ''}`}>{pLabel(RISK_STATUS_LABELS, r.status, i18n.language)}</span></td>
                    <td>
                      {bundle.canEdit && !r.convertedIssueId && (
                        <Button type="button" variant="ghost" size="sm" onClick={() => void handleConvert(r.id)}>
                          {isFa ? 'تبدیل به مسئله' : 'Convert to issue'}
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

      {/* Issues (existing problems) */}
      <section className="pl-stack" style={{ gap: '0.5rem' }}>
        <h3 style={{ margin: 0, fontSize: '0.95rem' }}>{isFa ? 'مسائل فعال پروژه' : 'Project issues'}</h3>
        {bundle.canEdit && (
          <form className="pl-form-grid" onSubmit={handleAddIssue}>
            <label className="pl-field">
              <span>{isFa ? 'عنوان مسئله' : 'Issue title'}</span>
              <input className="pl-input" value={issueTitle} onChange={(e) => setIssueTitle(e.target.value)} />
            </label>
            <label className="pl-field">
              <span>{isFa ? 'شدت' : 'Severity'}</span>
              <select className="pl-select" value={issueSev} onChange={(e) => setIssueSev(e.target.value as 'low' | 'medium' | 'high' | 'critical')}>
                {Object.keys(RISK_IMPACT_LABELS).map((k) => <option key={k} value={k}>{pLabel(RISK_IMPACT_LABELS, k, i18n.language)}</option>)}
              </select>
            </label>
            <div style={{ display: 'flex', alignItems: 'flex-end' }}>
              <Button type="submit" variant="secondary" size="sm">{isFa ? 'ثبت مسئله' : 'Add issue'}</Button>
            </div>
          </form>
        )}
        <div className="pl-table-wrap">
          <table className="pl-table">
            <thead>
              <tr>
                <th>{isFa ? 'مسئله' : 'Issue'}</th>
                <th>{isFa ? 'شدت' : 'Severity'}</th>
                <th>{isFa ? 'وضعیت' : 'Status'}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {bundle.issues.length === 0 ? (
                <tr><td colSpan={4} className="pl-dim-note">{isFa ? 'مسئله فعالی ثبت نشده است.' : 'No issues recorded.'}</td></tr>
              ) : (
                bundle.issues.map((iss) => (
                  <tr key={iss.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{iss.title}</div>
                      {iss.originRiskId && <div className="pl-dim-note">{isFa ? `تبدیل‌شده از ریسک ${iss.originRiskId}` : `Origin risk: ${iss.originRiskId}`}</div>}
                      {iss.correctiveAction && <div className="pl-dim-note">{iss.correctiveAction}</div>}
                    </td>
                    <td><span className={`pl-tag ${iss.severity === 'critical' || iss.severity === 'high' ? 'is-bad' : ''}`}>{pLabel(RISK_IMPACT_LABELS, iss.severity, i18n.language)}</span></td>
                    <td><span className={`pl-tag ${iss.status === 'resolved' ? 'is-ok' : ''}`}>{pLabel(ISSUE_STATUS_LABELS, iss.status, i18n.language)}</span></td>
                    <td>
                      {bundle.canEdit && (
                        iss.status !== 'resolved' ? (
                          <Button type="button" variant="ghost" size="sm" onClick={() => void handleIssueStatus(iss.id, 'resolved')}>{isFa ? 'رفع شد' : 'Resolve'}</Button>
                        ) : (
                          <Button type="button" variant="ghost" size="sm" onClick={() => void handleIssueStatus(iss.id, 'reopened')}>{isFa ? 'بازگشایی' : 'Reopen'}</Button>
                        )
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Multiple concurrent blockers per task */}
      <section className="pl-stack" style={{ gap: '0.5rem' }}>
        <h3 style={{ margin: 0, fontSize: '0.95rem' }}>{isFa ? 'موانع اجرای فعالیت‌ها (چندمانعه هم‌زمان)' : 'Task blockers (multiple concurrent)'}</h3>
        {bundle.canEdit && (
          <form className="pl-form-grid" onSubmit={handleAddBlocker}>
            <label className="pl-field">
              <span>{isFa ? 'فعالیت' : 'Activity'}</span>
              <select className="pl-select" value={blkTaskId} onChange={(e) => setBlkTaskId(e.target.value)}>
                {bundle.timelineRows.map((t) => <option key={t.taskId} value={t.taskId}>{t.code} — {t.title}</option>)}
              </select>
            </label>
            <label className="pl-field">
              <span>{isFa ? 'علت مانع' : 'Cause'}</span>
              <select className="pl-select" value={blkCause} onChange={(e) => setBlkCause(e.target.value)}>
                {Object.keys(BLOCKER_CAUSE_LABELS).map((k) => <option key={k} value={k}>{pLabel(BLOCKER_CAUSE_LABELS, k, i18n.language)}</option>)}
              </select>
            </label>
            <label className="pl-field">
              <span>{isFa ? 'شرح مانع' : 'Blocker title'}</span>
              <input className="pl-input" value={blkTitle} onChange={(e) => setBlkTitle(e.target.value)} />
            </label>
            <div style={{ display: 'flex', alignItems: 'flex-end' }}>
              <Button type="submit" variant="secondary" size="sm">{isFa ? 'ثبت مانع' : 'Add blocker'}</Button>
            </div>
          </form>
        )}
        <div className="pl-table-wrap">
          <table className="pl-table">
            <thead>
              <tr>
                <th>{isFa ? 'مانع' : 'Blocker'}</th>
                <th>{isFa ? 'فعالیت' : 'Activity'}</th>
                <th>{isFa ? 'علت' : 'Cause'}</th>
                <th>{isFa ? 'وضعیت' : 'State'}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {bundle.blockers.length === 0 ? (
                <tr><td colSpan={5} className="pl-dim-note">{isFa ? 'مانعی ثبت نشده است.' : 'No blockers recorded.'}</td></tr>
              ) : (
                bundle.blockers.map((b) => (
                  <tr key={b.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{b.title}</div>
                      {b.note && <div className="pl-dim-note">{b.note}</div>}
                    </td>
                    <td>{b.taskTitle}</td>
                    <td><span className="pl-tag">{pLabel(BLOCKER_CAUSE_LABELS, b.cause, i18n.language)}</span></td>
                    <td>
                      {b.resolvedAt ? (
                        <span className="pl-tag is-ok">{isFa ? 'برطرف‌شده' : 'Resolved'}</span>
                      ) : (
                        <span className="pl-tag is-bad">{isFa ? 'باز' : 'Open'}</span>
                      )}
                    </td>
                    <td>
                      {bundle.canEdit && !b.resolvedAt && (
                        <Button type="button" variant="ghost" size="sm" onClick={() => void handleResolveBlocker(b.id)}>
                          {isFa ? 'رفع این مانع' : 'Resolve'}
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
