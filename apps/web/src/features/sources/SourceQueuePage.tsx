import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Button } from '../../shared/ui/Button'
import { EmptyPlate, ErrorNotice, LoadingPlates } from '../../shared/ui/StateViews'
import { IS_SOURCE_PREVIEW_BUILD, sourceAtlasQueryKey } from './source-atlas-api'
import {
  fetchSourceQueue,
  invalidateSourceIntelQueries,
  runBulkQueueAction,
  updateSourceQueueState,
} from './source-intel-api'
import type { SourceQueueView } from '../../preview/selectors/sourceIntel'
import { atlasLabel, PRIORITY_LABELS, RESEARCH_STATUS_LABELS } from './sourceAtlasLabels'
import { SourceAtlasSubNav } from './SourceAtlasSubNav'
import './sourceAtlas.css'

interface QueueResponse {
  items: Array<{
    sourceId: string
    code: string
    name: string
    researchStatus: string
    priority: string | null
    priorityReason: string | null
    deferredUntil: string | null
    deferralReason: string | null
    assignedUserId: string | null
    assignedName: string | null
    openFindingCount: number
    authorizedDemandCount: number
    isDeferred: boolean
    reasons: string[]
  }>
  counts: Record<SourceQueueView, number>
  users: Array<{ id: string; name: string }>
  canEdit: boolean
}

const QUEUE_VIEWS: Array<{ key: SourceQueueView; fa: string; en: string }> = [
  { key: 'all', fa: 'همه', en: 'All' },
  { key: 'newly_identified', fa: 'تازه شناسایی‌شده', en: 'Newly identified' },
  { key: 'awaiting_assessment', fa: 'در انتظار ارزیابی', en: 'Awaiting assessment' },
  { key: 'overdue_review', fa: 'بازبینی عقب‌افتاده', en: 'Overdue review' },
  { key: 'open_findings', fa: 'یافته پایش باز', en: 'Open findings' },
  { key: 'potential_duplicates', fa: 'کاندیدای تکراری', en: 'Potential duplicates' },
  { key: 'planning_ready', fa: 'آماده برنامه‌ریزی', en: 'Planning ready' },
  { key: 'deferred', fa: 'به تعویق افتاده', en: 'Deferred' },
  { key: 'no_owner', fa: 'بدون مسئول', en: 'Unassigned' },
]

export function SourceQueuePage() {
  const { i18n } = useTranslation()
  const isEn = i18n.language.startsWith('en')
  const lang = i18n.language
  const queryClient = useQueryClient()

  const [view, setView] = useState<SourceQueueView>('all')
  const [q, setQ] = useState('')
  const [priorityFilter, setPriorityFilter] = useState('all')
  const [selected, setSelected] = useState<string[]>([])
  const [bulkUserId, setBulkUserId] = useState('')
  const [bulkDeferDate, setBulkDeferDate] = useState('2027-02-01')
  const [bulkReason, setBulkReason] = useState('')
  const [bulkFeedback, setBulkFeedback] = useState('')

  const query = useQuery({
    queryKey: sourceAtlasQueryKey('queue', view, q, priorityFilter),
    queryFn: () => fetchSourceQueue<QueueResponse>({ view, q, priority: priorityFilter }),
    enabled: IS_SOURCE_PREVIEW_BUILD,
  })

  const bulkMut = useMutation({
    mutationFn: (action: 'assign' | 'defer') =>
      runBulkQueueAction({
        sourceIds: selected,
        action,
        assignedUserId: action === 'assign' ? bulkUserId || null : undefined,
        deferredUntil: action === 'defer' ? bulkDeferDate : undefined,
        deferralReason: action === 'defer' ? bulkReason || 'تعویق گروهی' : undefined,
      }),
    onSuccess: (res) => {
      const okCount = res.results.filter((r) => r.ok).length
      const failCount = res.results.length - okCount
      setBulkFeedback(
        isEn
          ? `Completed: ${okCount} succeeded, ${failCount} failed.`
          : `نتیجه عملیات گروهی: ${okCount} موفق، ${failCount} ناموفق.`,
      )
      setSelected([])
      invalidateSourceIntelQueries(queryClient)
    },
    onError: (err: Error) => setBulkFeedback(err.message),
  })

  const itemMut = useMutation({
    mutationFn: ({ sourceId, priority, priorityReason }: { sourceId: string; priority: 'low' | 'medium' | 'high' | 'critical'; priorityReason: string }) =>
      updateSourceQueueState(sourceId, { priority, priorityReason }),
    onSuccess: () => invalidateSourceIntelQueries(queryClient),
  })

  if (!IS_SOURCE_PREVIEW_BUILD) {
    return (
      <div className="sa-page">
        <SourceAtlasSubNav />
        <EmptyPlate
          title={isEn ? 'Review queue requires preview mode' : 'صف بررسی و اولویت منابع در حالت پیش‌نمایش فعال است'}
          description={isEn ? 'Connected backend endpoint is not configured.' : 'قرارداد رسمی API صف بررسی در بک‌اند متصل فعال نشده است.'}
        />
      </div>
    )
  }

  const data = query.data

  const toggleAll = (checked: boolean) => {
    if (!data) return
    setSelected(checked ? data.items.map((x) => x.sourceId) : [])
  }

  const toggleOne = (sid: string) => {
    setSelected((prev) => (prev.includes(sid) ? prev.filter((x) => x !== sid) : [...prev, sid]))
  }

  return (
    <div className="sa-page">
      <div>
        <h1 style={{ margin: 0, fontSize: '1.3rem', fontWeight: 700 }}>
          {isEn ? 'Source Review & Prioritization Queue' : 'صف بررسی و اولویت‌بندی منابع'}
        </h1>
        <p style={{ margin: '0.2rem 0 0', fontSize: '0.84rem', color: 'var(--ink-secondary)' }}>
          {isEn
            ? 'Operational queue filtered strictly to authorized sources and project demand.'
            : 'صف عملیاتی با شمارش دقیق و صرفاً بر مبنای منابع و پروژه‌های مجاز برای نقش فعال شما.'}
        </p>
      </div>

      <SourceAtlasSubNav />

      {query.isLoading ? <LoadingPlates count={3} /> : null}
      {query.error ? <ErrorNotice message={(query.error as Error).message} /> : null}

      {data ? (
        <>
          <div className="sa-queue-views" role="tablist" aria-label={isEn ? 'Queue views' : 'نماهای صف'}>
            {QUEUE_VIEWS.map((tab) => (
              <button
                key={tab.key}
                type="button"
                role="tab"
                aria-selected={view === tab.key}
                className={`sa-queue-tab${view === tab.key ? ' is-active' : ''}`}
                onClick={() => setView(tab.key)}
              >
                <span>{isEn ? tab.en : tab.fa}</span>
                <span className="sa-rail-count">{data.counts[tab.key] ?? 0}</span>
              </button>
            ))}
          </div>

          <div className="sa-toolbar">
            <div className="sa-toolbar-group">
              <input
                className="sa-input"
                placeholder={isEn ? 'Search source…' : 'جستجو در صف…'}
                value={q}
                onChange={(e) => setQ(e.target.value)}
              />
              <select
                className="sa-select"
                aria-label={isEn ? 'Priority filter' : 'فیلتر اولویت'}
                value={priorityFilter}
                onChange={(e) => setPriorityFilter(e.target.value)}
              >
                <option value="all">{isEn ? 'All priorities' : 'همه اولویت‌ها'}</option>
                <option value="critical">{atlasLabel(PRIORITY_LABELS, 'critical', lang)}</option>
                <option value="high">{atlasLabel(PRIORITY_LABELS, 'high', lang)}</option>
                <option value="medium">{atlasLabel(PRIORITY_LABELS, 'medium', lang)}</option>
                <option value="low">{atlasLabel(PRIORITY_LABELS, 'low', lang)}</option>
                <option value="none">{isEn ? 'Unset' : 'تعیین‌نشده'}</option>
              </select>
            </div>
            {selected.length >= 2 && selected.length <= 5 ? (
              <Link to={`/sources/compare?ids=${encodeURIComponent(selected.join(','))}`} style={{ fontSize: '0.8rem', color: 'var(--accent)', fontWeight: 600 }}>
                {isEn ? `Compare selected (${selected.length})` : `مقایسه منابع انتخاب‌شده (${selected.length})`}
              </Link>
            ) : null}
          </div>

          {bulkFeedback ? <div className="sa-sim-note">{bulkFeedback}</div> : null}

          {data.canEdit && selected.length > 0 ? (
            <div className="sa-bulk-bar">
              <span>{isEn ? `${selected.length} selected` : `${selected.length} منبع انتخاب شده`}</span>
              <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '0.45rem' }}>
                <select className="sa-select" value={bulkUserId} onChange={(e) => setBulkUserId(e.target.value)}>
                  <option value="">{isEn ? 'Assign owner…' : 'انتخاب مسئول…'}</option>
                  {data.users.map((u) => (
                    <option key={u.id} value={u.id}>{u.name}</option>
                  ))}
                </select>
                <Button size="sm" disabled={!bulkUserId || bulkMut.isPending} onClick={() => bulkMut.mutate('assign')}>
                  {isEn ? 'Assign' : 'ارجاع گروهی'}
                </Button>
                <input
                  type="date"
                  className="sa-input"
                  value={bulkDeferDate}
                  onChange={(e) => setBulkDeferDate(e.target.value)}
                />
                <input
                  className="sa-input"
                  placeholder={isEn ? 'Deferral reason' : 'دلیل تعویق'}
                  value={bulkReason}
                  onChange={(e) => setBulkReason(e.target.value)}
                />
                <Button size="sm" disabled={bulkMut.isPending} onClick={() => bulkMut.mutate('defer')}>
                  {isEn ? 'Defer' : 'تعویق گروهی'}
                </Button>
              </div>
            </div>
          ) : null}

          <div className="sa-table-wrap">
            <table className="sa-table">
              <thead>
                <tr>
                  <th style={{ width: 32 }}>
                    <input
                      type="checkbox"
                      aria-label={isEn ? 'Select all' : 'انتخاب همه'}
                      checked={data.items.length > 0 && selected.length === data.items.length}
                      onChange={(e) => toggleAll(e.target.checked)}
                    />
                  </th>
                  <th>{isEn ? 'Source' : 'منبع'}</th>
                  <th>{isEn ? 'Priority' : 'اولویت'}</th>
                  <th>{isEn ? 'Reasons' : 'دلایل حضور در صف'}</th>
                  <th>{isEn ? 'Authorized Demand' : 'تقاضای مجاز'}</th>
                  <th>{isEn ? 'Owner' : 'مسئول'}</th>
                  {data.canEdit ? <th>{isEn ? 'Quick action' : 'تغییر اولویت'}</th> : null}
                </tr>
              </thead>
              <tbody>
                {data.items.map((row) => (
                  <tr key={row.sourceId} className={selected.includes(row.sourceId) ? 'is-selected' : ''}>
                    <td>
                      <input
                        type="checkbox"
                        checked={selected.includes(row.sourceId)}
                        onChange={() => toggleOne(row.sourceId)}
                        aria-label={row.name}
                      />
                    </td>
                    <td>
                      <Link to={`/sources/${encodeURIComponent(row.sourceId)}`} style={{ fontWeight: 600, color: 'var(--ink)', textDecoration: 'none' }}>
                        {row.name}
                      </Link>
                      <div style={{ fontSize: '0.73rem', color: 'var(--ink-secondary)' }}>
                        {row.code} · {atlasLabel(RESEARCH_STATUS_LABELS, row.researchStatus, lang)}
                      </div>
                    </td>
                    <td>
                      {row.priority ? (
                        <span className={`sa-status-tag ${row.priority === 'critical' ? 'is-restricted' : row.priority === 'high' ? 'is-warn' : ''}`}>
                          {atlasLabel(PRIORITY_LABELS, row.priority, lang)}
                        </span>
                      ) : (
                        <span style={{ fontSize: '0.76rem', color: 'var(--ink-secondary)' }}>{isEn ? 'Unset' : 'تعیین‌نشده'}</span>
                      )}
                      {row.priorityReason ? (
                        <div style={{ fontSize: '0.72rem', color: 'var(--ink-secondary)', marginTop: '0.15rem' }}>{row.priorityReason}</div>
                      ) : null}
                    </td>
                    <td>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.25rem' }}>
                        {row.reasons.map((rs, idx) => (
                          <span key={`${row.sourceId}-rs-${idx}`} className="sa-status-tag">{rs}</span>
                        ))}
                      </div>
                    </td>
                    <td style={{ fontVariantNumeric: 'tabular-nums' }}>{row.authorizedDemandCount}</td>
                    <td>{row.assignedName ?? (isEn ? 'Unassigned' : 'بدون مسئول')}</td>
                    {data.canEdit ? (
                      <td>
                        <select
                          className="sa-select"
                          aria-label={isEn ? `Set priority for ${row.name}` : `تعیین اولویت برای ${row.name}`}
                          value={row.priority ?? ''}
                          onChange={(e) => {
                            const val = e.target.value as 'low' | 'medium' | 'high' | 'critical'
                            if (val) {
                              itemMut.mutate({
                                sourceId: row.sourceId,
                                priority: val,
                                priorityReason: `تنظیم مستقیم در صف بررسی (${atlasLabel(PRIORITY_LABELS, val, lang)})`,
                              })
                            }
                          }}
                        >
                          <option value="">{isEn ? 'Select…' : 'انتخاب…'}</option>
                          <option value="critical">{atlasLabel(PRIORITY_LABELS, 'critical', lang)}</option>
                          <option value="high">{atlasLabel(PRIORITY_LABELS, 'high', lang)}</option>
                          <option value="medium">{atlasLabel(PRIORITY_LABELS, 'medium', lang)}</option>
                          <option value="low">{atlasLabel(PRIORITY_LABELS, 'low', lang)}</option>
                        </select>
                      </td>
                    ) : null}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : null}
    </div>
  )
}
