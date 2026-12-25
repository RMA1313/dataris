import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  BookmarkPlus,
  Building2,
  Columns3,
  FolderPlus,
  LayoutList,
  Lock,
  Plus,
  Search,
  SlidersHorizontal,
  Table2,
  X,
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { GlobalSourcesPage } from '../global/GlobalPages'
import { PageContainer } from '../../shared/ui/PageContainer'
import { PageHeader } from '../../shared/ui/PageHeader'
import { SourceAtlasSubNav } from './SourceAtlasSubNav'
import { Button } from '../../shared/ui/Button'
import { InspectorPanel } from '../../shared/ui/InspectorPanel'
import { Dialog } from '../../shared/ui/Dialog'
import { EmptyPlate, ErrorNotice, LoadingPlates } from '../../shared/ui/StateViews'
import { isPreviewMode } from '../../shared/runtime'
import {
  createCollection,
  fetchSourceAtlasList,
  fetchSourceProfile,
  invalidateSourceAtlasQueries,
  IS_SOURCE_PREVIEW_BUILD,
  saveSourceView,
  sourceAtlasQueryKey,
  updateCollectionItems,
  type SourceAtlasListItemDTO,
  type SourceAtlasQueryParams,
} from './source-atlas-api'
import {
  ACCESS_METHOD_LABELS,
  ACQUISITION_DERIVED_LABELS,
  AUTH_LABELS,
  MODALITY_LABELS,
  RESEARCH_STATUS_LABELS,
  TEMPORAL_MATCH_LABELS,
  atlasLabel,
} from './sourceAtlasLabels'
import { PublisherMonogram } from './SourceIdentityMarks'
import { SourceRegistrationDialog } from './SourceRegistrationDialog'
import './sourceAtlas.css'

const PAGE_SIZE = 20

const ALL_COLUMNS = [
  { id: 'code', fa: 'کد', en: 'Code' },
  { id: 'publisher', fa: 'ناشر / بستر', en: 'Publisher / Platform' },
  { id: 'subject', fa: 'موضوع', en: 'Subject' },
  { id: 'modality', fa: 'نوع داده', en: 'Modality' },
  { id: 'geo', fa: 'پوشش مکانی', en: 'Geography' },
  { id: 'temporal', fa: 'بازه زمانی', en: 'Temporal' },
  { id: 'frequency', fa: 'تواتر', en: 'Cadence' },
  { id: 'access', fa: 'روش دسترسی', en: 'Access' },
  { id: 'research', fa: 'وضعیت بررسی', en: 'Review' },
  { id: 'acquisition', fa: 'دریافت', en: 'Acquisition' },
  { id: 'assets', fa: 'دارایی‌ها', en: 'Assets' },
  { id: 'responsible', fa: 'مسئول', en: 'Owner' },
] as const

type ColumnId = (typeof ALL_COLUMNS)[number]['id']

const DEFAULT_COLUMNS: ColumnId[] = [
  'publisher',
  'modality',
  'geo',
  'temporal',
  'access',
  'research',
  'acquisition',
  'assets',
]

function statusToneClass(status: string): string {
  if (status === 'assessed' || status === 'previously_acquired' || status === 'observed_accessible') {
    return 'sa-status-tag is-verified'
  }
  if (status === 'last_acquisition_failed' || status === 'observed_degraded' || status === 'observed_unavailable') {
    return 'sa-status-tag is-warn'
  }
  if (status === 'rejected_for_purpose') {
    return 'sa-status-tag is-restricted'
  }
  if (status === 'under_investigation' || status === 'documented' || status === 'acquisition_in_progress') {
    return 'sa-status-tag is-accent'
  }
  return 'sa-status-tag'
}

export function SourceAtlasPage() {
  if (!IS_SOURCE_PREVIEW_BUILD || !isPreviewMode()) {
    return <GlobalSourcesPage />
  }
  return <PreviewSourceAtlasWorkspace />
}

function PreviewSourceAtlasWorkspace() {
  const { i18n } = useTranslation()
  const lang = i18n.language
  const isEn = lang.startsWith('en')
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const searchInputRef = useRef<HTMLInputElement | null>(null)

  const [viewMode, setViewMode] = useState<'editorial' | 'table'>(
    searchParams.get('view') === 'table' ? 'table' : 'editorial',
  )
  const [dense, setDense] = useState(false)
  const [filtersOpen, setFiltersOpen] = useState(false)
  const [colMenuOpen, setColMenuOpen] = useState(false)
  const [visibleCols, setVisibleCols] = useState<ColumnId[]>(DEFAULT_COLUMNS)
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [inspectSourceId, setInspectSourceId] = useState<string | null>(null)
  const [registerOpen, setRegisterOpen] = useState(false)
  const [newColOpen, setNewColOpen] = useState(false)
  const [newColName, setNewColName] = useState('')
  const [newColScope, setNewColScope] = useState<'personal' | 'org'>('personal')
  const [saveViewOpen, setSaveViewOpen] = useState(false)
  const [saveViewName, setSaveViewName] = useState('')
  const [bulkCollectionId, setBulkCollectionId] = useState('')
  const [page, setPage] = useState(1)
  const [feedback, setFeedback] = useState<string | null>(null)

  // Live search input synced cleanly to URL params
  const urlQ = searchParams.get('q') ?? ''
  const [prevUrlQ, setPrevUrlQ] = useState(urlQ)
  const [qDraft, setQDraft] = useState(urlQ)
  if (urlQ !== prevUrlQ) {
    setPrevUrlQ(urlQ)
    setQDraft(urlQ)
  }

  const params: SourceAtlasQueryParams = useMemo(() => {
    const g = (k: string) => searchParams.get(k) || undefined
    const vwd = g('verifiedWithinDays')
    const tm = g('temporalMode')
    const s = g('sort')
    return {
      q: g('q'),
      publisherId: g('publisherId'),
      platformId: g('platformId'),
      subject: g('subject'),
      geo: g('geo'),
      modality: g('modality'),
      frequency: g('frequency'),
      access: g('access'),
      auth: g('auth'),
      format: g('format'),
      research: g('research'),
      lifecycle: g('lifecycle'),
      acquisition: g('acquisition'),
      responsibleUserId: g('responsibleUserId'),
      responsibleTeamId: g('responsibleTeamId'),
      collectionId: g('collectionId'),
      yearFrom: g('yearFrom'),
      yearTo: g('yearTo'),
      temporalMode: tm === 'full' || tm === 'overlap' || tm === 'any' ? tm : undefined,
      verifiedWithinDays: vwd ? Number(vwd) : undefined,
      groupBy: g('groupBy'),
      sort:
        s === 'relevance' || s === 'title' || s === 'updated' || s === 'verified' || s === 'assets'
          ? s
          : undefined,
    }
  }, [searchParams])

  const updateParam = (key: string, value: string | null) => {
    const next = new URLSearchParams(searchParams)
    if (!value) next.delete(key)
    else next.set(key, value)
    setPage(1)
    setSearchParams(next, { replace: true })
  }

  const clearAllFilters = () => {
    setQDraft('')
    setPage(1)
    setSearchParams(new URLSearchParams(), { replace: true })
  }

  // Keyboard shortcuts: "/" focuses search
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      const target = ev.target as HTMLElement | null
      const inInput = target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)
      if (ev.key === '/' && !inInput) {
        ev.preventDefault()
        searchInputRef.current?.focus()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // Debounce qDraft → URL
  useEffect(() => {
    const currentQ = searchParams.get('q') ?? ''
    if (qDraft === currentQ) return
    const timer = window.setTimeout(() => {
      updateParam('q', qDraft.trim() || null)
    }, 220)
    return () => window.clearTimeout(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [qDraft])

  const listQuery = useQuery({
    queryKey: sourceAtlasQueryKey('list', params),
    queryFn: () => fetchSourceAtlasList(params),
    staleTime: 10_000,
  })

  const inspectQuery = useQuery({
    queryKey: sourceAtlasQueryKey('profile', inspectSourceId),
    queryFn: () => fetchSourceProfile(inspectSourceId!),
    enabled: Boolean(inspectSourceId),
    staleTime: 10_000,
  })

  const createColMutation = useMutation({
    mutationFn: () => createCollection({ name: newColName.trim(), scope: newColScope }),
    onSuccess: () => {
      setNewColName('')
      setNewColOpen(false)
      invalidateSourceAtlasQueries(queryClient)
      setFeedback(isEn ? 'Collection created.' : 'مجموعه جدید ایجاد شد.')
    },
  })

  const saveViewMutation = useMutation({
    mutationFn: () => {
      const obj: Record<string, string> = {}
      searchParams.forEach((v, k) => {
        if (k !== 'view') obj[k] = v
      })
      return saveSourceView({
        name: saveViewName.trim(),
        scope: 'personal',
        params: obj,
        viewMode,
      })
    },
    onSuccess: () => {
      setSaveViewName('')
      setSaveViewOpen(false)
      invalidateSourceAtlasQueries(queryClient)
      setFeedback(isEn ? 'View saved.' : 'نمای فعلی ذخیره شد.')
    },
  })

  const bulkAddMutation = useMutation({
    mutationFn: () => updateCollectionItems(bulkCollectionId, selectedIds, 'add'),
    onSuccess: () => {
      const count = selectedIds.length
      setSelectedIds([])
      setBulkCollectionId('')
      invalidateSourceAtlasQueries(queryClient)
      setFeedback(
        isEn
          ? `${count} sources added to collection.`
          : `${count} منبع به مجموعه انتخاب‌شده افزوده شد.`,
      )
    },
  })

  const data = listQuery.data
  const items = useMemo(() => data?.items ?? [], [data?.items])
  const totalPages = Math.max(1, Math.ceil(items.length / PAGE_SIZE))
  const safePage = Math.min(page, totalPages)
  const pagedItems = useMemo(
    () => items.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE),
    [items, safePage],
  )

  const groupedItems = useMemo(() => {
    const gBy = params.groupBy
    if (!gBy) return [{ key: 'all', label: '', rows: pagedItems }]
    const map = new Map<string, SourceAtlasListItemDTO[]>()
    for (const row of pagedItems) {
      let label = isEn ? 'Unspecified' : 'نامشخص'
      if (gBy === 'publisher') label = row.publisherUnknown ? (isEn ? 'Unknown publisher' : 'ناشر نامشخص') : (row.publisherName ?? label)
      else if (gBy === 'research') label = atlasLabel(RESEARCH_STATUS_LABELS, row.researchStatus, lang)
      else if (gBy === 'acquisition') label = atlasLabel(ACQUISITION_DERIVED_LABELS, row.acquisitionStatus, lang)
      else if (gBy === 'modality') label = row.modalities[0] ? atlasLabel(MODALITY_LABELS, row.modalities[0], lang) : label
      const bucket = map.get(label) ?? []
      bucket.push(row)
      map.set(label, bucket)
    }
    return [...map.entries()].map(([label, rows]) => ({ key: label, label, rows }))
  }, [pagedItems, params.groupBy, lang, isEn])

  const activeFilterEntries = useMemo(() => {
    const labels: Record<string, string> = {
      publisherId: isEn ? 'Publisher' : 'ناشر',
      platformId: isEn ? 'Platform' : 'بستر',
      subject: isEn ? 'Subject' : 'موضوع',
      geo: isEn ? 'Region' : 'منطقه',
      modality: isEn ? 'Modality' : 'نوع داده',
      access: isEn ? 'Access' : 'روش دسترسی',
      auth: isEn ? 'Auth' : 'احراز هویت',
      frequency: isEn ? 'Cadence' : 'تواتر',
      research: isEn ? 'Review' : 'وضعیت بررسی',
      acquisition: isEn ? 'Acquisition' : 'دریافت',
      lifecycle: isEn ? 'Lifecycle' : 'چرخه عمر',
      collectionId: isEn ? 'Collection' : 'مجموعه',
      yearFrom: isEn ? 'From year' : 'از سال',
      yearTo: isEn ? 'To year' : 'تا سال',
      verifiedWithinDays: isEn ? 'Verified days' : 'بازبینی اخیر (روز)',
    }
    const out: Array<{ key: string; label: string; value: string }> = []
    for (const [k, label] of Object.entries(labels)) {
      const val = searchParams.get(k)
      if (!val) continue
      out.push({ key: k, label, value: val })
    }
    return out
  }, [searchParams, isEn])

  const toggleSelectAll = (checked: boolean) => {
    if (checked) setSelectedIds(pagedItems.map((i) => i.id))
    else setSelectedIds([])
  }

  const toggleOne = (id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  const toggleColumn = (col: ColumnId) => {
    setVisibleCols((prev) => (prev.includes(col) ? prev.filter((x) => x !== col) : [...prev, col]))
  }

  return (
    <PageContainer family="dense">
      <div className="sa-page">
        <PageHeader
          eyebrow={isEn ? 'Source Intelligence' : 'اطلس منابع'}
          title={isEn ? 'Enterprise Data Source Atlas' : 'اطلس منابع داده'}
          meta={
            data ? (
              <span>
                {items.length} / {data.accessibleTotal}
              </span>
            ) : undefined
          }
          description={
            isEn
              ? 'Search, classify, and evaluate data sources across publishers and platforms before acquisition.'
              : 'جستجو، دسته‌بندی و ارزیابی منابع داده، ناشران و بسترهای انتشار پیش از مرحله دریافت.'
          }
          actions={
            <div className="sa-toolbar-group">
              <Button variant="secondary" size="sm" onClick={() => navigate('/publishers')}>
                <Building2 size={15} />
                <span>{isEn ? 'Publishers & Platforms' : 'ناشران و بسترها'}</span>
              </Button>
              {data?.canEdit && (
                <Button size="sm" onClick={() => setRegisterOpen(true)}>
                  <Plus size={15} />
                  <span>{isEn ? 'Register source' : 'ثبت منبع جدید'}</span>
                </Button>
              )}
            </div>
          }
        />

        <SourceAtlasSubNav />

        {/* Search-first command bar */}
        <div className="sa-search-bar" role="search">
          <Search size={18} style={{ color: 'var(--ink-secondary)', flexShrink: 0 }} aria-hidden="true" />
          <input
            ref={searchInputRef}
            type="search"
            className="sa-search-input"
            aria-label={isEn ? 'Search sources' : 'جستجو در منابع، ناشران، موضوعات و شاخص‌ها'}
            placeholder={
              isEn
                ? 'Search Persian/English titles, acronyms (GPPD, FAOSTAT), fields, publishers, hosts…  (/)'
                : 'جستجوی نام فارسی یا انگلیسی، مخفف (FAOSTAT, GPPD)، ناشر، موضوع، شاخص یا نشانی…  (/)'
            }
            value={qDraft}
            onChange={(e) => setQDraft(e.target.value)}
          />
          {qDraft && (
            <Button variant="ghost" size="sm" onClick={() => { setQDraft(''); updateParam('q', null) }}>
              <X size={14} />
            </Button>
          )}
          <Button
            variant={filtersOpen ? 'default' : 'secondary'}
            size="sm"
            onClick={() => setFiltersOpen((v) => !v)}
          >
            <SlidersHorizontal size={14} />
            <span>{isEn ? 'Filters' : 'فیلترها'}</span>
            {activeFilterEntries.length > 0 && <span>({activeFilterEntries.length})</span>}
          </Button>
        </div>

        {feedback && (
          <div className="sa-bulk-bar" role="status">
            <span>{feedback}</span>
            <Button size="sm" variant="ghost" onClick={() => setFeedback(null)}>
              <X size={14} />
            </Button>
          </div>
        )}

        {/* Composable filter drawer */}
        {filtersOpen && data && (
          <section className="sa-filter-panel" aria-label={isEn ? 'Filters' : 'فیلترهای ترکیبی'}>
            <div className="sa-field">
              <label htmlFor="sa-f-pub">{isEn ? 'Publisher' : 'ناشر'}</label>
              <select id="sa-f-pub" className="sa-select" value={params.publisherId ?? ''} onChange={(e) => updateParam('publisherId', e.target.value || null)}>
                <option value="">{isEn ? 'All' : 'همه'}</option>
                {data.facets.publishers.map((p) => (
                  <option key={p.id} value={p.id}>{p.name} ({p.count})</option>
                ))}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="sa-f-plat">{isEn ? 'Platform' : 'بستر انتشار'}</label>
              <select id="sa-f-plat" className="sa-select" value={params.platformId ?? ''} onChange={(e) => updateParam('platformId', e.target.value || null)}>
                <option value="">{isEn ? 'All' : 'همه'}</option>
                {data.facets.platforms.map((pl) => (
                  <option key={pl.id} value={pl.id}>{pl.name} ({pl.count})</option>
                ))}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="sa-f-sub">{isEn ? 'Subject' : 'موضوع'}</label>
              <select id="sa-f-sub" className="sa-select" value={params.subject ?? ''} onChange={(e) => updateParam('subject', e.target.value || null)}>
                <option value="">{isEn ? 'All' : 'همه'}</option>
                {data.facets.subjects.map((s) => (
                  <option key={s.value} value={s.value}>{s.value} ({s.count})</option>
                ))}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="sa-f-geo">{isEn ? 'Geography' : 'پوشش جغرافیایی'}</label>
              <select id="sa-f-geo" className="sa-select" value={params.geo ?? ''} onChange={(e) => updateParam('geo', e.target.value || null)}>
                <option value="">{isEn ? 'All' : 'همه'}</option>
                {data.facets.geos.map((g) => (
                  <option key={g.value} value={g.value}>{g.value} ({g.count})</option>
                ))}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="sa-f-mod">{isEn ? 'Modality' : 'نوع داده'}</label>
              <select id="sa-f-mod" className="sa-select" value={params.modality ?? ''} onChange={(e) => updateParam('modality', e.target.value || null)}>
                <option value="">{isEn ? 'All' : 'همه'}</option>
                {data.facets.modalities.map((m) => (
                  <option key={m.value} value={m.value}>{atlasLabel(MODALITY_LABELS, m.value, lang)} ({m.count})</option>
                ))}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="sa-f-am">{isEn ? 'Access method' : 'روش دسترسی'}</label>
              <select id="sa-f-am" className="sa-select" value={params.access ?? ''} onChange={(e) => updateParam('access', e.target.value || null)}>
                <option value="">{isEn ? 'All' : 'همه'}</option>
                {data.facets.accessMethods.map((a) => (
                  <option key={a.value} value={a.value}>{atlasLabel(ACCESS_METHOD_LABELS, a.value, lang)} ({a.count})</option>
                ))}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="sa-f-auth">{isEn ? 'Auth' : 'احراز هویت'}</label>
              <select id="sa-f-auth" className="sa-select" value={params.auth ?? ''} onChange={(e) => updateParam('auth', e.target.value || null)}>
                <option value="">{isEn ? 'All' : 'همه'}</option>
                {Object.keys(AUTH_LABELS).map((k) => (
                  <option key={k} value={k}>{atlasLabel(AUTH_LABELS, k, lang)}</option>
                ))}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="sa-f-res">{isEn ? 'Research status' : 'وضعیت بررسی'}</label>
              <select id="sa-f-res" className="sa-select" value={params.research ?? ''} onChange={(e) => updateParam('research', e.target.value || null)}>
                <option value="">{isEn ? 'All' : 'همه'}</option>
                {data.facets.researchStatuses.map((r) => (
                  <option key={r.value} value={r.value}>{atlasLabel(RESEARCH_STATUS_LABELS, r.value, lang)} ({r.count})</option>
                ))}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="sa-f-acq">{isEn ? 'Acquisition' : 'وضعیت دریافت'}</label>
              <select id="sa-f-acq" className="sa-select" value={params.acquisition ?? ''} onChange={(e) => updateParam('acquisition', e.target.value || null)}>
                <option value="">{isEn ? 'All' : 'همه'}</option>
                {Object.keys(ACQUISITION_DERIVED_LABELS).map((k) => (
                  <option key={k} value={k}>{atlasLabel(ACQUISITION_DERIVED_LABELS, k, lang)}</option>
                ))}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="sa-f-yf">{isEn ? 'Temporal from (year)' : 'از سال (پوشش زمانی)'}</label>
              <input id="sa-f-yf" className="sa-input" dir="ltr" placeholder="2015 / 1395" value={params.yearFrom ?? ''} onChange={(e) => updateParam('yearFrom', e.target.value || null)} />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-f-yt">{isEn ? 'Temporal to (year)' : 'تا سال'}</label>
              <input id="sa-f-yt" className="sa-input" dir="ltr" placeholder="2024 / 1403" value={params.yearTo ?? ''} onChange={(e) => updateParam('yearTo', e.target.value || null)} />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-f-tm">{isEn ? 'Range match mode' : 'نوع تطبیق زمانی'}</label>
              <select id="sa-f-tm" className="sa-select" value={params.temporalMode ?? 'any'} onChange={(e) => updateParam('temporalMode', e.target.value === 'any' ? null : e.target.value)}>
                <option value="any">{isEn ? 'Any incl. unknown' : 'همه (شامل نامشخص)'}</option>
                <option value="overlap">{isEn ? 'Partial overlap' : 'هم‌پوشانی جزئی'}</option>
                <option value="full">{isEn ? 'Full coverage only' : 'فقط پوشش کامل'}</option>
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="sa-f-life">{isEn ? 'Lifecycle' : 'چرخه عمر'}</label>
              <select id="sa-f-life" className="sa-select" value={params.lifecycle ?? ''} onChange={(e) => updateParam('lifecycle', e.target.value || null)}>
                <option value="">{isEn ? 'Active (hide archived)' : 'فعال (بدون بایگانی)'}</option>
                <option value="archived">{isEn ? 'Archived only' : 'فقط بایگانی‌شده'}</option>
                <option value="all">{isEn ? 'All statuses' : 'همه وضعیت‌ها'}</option>
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="sa-f-ver">{isEn ? 'Verified within (days)' : 'بازبینی‌شده طی (روز)'}</label>
              <input id="sa-f-ver" type="number" min={1} className="sa-input" value={params.verifiedWithinDays ?? ''} onChange={(e) => updateParam('verifiedWithinDays', e.target.value || null)} />
            </div>
          </section>
        )}

        {/* Active filter chips */}
        {activeFilterEntries.length > 0 && (
          <div className="sa-active-chips">
            {activeFilterEntries.map((entry) => (
              <span key={entry.key} className="sa-chip">
                <span>{entry.label}: {entry.value}</span>
                <button
                  type="button"
                  className="sa-chip-btn"
                  aria-label={`${isEn ? 'Remove' : 'حذف'} ${entry.label}`}
                  onClick={() => updateParam(entry.key, null)}
                >
                  <X size={12} />
                </button>
              </span>
            ))}
            <Button variant="ghost" size="sm" onClick={clearAllFilters}>
              {isEn ? 'Clear all' : 'پاک‌کردن همه'}
            </Button>
          </div>
        )}

        <div className="sa-layout">
          {/* Collections & Saved Views rail */}
          <aside className="sa-rail" aria-label={isEn ? 'Collections and saved views' : 'مجموعه‌ها و نماهای ذخیره‌شده'}>
            <div className="sa-rail-section">
              <div className="sa-rail-heading">
                <span>{isEn ? 'Atlas' : 'نمای اطلس'}</span>
              </div>
              <button
                type="button"
                className={`sa-rail-btn${!params.collectionId ? ' is-active' : ''}`}
                onClick={() => updateParam('collectionId', null)}
              >
                <span>{isEn ? 'All accessible sources' : 'همه منابع در دسترس'}</span>
                <span className="sa-rail-count">{data?.accessibleTotal ?? '—'}</span>
              </button>
            </div>

            <div className="sa-rail-section">
              <div className="sa-rail-heading">
                <span>{isEn ? 'Collections' : 'مجموعه‌های پژوهشی'}</span>
                {data?.canEdit && (
                  <button
                    type="button"
                    className="sa-chip-btn"
                    aria-label={isEn ? 'New collection' : 'مجموعه جدید'}
                    onClick={() => setNewColOpen(true)}
                  >
                    <FolderPlus size={14} />
                  </button>
                )}
              </div>
              {(data?.collections ?? []).map((col) => (
                <button
                  key={col.id}
                  type="button"
                  className={`sa-rail-btn${params.collectionId === col.id ? ' is-active' : ''}`}
                  onClick={() => updateParam('collectionId', col.id)}
                >
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{col.name}</span>
                  <span className="sa-rail-count">{col.count}</span>
                </button>
              ))}
            </div>

            <div className="sa-rail-section">
              <div className="sa-rail-heading">
                <span>{isEn ? 'Saved views' : 'نماهای ذخیره‌شده'}</span>
                <button
                  type="button"
                  className="sa-chip-btn"
                  aria-label={isEn ? 'Save current view' : 'ذخیره نمای فعلی'}
                  onClick={() => setSaveViewOpen(true)}
                >
                  <BookmarkPlus size={14} />
                </button>
              </div>
              {(data?.savedViews ?? []).map((sv) => (
                <button
                  key={sv.id}
                  type="button"
                  className="sa-rail-btn"
                  onClick={() => {
                    const next = new URLSearchParams(sv.params)
                    setViewMode(sv.viewMode === 'table' ? 'table' : 'editorial')
                    setSearchParams(next, { replace: true })
                    setPage(1)
                  }}
                >
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{sv.name}</span>
                </button>
              ))}
            </div>
          </aside>

          {/* Main results area */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem', minWidth: 0 }}>
            <div className="sa-toolbar">
              <div className="sa-toolbar-group">
                <div className="sa-seg" role="group" aria-label={isEn ? 'View mode' : 'حالت نمایش'}>
                  <button
                    type="button"
                    className={`sa-seg-btn${viewMode === 'editorial' ? ' is-active' : ''}`}
                    onClick={() => setViewMode('editorial')}
                  >
                    <LayoutList size={14} />
                    <span>{isEn ? 'Editorial' : 'تحریریه'}</span>
                  </button>
                  <button
                    type="button"
                    className={`sa-seg-btn${viewMode === 'table' ? ' is-active' : ''}`}
                    onClick={() => setViewMode('table')}
                  >
                    <Table2 size={14} />
                    <span>{isEn ? 'Table' : 'جدول'}</span>
                  </button>
                </div>

                <select
                  aria-label={isEn ? 'Sort by' : 'مرتب‌سازی'}
                  className="sa-select"
                  value={params.sort ?? (params.q ? 'relevance' : 'updated')}
                  onChange={(e) => updateParam('sort', e.target.value)}
                >
                  <option value="relevance">{isEn ? 'Relevance' : 'مرتبط‌ترین'}</option>
                  <option value="updated">{isEn ? 'Recently updated' : 'جدیدترین ویرایش'}</option>
                  <option value="verified">{isEn ? 'Recently verified' : 'تازه‌ترین بازبینی'}</option>
                  <option value="assets">{isEn ? 'Most linked assets' : 'بیشترین دارایی'}</option>
                  <option value="title">{isEn ? 'Title' : 'عنوان (الفبا)'}</option>
                </select>

                <select
                  aria-label={isEn ? 'Group by' : 'گروه‌بندی'}
                  className="sa-select"
                  value={params.groupBy ?? ''}
                  onChange={(e) => updateParam('groupBy', e.target.value || null)}
                >
                  <option value="">{isEn ? 'No grouping' : 'بدون گروه‌بندی'}</option>
                  <option value="publisher">{isEn ? 'By publisher' : 'بر اساس ناشر'}</option>
                  <option value="research">{isEn ? 'By review status' : 'بر اساس وضعیت بررسی'}</option>
                  <option value="acquisition">{isEn ? 'By acquisition' : 'بر اساس وضعیت دریافت'}</option>
                  <option value="modality">{isEn ? 'By modality' : 'بر اساس نوع داده'}</option>
                </select>
              </div>

              {viewMode === 'table' && (
                <div className="sa-toolbar-group" style={{ position: 'relative' }}>
                  <Button variant="ghost" size="sm" onClick={() => setDense((v) => !v)}>
                    {dense ? (isEn ? 'Comfort' : 'فاصله عادی') : (isEn ? 'Compact' : 'فشرده')}
                  </Button>
                  <Button variant="secondary" size="sm" onClick={() => setColMenuOpen((v) => !v)}>
                    <Columns3 size={14} />
                    <span>{isEn ? 'Columns' : 'ستون‌ها'}</span>
                  </Button>
                  {colMenuOpen && (
                    <div
                      style={{
                        position: 'absolute',
                        insetInlineEnd: 0,
                        top: '100%',
                        zIndex: 20,
                        marginTop: '0.35rem',
                        padding: '0.6rem',
                        background: 'var(--surface)',
                        border: '1px solid var(--border)',
                        borderRadius: '8px',
                        boxShadow: '0 8px 24px rgba(0,0,0,0.12)',
                        minWidth: '175px',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: '0.3rem',
                      }}
                    >
                      {ALL_COLUMNS.map((col) => (
                        <label key={col.id} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontSize: '0.78rem', cursor: 'pointer' }}>
                          <input
                            type="checkbox"
                            checked={visibleCols.includes(col.id)}
                            onChange={() => toggleColumn(col.id)}
                          />
                          <span>{isEn ? col.en : col.fa}</span>
                        </label>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>

            {selectedIds.length > 0 && data?.canEdit && (
              <div className="sa-bulk-bar">
                <span>
                  {isEn
                    ? `${selectedIds.length} selected`
                    : `${selectedIds.length} منبع انتخاب شده`}
                </span>
                <div className="sa-toolbar-group">
                  <select
                    className="sa-select"
                    value={bulkCollectionId}
                    onChange={(e) => setBulkCollectionId(e.target.value)}
                  >
                    <option value="">{isEn ? 'Add to collection…' : 'افزودن به مجموعه…'}</option>
                    {data.collections.map((c) => (
                      <option key={c.id} value={c.id}>{c.name}</option>
                    ))}
                  </select>
                  <Button
                    size="sm"
                    disabled={!bulkCollectionId || bulkAddMutation.isPending}
                    onClick={() => bulkAddMutation.mutate()}
                  >
                    {isEn ? 'Apply' : 'اعمال'}
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setSelectedIds([])}>
                    {isEn ? 'Clear' : 'لغو'}
                  </Button>
                  {selectedIds.length >= 2 && selectedIds.length <= 5 && (
                    <Link
                      to={`/sources/compare?ids=${encodeURIComponent(selectedIds.join(','))}`}
                      style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--accent)', textDecoration: 'none' }}
                    >
                      {isEn ? `Compare (${selectedIds.length})` : `مقایسه منابع انتخاب‌شده (${selectedIds.length})`}
                    </Link>
                  )}
                </div>
              </div>
            )}

            {listQuery.isLoading && <LoadingPlates count={4} />}
            {listQuery.isError && (
              <ErrorNotice
                message={listQuery.error instanceof Error ? listQuery.error.message : 'Failed to load sources'}
                onRetry={() => void listQuery.refetch()}
              />
            )}

            {!listQuery.isLoading && !listQuery.isError && items.length === 0 && (
              <EmptyPlate
                title={isEn ? 'No matching sources' : 'منبعی با این مشخصات یافت نشد'}
                description={
                  isEn
                    ? 'Try relaxing filters or registering a newly discovered source.'
                    : 'می‌توانید فیلترها را کاهش دهید یا منبع جدیدی در اطلس ثبت کنید.'
                }
                action={
                  <div className="sa-toolbar-group">
                    {activeFilterEntries.length > 0 && (
                      <Button variant="secondary" size="sm" onClick={clearAllFilters}>
                        {isEn ? 'Reset filters' : 'بازنشانی فیلترها'}
                      </Button>
                    )}
                    {data?.canEdit && (
                      <Button size="sm" onClick={() => setRegisterOpen(true)}>
                        {isEn ? 'Register source' : 'ثبت منبع جدید'}
                      </Button>
                    )}
                  </div>
                }
              />
            )}

            {!listQuery.isLoading && !listQuery.isError && items.length > 0 && viewMode === 'editorial' && (
              <div className="sa-editorial-list">
                {groupedItems.map((grp) => (
                  <div key={grp.key}>
                    {grp.label && (
                      <div className="sa-group-header">
                        <span>{grp.label}</span>
                        <span>{grp.rows.length}</span>
                      </div>
                    )}
                    {grp.rows.map((item) => (
                      <article
                        key={item.id}
                        className={`sa-editorial-item${inspectSourceId === item.id ? ' is-selected' : ''}`}
                        onClick={() => setInspectSourceId(item.id)}
                      >
                        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                          {data?.canEdit && (
                            <input
                              type="checkbox"
                              aria-label={item.name}
                              checked={selectedIds.includes(item.id)}
                              onClick={(e) => e.stopPropagation()}
                              onChange={() => toggleOne(item.id)}
                            />
                          )}
                          <PublisherMonogram
                            seed={item.publisherId ?? item.id}
                            name={item.publisherName ?? item.name}
                            acronym={item.acronym}
                            unknown={item.publisherUnknown}
                          />
                        </div>

                        <div style={{ minWidth: 0 }}>
                          <div className="sa-item-title-row">
                            <Link
                              to={`/sources/${encodeURIComponent(item.id)}`}
                              className="sa-item-title"
                              onClick={(e) => e.stopPropagation()}
                            >
                              {item.name}
                            </Link>
                            <span className="sa-item-code">{item.code}</span>
                            {item.acronym && <span className="sa-item-orig" dir="ltr">({item.acronym})</span>}
                            {item.internalRestricted && (
                              <span className="sa-status-tag is-restricted">
                                <Lock size={11} />
                                {isEn ? 'Restricted' : 'محدود'}
                              </span>
                            )}
                          </div>
                          {item.originalTitle && item.originalTitle !== item.name && (
                            <div className="sa-item-orig" dir="auto">{item.originalTitle}</div>
                          )}
                          {item.description && <p className="sa-item-desc">{item.description}</p>}
                          <div className="sa-item-meta">
                            <span>
                              {item.publisherUnknown
                                ? (isEn ? 'Unknown publisher' : 'ناشر نامشخص')
                                : (item.publisherName ?? '—')}
                            </span>
                            {item.platformNames.length > 0 && (
                              <span>{item.platformNames.join('، ')}</span>
                            )}
                            <span>{item.geoAreas.slice(0, 2).join('، ') || (isEn ? 'Geo unknown' : 'پوشش مکانی نامشخص')}</span>
                            <span>
                              {item.temporalSummary}
                              {item.hasKnownGaps ? (isEn ? ' · has gaps' : ' · دارای وقفه') : ''}
                            </span>
                            {params.yearFrom || params.yearTo ? (
                              <span className="sa-status-tag">
                                {atlasLabel(TEMPORAL_MATCH_LABELS, item.temporalMatch, lang)}
                              </span>
                            ) : null}
                            <span>
                              {item.accessMethodTypes.length > 0
                                ? item.accessMethodTypes.map((m) => atlasLabel(ACCESS_METHOD_LABELS, m, lang)).join('، ')
                                : (isEn ? 'No access method yet' : 'روش دسترسی ثبت‌نشده')}
                            </span>
                          </div>
                        </div>

                        <div className="sa-item-side">
                          <span className={statusToneClass(item.researchStatus)}>
                            {atlasLabel(RESEARCH_STATUS_LABELS, item.researchStatus, lang)}
                          </span>
                          <span className={statusToneClass(item.acquisitionStatus)}>
                            {atlasLabel(ACQUISITION_DERIVED_LABELS, item.acquisitionStatus, lang)}
                          </span>
                          <span className="sa-item-code">
                            {isEn ? `${item.linkedAssetCount} assets` : `${item.linkedAssetCount} دارایی`}
                          </span>
                        </div>
                      </article>
                    ))}
                  </div>
                ))}
              </div>
            )}

            {!listQuery.isLoading && !listQuery.isError && items.length > 0 && viewMode === 'table' && (
              <div className="sa-table-wrap">
                <table className={`sa-table${dense ? ' is-compact' : ''}`}>
                  <thead>
                    <tr>
                      {data?.canEdit && (
                        <th style={{ width: 32 }}>
                          <input
                            type="checkbox"
                            aria-label={isEn ? 'Select page' : 'انتخاب صفحه'}
                            checked={pagedItems.length > 0 && pagedItems.every((i) => selectedIds.includes(i.id))}
                            onChange={(e) => toggleSelectAll(e.target.checked)}
                          />
                        </th>
                      )}
                      {visibleCols.includes('code') && <th>{isEn ? 'Code' : 'کد'}</th>}
                      <th>{isEn ? 'Title' : 'عنوان منبع'}</th>
                      {visibleCols.includes('publisher') && <th>{isEn ? 'Publisher' : 'ناشر'}</th>}
                      {visibleCols.includes('subject') && <th>{isEn ? 'Subject' : 'موضوع'}</th>}
                      {visibleCols.includes('modality') && <th>{isEn ? 'Modality' : 'نوع داده'}</th>}
                      {visibleCols.includes('geo') && <th>{isEn ? 'Geography' : 'پوشش مکانی'}</th>}
                      {visibleCols.includes('temporal') && <th>{isEn ? 'Temporal' : 'بازه زمانی'}</th>}
                      {visibleCols.includes('frequency') && <th>{isEn ? 'Cadence' : 'تواتر'}</th>}
                      {visibleCols.includes('access') && <th>{isEn ? 'Access' : 'دسترسی'}</th>}
                      {visibleCols.includes('research') && <th>{isEn ? 'Review' : 'بررسی'}</th>}
                      {visibleCols.includes('acquisition') && <th>{isEn ? 'Acquisition' : 'دریافت'}</th>}
                      {visibleCols.includes('assets') && <th>{isEn ? 'Assets' : 'دارایی'}</th>}
                      {visibleCols.includes('responsible') && <th>{isEn ? 'Owner' : 'مسئول'}</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {pagedItems.map((item) => (
                      <tr
                        key={item.id}
                        className={inspectSourceId === item.id ? 'is-selected' : undefined}
                        onClick={() => setInspectSourceId(item.id)}
                        style={{ cursor: 'pointer' }}
                      >
                        {data?.canEdit && (
                          <td onClick={(e) => e.stopPropagation()}>
                            <input
                              type="checkbox"
                              aria-label={item.name}
                              checked={selectedIds.includes(item.id)}
                              onChange={() => toggleOne(item.id)}
                            />
                          </td>
                        )}
                        {visibleCols.includes('code') && <td className="sa-item-code">{item.code}</td>}
                        <td>
                          <Link
                            to={`/sources/${encodeURIComponent(item.id)}`}
                            className="sa-item-title"
                            onClick={(e) => e.stopPropagation()}
                          >
                            {item.name}
                          </Link>
                        </td>
                        {visibleCols.includes('publisher') && (
                          <td>{item.publisherUnknown ? (isEn ? 'Unknown' : 'نامشخص') : (item.publisherName ?? '—')}</td>
                        )}
                        {visibleCols.includes('subject') && <td>{item.subjects.slice(0, 2).join('، ') || '—'}</td>}
                        {visibleCols.includes('modality') && (
                          <td>{item.modalities.map((m) => atlasLabel(MODALITY_LABELS, m, lang)).join('، ')}</td>
                        )}
                        {visibleCols.includes('geo') && <td>{item.geoAreas.slice(0, 2).join('، ') || '—'}</td>}
                        {visibleCols.includes('temporal') && <td>{item.temporalSummary}</td>}
                        {visibleCols.includes('frequency') && <td>{item.frequency}</td>}
                        {visibleCols.includes('access') && (
                          <td>{item.accessMethodTypes.map((m) => atlasLabel(ACCESS_METHOD_LABELS, m, lang)).join('، ') || '—'}</td>
                        )}
                        {visibleCols.includes('research') && (
                          <td>
                            <span className={statusToneClass(item.researchStatus)}>
                              {atlasLabel(RESEARCH_STATUS_LABELS, item.researchStatus, lang)}
                            </span>
                          </td>
                        )}
                        {visibleCols.includes('acquisition') && (
                          <td>
                            <span className={statusToneClass(item.acquisitionStatus)}>
                              {atlasLabel(ACQUISITION_DERIVED_LABELS, item.acquisitionStatus, lang)}
                            </span>
                          </td>
                        )}
                        {visibleCols.includes('assets') && <td className="sa-item-code">{item.linkedAssetCount}</td>}
                        {visibleCols.includes('responsible') && <td>{item.responsibleName ?? '—'}</td>}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {totalPages > 1 && (
              <div className="sa-pagination">
                <span>
                  {isEn
                    ? `Page ${safePage} of ${totalPages} (${items.length} sources)`
                    : `صفحه ${safePage} از ${totalPages} (${items.length} منبع)`}
                </span>
                <div className="sa-toolbar-group">
                  <Button size="sm" variant="secondary" disabled={safePage <= 1} onClick={() => setPage((p) => p - 1)}>
                    {isEn ? 'Previous' : 'قبلی'}
                  </Button>
                  <Button size="sm" variant="secondary" disabled={safePage >= totalPages} onClick={() => setPage((p) => p + 1)}>
                    {isEn ? 'Next' : 'بعدی'}
                  </Button>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Contextual Inspector keeping search/filters/scroll intact */}
        <InspectorPanel
          open={Boolean(inspectSourceId)}
          title={inspectQuery.data?.name ?? (isEn ? 'Source preview' : 'مرور سریع منبع')}
          subtitle={inspectQuery.data?.code}
          fullPageTo={inspectSourceId ? `/sources/${encodeURIComponent(inspectSourceId)}` : undefined}
          loading={inspectQuery.isLoading}
          error={inspectQuery.isError ? (isEn ? 'Could not load source details.' : 'دریافت جزئیات منبع ممکن نشد.') : null}
          onClose={() => setInspectSourceId(null)}
        >
          {inspectQuery.data && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
              <div className="sa-aside-block">
                <span className="sa-aside-label">{isEn ? 'Publisher' : 'ناشر'}</span>
                <span className="sa-aside-value">
                  {inspectQuery.data.publisherUnknown
                    ? (isEn ? 'Unknown publisher' : 'ناشر نامشخص')
                    : (inspectQuery.data.publisher?.name ?? '—')}
                </span>
              </div>
              <div className="sa-aside-block">
                <span className="sa-aside-label">{isEn ? 'Summary' : 'معرفی'}</span>
                <p style={{ margin: 0, fontSize: '0.82rem', color: 'var(--ink-secondary)', lineHeight: 1.6 }}>
                  {inspectQuery.data.description || (isEn ? 'No description recorded yet.' : 'توضیحی هنوز ثبت نشده است.')}
                </p>
              </div>
              <div className="sa-aside-block">
                <span className="sa-aside-label">{isEn ? 'Status' : 'وضعیت‌های مستقل'}</span>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem' }}>
                  <span className={statusToneClass(inspectQuery.data.meta?.researchStatus ?? 'newly_identified')}>
                    {atlasLabel(RESEARCH_STATUS_LABELS, inspectQuery.data.meta?.researchStatus, lang)}
                  </span>
                  <span className={statusToneClass(inspectQuery.data.acquisitionStatus)}>
                    {atlasLabel(ACQUISITION_DERIVED_LABELS, inspectQuery.data.acquisitionStatus, lang)}
                  </span>
                </div>
              </div>
              <div className="sa-aside-block">
                <span className="sa-aside-label">{isEn ? 'Access methods' : 'روش‌های دسترسی ثبت‌شده'}</span>
                <span className="sa-aside-value">
                  {inspectQuery.data.accessMethods.length === 0
                    ? (isEn ? 'None recorded' : 'هنوز ثبت نشده است')
                    : inspectQuery.data.accessMethods.map((m) => m.displayName).join('، ')}
                </span>
              </div>
              <div className="sa-aside-block">
                <span className="sa-aside-label">{isEn ? 'Linked records' : 'ارتباطات'}</span>
                <span className="sa-aside-value">
                  {isEn
                    ? `${inspectQuery.data.linkedAssets.length} assets · ${inspectQuery.data.linkedProjects.length} projects`
                    : `${inspectQuery.data.linkedAssets.length} دارایی · ${inspectQuery.data.linkedProjects.length} پروژه`}
                </span>
              </div>
              <Button onClick={() => navigate(`/sources/${encodeURIComponent(inspectQuery.data!.id)}`)}>
                {isEn ? 'Open full source profile' : 'باز کردن پرونده کامل منبع'}
              </Button>
            </div>
          )}
        </InspectorPanel>

        <SourceRegistrationDialog
          open={registerOpen}
          onClose={() => setRegisterOpen(false)}
          onCreated={(sourceId) => navigate(`/sources/${encodeURIComponent(sourceId)}`)}
          publishers={data?.facets.publishers.map((p) => ({ id: p.id, name: p.name })) ?? []}
          platforms={data?.facets.platforms.map((p) => ({ id: p.id, name: p.name })) ?? []}
          users={data?.facets.users ?? []}
        />

        <Dialog open={newColOpen} onClose={() => setNewColOpen(false)} title={isEn ? 'New collection' : 'ایجاد مجموعه منابع'}>
          <div className="sa-page" style={{ gap: '0.75rem' }}>
            <div className="sa-field">
              <label htmlFor="sa-new-col-name">{isEn ? 'Collection name' : 'نام مجموعه'}</label>
              <input id="sa-new-col-name" className="sa-input" value={newColName} onChange={(e) => setNewColName(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-new-col-scope">{isEn ? 'Visibility' : 'دامنه'}</label>
              <select id="sa-new-col-scope" className="sa-select" value={newColScope} onChange={(e) => setNewColScope(e.target.value as 'personal' | 'org')}>
                <option value="personal">{isEn ? 'Personal' : 'شخصی'}</option>
                <option value="org">{isEn ? 'Shared with organization' : 'سازمانی'}</option>
              </select>
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem' }}>
              <Button variant="secondary" onClick={() => setNewColOpen(false)}>{isEn ? 'Cancel' : 'انصراف'}</Button>
              <Button disabled={!newColName.trim() || createColMutation.isPending} onClick={() => createColMutation.mutate()}>
                {isEn ? 'Create' : 'ایجاد'}
              </Button>
            </div>
          </div>
        </Dialog>

        <Dialog open={saveViewOpen} onClose={() => setSaveViewOpen(false)} title={isEn ? 'Save current view' : 'ذخیره نمای فعلی'}>
          <div className="sa-page" style={{ gap: '0.75rem' }}>
            <div className="sa-field">
              <label htmlFor="sa-sv-name">{isEn ? 'View name' : 'عنوان نما'}</label>
              <input id="sa-sv-name" className="sa-input" value={saveViewName} onChange={(e) => setSaveViewName(e.target.value)} />
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem' }}>
              <Button variant="secondary" onClick={() => setSaveViewOpen(false)}>{isEn ? 'Cancel' : 'انصراف'}</Button>
              <Button disabled={!saveViewName.trim() || saveViewMutation.isPending} onClick={() => saveViewMutation.mutate()}>
                {isEn ? 'Save view' : 'ذخیره نما'}
              </Button>
            </div>
          </div>
        </Dialog>
      </div>
    </PageContainer>
  )
}
