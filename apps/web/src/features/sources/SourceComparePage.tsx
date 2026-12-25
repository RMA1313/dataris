import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { ChevronDown, ChevronUp, Pin, Plus, Save, X } from 'lucide-react'
import { Button } from '../../shared/ui/Button'
import { EmptyPlate, ErrorNotice, LoadingPlates } from '../../shared/ui/StateViews'
import { IS_SOURCE_PREVIEW_BUILD, sourceAtlasQueryKey } from './source-atlas-api'
import {
  fetchSourceComparison,
  invalidateSourceIntelQueries,
  saveSourceComparison,
} from './source-intel-api'
import {
  atlasLabel,
  COMPARISON_CONCLUSION_LABELS,
  RESEARCH_STATUS_LABELS,
  VARIABLE_STATE_LABELS,
} from './sourceAtlasLabels'
import { SourceAtlasSubNav } from './SourceAtlasSubNav'
import type { ComparisonConclusionKind } from '../../preview/domain/sourceIntelTypes'
import type { ComparisonMatrixResult } from '../../preview/selectors/sourceIntelEngine'
import './sourceAtlas.css'

interface CompareResponse {
  sources: Array<{
    id: string
    code: string
    name: string
    publisherName: string | null
    researchStatus: string
    temporalSummary: string
  }>
  matrix: ComparisonMatrixResult | null
  savedComparisons: Array<{
    id: string
    title: string
    purpose: string
    conclusion: string
    reasoning: string
    authorName: string
    createdAt: string
    sourceIds: string[]
    evidenceSnapshot: Array<{ sourceId: string; code: string; name: string; temporalSummary: string }>
    redactedSnapshotCount: number
  }>
  availableSources: Array<{ id: string; code: string; name: string }>
  canEdit: boolean
}

const GROUP_LABELS: Record<string, { fa: string; en: string }> = {
  identity: { fa: 'هویت و مرجع', en: 'Identity' },
  scope: { fa: 'موضوع و گونه', en: 'Scope & Modality' },
  coverage: { fa: 'پوشش جغرافیایی و زمانی', en: 'Coverage' },
  access: { fa: 'دسترسی و قالب', en: 'Access & Format' },
  structure: { fa: 'ساختار اعلام‌شده', en: 'Declared Structure' },
  reuse: { fa: 'مجوز و بازاستفاده', en: 'Reuse & Policy' },
  quality: { fa: 'وضعیت گردآوری و ارزیابی', en: 'Acquisition & Assessment' },
}

export function SourceComparePage() {
  const { i18n } = useTranslation()
  const isEn = i18n.language.startsWith('en')
  const lang = i18n.language
  const [searchParams, setSearchParams] = useSearchParams()
  const queryClient = useQueryClient()

  const ids = useMemo(() => {
    const raw = searchParams.get('ids') ?? ''
    return [...new Set(raw.split(',').map((s) => s.trim()).filter(Boolean))].slice(0, 5)
  }, [searchParams])

  const [pinnedId, setPinnedId] = useState<string>('')
  const [hideIdentical, setHideIdentical] = useState(false)
  const [showDiffOnly, setShowDiffOnly] = useState(false)
  const [collapsedGroups, setCollapsedGroups] = useState<Record<string, boolean>>({})
  const [pickToAdd, setPickToAdd] = useState('')
  const [saveOpen, setSaveOpen] = useState(false)
  const [saveTitle, setSaveTitle] = useState('')
  const [savePurpose, setSavePurpose] = useState('')
  const [saveConclusion, setSaveConclusion] = useState<ComparisonConclusionKind>('single_preferred')
  const [saveReasoning, setSaveReasoning] = useState('')
  const [saveFallbackId, setSaveFallbackId] = useState('')
  const [saveError, setSaveError] = useState('')

  const query = useQuery({
    queryKey: sourceAtlasQueryKey('compare', ids.join(',')),
    queryFn: () => fetchSourceComparison<CompareResponse>(ids),
    enabled: IS_SOURCE_PREVIEW_BUILD,
  })

  const saveMutation = useMutation({
    mutationFn: () =>
      saveSourceComparison({
        title: saveTitle,
        purpose: savePurpose,
        sourceIds: ids,
        pinnedSourceId: pinnedId || ids[0],
        conclusion: saveConclusion,
        selectedSourceIds: pinnedId ? [pinnedId] : [ids[0]],
        fallbackSourceId: saveFallbackId || null,
        reasoning: saveReasoning,
      }),
    onSuccess: () => {
      setSaveOpen(false)
      setSaveTitle('')
      setSavePurpose('')
      setSaveReasoning('')
      setSaveError('')
      invalidateSourceIntelQueries(queryClient)
    },
    onError: (err: Error) => setSaveError(err.message),
  })

  const data = query.data
  const activePinned = pinnedId && data?.sources.some((s) => s.id === pinnedId) ? pinnedId : data?.sources[0]?.id ?? ''

  const orderedSources = useMemo(() => {
    if (!data) return []
    const list = [...data.sources]
    list.sort((a, b) => (a.id === activePinned ? -1 : b.id === activePinned ? 1 : 0))
    return list
  }, [data, activePinned])

  const groupedRows = useMemo(() => {
    const matrix = data?.matrix
    if (!matrix) return []
    const groups = ['identity', 'scope', 'coverage', 'access', 'structure', 'reuse', 'quality']
    return groups.map((g) => ({
      key: g,
      label: isEn ? GROUP_LABELS[g].en : GROUP_LABELS[g].fa,
      rows: matrix.rows.filter(
        (r) => r.group === g && (!hideIdentical && !showDiffOnly ? true : !r.allIdentical),
      ),
    })).filter((g) => g.rows.length > 0)
  }, [data, hideIdentical, showDiffOnly, isEn])

  if (!IS_SOURCE_PREVIEW_BUILD) {
    return (
      <div className="sa-page">
        <SourceAtlasSubNav />
        <EmptyPlate
          title={isEn ? 'Source comparison requires preview mode' : 'مقایسه پیشرفته منابع در حالت پیش‌نمایش فعال است'}
          description={isEn ? 'Connected comparison API is not configured yet.' : 'قرارداد رسمی API مقایسه منابع در بک‌اند متصل فعال نشده است.'}
        />
      </div>
    )
  }

  const setIds = (next: string[]) => {
    const clean = [...new Set(next)].slice(0, 5)
    if (clean.length === 0) setSearchParams({})
    else setSearchParams({ ids: clean.join(',') })
  }

  return (
    <div className="sa-page">
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '0.75rem' }}>
        <div>
          <h1 style={{ margin: 0, fontSize: '1.3rem', fontWeight: 700 }}>
            {isEn ? 'Source Comparison' : 'مقایسه منابع داده'}
          </h1>
          <p style={{ margin: '0.2rem 0 0', fontSize: '0.84rem', color: 'var(--ink-secondary)' }}>
            {isEn
              ? 'Compare 2 to 5 authorized sources side-by-side with aligned temporal coverage, gaps, and saved decisions.'
              : 'مقایسه ساختاریافته ۲ تا ۵ منبع مجاز همراه با نوار هم‌تراز پوشش زمانی، نمایش وقفه‌ها و ثبت تصمیم ماندگار.'}
          </p>
        </div>
        {data?.canEdit && orderedSources.length >= 2 ? (
          <Button size="sm" onClick={() => setSaveOpen((v) => !v)}>
            <Save size={14} aria-hidden />
            {isEn ? 'Save decision' : 'ثبت تصمیم مقایسه'}
          </Button>
        ) : null}
      </div>

      <SourceAtlasSubNav />

      {query.isLoading ? <LoadingPlates count={3} /> : null}
      {query.error ? <ErrorNotice message={(query.error as Error).message} /> : null}

      {data ? (
        <>
          {/* Source picker bar (2..5 sources) */}
          <div className="sa-section">
            <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '0.5rem', justifyContent: 'space-between' }}>
              <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '0.4rem' }}>
                {orderedSources.map((s) => (
                  <span key={s.id} className="sa-chip">
                    <button
                      type="button"
                      className="sa-chip-btn"
                      title={isEn ? 'Pin as reference' : 'سنجاق به‌عنوان منبع مرجع'}
                      onClick={() => setPinnedId(s.id)}
                    >
                      <Pin size={12} color={s.id === activePinned ? 'var(--accent)' : undefined} />
                    </button>
                    <span>{s.name}</span>
                    <button
                      type="button"
                      className="sa-chip-btn"
                      aria-label={isEn ? `Remove ${s.name}` : `حذف ${s.name}`}
                      onClick={() => setIds(ids.filter((x) => x !== s.id))}
                    >
                      <X size={12} />
                    </button>
                  </span>
                ))}
                {ids.length < 5 ? (
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.3rem' }}>
                    <select
                      className="sa-select"
                      aria-label={isEn ? 'Add source to comparison' : 'افزودن منبع به مقایسه'}
                      value={pickToAdd}
                      onChange={(e) => setPickToAdd(e.target.value)}
                    >
                      <option value="">{isEn ? 'Add source…' : 'انتخاب منبع…'}</option>
                      {data.availableSources
                        .filter((s) => !ids.includes(s.id))
                        .map((s) => (
                          <option key={s.id} value={s.id}>{s.name} ({s.code})</option>
                        ))}
                    </select>
                    <Button
                      size="sm"
                      disabled={!pickToAdd}
                      onClick={() => {
                        if (pickToAdd) {
                          setIds([...ids, pickToAdd])
                          setPickToAdd('')
                        }
                      }}
                    >
                      <Plus size={14} aria-hidden />
                      {isEn ? 'Add' : 'افزودن'}
                    </Button>
                  </span>
                ) : null}
              </div>

              <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '0.6rem', fontSize: '0.8rem' }}>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: '0.3rem', cursor: 'pointer' }}>
                  <input
                    type="checkbox"
                    checked={hideIdentical}
                    onChange={(e) => setHideIdentical(e.target.checked)}
                  />
                  <span>{isEn ? 'Hide identical rows' : 'پنهان‌کردن ردیف‌های یکسان'}</span>
                </label>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: '0.3rem', cursor: 'pointer' }}>
                  <input
                    type="checkbox"
                    checked={showDiffOnly}
                    onChange={(e) => setShowDiffOnly(e.target.checked)}
                  />
                  <span>{isEn ? 'Differences only' : 'فقط تفاوت‌ها'}</span>
                </label>
              </div>
            </div>

            {ids.length < 2 ? (
              <div style={{ fontSize: '0.83rem', color: 'var(--ink-secondary)' }}>
                {isEn
                  ? 'Select at least 2 authorized sources to render the aligned comparison matrix.'
                  : 'برای نمایش ماتریس مقایسه و نوار هم‌تراز زمانی، حداقل ۲ منبع مجاز انتخاب کنید.'}
                {data.savedComparisons.length > 0 ? (
                  <button
                    type="button"
                    className="sa-rail-btn"
                    style={{ width: 'auto', display: 'inline-flex', marginInlineStart: '0.6rem', color: 'var(--accent)' }}
                    onClick={() => setIds(data.savedComparisons[0].sourceIds)}
                  >
                    {isEn ? 'Open saved sample comparison' : 'بازکردن مقایسه ذخیره‌شده نمونه'}
                  </button>
                ) : null}
              </div>
            ) : null}
          </div>

          {/* Save decision drawer */}
          {saveOpen && orderedSources.length >= 2 ? (
            <div className="sa-section">
              <h2 className="sa-section-title">{isEn ? 'Record comparison decision & immutable snapshot' : 'ثبت تصمیم مقایسه و تصویر لحظه‌ای شواهد'}</h2>
              {saveError ? <div className="sa-error-box">{saveError}</div> : null}
              <div className="sa-form-grid">
                <div className="sa-field">
                  <label htmlFor="cmp-title">{isEn ? 'Title' : 'عنوان تصمیم'}</label>
                  <input id="cmp-title" className="sa-input" value={saveTitle} onChange={(e) => setSaveTitle(e.target.value)} />
                </div>
                <div className="sa-field">
                  <label htmlFor="cmp-purpose">{isEn ? 'Purpose' : 'هدف ارزیابی'}</label>
                  <input id="cmp-purpose" className="sa-input" value={savePurpose} onChange={(e) => setSavePurpose(e.target.value)} />
                </div>
                <div className="sa-field">
                  <label htmlFor="cmp-conclusion">{isEn ? 'Conclusion' : 'جمع‌بندی'}</label>
                  <select id="cmp-conclusion" className="sa-select" value={saveConclusion} onChange={(e) => setSaveConclusion(e.target.value as ComparisonConclusionKind)}>
                    {Object.entries(COMPARISON_CONCLUSION_LABELS).map(([k, v]) => (
                      <option key={k} value={k}>{isEn ? v.en : v.fa}</option>
                    ))}
                  </select>
                </div>
                <div className="sa-field">
                  <label htmlFor="cmp-fallback">{isEn ? 'Fallback (optional)' : 'منبع پشتیبان (اختیاری)'}</label>
                  <select id="cmp-fallback" className="sa-select" value={saveFallbackId} onChange={(e) => setSaveFallbackId(e.target.value)}>
                    <option value="">{isEn ? 'None' : 'بدون پشتیبان'}</option>
                    {orderedSources.map((s) => (
                      <option key={s.id} value={s.id}>{s.name}</option>
                    ))}
                  </select>
                </div>
                <div className="sa-field sa-form-col-full">
                  <label htmlFor="cmp-reason">{isEn ? 'Reasoning & limitations' : 'دلیل انتخاب و محدودیت‌ها'}</label>
                  <textarea id="cmp-reason" className="sa-textarea" value={saveReasoning} onChange={(e) => setSaveReasoning(e.target.value)} />
                </div>
              </div>
              <div style={{ display: 'flex', gap: '0.5rem' }}>
                <Button size="sm" disabled={saveMutation.isPending || !saveTitle.trim()} onClick={() => saveMutation.mutate()}>
                  {isEn ? 'Save snapshot' : 'ذخیره تصمیم'}
                </Button>
                <Button size="sm" onClick={() => setSaveOpen(false)}>{isEn ? 'Cancel' : 'انصراف'}</Button>
              </div>
            </div>
          ) : null}

          {/* Aligned normalized temporal strips w/ explicit gaps */}
          {data.matrix && orderedSources.length >= 2 ? (
            <div className="sa-section">
              <h2 className="sa-section-title">
                <span>{isEn ? 'Aligned Temporal Coverage & Gaps' : 'نوار هم‌تراز پوشش زمانی و وقفه‌های شناخته‌شده'}</span>
                {data.matrix.temporalWindow ? (
                  <span style={{ fontSize: '0.78rem', fontWeight: 400, color: 'var(--ink-secondary)' }}>
                    {data.matrix.temporalWindow.minYear} — {data.matrix.temporalWindow.maxYear}
                  </span>
                ) : null}
              </h2>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.55rem' }}>
                {orderedSources.map((s) => {
                  const bar = data.matrix!.temporalBars[s.id]
                  return (
                    <div key={s.id} style={{ display: 'grid', gridTemplateColumns: 'minmax(150px, 220px) minmax(0, 1fr)', gap: '0.75rem', alignItems: 'center' }}>
                      <div style={{ fontSize: '0.8rem', minWidth: 0 }}>
                        <Link to={`/sources/${encodeURIComponent(s.id)}`} style={{ color: 'var(--ink)', fontWeight: 600, textDecoration: 'none' }}>
                          {s.name}
                        </Link>
                        <div style={{ fontSize: '0.72rem', color: 'var(--ink-secondary)' }}>{s.temporalSummary}</div>
                      </div>
                      <div className="sa-compare-bar-track" aria-label={`نوار زمانی ${s.name}`}>
                        {bar?.segments.map((seg, i) => (
                          <div
                            key={`${s.id}-seg-${i}`}
                            className={seg.kind === 'gap' ? 'sa-compare-bar-gap' : 'sa-compare-bar-covered'}
                            style={{ left: `${seg.startPct}%`, width: `${seg.widthPct}%` }}
                            title={seg.kind === 'gap' ? (isEn ? 'Known gap' : 'وقفه شناخته‌شده') : (isEn ? 'Covered' : 'دارای پوشش')}
                          />
                        ))}
                      </div>
                    </div>
                  )
                })}
                <div style={{ fontSize: '0.73rem', color: 'var(--ink-secondary)' }}>
                  {isEn
                    ? 'Hatched segments represent explicitly recorded gaps. Missing boundaries are not plotted as confirmed absence.'
                    : 'بخش‌های هاشورخورده بیانگر وقفه‌های زمانی ثبت‌شده هستند؛ بازه‌های نامشخص به‌عنوان فقدان قطعی نمایش داده نمی‌شوند.'}
                </div>
              </div>
            </div>
          ) : null}

          {/* Side-by-side comparison matrix */}
          {data.matrix && orderedSources.length >= 2 ? (
            <div className="sa-table-wrap">
              <table className="sa-table sa-compare-matrix">
                <thead>
                  <tr>
                    <th style={{ minWidth: 165 }}>{isEn ? 'Attribute' : 'ویژگی'}</th>
                    {orderedSources.map((s, idx) => (
                      <th
                        key={s.id}
                        className={`${s.id === activePinned ? 'is-pinned' : ''} ${idx >= 2 ? 'is-mobile-hidden' : ''}`}
                        style={{ minWidth: 170 }}
                      >
                        <div style={{ display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
                          {s.id === activePinned ? <Pin size={12} color="var(--accent)" /> : null}
                          <Link to={`/sources/${encodeURIComponent(s.id)}`} style={{ color: 'inherit', textDecoration: 'none' }}>
                            {s.name}
                          </Link>
                        </div>
                        <div style={{ fontSize: '0.72rem', fontWeight: 400, color: 'var(--ink-secondary)' }}>
                          {s.code} · {atlasLabel(RESEARCH_STATUS_LABELS, s.researchStatus, lang)}
                        </div>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {groupedRows.map((group) => {
                    const collapsed = Boolean(collapsedGroups[group.key])
                    return (
                      <>
                        <tr key={`grp-${group.key}`}>
                          <td colSpan={orderedSources.length + 1} style={{ background: 'var(--surface-muted)', padding: '0.4rem 0.7rem' }}>
                            <button
                              type="button"
                              onClick={() => setCollapsedGroups((prev) => ({ ...prev, [group.key]: !prev[group.key] }))}
                              style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem', border: 0, background: 'transparent', color: 'var(--ink)', font: 'inherit', fontSize: '0.78rem', fontWeight: 700, cursor: 'pointer' }}
                            >
                              {collapsed ? <ChevronDown size={14} /> : <ChevronUp size={14} />}
                              <span>{group.label}</span>
                            </button>
                          </td>
                        </tr>
                        {!collapsed
                          ? group.rows.map((row) => (
                              <tr key={row.key}>
                                <td style={{ fontWeight: 500, color: 'var(--ink-secondary)' }}>{row.label}</td>
                                {orderedSources.map((s, idx) => (
                                  <td
                                    key={`${row.key}-${s.id}`}
                                    className={`${s.id === activePinned ? 'is-pinned' : ''} ${idx >= 2 ? 'is-mobile-hidden' : ''}`}
                                  >
                                    {row.values[s.id]}
                                  </td>
                                ))}
                              </tr>
                            ))
                          : null}
                      </>
                    )
                  })}
                </tbody>
              </table>
            </div>
          ) : null}

          {/* Variable & field mapping matrix */}
          {data.matrix && data.matrix.variableRows.length > 0 && orderedSources.length >= 2 ? (
            <div className="sa-section">
              <h2 className="sa-section-title">{isEn ? 'Declared Variables Comparison' : 'مقایسه متغیرها و فیلدهای اعلام‌شده'}</h2>
              <div className="sa-table-wrap">
                <table className="sa-table is-compact sa-compare-matrix">
                  <thead>
                    <tr>
                      <th>{isEn ? 'Variable' : 'متغیر / فیلد'}</th>
                      {orderedSources.map((s, idx) => (
                        <th key={s.id} className={idx >= 2 ? 'is-mobile-hidden' : ''}>{s.code}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {data.matrix.variableRows
                      .filter((r) => (!hideIdentical && !showDiffOnly ? true : !r.allIdentical))
                      .map((vrow) => (
                        <tr key={vrow.canonicalKey}>
                          <td style={{ fontWeight: 500 }}>{vrow.label}</td>
                          {orderedSources.map((s, idx) => {
                            const cell = vrow.cells[s.id]
                            return (
                              <td key={`${vrow.canonicalKey}-${s.id}`} className={idx >= 2 ? 'is-mobile-hidden' : ''}>
                                <span
                                  className={`sa-status-tag ${
                                    cell.state === 'confirmed_equivalent' || cell.state === 'present'
                                      ? 'is-verified'
                                      : cell.state === 'missing_verified'
                                        ? 'is-warn'
                                        : ''
                                  }`}
                                >
                                  {atlasLabel(VARIABLE_STATE_LABELS, cell.state, lang)}
                                </span>
                                <div style={{ fontSize: '0.7rem', color: 'var(--ink-secondary)', marginTop: '0.2rem' }}>
                                  {cell.detail}
                                </div>
                              </td>
                            )
                          })}
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}

          {/* Saved comparisons */}
          {data.savedComparisons.length > 0 ? (
            <div className="sa-section">
              <h2 className="sa-section-title">{isEn ? 'Saved Comparison Decisions' : 'تصمیم‌های مقایسه ذخیره‌شده'}</h2>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.65rem' }}>
                {data.savedComparisons.map((cmp) => (
                  <div key={cmp.id} className="sa-asmt-card">
                    <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '0.5rem' }}>
                      <div>
                        <strong>{cmp.title}</strong>
                        <div style={{ fontSize: '0.77rem', color: 'var(--ink-secondary)' }}>
                          {cmp.purpose} · {cmp.authorName} · {cmp.createdAt.slice(0, 10)}
                        </div>
                      </div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                        <span className="sa-status-tag is-accent">
                          {atlasLabel(COMPARISON_CONCLUSION_LABELS, cmp.conclusion, lang)}
                        </span>
                        <Button size="sm" onClick={() => setIds(cmp.sourceIds)}>
                          {isEn ? 'Load' : 'بارگذاری'}
                        </Button>
                      </div>
                    </div>
                    <p style={{ margin: 0, fontSize: '0.82rem', color: 'var(--ink-secondary)' }}>{cmp.reasoning}</p>
                    {cmp.redactedSnapshotCount > 0 ? (
                      <div className="sa-sim-note">
                        {isEn
                          ? `${cmp.redactedSnapshotCount} source(s) in this snapshot are hidden due to current permissions.`
                          : `${cmp.redactedSnapshotCount} منبع از تصویر لحظه‌ای این تصمیم به‌دلیل محدودیت دسترسی فعلی پنهان شده است.`}
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            </div>
          ) : null}
        </>
      ) : null}
    </div>
  )
}
