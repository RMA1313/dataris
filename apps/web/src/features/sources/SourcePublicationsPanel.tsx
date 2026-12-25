import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Button } from '../../shared/ui/Button'
import { IS_SOURCE_PREVIEW_BUILD, sourceAtlasQueryKey } from './source-atlas-api'
import {
  fetchSourcePublications,
  invalidateSourceIntelQueries,
  recordSourcePublication,
} from './source-intel-api'
import { atlasLabel, PUBLICATION_PATTERN_LABELS } from './sourceAtlasLabels'
import type { PublicationDiffResult } from '../../preview/selectors/sourceIntelEngine'

interface PublicationsResponse {
  publications: Array<{
    id: string
    externalReleaseId: string
    versionLabel: string
    observationPeriod: string
    publicationDate: string
    discoveryDate: string
    retrievalDate: string | null
    fileFormatSummary: string | null
    evidenceNote: string
    recordedByName: string
  }>
  diff: (PublicationDiffResult & { baseId: string; baseLabel: string; targetId: string; targetLabel: string }) | null
  downstreamImpact: {
    confirmedAssets: Array<{ id: string; name: string }>
    potentialProjects: Array<{ id: string; name: string }>
    unknownImpactNotice: string | null
  }
  expectation: { pattern: string; expectedCadenceLabel: string } | null
  expectationEval: { status: string; overdueDays: number }
  canEdit: boolean
}

export function SourcePublicationsPanel({ sourceId }: { sourceId: string }) {
  const { i18n } = useTranslation()
  const isEn = i18n.language.startsWith('en')
  const lang = i18n.language
  const queryClient = useQueryClient()

  const [baseId, setBaseId] = useState('')
  const [targetId, setTargetId] = useState('')
  const [addOpen, setAddOpen] = useState(false)
  const [versionLabel, setVersionLabel] = useState('')
  const [obsPeriod, setObsPeriod] = useState('2026-Q4')
  const [pubDate, setPubDate] = useState('2026-12-20')
  const [note, setNote] = useState('')

  const query = useQuery({
    queryKey: sourceAtlasQueryKey('publications', sourceId, baseId, targetId),
    queryFn: () => fetchSourcePublications<PublicationsResponse>(sourceId, baseId || undefined, targetId || undefined),
    enabled: IS_SOURCE_PREVIEW_BUILD,
  })

  const addMut = useMutation({
    mutationFn: () =>
      recordSourcePublication(sourceId, {
        externalReleaseId: versionLabel,
        versionLabel,
        observationPeriod: obsPeriod,
        publicationDate: pubDate,
        evidenceNote: note,
      }),
    onSuccess: () => {
      setAddOpen(false)
      setVersionLabel('')
      setNote('')
      invalidateSourceIntelQueries(queryClient)
    },
  })

  if (!IS_SOURCE_PREVIEW_BUILD) return null
  const data = query.data

  return (
    <div className="sa-section">
      <div className="sa-section-title">
        <span>{isEn ? 'External Publication History & Structural Changes' : 'تاریخچه نسخه‌های منتشرشده بیرونی و تغییرات ساختاری'}</span>
        {data?.canEdit ? (
          <Button size="sm" onClick={() => setAddOpen((v) => !v)}>
            {isEn ? 'Record release' : 'ثبت نسخه بیرونی'}
          </Button>
        ) : null}
      </div>

      <p style={{ margin: 0, fontSize: '0.78rem', color: 'var(--ink-secondary)' }}>
        {isEn
          ? 'External source releases are tracked independently from internal AssetVersion records.'
          : 'نسخه‌های منتشرشده توسط ناشر خارجی کاملاً مستقل از نسخه‌های داخلی دارایی داده (AssetVersion) نگهداری می‌شوند.'}
      </p>

      {data?.expectation ? (
        <div className="sa-sim-note">
          الگوی انتشار مورد انتظار: <strong>{atlasLabel(PUBLICATION_PATTERN_LABELS, data.expectation.pattern, lang)}</strong>
          {' · '}
          {data.expectationEval.status === 'overdue'
            ? `عقب‌افتاده (${data.expectationEval.overdueDays} روز پس از مهلت)`
            : data.expectationEval.status === 'not_expected'
              ? 'بدون انتظار دوره‌ای ثابت (عدم صدور هشدار کاذب)'
              : data.expectationEval.status === 'on_schedule'
                ? 'طبق برنامه'
                : 'نامشخص'}
        </div>
      ) : null}

      {addOpen ? (
        <div className="sa-asmt-card">
          <div className="sa-form-grid">
            <div className="sa-field">
              <label htmlFor="pub-ver">{isEn ? 'Version label' : 'برچسب نسخه'}</label>
              <input id="pub-ver" className="sa-input" value={versionLabel} onChange={(e) => setVersionLabel(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="pub-period">{isEn ? 'Observation period' : 'دوره مشاهده'}</label>
              <input id="pub-period" className="sa-input" value={obsPeriod} onChange={(e) => setObsPeriod(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="pub-date">{isEn ? 'Publication date' : 'تاریخ انتشار'}</label>
              <input id="pub-date" type="date" className="sa-input" value={pubDate} onChange={(e) => setPubDate(e.target.value)} />
            </div>
            <div className="sa-field sa-form-col-full">
              <label htmlFor="pub-note">{isEn ? 'Note' : 'توضیح'}</label>
              <input id="pub-note" className="sa-input" value={note} onChange={(e) => setNote(e.target.value)} />
            </div>
          </div>
          <div style={{ display: 'flex', gap: '0.45rem' }}>
            <Button size="sm" variant="default" disabled={!versionLabel.trim() || addMut.isPending} onClick={() => addMut.mutate()}>
              {isEn ? 'Save' : 'ذخیره'}
            </Button>
            <Button size="sm" onClick={() => setAddOpen(false)}>{isEn ? 'Cancel' : 'انصراف'}</Button>
          </div>
        </div>
      ) : null}

      {data && data.publications.length > 0 ? (
        <div className="sa-table-wrap">
          <table className="sa-table is-compact">
            <thead>
              <tr>
                <th>{isEn ? 'Version' : 'نسخه'}</th>
                <th>{isEn ? 'Period' : 'دوره مشاهده'}</th>
                <th>{isEn ? 'Published' : 'تاریخ انتشار'}</th>
                <th>{isEn ? 'Retrieved' : 'بازیابی'}</th>
                <th>{isEn ? 'Format' : 'قالب'}</th>
              </tr>
            </thead>
            <tbody>
              {data.publications.map((p) => (
                <tr key={p.id}>
                  <td><strong>{p.versionLabel}</strong></td>
                  <td>{p.observationPeriod}</td>
                  <td>{p.publicationDate}</td>
                  <td>{p.retrievalDate ?? 'بازیابی‌نشده'}</td>
                  <td>{p.fileFormatSummary ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div style={{ fontSize: '0.82rem', color: 'var(--ink-secondary)' }}>
          {isEn ? 'No external releases recorded yet.' : 'هنوز سابقه انتشار بیرونی برای این منبع ثبت نشده است.'}
        </div>
      )}

      {data && data.publications.length >= 2 && data.diff ? (
        <div className="sa-asmt-card">
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '0.5rem' }}>
            <strong>
              {isEn ? 'Release comparison:' : 'مقایسه دو نسخه:'} {data.diff.baseLabel} ← {data.diff.targetLabel}
            </strong>
            <div style={{ display: 'flex', gap: '0.4rem' }}>
              <select className="sa-select" value={baseId || data.diff.baseId} onChange={(e) => setBaseId(e.target.value)}>
                {data.publications.map((p) => <option key={p.id} value={p.id}>{p.versionLabel}</option>)}
              </select>
              <select className="sa-select" value={targetId || data.diff.targetId} onChange={(e) => setTargetId(e.target.value)}>
                {data.publications.map((p) => <option key={p.id} value={p.id}>{p.versionLabel}</option>)}
              </select>
            </div>
          </div>

          {data.diff.isSamePeriodCorrection ? (
            <span className="sa-status-tag is-warn" style={{ alignSelf: 'flex-start' }}>
              {isEn ? 'Correction release for the same observation period' : 'نسخه اصلاحی برای همان دوره مشاهده'}
            </span>
          ) : null}

          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.4rem' }}>
            {data.diff.removed.map((f) => (
              <div key={`rem-${f.originalName}`} className="sa-diff-removed">
                حذف فیلد: <strong dir="ltr">{f.originalName}</strong> ({f.persianLabel})
              </div>
            ))}
            {data.diff.added.map((f) => (
              <div key={`add-${f.originalName}`} className="sa-diff-added">
                افزودن فیلد جدید: <strong dir="ltr">{f.originalName}</strong> ({f.persianLabel})
              </div>
            ))}
            {data.diff.changed.map((c, idx) => (
              <div key={`chg-${idx}`} className="sa-diff-changed">
                تغییر در <strong dir="ltr">{c.fieldName}</strong>: {c.fromValue} ← <strong>{c.toValue}</strong>
              </div>
            ))}
            {data.diff.potentialRenames.map((rn, idx) => (
              <div key={`ren-${idx}`} className="sa-diff-changed">
                تغییر نام احتمالی: <strong dir="ltr">{rn.fromField}</strong> ← <strong dir="ltr">{rn.toField}</strong> ({rn.reason})
              </div>
            ))}
          </div>
        </div>
      ) : null}

      {data ? (
        <div className="sa-asmt-card">
          <strong style={{ fontSize: '0.84rem' }}>
            {isEn ? 'Authorized Downstream Impact' : 'تحلیل اثر پایین‌دستی (محدوده مجاز)'}
          </strong>
          <div style={{ fontSize: '0.8rem', display: 'flex', flexWrap: 'wrap', gap: '0.45rem' }}>
            {data.downstreamImpact.confirmedAssets.map((a) => (
              <span key={a.id} className="sa-status-tag is-verified">وابستگی قطعی دارایی: {a.name}</span>
            ))}
            {data.downstreamImpact.potentialProjects.map((p) => (
              <span key={p.id} className="sa-status-tag is-warn">اثر احتمالی پروژه: {p.name}</span>
            ))}
          </div>
          {data.downstreamImpact.unknownImpactNotice ? (
            <div style={{ fontSize: '0.75rem', color: 'var(--ink-secondary)' }}>
              {data.downstreamImpact.unknownImpactNotice}
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
