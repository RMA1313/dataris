import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Lock } from 'lucide-react'
import { Button } from '../../shared/ui/Button'
import { IS_SOURCE_PREVIEW_BUILD, sourceAtlasQueryKey } from './source-atlas-api'
import {
  createAssessmentDraft,
  fetchSourceAssessments,
  finalizeAssessment,
  invalidateSourceIntelQueries,
  updateAssessmentDraft,
} from './source-intel-api'
import {
  ASSESSMENT_CONCLUSION_LABELS,
  ASSESSMENT_DIMENSION_LABELS,
  atlasLabel,
  CRITERION_OUTCOME_LABELS,
} from './sourceAtlasLabels'
import type {
  AssessmentConclusion,
  AssessmentCriterionEntry,
  CriterionOutcome,
} from '../../preview/domain/sourceIntelTypes'
import type { AssessmentEvaluationSummary } from '../../preview/selectors/sourceIntelEngine'

interface AssessmentDTO {
  id: string
  purpose: string
  projectName: string | null
  evaluatorName: string
  state: 'draft' | 'finalized'
  conclusion: AssessmentConclusion | null
  findings: string
  limitations: string
  recommendation: string
  nextReviewDate: string | null
  finalizedAt: string | null
  isOverdue: boolean
  criteria: AssessmentCriterionEntry[]
  evaluationSummary: AssessmentEvaluationSummary
}

interface AssessmentsResponse {
  items: AssessmentDTO[]
  canEdit: boolean
}

export function SourceAssessmentsPanel({ sourceId }: { sourceId: string }) {
  const { i18n } = useTranslation()
  const isEn = i18n.language.startsWith('en')
  const lang = i18n.language
  const queryClient = useQueryClient()

  const [newOpen, setNewOpen] = useState(false)
  const [purpose, setPurpose] = useState('')
  const [findings, setFindings] = useState('')
  const [limitations, setLimitations] = useState('')
  const [nextReviewDate, setNextReviewDate] = useState('2027-06-01')
  const [draftError, setDraftError] = useState('')
  const [finalizeChoice, setFinalizeChoice] = useState<Record<string, AssessmentConclusion>>({})

  const query = useQuery({
    queryKey: sourceAtlasQueryKey('assessments', sourceId),
    queryFn: () => fetchSourceAssessments<AssessmentsResponse>(sourceId),
    enabled: IS_SOURCE_PREVIEW_BUILD,
  })

  const createMut = useMutation({
    mutationFn: () =>
      createAssessmentDraft(sourceId, {
        purpose,
        findings,
        limitations,
        nextReviewDate,
        conclusion: 'needs_investigation',
      }),
    onSuccess: () => {
      setNewOpen(false)
      setPurpose('')
      setFindings('')
      setLimitations('')
      setDraftError('')
      invalidateSourceIntelQueries(queryClient)
    },
    onError: (err: Error) => setDraftError(err.message),
  })

  const updateCritMut = useMutation({
    mutationFn: ({ id, criteria }: { id: string; criteria: AssessmentCriterionEntry[] }) =>
      updateAssessmentDraft(id, { criteria }),
    onSuccess: () => {
      setDraftError('')
      invalidateSourceIntelQueries(queryClient)
    },
    onError: (err: Error) => setDraftError(err.message),
  })

  const finalizeMut = useMutation({
    mutationFn: ({ id, conclusion }: { id: string; conclusion: AssessmentConclusion }) =>
      finalizeAssessment(id, conclusion),
    onSuccess: () => {
      setDraftError('')
      invalidateSourceIntelQueries(queryClient)
    },
    onError: (err: Error) => setDraftError(err.message),
  })

  if (!IS_SOURCE_PREVIEW_BUILD) return null
  const data = query.data

  return (
    <div className="sa-section">
      <div className="sa-section-title">
        <span>{isEn ? 'Purpose-Specific Assessments' : 'ارزیابی‌های مبتنی بر شواهد و هدف'}</span>
        {data?.canEdit ? (
          <Button size="sm" onClick={() => setNewOpen((v) => !v)}>
            {isEn ? 'New assessment' : 'ثبت ارزیابی جدید'}
          </Button>
        ) : null}
      </div>

      <p style={{ margin: 0, fontSize: '0.78rem', color: 'var(--ink-secondary)' }}>
        {isEn
          ? 'No single universal score is calculated. Suitability depends on the stated purpose and mandatory criteria.'
          : 'برای جلوگیری از گمراه‌کنندگی، امتیاز کل یا میانگین ساده محاسبه نمی‌شود؛ تناسب منبع صرفاً بر اساس هدف مشخص و معیارهای الزامی ثبت می‌شود.'}
      </p>

      {draftError ? <div className="sa-error-box">{draftError}</div> : null}

      {newOpen ? (
        <div className="sa-asmt-card">
          <div className="sa-form-grid">
            <div className="sa-field">
              <label htmlFor="asmt-purpose">{isEn ? 'Purpose (required)' : 'هدف ارزیابی (الزامی)'}</label>
              <input id="asmt-purpose" className="sa-input" value={purpose} onChange={(e) => setPurpose(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="asmt-next">{isEn ? 'Next review date' : 'تاریخ بازبینی بعدی'}</label>
              <input id="asmt-next" type="date" className="sa-input" value={nextReviewDate} onChange={(e) => setNextReviewDate(e.target.value)} />
            </div>
            <div className="sa-field sa-form-col-full">
              <label htmlFor="asmt-find">{isEn ? 'Findings' : 'یافته‌ها'}</label>
              <input id="asmt-find" className="sa-input" value={findings} onChange={(e) => setFindings(e.target.value)} />
            </div>
            <div className="sa-field sa-form-col-full">
              <label htmlFor="asmt-lim">{isEn ? 'Limitations' : 'محدودیت‌ها'}</label>
              <input id="asmt-lim" className="sa-input" value={limitations} onChange={(e) => setLimitations(e.target.value)} />
            </div>
          </div>
          <div style={{ display: 'flex', gap: '0.45rem' }}>
            <Button size="sm" disabled={!purpose.trim() || createMut.isPending} onClick={() => createMut.mutate()}>
              {isEn ? 'Create draft' : 'ایجاد پیش‌نویس'}
            </Button>
            <Button size="sm" onClick={() => setNewOpen(false)}>{isEn ? 'Cancel' : 'انصراف'}</Button>
          </div>
        </div>
      ) : null}

      {data && data.items.length === 0 ? (
        <div style={{ fontSize: '0.82rem', color: 'var(--ink-secondary)' }}>
          {isEn ? 'No purpose-specific assessments recorded yet.' : 'هنوز ارزیابی هدف‌محوری برای این منبع ثبت نشده است.'}
        </div>
      ) : null}

      {data?.items.map((a) => {
        const chosen = finalizeChoice[a.id] ?? a.conclusion ?? 'needs_investigation'
        return (
          <div key={a.id} className="sa-asmt-card">
            <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '0.5rem' }}>
              <div>
                <strong>{a.purpose}</strong>
                <div style={{ fontSize: '0.75rem', color: 'var(--ink-secondary)' }}>
                  {a.evaluatorName} {a.projectName ? `· ${a.projectName}` : ''} {a.nextReviewDate ? `· بازبینی بعدی: ${a.nextReviewDate}` : ''}
                </div>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', alignItems: 'center' }}>
                {a.isOverdue ? <span className="sa-status-tag is-warn">{isEn ? 'Review overdue' : 'بازبینی عقب‌افتاده'}</span> : null}
                <span className={`sa-status-tag ${a.conclusion === 'unsuitable' ? 'is-restricted' : a.conclusion === 'suitable' ? 'is-verified' : 'is-accent'}`}>
                  {a.conclusion ? atlasLabel(ASSESSMENT_CONCLUSION_LABELS, a.conclusion, lang) : (isEn ? 'Draft' : 'پیش‌نویس')}
                </span>
                {a.state === 'finalized' ? (
                  <span className="sa-status-tag">
                    <Lock size={11} aria-hidden />
                    {isEn ? 'Finalized' : 'نهایی و قفل‌شده'}
                  </span>
                ) : null}
              </div>
            </div>

            {a.findings ? <div style={{ fontSize: '0.82rem' }}>{a.findings}</div> : null}
            {a.limitations ? <div style={{ fontSize: '0.78rem', color: 'var(--ink-secondary)' }}>محدودیت‌ها: {a.limitations}</div> : null}

            <div className="sa-table-wrap">
              <table className="sa-table is-compact">
                <thead>
                  <tr>
                    <th>{isEn ? 'Dimension' : 'بُعد'}</th>
                    <th>{isEn ? 'Criterion' : 'معیار'}</th>
                    <th>{isEn ? 'Outcome' : 'نتیجه'}</th>
                    <th>{isEn ? 'Note' : 'توضیح / شاهد'}</th>
                  </tr>
                </thead>
                <tbody>
                  {a.criteria.map((c, idx) => (
                    <tr key={c.key}>
                      <td>{atlasLabel(ASSESSMENT_DIMENSION_LABELS, c.dimension, lang)}</td>
                      <td>
                        {c.label}
                        {c.mandatory ? <span style={{ color: '#b45309', fontSize: '0.72rem' }}> *</span> : null}
                      </td>
                      <td>
                        {a.state === 'draft' && data.canEdit ? (
                          <select
                            className="sa-select"
                            value={c.outcome}
                            aria-label={c.label}
                            onChange={(e) => {
                              const next = a.criteria.map((item, i) =>
                                i === idx ? { ...item, outcome: e.target.value as CriterionOutcome } : item,
                              )
                              updateCritMut.mutate({ id: a.id, criteria: next })
                            }}
                          >
                            {Object.entries(CRITERION_OUTCOME_LABELS).map(([k, v]) => (
                              <option key={k} value={k}>{isEn ? v.en : v.fa}</option>
                            ))}
                          </select>
                        ) : (
                          <span className={`sa-status-tag ${c.outcome === 'meets' ? 'is-verified' : c.outcome === 'does_not_meet' ? 'is-restricted' : c.outcome === 'insufficient_evidence' ? 'is-warn' : ''}`}>
                            {atlasLabel(CRITERION_OUTCOME_LABELS, c.outcome, lang)}
                          </span>
                        )}
                      </td>
                      <td style={{ fontSize: '0.75rem', color: 'var(--ink-secondary)' }}>{c.note || c.evidenceRef || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {a.state === 'draft' && data.canEdit ? (
              <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '0.5rem' }}>
                <select
                  className="sa-select"
                  aria-label={isEn ? 'Final conclusion' : 'نتیجه‌گیری نهایی'}
                  value={chosen}
                  onChange={(e) =>
                    setFinalizeChoice((prev) => ({ ...prev, [a.id]: e.target.value as AssessmentConclusion }))
                  }
                >
                  {Object.entries(ASSESSMENT_CONCLUSION_LABELS).map(([k, v]) => (
                    <option key={k} value={k}>{isEn ? v.en : v.fa}</option>
                  ))}
                </select>
                <Button
                  size="sm"
                  variant="default"
                  disabled={finalizeMut.isPending}
                  onClick={() => finalizeMut.mutate({ id: a.id, conclusion: chosen })}
                >
                  {isEn ? 'Finalize & lock' : 'نهایی‌سازی و ثبت در تاریخچه'}
                </Button>
                {!a.evaluationSummary.canFinalizeAs.suitable ? (
                  <span style={{ fontSize: '0.74rem', color: '#b45309' }}>
                    {isEn
                      ? 'Mandatory gate incomplete: cannot finalize as Suitable.'
                      : 'معیار الزامی رد یا بدون شاهد کافی است؛ نهایی‌سازی به‌عنوان «مناسب» مسدود است.'}
                  </span>
                ) : null}
              </div>
            ) : null}
          </div>
        )
      })}
    </div>
  )
}
