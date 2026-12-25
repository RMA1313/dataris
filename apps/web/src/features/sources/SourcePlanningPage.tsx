import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Button } from '../../shared/ui/Button'
import { EmptyPlate, ErrorNotice, LoadingPlates } from '../../shared/ui/StateViews'
import { IS_SOURCE_PREVIEW_BUILD, sourceAtlasQueryKey } from './source-atlas-api'
import {
  createAcquisitionPlan,
  createTaskFromAcquisitionPlan,
  fetchAcquisitionPlans,
  invalidateSourceIntelQueries,
  transitionAcquisitionPlan,
} from './source-intel-api'
import { atlasLabel, PLAN_STATE_LABELS, PRIORITY_LABELS } from './sourceAtlasLabels'
import { SourceAtlasSubNav } from './SourceAtlasSubNav'
import type { ReadinessCheckItem } from '../../preview/selectors/sourceIntelEngine'
import './sourceAtlas.css'

interface PlanningResponse {
  plans: Array<{
    id: string
    sourceId: string
    sourceName: string
    sourceCode: string
    methodName: string | null
    requestedInfo: string
    geoScope: string
    temporalScope: string
    purpose: string
    projectId: string | null
    projectName: string | null
    priority: string
    responsibleName: string | null
    teamName: string | null
    targetDate: string | null
    state: string
    linkedTaskIds: string[]
    approvedByName: string | null
    cadence: string
    readiness: { readyForApproval: boolean; items: ReadinessCheckItem[] }
  }>
  options: {
    sources: Array<{
      id: string
      code: string
      name: string
      methods: Array<{ id: string; displayName: string }>
      assessments: Array<{ id: string; purpose: string; state: string }>
    }>
    projects: Array<{ id: string; name: string }>
    users: Array<{ id: string; name: string }>
    teams: Array<{ id: string; name: string }>
  }
  canEdit: boolean
}

export function SourcePlanningPage() {
  const { i18n } = useTranslation()
  const isEn = i18n.language.startsWith('en')
  const lang = i18n.language
  const queryClient = useQueryClient()

  const [createOpen, setCreateOpen] = useState(false)
  const [sourceId, setSourceId] = useState('')
  const [methodId, setMethodId] = useState('')
  const [requestedInfo, setRequestedInfo] = useState('')
  const [purpose, setPurpose] = useState('')
  const [geoScope, setGeoScope] = useState('کشوری')
  const [temporalScope, setTemporalScope] = useState('2020 تا 2025')
  const [projectId, setProjectId] = useState('')
  const [targetDate, setTargetDate] = useState('2027-02-15')
  const [responsibleUserId, setResponsibleUserId] = useState('')
  const [feedback, setFeedback] = useState('')

  const query = useQuery({
    queryKey: sourceAtlasQueryKey('planning'),
    queryFn: () => fetchAcquisitionPlans<PlanningResponse>(),
    enabled: IS_SOURCE_PREVIEW_BUILD,
  })

  const createMut = useMutation({
    mutationFn: () =>
      createAcquisitionPlan({
        sourceId,
        accessMethodId: methodId || null,
        requestedInfo,
        purpose,
        geoScope,
        temporalScope,
        projectId: projectId || null,
        responsibleUserId: responsibleUserId || null,
        targetDate: targetDate || null,
      }),
    onSuccess: () => {
      setCreateOpen(false)
      setRequestedInfo('')
      setPurpose('')
      setFeedback(isEn ? 'Acquisition intent saved.' : 'برنامه گردآوری (قصد اجرا) با موفقیت ثبت شد.')
      invalidateSourceIntelQueries(queryClient)
    },
    onError: (err: Error) => setFeedback(err.message),
  })

  const stateMut = useMutation({
    mutationFn: ({ id, state }: { id: string; state: 'approved' | 'deferred' }) =>
      transitionAcquisitionPlan(id, state),
    onSuccess: () => {
      setFeedback(isEn ? 'Plan updated.' : 'وضعیت برنامه گردآوری به‌روزرسانی شد.')
      invalidateSourceIntelQueries(queryClient)
    },
    onError: (err: Error) => setFeedback(err.message),
  })

  const taskMut = useMutation({
    mutationFn: (id: string) => createTaskFromAcquisitionPlan(id),
    onSuccess: (res) => {
      setFeedback(
        res.reused
          ? (isEn ? `Reused existing task: ${res.task.title}` : `فعالیت مرتبط قبلی بدون ایجاد تکراری بازیابی شد: ${res.task.title}`)
          : (isEn ? `Created task: ${res.task.title}` : `فعالیت کاری یکتا در فضای کاری و تقویم ایجاد شد: ${res.task.title}`),
      )
      invalidateSourceIntelQueries(queryClient)
    },
    onError: (err: Error) => setFeedback(err.message),
  })

  if (!IS_SOURCE_PREVIEW_BUILD) {
    return (
      <div className="sa-page">
        <SourceAtlasSubNav />
        <EmptyPlate
          title={isEn ? 'Acquisition planning requires preview mode' : 'برنامه‌ریزی گردآوری در حالت پیش‌نمایش فعال است'}
          description={isEn ? 'Plans record acquisition intent only and never execute live fetches.' : 'این بخش صرفاً قصد گردآوری را ثبت می‌کند و اجرای خودکار دریافت را آغاز نمی‌کند.'}
        />
      </div>
    )
  }

  const data = query.data
  const pickedSource = data?.options.sources.find((s) => s.id === sourceId)

  return (
    <div className="sa-page">
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '0.75rem' }}>
        <div>
          <h1 style={{ margin: 0, fontSize: '1.3rem', fontWeight: 700 }}>
            {isEn ? 'Acquisition Preparation & Planning' : 'آماده‌سازی و برنامه‌ریزی گردآوری منابع'}
          </h1>
          <p style={{ margin: '0.2rem 0 0', fontSize: '0.84rem', color: 'var(--ink-secondary)' }}>
            {isEn
              ? 'Records preparation intent and readiness checks only — never triggers live acquisition execution.'
              : 'ثبت قصد گردآوری، ارزیابی آمادگی و ارجاع یکتا به وظایف کاری — بدون آغاز اجرای واقعی دریافت.'}
          </p>
        </div>
        {data?.canEdit ? (
          <Button variant="default" size="sm" onClick={() => setCreateOpen((v) => !v)}>
            {isEn ? 'New acquisition plan' : 'ثبت برنامه گردآوری جدید'}
          </Button>
        ) : null}
      </div>

      <SourceAtlasSubNav />

      {feedback ? <div className="sa-sim-note">{feedback}</div> : null}
      {query.isLoading ? <LoadingPlates count={3} /> : null}
      {query.error ? <ErrorNotice message={(query.error as Error).message} /> : null}

      {createOpen && data ? (
        <div className="sa-section">
          <h2 className="sa-section-title">{isEn ? 'Create acquisition intent' : 'ثبت قصد گردآوری جدید'}</h2>
          <div className="sa-form-grid">
            <div className="sa-field">
              <label htmlFor="pl-src">{isEn ? 'Source' : 'منبع'}</label>
              <select id="pl-src" className="sa-select" value={sourceId} onChange={(e) => { setSourceId(e.target.value); setMethodId('') }}>
                <option value="">{isEn ? 'Select source…' : 'انتخاب منبع…'}</option>
                {data.options.sources.map((s) => <option key={s.id} value={s.id}>{s.name} ({s.code})</option>)}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="pl-method">{isEn ? 'Method' : 'روش دسترسی'}</label>
              <select id="pl-method" className="sa-select" value={methodId} onChange={(e) => setMethodId(e.target.value)}>
                <option value="">{isEn ? 'Select method…' : 'انتخاب روش…'}</option>
                {(pickedSource?.methods ?? []).map((m) => <option key={m.id} value={m.id}>{m.displayName}</option>)}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="pl-proj">{isEn ? 'Project (optional — supports org-driven)' : 'پروژه (اختیاری — مستقل از کارفرما مجاز است)'}</label>
              <select id="pl-proj" className="sa-select" value={projectId} onChange={(e) => setProjectId(e.target.value)}>
                <option value="">{isEn ? 'Independent org initiative' : 'اقدام مستقل داخلی سازمان'}</option>
                {data.options.projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="pl-owner">{isEn ? 'Responsible' : 'مسئول پیگیری'}</label>
              <select id="pl-owner" className="sa-select" value={responsibleUserId} onChange={(e) => setResponsibleUserId(e.target.value)}>
                <option value="">{isEn ? 'Current user' : 'کاربر فعلی'}</option>
                {data.options.users.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="pl-info">{isEn ? 'Requested info' : 'داده مورد انتظار'}</label>
              <input id="pl-info" className="sa-input" value={requestedInfo} onChange={(e) => setRequestedInfo(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="pl-purpose">{isEn ? 'Purpose' : 'هدف'}</label>
              <input id="pl-purpose" className="sa-input" value={purpose} onChange={(e) => setPurpose(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="pl-geo">{isEn ? 'Geo scope' : 'محدوده جغرافیایی'}</label>
              <input id="pl-geo" className="sa-input" value={geoScope} onChange={(e) => setGeoScope(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="pl-temp">{isEn ? 'Temporal scope' : 'بازه زمانی'}</label>
              <input id="pl-temp" className="sa-input" value={temporalScope} onChange={(e) => setTemporalScope(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="pl-date">{isEn ? 'Target date' : 'تاریخ هدف'}</label>
              <input id="pl-date" type="date" className="sa-input" value={targetDate} onChange={(e) => setTargetDate(e.target.value)} />
            </div>
          </div>
          <div style={{ display: 'flex', gap: '0.5rem' }}>
            <Button variant="default" size="sm" disabled={!sourceId || !requestedInfo.trim() || !purpose.trim() || createMut.isPending} onClick={() => createMut.mutate()}>
              {isEn ? 'Save plan' : 'ذخیره برنامه'}
            </Button>
            <Button size="sm" onClick={() => setCreateOpen(false)}>{isEn ? 'Cancel' : 'انصراف'}</Button>
          </div>
        </div>
      ) : null}

      {data ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.9rem' }}>
          {data.plans.map((pl) => (
            <div key={pl.id} className="sa-section">
              <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '0.5rem' }}>
                <div>
                  <Link to={`/sources/${encodeURIComponent(pl.sourceId)}`} style={{ fontSize: '1rem', fontWeight: 700, color: 'var(--ink)', textDecoration: 'none' }}>
                    {pl.sourceName}
                  </Link>{' '}
                  <span className="sa-item-code">({pl.sourceCode})</span>
                  <div style={{ fontSize: '0.82rem', color: 'var(--ink-secondary)', marginTop: '0.15rem' }}>
                    {pl.requestedInfo} · {pl.purpose}
                  </div>
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', alignItems: 'center' }}>
                  <span className="sa-status-tag is-accent">{atlasLabel(PLAN_STATE_LABELS, pl.state, lang)}</span>
                  <span className="sa-status-tag">{atlasLabel(PRIORITY_LABELS, pl.priority, lang)}</span>
                  <span className="sa-status-tag">{pl.projectName ?? (isEn ? 'Org-driven' : 'مستقل داخلی')}</span>
                </div>
              </div>

              <div className="sa-kv-grid" style={{ fontSize: '0.8rem' }}>
                <div><span className="sa-aside-label">{isEn ? 'Method' : 'روش دسترسی'}: </span>{pl.methodName ?? 'نامشخص'}</div>
                <div><span className="sa-aside-label">{isEn ? 'Geo / Time' : 'محدوده'}: </span>{pl.geoScope} · {pl.temporalScope}</div>
                <div><span className="sa-aside-label">{isEn ? 'Owner' : 'مسئول'}: </span>{pl.responsibleName ?? 'نامشخص'}</div>
                <div><span className="sa-aside-label">{isEn ? 'Target' : 'موعد هدف'}: </span>{pl.targetDate ?? 'نامشخص'}</div>
              </div>

              <div className="sa-checklist">
                <div style={{ fontSize: '0.78rem', fontWeight: 600, color: 'var(--ink-secondary)' }}>
                  {isEn ? 'Readiness checklist' : 'فهرست بررسی آمادگی گردآوری'}
                </div>
                {pl.readiness.items.map((chk) => (
                  <div key={chk.key} className="sa-check-row">
                    <div>
                      <strong>{chk.label}</strong>
                      {chk.mandatory ? <span style={{ color: 'var(--ink-secondary)', fontSize: '0.72rem' }}> ({isEn ? 'mandatory' : 'الزامی'})</span> : null}
                      <div style={{ fontSize: '0.74rem', color: 'var(--ink-secondary)' }}>{chk.note}</div>
                    </div>
                    <span className={`sa-status-tag ${chk.status === 'ready' ? 'is-verified' : chk.status === 'missing' ? 'is-warn' : ''}`}>
                      {chk.status === 'ready' ? 'آماده' : chk.status === 'missing' ? 'ناقص' : 'نامربوط'}
                    </span>
                  </div>
                ))}
              </div>

              {data.canEdit ? (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', alignItems: 'center' }}>
                  {pl.state !== 'approved' && pl.state !== 'scheduled_intent' ? (
                    <Button
                      size="sm"
                      variant="default"
                      disabled={!pl.readiness.readyForApproval || stateMut.isPending}
                      onClick={() => stateMut.mutate({ id: pl.id, state: 'approved' })}
                    >
                      {isEn ? 'Approve intent' : 'تصویب قصد گردآوری'}
                    </Button>
                  ) : null}
                  <Button
                    size="sm"
                    disabled={taskMut.isPending}
                    onClick={() => taskMut.mutate(pl.id)}
                  >
                    {pl.linkedTaskIds.length > 0
                      ? (isEn ? 'Open / reuse linked task' : `بازیابی فعالیت یکتا (${pl.linkedTaskIds.length})`)
                      : (isEn ? 'Create workspace task' : 'ایجاد فعالیت یکتا در فضای کاری')}
                  </Button>
                  {pl.state !== 'deferred' ? (
                    <Button size="sm" onClick={() => stateMut.mutate({ id: pl.id, state: 'deferred' })}>
                      {isEn ? 'Defer' : 'تعویق'}
                    </Button>
                  ) : null}
                </div>
              ) : null}
            </div>
          ))}
        </div>
      ) : null}
    </div>
  )
}
