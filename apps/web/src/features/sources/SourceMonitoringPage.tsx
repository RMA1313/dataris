import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Button } from '../../shared/ui/Button'
import { EmptyPlate, ErrorNotice, LoadingPlates } from '../../shared/ui/StateViews'
import { IS_SOURCE_PREVIEW_BUILD, sourceAtlasQueryKey } from './source-atlas-api'
import {
  fetchSourceMonitoring,
  invalidateSourceIntelQueries,
  recordMonitoringObservation,
  updateMonitoringFinding,
  upsertPublicationExpectation,
} from './source-intel-api'
import {
  atlasLabel,
  FINDING_KIND_LABELS,
  OBSERVATION_RESULT_LABELS,
  OBSERVATION_TYPE_LABELS,
  PUBLICATION_PATTERN_LABELS,
} from './sourceAtlasLabels'
import { SourceAtlasSubNav } from './SourceAtlasSubNav'
import type {
  MonitoringObservationResult,
  MonitoringObservationType,
  PublicationPattern,
} from '../../preview/domain/sourceIntelTypes'
import './sourceAtlas.css'

interface MonitoringResponse {
  findings: Array<{
    id: string
    sourceId: string
    sourceName: string
    sourceCode: string
    kind: string
    severity: string
    summary: string
    evidenceNote: string
    detectedAt: string
    status: 'open' | 'acknowledged' | 'resolved'
    assignedName: string | null
    resolutionReason: string | null
  }>
  observations: Array<{
    id: string
    sourceId: string
    sourceName: string
    observationType: string
    result: string
    observedAt: string
    observerName: string
    evidenceNote: string
    methodName: string | null
    isSimulated: true
  }>
  expectations: Array<{
    sourceId: string
    sourceName: string
    pattern: string
    expectedCadenceLabel: string
    delayDays: number
    graceDays: number
    expectedNextReleaseAt: string | null
    scheduleStatus: 'on_schedule' | 'overdue' | 'not_expected' | 'unknown'
    overdueDays: number
    latestAccessibility: string
  }>
  summary: { open: number; acknowledged: number; resolved: number; overdueExpectations: number }
  sources: Array<{ id: string; code: string; name: string; methods: Array<{ id: string; displayName: string }> }>
  canEdit: boolean
}

export function SourceMonitoringPage() {
  const { i18n } = useTranslation()
  const isEn = i18n.language.startsWith('en')
  const lang = i18n.language
  const queryClient = useQueryClient()

  const [statusFilter, setStatusFilter] = useState('all')
  const [obsSourceId, setObsSourceId] = useState('')
  const [obsMethodId, setObsMethodId] = useState('')
  const [obsType, setObsType] = useState<MonitoringObservationType>('accessibility')
  const [obsResult, setObsResult] = useState<MonitoringObservationResult>('observed_degraded')
  const [obsNote, setObsNote] = useState('')
  const [resolveDraft, setResolveDraft] = useState<Record<string, string>>({})
  const [expSourceId, setExpSourceId] = useState('')
  const [expPattern, setExpPattern] = useState<PublicationPattern>('irregular')
  const [expLabel, setExpLabel] = useState('')

  const query = useQuery({
    queryKey: sourceAtlasQueryKey('monitoring', statusFilter),
    queryFn: () => fetchSourceMonitoring<MonitoringResponse>({ status: statusFilter }),
    enabled: IS_SOURCE_PREVIEW_BUILD,
  })

  const obsMut = useMutation({
    mutationFn: () =>
      recordMonitoringObservation({
        sourceId: obsSourceId,
        accessMethodId: obsMethodId || null,
        observationType: obsType,
        result: obsResult,
        evidenceNote: obsNote,
      }),
    onSuccess: () => {
      setObsNote('')
      invalidateSourceIntelQueries(queryClient)
    },
  })

  const findingMut = useMutation({
    mutationFn: ({ id, action, reason }: { id: string; action: 'acknowledge' | 'resolve' | 'reopen'; reason?: string }) =>
      updateMonitoringFinding(id, { action, reason }),
    onSuccess: () => invalidateSourceIntelQueries(queryClient),
  })

  const expMut = useMutation({
    mutationFn: () =>
      upsertPublicationExpectation(expSourceId, {
        pattern: expPattern,
        expectedCadenceLabel: expLabel || atlasLabel(PUBLICATION_PATTERN_LABELS, expPattern, lang),
      }),
    onSuccess: () => {
      setExpLabel('')
      invalidateSourceIntelQueries(queryClient)
    },
  })

  if (!IS_SOURCE_PREVIEW_BUILD) {
    return (
      <div className="sa-page">
        <SourceAtlasSubNav />
        <EmptyPlate
          title={isEn ? 'Monitoring console requires preview mode' : 'کنسول پایش منابع در حالت پیش‌نمایش فعال است'}
          description={isEn ? 'No live network probes are executed from the browser.' : 'هیچ درخواست شبکه مستقیمی به منابع بیرونی از مرورگر ارسال نمی‌شود.'}
        />
      </div>
    )
  }

  const data = query.data
  const pickedSource = data?.sources.find((s) => s.id === obsSourceId)

  return (
    <div className="sa-page">
      <div>
        <h1 style={{ margin: 0, fontSize: '1.3rem', fontWeight: 700 }}>
          {isEn ? 'Source Monitoring & Freshness' : 'پایش، دسترس‌پذیری و تازگی منابع'}
        </h1>
        <p style={{ margin: '0.2rem 0 0', fontSize: '0.84rem', color: 'var(--ink-secondary)' }}>
          {isEn
            ? 'All observations are simulated preview entries. Irregular and unknown patterns never trigger false overdue alerts.'
            : 'تمام مشاهدات به‌صورت شبیه‌سازی‌شده در پیش‌نمایش ثبت می‌شوند و هیچ کاوش زنده شبکه‌ای به منابع بیرونی انجام نمی‌شود.'}
        </p>
      </div>

      <SourceAtlasSubNav />

      {query.isLoading ? <LoadingPlates count={3} /> : null}
      {query.error ? <ErrorNotice message={(query.error as Error).message} /> : null}

      {data ? (
        <>
          <div className="sa-summary-strip">
            <div className="sa-summary-cell">
              <span className="sa-summary-label">{isEn ? 'Open findings' : 'یافته‌های باز'}</span>
              <span className="sa-summary-num">{data.summary.open}</span>
            </div>
            <div className="sa-summary-cell">
              <span className="sa-summary-label">{isEn ? 'Acknowledged' : 'در حال پیگیری (تأییدشده)'}</span>
              <span className="sa-summary-num">{data.summary.acknowledged}</span>
            </div>
            <div className="sa-summary-cell">
              <span className="sa-summary-label">{isEn ? 'Resolved' : 'حل‌شده'}</span>
              <span className="sa-summary-num">{data.summary.resolved}</span>
            </div>
            <div className="sa-summary-cell">
              <span className="sa-summary-label">{isEn ? 'Overdue periodic releases' : 'انتشارهای دوره‌ای عقب‌افتاده'}</span>
              <span className="sa-summary-num">{data.summary.overdueExpectations}</span>
            </div>
          </div>

          <div className="sa-sim-note">
            {isEn
              ? 'Simulated monitoring mode: accessibility, freshness, publication schedule, and internal asset usability remain strictly separate dimensions.'
              : 'توجه: دسترس‌پذیری فنی، تازگی داده، برنامه انتشار و اعتبار دارایی‌های دریافت‌شده قبلی به‌صورت کاملاً مستقل نمایش داده می‌شوند.'}
          </div>

          {/* Findings queue */}
          <div className="sa-section">
            <div className="sa-section-title">
              <span>{isEn ? 'Monitoring Findings Queue' : 'صف یافته‌ها و هشدارهای پایش'}</span>
              <select className="sa-select" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
                <option value="all">{isEn ? 'All statuses' : 'همه وضعیت‌ها'}</option>
                <option value="open">{isEn ? 'Open' : 'باز'}</option>
                <option value="acknowledged">{isEn ? 'Acknowledged' : 'تأییدشده'}</option>
                <option value="resolved">{isEn ? 'Resolved' : 'حل‌شده'}</option>
              </select>
            </div>
            {data.findings.length === 0 ? (
              <div style={{ fontSize: '0.83rem', color: 'var(--ink-secondary)' }}>
                {isEn ? 'No findings match the current filter.' : 'یافته‌ای در این فیلتر وجود ندارد.'}
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
                {data.findings.map((f) => (
                  <div key={f.id} className="sa-asmt-card">
                    <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '0.5rem' }}>
                      <div>
                        <Link to={`/sources/${encodeURIComponent(f.sourceId)}`} style={{ fontWeight: 600, color: 'var(--ink)', textDecoration: 'none' }}>
                          {f.sourceName}
                        </Link>{' '}
                        <span className="sa-item-code">({f.sourceCode})</span>
                        <div style={{ fontSize: '0.82rem', marginTop: '0.15rem' }}>{f.summary}</div>
                      </div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
                        <span className={`sa-status-tag ${f.severity === 'critical' ? 'is-restricted' : f.severity === 'warning' ? 'is-warn' : ''}`}>
                          {atlasLabel(FINDING_KIND_LABELS, f.kind, lang)}
                        </span>
                        <span className="sa-status-tag">{f.status === 'open' ? 'باز' : f.status === 'acknowledged' ? 'در حال پیگیری' : 'حل‌شده'}</span>
                      </div>
                    </div>
                    <div style={{ fontSize: '0.77rem', color: 'var(--ink-secondary)' }}>{f.evidenceNote}</div>
                    {f.resolutionReason ? (
                      <div style={{ fontSize: '0.77rem', color: '#15803d' }}>دلیل بسته‌شدن: {f.resolutionReason}</div>
                    ) : null}
                    {data.canEdit ? (
                      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '0.45rem' }}>
                        {f.status === 'open' ? (
                          <Button size="sm" onClick={() => findingMut.mutate({ id: f.id, action: 'acknowledge' })}>
                            {isEn ? 'Acknowledge' : 'تأیید و شروع پیگیری'}
                          </Button>
                        ) : null}
                        {f.status !== 'resolved' ? (
                          <>
                            <input
                              className="sa-input"
                              placeholder={isEn ? 'Resolution reason (required)' : 'دلیل حل‌شدن (الزامی)'}
                              value={resolveDraft[f.id] ?? ''}
                              onChange={(e) => setResolveDraft((prev) => ({ ...prev, [f.id]: e.target.value }))}
                            />
                            <Button
                              size="sm"
                              variant="default"
                              disabled={!(resolveDraft[f.id] ?? '').trim()}
                              onClick={() => findingMut.mutate({ id: f.id, action: 'resolve', reason: resolveDraft[f.id] })}
                            >
                              {isEn ? 'Resolve' : 'بستن یافته'}
                            </Button>
                          </>
                        ) : (
                          <Button size="sm" onClick={() => findingMut.mutate({ id: f.id, action: 'reopen' })}>
                            {isEn ? 'Reopen' : 'بازگشایی'}
                          </Button>
                        )}
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Record simulated observation */}
          {data.canEdit ? (
            <div className="sa-section">
              <h2 className="sa-section-title">{isEn ? 'Record Simulated Observation' : 'ثبت مشاهده شبیه‌سازی‌شده جدید'}</h2>
              <div className="sa-form-grid">
                <div className="sa-field">
                  <label htmlFor="obs-src">{isEn ? 'Source' : 'منبع'}</label>
                  <select id="obs-src" className="sa-select" value={obsSourceId} onChange={(e) => { setObsSourceId(e.target.value); setObsMethodId('') }}>
                    <option value="">{isEn ? 'Select source…' : 'انتخاب منبع…'}</option>
                    {data.sources.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                  </select>
                </div>
                <div className="sa-field">
                  <label htmlFor="obs-method">{isEn ? 'Access method' : 'روش دسترسی'}</label>
                  <select id="obs-method" className="sa-select" value={obsMethodId} onChange={(e) => setObsMethodId(e.target.value)}>
                    <option value="">{isEn ? 'General / All' : 'کلی منبع'}</option>
                    {(pickedSource?.methods ?? []).map((m) => <option key={m.id} value={m.id}>{m.displayName}</option>)}
                  </select>
                </div>
                <div className="sa-field">
                  <label htmlFor="obs-type">{isEn ? 'Observation type' : 'نوع مشاهده'}</label>
                  <select id="obs-type" className="sa-select" value={obsType} onChange={(e) => setObsType(e.target.value as MonitoringObservationType)}>
                    {Object.entries(OBSERVATION_TYPE_LABELS).map(([k, v]) => <option key={k} value={k}>{isEn ? v.en : v.fa}</option>)}
                  </select>
                </div>
                <div className="sa-field">
                  <label htmlFor="obs-res">{isEn ? 'Result' : 'نتیجه'}</label>
                  <select id="obs-res" className="sa-select" value={obsResult} onChange={(e) => setObsResult(e.target.value as MonitoringObservationResult)}>
                    {Object.entries(OBSERVATION_RESULT_LABELS).map(([k, v]) => <option key={k} value={k}>{isEn ? v.en : v.fa}</option>)}
                  </select>
                </div>
                <div className="sa-field sa-form-col-full">
                  <label htmlFor="obs-note">{isEn ? 'Evidence note' : 'یادداشت و شاهد مشاهده'}</label>
                  <input id="obs-note" className="sa-input" value={obsNote} onChange={(e) => setObsNote(e.target.value)} />
                </div>
              </div>
              <div>
                <Button variant="default" size="sm" disabled={!obsSourceId || obsMut.isPending} onClick={() => obsMut.mutate()}>
                  {isEn ? 'Save simulated observation' : 'ثبت مشاهده شبیه‌سازی‌شده'}
                </Button>
              </div>
            </div>
          ) : null}

          {/* Publication expectations table */}
          <div className="sa-section">
            <h2 className="sa-section-title">{isEn ? 'Publication Expectations' : 'الگوی انتظار انتشار منابع'}</h2>
            <div className="sa-table-wrap">
              <table className="sa-table is-compact">
                <thead>
                  <tr>
                    <th>{isEn ? 'Source' : 'منبع'}</th>
                    <th>{isEn ? 'Pattern' : 'الگو'}</th>
                    <th>{isEn ? 'Delay / Grace' : 'تأخیر / مهلت (روز)'}</th>
                    <th>{isEn ? 'Schedule status' : 'وضعیت زمان‌بندی'}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.expectations.map((e) => (
                    <tr key={e.sourceId}>
                      <td><Link to={`/sources/${encodeURIComponent(e.sourceId)}`}>{e.sourceName}</Link></td>
                      <td>{atlasLabel(PUBLICATION_PATTERN_LABELS, e.pattern, lang)}</td>
                      <td style={{ fontVariantNumeric: 'tabular-nums' }}>{e.delayDays} / {e.graceDays}</td>
                      <td>
                        <span className={`sa-status-tag ${e.scheduleStatus === 'overdue' ? 'is-warn' : e.scheduleStatus === 'on_schedule' ? 'is-verified' : ''}`}>
                          {e.scheduleStatus === 'overdue'
                            ? (isEn ? `Overdue (${e.overdueDays}d)` : `عقب‌افتاده (${e.overdueDays} روز)`)
                            : e.scheduleStatus === 'on_schedule'
                              ? (isEn ? 'On schedule' : 'طبق برنامه')
                              : e.scheduleStatus === 'not_expected'
                                ? (isEn ? 'Irregular / no overdue alert' : 'بدون انتظار دوره‌ای ثابت')
                                : (isEn ? 'Unknown' : 'نامشخص')}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {data.canEdit ? (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem', alignItems: 'center' }}>
                <select className="sa-select" value={expSourceId} onChange={(e) => setExpSourceId(e.target.value)}>
                  <option value="">{isEn ? 'Update source expectation…' : 'به‌روزرسانی الگوی انتظار منبع…'}</option>
                  {data.sources.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
                <select className="sa-select" value={expPattern} onChange={(e) => setExpPattern(e.target.value as PublicationPattern)}>
                  {Object.entries(PUBLICATION_PATTERN_LABELS).map(([k, v]) => <option key={k} value={k}>{isEn ? v.en : v.fa}</option>)}
                </select>
                <input className="sa-input" placeholder={isEn ? 'Label' : 'توضیح کوتاه'} value={expLabel} onChange={(e) => setExpLabel(e.target.value)} />
                <Button size="sm" disabled={!expSourceId || expMut.isPending} onClick={() => expMut.mutate()}>
                  {isEn ? 'Save pattern' : 'ذخیره الگو'}
                </Button>
              </div>
            ) : null}
          </div>

          {/* Recent simulated observations */}
          <div className="sa-section">
            <h2 className="sa-section-title">{isEn ? 'Recent Observations (Simulated)' : 'تاریخچه مشاهدات اخیر (شبیه‌سازی‌شده)'}</h2>
            <div className="sa-table-wrap">
              <table className="sa-table is-compact">
                <thead>
                  <tr>
                    <th>{isEn ? 'Source' : 'منبع'}</th>
                    <th>{isEn ? 'Type' : 'نوع'}</th>
                    <th>{isEn ? 'Result' : 'نتیجه'}</th>
                    <th>{isEn ? 'Observer' : 'ثبت‌کننده'}</th>
                    <th>{isEn ? 'Note' : 'توضیح'}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.observations.map((o) => (
                    <tr key={o.id}>
                      <td><Link to={`/sources/${encodeURIComponent(o.sourceId)}`}>{o.sourceName}</Link></td>
                      <td>{atlasLabel(OBSERVATION_TYPE_LABELS, o.observationType, lang)}</td>
                      <td><span className="sa-status-tag">{atlasLabel(OBSERVATION_RESULT_LABELS, o.result, lang)}</span></td>
                      <td>{o.observerName}</td>
                      <td style={{ fontSize: '0.78rem', color: 'var(--ink-secondary)' }}>{o.evidenceNote}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      ) : null}
    </div>
  )
}
