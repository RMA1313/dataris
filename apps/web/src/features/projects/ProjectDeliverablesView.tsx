import { useState, type FormEvent } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { formatDateForCalendar } from '../../shared/calendar/jalali'
import { Button } from '../../shared/ui/Button'
import {
  createProjectDeliverable,
  invalidatePlanningQueries,
  updateDeliverableCondition,
  type PlanningBundleDTO,
} from './planning-api'
import {
  CONDITION_STATE_LABELS,
  DELIVERABLE_READINESS_LABELS,
  pLabel,
} from './planningLabels'
import './planning.css'

export interface ProjectDeliverablesViewProps {
  bundle: PlanningBundleDTO
  onToast: (msg: string) => void
}

export function ProjectDeliverablesView({ bundle, onToast }: ProjectDeliverablesViewProps) {
  const { i18n } = useTranslation()
  const isFa = !i18n.language.startsWith('en')
  const cal = isFa ? 'jalali' : 'gregorian'
  const qc = useQueryClient()

  const [title, setTitle] = useState('')
  const [plannedDate, setPlannedDate] = useState(bundle.simulationToday)
  const [recipientKind, setRecipientKind] = useState<'internal' | 'customer'>(
    bundle.projectType === 'customer' ? 'customer' : 'internal',
  )
  const [recipientLabel, setRecipientLabel] = useState('')

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault()
    if (!title.trim()) return
    try {
      await createProjectDeliverable(bundle.projectId, {
        title: title.trim(),
        plannedDate,
        recipientKind,
        recipientLabel: recipientLabel.trim(),
      })
      setTitle('')
      setRecipientLabel('')
      invalidatePlanningQueries(qc, bundle.projectId)
      onToast(isFa ? 'خروجی برنامه‌ریزی‌شده ثبت شد.' : 'Deliverable created.')
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Error')
    }
  }

  const handleCondition = async (delivId: string, condId: string, status: string) => {
    try {
      await updateDeliverableCondition(bundle.projectId, delivId, condId, status)
      invalidatePlanningQueries(qc, bundle.projectId)
      onToast(isFa ? 'شرط آمادگی خروجی به‌روزرسانی شد.' : 'Readiness condition updated.')
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Error')
    }
  }

  return (
    <div className="pl-stack">
      <div className="pl-banner">
        <span>
          {isFa
            ? 'آمادگی خروجی، تحویل فیزیکی و پذیرش رسمی کارفرما سه وضعیت کاملاً مجزا هستند. نقص در هر شرط اجباری مانع از تأیید آمادگی می‌شود.'
            : 'Readiness, physical delivery, and formal acceptance are strictly distinct. Any unmet or unknown mandatory condition prevents confirmed readiness.'}
        </span>
      </div>

      {bundle.canEdit && (
        <form className="pl-form-grid" onSubmit={handleCreate}>
          <label className="pl-field">
            <span>{isFa ? 'عنوان خروجی برنامه‌ریزی‌شده' : 'Deliverable title'}</span>
            <input className="pl-input" value={title} onChange={(e) => setTitle(e.target.value)} />
          </label>
          <label className="pl-field">
            <span>{isFa ? 'نوع مخاطب' : 'Recipient type'}</span>
            <select className="pl-select" value={recipientKind} onChange={(e) => setRecipientKind(e.target.value as 'internal' | 'customer')}>
              <option value="internal">{isFa ? 'مصرف داخلی' : 'Internal'}</option>
              <option value="customer">{isFa ? 'کارفرمای خارجی' : 'External customer'}</option>
            </select>
          </label>
          <label className="pl-field">
            <span>{isFa ? 'نام مخاطب / بهره‌بردار' : 'Recipient'}</span>
            <input className="pl-input" value={recipientLabel} onChange={(e) => setRecipientLabel(e.target.value)} />
          </label>
          <label className="pl-field">
            <span>{isFa ? 'تاریخ هدف' : 'Planned date'}</span>
            <input type="date" className="pl-input" value={plannedDate} onChange={(e) => setPlannedDate(e.target.value)} />
          </label>
          <div style={{ display: 'flex', alignItems: 'flex-end' }}>
            <Button type="submit" variant="default" size="sm">{isFa ? 'افزودن خروجی' : 'Add deliverable'}</Button>
          </div>
        </form>
      )}

      {bundle.deliverables.length === 0 ? (
        <div className="pl-banner">{isFa ? 'هنوز خروجی برنامه‌ریزی‌شده‌ای ثبت نشده است.' : 'No deliverables planned yet.'}</div>
      ) : (
        bundle.deliverables.map((d) => (
          <section key={d.id} className="pl-table-wrap" style={{ padding: '0.9rem' }}>
            <div className="pl-toolbar" style={{ justifyContent: 'space-between', marginBlockEnd: '0.65rem' }}>
              <div>
                <div style={{ fontWeight: 600 }}>{d.title}</div>
                <div className="pl-dim-note">
                  {d.recipientLabel} · {d.plannedDate ? formatDateForCalendar(d.plannedDate, cal, i18n.language, 'full') : '—'}
                  {d.pinnedVersionLabel ? ` · ${isFa ? 'نسخه قفل‌شده: ' : 'Pinned: '}${d.pinnedVersionLabel}` : ''}
                </div>
              </div>
              <span className={`pl-tag ${d.readiness === 'ready' ? 'is-ok' : d.readiness === 'not_ready' ? 'is-bad' : 'is-warn'}`}>
                {pLabel(DELIVERABLE_READINESS_LABELS, d.readiness, i18n.language)}
              </span>
            </div>

            <table className="pl-table">
              <thead>
                <tr>
                  <th>{isFa ? 'شرط آمادگی' : 'Condition'}</th>
                  <th>{isFa ? 'نوع' : 'Rule'}</th>
                  <th>{isFa ? 'وضعیت' : 'State'}</th>
                </tr>
              </thead>
              <tbody>
                {d.conditions.map((c) => (
                  <tr key={c.id}>
                    <td>
                      <div>{c.label}</div>
                      {c.evidenceNote && <div className="pl-dim-note">{c.evidenceNote}</div>}
                    </td>
                    <td>{c.mandatory ? (isFa ? 'اجباری' : 'Mandatory') : isFa ? 'تکمیلی' : 'Optional'}</td>
                    <td>
                      {bundle.canEdit ? (
                        <select
                          className="pl-select"
                          value={c.status}
                          aria-label={c.label}
                          onChange={(e) => void handleCondition(d.id, c.id, e.target.value)}
                        >
                          {Object.keys(CONDITION_STATE_LABELS).map((k) => (
                            <option key={k} value={k}>{pLabel(CONDITION_STATE_LABELS, k, i18n.language)}</option>
                          ))}
                        </select>
                      ) : (
                        <span className="pl-tag">{pLabel(CONDITION_STATE_LABELS, c.status, i18n.language)}</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        ))
      )}
    </div>
  )
}
