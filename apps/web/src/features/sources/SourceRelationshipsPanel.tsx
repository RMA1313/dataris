import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { AlertTriangle, Trash2 } from 'lucide-react'
import { Button } from '../../shared/ui/Button'
import { IS_SOURCE_PREVIEW_BUILD, sourceAtlasQueryKey } from './source-atlas-api'
import {
  createSourceRelationship,
  deleteSourceRelationship,
  fetchSourceRelationships,
  invalidateSourceIntelQueries,
  recordDuplicateReview,
} from './source-intel-api'
import {
  atlasLabel,
  DUPLICATE_OUTCOME_LABELS,
  RELATIONSHIP_TYPE_LABELS,
} from './sourceAtlasLabels'
import type {
  DuplicateReviewOutcome,
  SourceRelationshipType,
} from '../../preview/domain/sourceIntelTypes'

interface RelationshipsResponse {
  relationships: Array<{
    id: string
    type: SourceRelationshipType
    sourceId: string
    sourceName: string
    sourceCode: string
    targetSourceId: string
    targetName: string
    targetCode: string
    purposeScope: string | null
    verificationStatus: string
    note: string | null
    fallbackMeta: { isPartial: boolean; missingFields: string[]; geoLimitations: string | null } | null
  }>
  graph: {
    truncated: boolean
    nodes: Array<{ sourceId: string; code: string; name: string; depth: number; isCenter: boolean }>
    edges: Array<{ id: string; type: string; sourceId: string; targetSourceId: string }>
    sharedOriginalWarnings: Array<{ originSourceId: string; originName: string; republisherNames: string[] }>
  }
  duplicateReviews: Array<{
    id: string
    otherSourceId: string
    otherSourceName: string
    otherSourceCode: string
    outcome: DuplicateReviewOutcome
    canonicalSourceName: string | null
    note: string
  }>
  duplicateCandidates: Array<{
    sourceAId: string
    sourceBId: string
    otherSourceId: string
    otherSourceName: string
    otherSourceCode: string
    reasons: string[]
  }>
  canonicalSourceRef: { id: string; name: string; code: string } | null
  candidateTargets: Array<{ id: string; code: string; name: string }>
  canEdit: boolean
}

export function SourceRelationshipsPanel({ sourceId }: { sourceId: string }) {
  const { i18n } = useTranslation()
  const isEn = i18n.language.startsWith('en')
  const lang = i18n.language
  const queryClient = useQueryClient()

  const [relType, setRelType] = useState<SourceRelationshipType>('complementary_to')
  const [targetId, setTargetId] = useState('')
  const [relNote, setRelNote] = useState('')
  const [errorMsg, setErrorMsg] = useState('')
  const [dupOutcome, setDupOutcome] = useState<Record<string, DuplicateReviewOutcome>>({})

  const query = useQuery({
    queryKey: sourceAtlasQueryKey('relationships', sourceId),
    queryFn: () => fetchSourceRelationships<RelationshipsResponse>(sourceId),
    enabled: IS_SOURCE_PREVIEW_BUILD,
  })

  const addRelMut = useMutation({
    mutationFn: () =>
      createSourceRelationship({
        type: relType,
        sourceId,
        targetSourceId: targetId,
        note: relNote || null,
      }),
    onSuccess: () => {
      setTargetId('')
      setRelNote('')
      setErrorMsg('')
      invalidateSourceIntelQueries(queryClient)
    },
    onError: (err: Error) => setErrorMsg(err.message),
  })

  const delRelMut = useMutation({
    mutationFn: (id: string) => deleteSourceRelationship(id),
    onSuccess: () => invalidateSourceIntelQueries(queryClient),
  })

  const dupMut = useMutation({
    mutationFn: (args: { otherId: string; outcome: DuplicateReviewOutcome; canonicalSourceId?: string | null; reasons: string[] }) =>
      recordDuplicateReview({
        sourceAId: sourceId,
        sourceBId: args.otherId,
        outcome: args.outcome,
        canonicalSourceId: args.canonicalSourceId ?? null,
        reasons: args.reasons,
      }),
    onSuccess: () => {
      setErrorMsg('')
      invalidateSourceIntelQueries(queryClient)
    },
    onError: (err: Error) => setErrorMsg(err.message),
  })

  if (!IS_SOURCE_PREVIEW_BUILD) return null
  const data = query.data
  if (!data) return null

  // Compute deterministic circular SVG layout for bounded authorized neighborhood
  const nodes = data.graph.nodes
  const cx = 240
  const cy = 125
  const pos = new Map<string, { x: number; y: number }>()
  const others = nodes.filter((n) => !n.isCenter)
  pos.set(sourceId, { x: cx, y: cy })
  others.forEach((n, idx) => {
    const angle = (2 * Math.PI * idx) / Math.max(1, others.length) - Math.PI / 2
    const rx = n.depth === 1 ? 125 : 195
    const ry = n.depth === 1 ? 75 : 102
    pos.set(n.sourceId, { x: cx + Math.cos(angle) * rx, y: cy + Math.sin(angle) * ry })
  })

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
      {data.canonicalSourceRef ? (
        <div className="sa-hint-box">
          <strong>{isEn ? 'Non-destructive duplicate reference:' : 'ارجاع غیرتخریبی به منبع مرجع:'}</strong>
          <span>
            این منبع بدون حذف سابقه یا دارایی‌های مرتبط، به‌عنوان رکورد هم‌ارزِ{' '}
            <Link to={`/sources/${encodeURIComponent(data.canonicalSourceRef.id)}`} style={{ fontWeight: 700 }}>
              {data.canonicalSourceRef.name} ({data.canonicalSourceRef.code})
            </Link>{' '}
            ثبت شده است.
          </span>
        </div>
      ) : null}

      {data.graph.sharedOriginalWarnings.map((w) => (
        <div key={w.originSourceId} className="sa-hint-box">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontWeight: 600 }}>
            <AlertTriangle size={14} aria-hidden />
            <span>{isEn ? 'Origin independence warning' : 'هشدار استقلال منبع اصلی'}</span>
          </div>
          <span>
            منابع {w.republisherNames.join(' و ')} هر دو از تولیدکننده مشترک «{w.originName}» بازنشر/مشتق شده‌اند و تأیید مستقل محسوب نمی‌شوند.
          </span>
        </div>
      ))}

      {errorMsg ? <div className="sa-error-box">{errorMsg}</div> : null}

      {/* Bounded SVG neighborhood graph */}
      <div className="sa-section">
        <div className="sa-section-title">
          <span>{isEn ? 'Authorized Relationship Neighborhood' : 'نقشه محدود ارتباطات مجاز منابع'}</span>
          {data.graph.truncated ? <span className="sa-status-tag">محدود به ۱۶ گره</span> : null}
        </div>
        <div className="sa-graph-wrap">
          <svg className="sa-graph-svg" viewBox="0 0 480 250" role="img" aria-label={isEn ? 'Source relationship graph' : 'گراف ارتباطات منبع'}>
            {data.graph.edges.map((e) => {
              const p1 = pos.get(e.sourceId)
              const p2 = pos.get(e.targetSourceId)
              if (!p1 || !p2) return null
              return (
                <line
                  key={e.id}
                  x1={p1.x}
                  y1={p1.y}
                  x2={p2.x}
                  y2={p2.y}
                  stroke="var(--border)"
                  strokeWidth="1.6"
                  strokeDasharray={e.type === 'alternative_to' || e.type === 'complementary_to' ? '4 3' : undefined}
                />
              )
            })}
            {nodes.map((n) => {
              const p = pos.get(n.sourceId)
              if (!p) return null
              return (
                <g key={n.sourceId}>
                  <circle
                    cx={p.x}
                    cy={p.y}
                    r={n.isCenter ? 16 : 11}
                    fill={n.isCenter ? 'var(--accent)' : 'var(--surface)'}
                    stroke={n.isCenter ? 'var(--accent)' : 'var(--border)'}
                    strokeWidth="2"
                  />
                  <text
                    x={p.x}
                    y={p.y + (n.isCenter ? 29 : 24)}
                    textAnchor="middle"
                    fontSize="10"
                    fill="var(--ink)"
                  >
                    {n.code}
                  </text>
                </g>
              )
            })}
          </svg>
        </div>

        {/* Typed relationships list */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.45rem' }}>
          {data.relationships.map((r) => (
            <div key={r.id} className="sa-check-row">
              <div>
                <strong>{r.sourceName}</strong>{' '}
                <span className="sa-status-tag is-accent">{atlasLabel(RELATIONSHIP_TYPE_LABELS, r.type, lang)}</span>{' '}
                <strong>{r.targetName}</strong>
                {r.note ? <div style={{ fontSize: '0.74rem', color: 'var(--ink-secondary)', marginTop: '0.15rem' }}>{r.note}</div> : null}
                {r.fallbackMeta?.isPartial ? (
                  <div style={{ fontSize: '0.73rem', color: '#b45309', marginTop: '0.15rem' }}>
                    پشتیبان جزئی (بدون جایگزینی خودکار) — محدودیت‌ها: {r.fallbackMeta.geoLimitations || r.fallbackMeta.missingFields.join('، ')}
                  </div>
                ) : null}
              </div>
              {data.canEdit ? (
                <Button size="sm" aria-label={isEn ? 'Remove relationship' : 'حذف ارتباط'} onClick={() => delRelMut.mutate(r.id)}>
                  <Trash2 size={13} aria-hidden />
                </Button>
              ) : null}
            </div>
          ))}
        </div>

        {data.canEdit ? (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem', alignItems: 'center' }}>
            <select className="sa-select" value={relType} onChange={(e) => setRelType(e.target.value as SourceRelationshipType)}>
              {Object.entries(RELATIONSHIP_TYPE_LABELS).map(([k, v]) => (
                <option key={k} value={k}>{isEn ? v.en : v.fa}</option>
              ))}
            </select>
            <select className="sa-select" value={targetId} onChange={(e) => setTargetId(e.target.value)}>
              <option value="">{isEn ? 'Target source…' : 'منبع مقصد…'}</option>
              {data.candidateTargets.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.code})</option>)}
            </select>
            <input className="sa-input" placeholder={isEn ? 'Reason / note' : 'توضیح یا شاهد'} value={relNote} onChange={(e) => setRelNote(e.target.value)} />
            <Button size="sm" variant="default" disabled={!targetId || addRelMut.isPending} onClick={() => addRelMut.mutate()}>
              {isEn ? 'Add link' : 'ثبت ارتباط'}
            </Button>
          </div>
        ) : null}
      </div>

      {/* Explainable duplicate investigation */}
      <div className="sa-section">
        <h2 className="sa-section-title">{isEn ? 'Duplicate & Overlap Investigation' : 'بررسی توضیح‌پذیر هم‌پوشانی و تکراری'}</h2>
        {data.duplicateReviews.map((d) => (
          <div key={d.id} className="sa-check-row">
            <div>
              <Link to={`/sources/${encodeURIComponent(d.otherSourceId)}`} style={{ fontWeight: 600 }}>
                {d.otherSourceName} ({d.otherSourceCode})
              </Link>
              <div style={{ fontSize: '0.75rem', color: 'var(--ink-secondary)' }}>
                {d.note} {d.canonicalSourceName ? `— مرجع کانونیک: ${d.canonicalSourceName}` : ''}
              </div>
            </div>
            <span className="sa-status-tag">{atlasLabel(DUPLICATE_OUTCOME_LABELS, d.outcome, lang)}</span>
          </div>
        ))}
        {data.duplicateCandidates.map((c) => {
          const outcome = dupOutcome[c.otherSourceId] ?? 'related_distinct'
          return (
            <div key={c.otherSourceId} className="sa-asmt-card">
              <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: '0.4rem' }}>
                <Link to={`/sources/${encodeURIComponent(c.otherSourceId)}`} style={{ fontWeight: 600 }}>
                  {c.otherSourceName} ({c.otherSourceCode})
                </Link>
                <span style={{ fontSize: '0.75rem', color: 'var(--ink-secondary)' }}>{c.reasons.join(' · ')}</span>
              </div>
              {data.canEdit ? (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', alignItems: 'center' }}>
                  <select
                    className="sa-select"
                    value={outcome}
                    onChange={(e) => setDupOutcome((prev) => ({ ...prev, [c.otherSourceId]: e.target.value as DuplicateReviewOutcome }))}
                  >
                    {Object.entries(DUPLICATE_OUTCOME_LABELS).map(([k, v]) => (
                      <option key={k} value={k}>{isEn ? v.en : v.fa}</option>
                    ))}
                  </select>
                  <Button
                    size="sm"
                    variant="default"
                    onClick={() =>
                      dupMut.mutate({
                        otherId: c.otherSourceId,
                        outcome,
                        canonicalSourceId: outcome === 'confirmed_duplicate' ? sourceId : null,
                        reasons: c.reasons,
                      })
                    }
                  >
                    {isEn ? 'Record review' : 'ثبت نتیجه بررسی'}
                  </Button>
                </div>
              ) : null}
            </div>
          )
        })}
        {data.duplicateReviews.length === 0 && data.duplicateCandidates.length === 0 ? (
          <div style={{ fontSize: '0.82rem', color: 'var(--ink-secondary)' }}>
            {isEn ? 'No duplicate candidates flagged among authorized sources.' : 'هیچ کاندیدای هم‌پوشانی یا تکراری در میان منابع مجاز شناسایی نشد.'}
          </div>
        ) : null}
      </div>
    </div>
  )
}
