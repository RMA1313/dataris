/**
 * Pure deterministic domain engine for FP-06B:
 * Zero React/DOM/IO dependencies — safe for direct unit testing and benchmarking.
 */

import type {
  AssessmentConclusion,
  AssessmentCriterionEntry,
  AssessmentDimensionKey,
  DataSource,
  SourceAccessMethod,
  SourceAcquisitionPlan,
  SourceAssessment,
  SourceDeclaredField,
  SourceExtendedMeta,
  SourcePublicationExpectation,
  SourcePublicationRecord,
  SourceRelationship,
  SourceRelationshipType,
  VariableComparisonState,
} from '../domain/types'
import { evaluateTemporalCoverageDetailed } from './sourceAtlasEngine'
import { normalizeSearchText } from '../../shared/search/normalize'

/* ── 1. Assessment mandatory gate & dimension summary (NO universal score/average!) ── */

export interface AssessmentEvaluationSummary {
  canFinalizeAs: Record<AssessmentConclusion, boolean>
  mandatoryFailed: AssessmentCriterionEntry[]
  mandatoryInsufficient: AssessmentCriterionEntry[]
  mandatoryMissingEvidence: AssessmentCriterionEntry[]
  dimensions: Array<{
    dimension: AssessmentDimensionKey
    total: number
    meets: number
    partiallyMeets: number
    doesNotMeet: number
    insufficientEvidence: number
    notApplicable: number
    hasMandatoryBlocker: boolean
  }>
}

const ALL_DIMENSIONS: AssessmentDimensionKey[] = [
  'credibility',
  'content_suitability',
  'acquisition_usability',
  'reliability',
]

export function evaluateAssessmentOutcome(
  criteria: AssessmentCriterionEntry[],
): AssessmentEvaluationSummary {
  const mandatoryFailed = criteria.filter((c) => c.mandatory && c.outcome === 'does_not_meet')
  const mandatoryInsufficient = criteria.filter(
    (c) => c.mandatory && c.outcome === 'insufficient_evidence',
  )
  const mandatoryMissingEvidence = criteria.filter(
    (c) => c.mandatory && c.outcome === 'meets' && !c.evidenceRef && !c.note.trim(),
  )

  const dimensions = ALL_DIMENSIONS.map((dimension) => {
    const items = criteria.filter((c) => c.dimension === dimension)
    return {
      dimension,
      total: items.length,
      meets: items.filter((c) => c.outcome === 'meets').length,
      partiallyMeets: items.filter((c) => c.outcome === 'partially_meets').length,
      doesNotMeet: items.filter((c) => c.outcome === 'does_not_meet').length,
      insufficientEvidence: items.filter((c) => c.outcome === 'insufficient_evidence').length,
      notApplicable: items.filter((c) => c.outcome === 'not_applicable').length,
      hasMandatoryBlocker: items.some(
        (c) => c.mandatory && (c.outcome === 'does_not_meet' || c.outcome === 'insufficient_evidence'),
      ),
    }
  })

  const hasMandatoryFailure = mandatoryFailed.length > 0
  const hasMandatoryGap = mandatoryInsufficient.length > 0 || mandatoryMissingEvidence.length > 0

  return {
    canFinalizeAs: {
      suitable: !hasMandatoryFailure && !hasMandatoryGap,
      suitable_with_limits: !hasMandatoryFailure && !hasMandatoryGap,
      needs_investigation: true,
      unsuitable: true,
    },
    mandatoryFailed,
    mandatoryInsufficient,
    mandatoryMissingEvidence,
    dimensions,
  }
}

export function validateAssessmentFinalization(
  criteria: AssessmentCriterionEntry[],
  conclusion: AssessmentConclusion | null,
): { ok: boolean; errorCode: string | null } {
  if (!conclusion) return { ok: false, errorCode: 'conclusion_required' }
  if (criteria.length === 0) return { ok: false, errorCode: 'criteria_required' }
  const summary = evaluateAssessmentOutcome(criteria)
  if ((conclusion === 'suitable' || conclusion === 'suitable_with_limits') && summary.mandatoryFailed.length > 0) {
    return { ok: false, errorCode: 'mandatory_criterion_failed' }
  }
  if ((conclusion === 'suitable' || conclusion === 'suitable_with_limits') && summary.mandatoryInsufficient.length > 0) {
    return { ok: false, errorCode: 'mandatory_evidence_insufficient' }
  }
  if ((conclusion === 'suitable' || conclusion === 'suitable_with_limits') && summary.mandatoryMissingEvidence.length > 0) {
    return { ok: false, errorCode: 'mandatory_evidence_ref_missing' }
  }
  return { ok: true, errorCode: null }
}

/* ── 2. Comparison matrix & aligned normalized temporal bars w/ explicit gaps ── */

export interface TemporalBarSegment {
  kind: 'covered' | 'gap'
  startPct: number
  widthPct: number
  startDay: number
  endDay: number
}

export interface ComparisonSourceInput {
  source: DataSource
  meta: SourceExtendedMeta | undefined
  publisherName: string | null
  platformNames: string[]
  methods: SourceAccessMethod[]
  acquisitionStatus: string
  latestAssessment: SourceAssessment | null
  linkedAssetCount: number
}

export interface ComparisonRowItem {
  key: string
  group: 'identity' | 'scope' | 'coverage' | 'access' | 'structure' | 'reuse' | 'quality'
  label: string
  values: Record<string, string>
  allIdentical: boolean
}

export interface VariableMatrixRow {
  canonicalKey: string
  label: string
  cells: Record<string, { state: VariableComparisonState; detail: string }>
  allIdentical: boolean
}

export interface ComparisonMatrixResult {
  temporalWindow: { minDay: number; maxDay: number; minYear: number; maxYear: number } | null
  temporalBars: Record<
    string,
    {
      segments: TemporalBarSegment[]
      hasUnknownBounds: boolean
      hasKnownGaps: boolean
      status: string
    }
  >
  rows: ComparisonRowItem[]
  variableRows: VariableMatrixRow[]
}

function dayToYear(day: number): number {
  return new Date(day * 86_400_000).getUTCFullYear()
}

export function buildComparisonMatrix(items: ComparisonSourceInput[]): ComparisonMatrixResult {
  const detailedById = new Map<string, ReturnType<typeof evaluateTemporalCoverageDetailed>>()
  let minDay = Number.POSITIVE_INFINITY
  let maxDay = Number.NEGATIVE_INFINITY
  const capOpenDay = Date.UTC(2030, 11, 31) / 86_400_000
  const floorDay = Date.UTC(1950, 0, 1) / 86_400_000

  for (const item of items) {
    const det = evaluateTemporalCoverageDetailed(item.meta?.temporalCoverage)
    detailedById.set(item.source.id, det)
    for (const seg of det.effectiveSpans) {
      const s = Math.max(floorDay, seg.start)
      const e = Math.min(capOpenDay, seg.end)
      if (e >= s) {
        if (s < minDay) minDay = s
        if (e > maxDay) maxDay = e
      }
    }
    for (const gap of det.gapSpans) {
      const s = Math.max(floorDay, gap.start)
      const e = Math.min(capOpenDay, gap.end)
      if (e >= s) {
        if (s < minDay) minDay = s
        if (e > maxDay) maxDay = e
      }
    }
  }

  const hasWindow = Number.isFinite(minDay) && Number.isFinite(maxDay) && maxDay >= minDay
  const spanDays = hasWindow ? Math.max(1, maxDay - minDay) : 1
  const temporalWindow = hasWindow
    ? { minDay, maxDay, minYear: dayToYear(minDay), maxYear: dayToYear(maxDay) }
    : null

  const temporalBars: ComparisonMatrixResult['temporalBars'] = {}
  for (const item of items) {
    const det = detailedById.get(item.source.id)!
    const segments: TemporalBarSegment[] = []
    if (hasWindow) {
      for (const seg of det.effectiveSpans) {
        const s = Math.max(minDay, Math.min(maxDay, seg.start))
        const e = Math.max(minDay, Math.min(maxDay, seg.end))
        if (e >= s) {
          segments.push({
            kind: 'covered',
            startPct: ((s - minDay) / spanDays) * 100,
            widthPct: Math.max(1.2, ((e - s) / spanDays) * 100),
            startDay: s,
            endDay: e,
          })
        }
      }
      for (const gap of det.gapSpans) {
        const s = Math.max(minDay, Math.min(maxDay, gap.start))
        const e = Math.max(minDay, Math.min(maxDay, gap.end))
        if (e >= s) {
          segments.push({
            kind: 'gap',
            startPct: ((s - minDay) / spanDays) * 100,
            widthPct: Math.max(1.2, ((e - s) / spanDays) * 100),
            startDay: s,
            endDay: e,
          })
        }
      }
      segments.sort((a, b) => a.startPct - b.startPct)
    }
    temporalBars[item.source.id] = {
      segments,
      hasUnknownBounds: det.hasUnknownBounds,
      hasKnownGaps: det.gapSpans.length > 0,
      status: item.meta?.temporalCoverage.status ?? 'unknown',
    }
  }

  const makeRow = (
    key: string,
    group: ComparisonRowItem['group'],
    label: string,
    getter: (item: ComparisonSourceInput) => string,
  ): ComparisonRowItem => {
    const values: Record<string, string> = {}
    const distinct = new Set<string>()
    for (const item of items) {
      const val = getter(item) || 'نامشخص'
      values[item.source.id] = val
      distinct.add(val)
    }
    return { key, group, label, values, allIdentical: distinct.size <= 1 }
  }

  const rows: ComparisonRowItem[] = [
    makeRow('publisher', 'identity', 'ناشر اصلی', (i) => (i.meta?.publisherUnknown ? 'نامشخص' : i.publisherName ?? 'نامشخص')),
    makeRow('platforms', 'identity', 'بسترهای انتشار', (i) => i.platformNames.join('، ') || 'ثبت‌نشده'),
    makeRow('sourceType', 'identity', 'نوع منبع', (i) => i.source.type),
    makeRow('researchStatus', 'identity', 'وضعیت پژوهشی', (i) => i.meta?.researchStatus ?? 'newly_identified'),
    makeRow('subjects', 'scope', 'حوزه‌های موضوعی', (i) => (i.meta?.subjects ?? []).join('، ') || 'نامشخص'),
    makeRow('modalities', 'scope', 'گونه‌های داده', (i) => (i.meta?.modalities ?? []).join('، ') || 'نامشخص'),
    makeRow('geoAreas', 'coverage', 'محدوده جغرافیایی', (i) => (i.meta?.geoScope.areas ?? []).map((a) => a.label).join('، ') || 'نامشخص'),
    makeRow('geoGranularity', 'coverage', 'دقت جغرافیایی', (i) => i.meta?.geoScope.granularityLabel || 'نامشخص'),
    makeRow('frequency', 'coverage', 'تواتر انتشار', (i) => i.meta?.temporalCoverage.frequency || i.source.updateCadence || 'نامشخص'),
    makeRow('knownGaps', 'coverage', 'وقفه‌های زمانی', (i) =>
      (i.meta?.temporalCoverage.knownGaps ?? []).map((g) => g.label).join('، ') || 'ثبت‌نشده',
    ),
    makeRow('accessMethods', 'access', 'روش‌های دسترسی', (i) => [...new Set(i.methods.map((m) => m.methodType))].join('، ') || 'ثبت‌نشده'),
    makeRow('authReq', 'access', 'نیاز احراز هویت', (i) => [...new Set(i.methods.map((m) => m.authRequirement))].join('، ') || 'نامشخص'),
    makeRow('formats', 'access', 'قالب‌های فایل', (i) => [...new Set(i.methods.map((m) => m.format).filter(Boolean))].join('، ') || 'نامشخص'),
    makeRow('accessibility', 'access', 'دسترس‌پذیری فنی', (i) => i.meta?.technicalAccessibility ?? 'unknown'),
    makeRow('declaredCount', 'structure', 'تعداد فیلدهای اعلام‌شده', (i) => String(i.meta?.declaredStructure?.fields.length ?? 0)),
    makeRow('reuseStatus', 'reuse', 'وضعیت بازاستفاده', (i) => i.meta?.reusePolicy.reuseStatus ?? 'unassessed'),
    makeRow('canShare', 'reuse', 'اشتراک داخلی', (i) =>
      i.meta?.reusePolicy.canShareInternally === true
        ? 'مجاز'
        : i.meta?.reusePolicy.canShareInternally === false
          ? 'ناممجاز'
          : 'نامشخص',
    ),
    makeRow('acquisitionStatus', 'quality', 'وضعیت گردآوری', (i) => i.acquisitionStatus),
    makeRow('latestAssessment', 'quality', 'آخرین ارزیابی ثبت‌شده', (i) =>
      i.latestAssessment ? `${i.latestAssessment.conclusion ?? 'پیش‌نویس'} (${i.latestAssessment.purpose})` : 'ارزیابی‌نشده',
    ),
    makeRow('linkedAssets', 'quality', 'دارایی‌های مرتبط مجاز', (i) => String(i.linkedAssetCount)),
  ]

  // Build variable / declared field comparison matrix (strictly distinguishing missing vs unknown!)
  const varBuckets = new Map<string, { label: string; sourcesWith: Map<string, { state: VariableComparisonState; detail: string }> }>()
  for (const item of items) {
    const fields = item.meta?.declaredStructure?.fields ?? []
    const varNames = item.meta?.variables ?? []
    const hasStructure = fields.length > 0 || varNames.length > 0
    for (const f of fields) {
      const key = normalizeSearchText(f.relatedVariable || f.originalName)
      if (!key) continue
      const bucket = varBuckets.get(key) ?? { label: f.persianLabel || f.originalName, sourcesWith: new Map() }
      const state: VariableComparisonState = f.relatedVariable ? 'confirmed_equivalent' : 'present'
      bucket.sourcesWith.set(item.source.id, {
        state,
        detail: `${f.originalName}${f.unit ? ` (${f.unit})` : ''}`,
      })
      varBuckets.set(key, bucket)
    }
    for (const v of varNames) {
      const key = normalizeSearchText(v)
      if (!key || varBuckets.get(key)?.sourcesWith.has(item.source.id)) continue
      const bucket = varBuckets.get(key) ?? { label: v, sourcesWith: new Map() }
      bucket.sourcesWith.set(item.source.id, {
        state: 'potentially_related',
        detail: v,
      })
      varBuckets.set(key, bucket)
    }
    // Note: if source has zero declared structure, mark missing cells as `unknown`, not `missing_verified`
    void hasStructure
  }

  const variableRows: VariableMatrixRow[] = [...varBuckets.entries()]
    .slice(0, 40)
    .map(([canonicalKey, bucket]) => {
      const cells: VariableMatrixRow['cells'] = {}
      const distinctStates = new Set<string>()
      for (const item of items) {
        const hit = bucket.sourcesWith.get(item.source.id)
        if (hit) {
          cells[item.source.id] = hit
          distinctStates.add(hit.state)
        } else {
          const hasDeclared = (item.meta?.declaredStructure?.fields.length ?? 0) > 0
          const st: VariableComparisonState = hasDeclared ? 'missing_verified' : 'unknown'
          cells[item.source.id] = {
            state: st,
            detail: hasDeclared ? 'در فهرست اعلام‌شده موجود نیست' : 'ساختار اعلام نشده (نامشخص)',
          }
          distinctStates.add(st)
        }
      }
      return { canonicalKey, label: bucket.label, cells, allIdentical: distinctStates.size <= 1 }
    })

  return { temporalWindow, temporalBars, rows, variableRows }
}

/* ── 3. Typed Source Relationships & Selective DAG Cycle Validation ── */

export const SYMMETRIC_RELATION_TYPES = new Set<SourceRelationshipType>([
  'alternative_to',
  'complementary_to',
  'overlaps_with',
])

export const ACYCLIC_RELATION_TYPES = new Set<SourceRelationshipType>([
  'original_of',
  'republishes',
  'derived_from',
  'duplicate_of',
  'supersedes',
  'predecessor_of',
])

export function validateSourceRelationship(
  existing: SourceRelationship[],
  candidate: {
    type: SourceRelationshipType
    sourceId: string
    targetSourceId: string
  },
): { ok: boolean; errorCode: string | null } {
  if (!candidate.sourceId || !candidate.targetSourceId) {
    return { ok: false, errorCode: 'relationship_endpoints_required' }
  }
  if (candidate.sourceId === candidate.targetSourceId) {
    return { ok: false, errorCode: 'self_reference_forbidden' }
  }

  const isSym = SYMMETRIC_RELATION_TYPES.has(candidate.type)
  const dup = existing.some((r) => {
    if (r.type !== candidate.type) return false
    if (r.sourceId === candidate.sourceId && r.targetSourceId === candidate.targetSourceId) return true
    if (isSym && r.sourceId === candidate.targetSourceId && r.targetSourceId === candidate.sourceId) return true
    return false
  })
  if (dup) return { ok: false, errorCode: 'duplicate_relationship' }

  // Selective DAG cycle check: reject cycles ONLY for hierarchical/lineage/canonical types
  if (ACYCLIC_RELATION_TYPES.has(candidate.type)) {
    const adj = new Map<string, string[]>()
    for (const r of existing) {
      if (!ACYCLIC_RELATION_TYPES.has(r.type)) continue
      const arr = adj.get(r.sourceId) ?? []
      arr.push(r.targetSourceId)
      adj.set(r.sourceId, arr)
    }
    // Check whether targetSourceId can already reach sourceId (adding sourceId -> targetSourceId closes a cycle)
    const visited = new Set<string>()
    const stack = [candidate.targetSourceId]
    while (stack.length > 0) {
      const cur = stack.pop()!
      if (cur === candidate.sourceId) {
        return { ok: false, errorCode: 'relationship_cycle_detected' }
      }
      if (visited.has(cur)) continue
      visited.add(cur)
      for (const nxt of adj.get(cur) ?? []) {
        if (!visited.has(nxt)) stack.push(nxt)
      }
    }
  }

  return { ok: true, errorCode: null }
}

export interface NeighborhoodNode {
  sourceId: string
  depth: number
  isCenter: boolean
}

export interface BoundedNeighborhoodResult {
  nodes: NeighborhoodNode[]
  edges: SourceRelationship[]
  truncated: boolean
  sharedOriginalWarnings: Array<{ originSourceId: string; republisherSourceIds: string[] }>
}

/**
 * Computes a bounded, authorization-safe neighborhood graph (maxDepth=2, maxNodes=16)
 * and surfaces shared original-source provenance warnings so republishers are never
 * mistaken for independent corroborating evidence.
 */
export function computeBoundedNeighborhood(
  centerId: string,
  relationships: SourceRelationship[],
  allowedSourceIds: Set<string>,
  maxDepth = 2,
  maxNodes = 16,
): BoundedNeighborhoodResult {
  if (!allowedSourceIds.has(centerId)) {
    return { nodes: [], edges: [], truncated: false, sharedOriginalWarnings: [] }
  }
  const authorizedRels = relationships.filter(
    (r) => allowedSourceIds.has(r.sourceId) && allowedSourceIds.has(r.targetSourceId),
  )

  const depthById = new Map<string, number>([[centerId, 0]])
  const queue: Array<{ id: string; depth: number }> = [{ id: centerId, depth: 0 }]
  let truncated = false

  while (queue.length > 0) {
    const cur = queue.shift()!
    if (cur.depth >= maxDepth) continue
    for (const r of authorizedRels) {
      const neighbor = r.sourceId === cur.id ? r.targetSourceId : r.targetSourceId === cur.id ? r.sourceId : null
      if (!neighbor || depthById.has(neighbor)) continue
      if (depthById.size >= maxNodes) {
        truncated = true
        continue
      }
      depthById.set(neighbor, cur.depth + 1)
      queue.push({ id: neighbor, depth: cur.depth + 1 })
    }
  }

  const nodeIds = new Set(depthById.keys())
  const edges = authorizedRels.filter((r) => nodeIds.has(r.sourceId) && nodeIds.has(r.targetSourceId))

  // Detect shared original producer across republishers/derivatives
  const repubsByOrigin = new Map<string, Set<string>>()
  for (const r of edges) {
    if (r.type === 'republishes' || r.type === 'derived_from') {
      const set = repubsByOrigin.get(r.targetSourceId) ?? new Set()
      set.add(r.sourceId)
      repubsByOrigin.set(r.targetSourceId, set)
    } else if (r.type === 'original_of') {
      const set = repubsByOrigin.get(r.sourceId) ?? new Set()
      set.add(r.targetSourceId)
      repubsByOrigin.set(r.sourceId, set)
    }
  }
  const sharedOriginalWarnings = [...repubsByOrigin.entries()]
    .filter(([, repubs]) => repubs.size >= 2)
    .map(([originSourceId, repubs]) => ({
      originSourceId,
      republisherSourceIds: [...repubs],
    }))

  return {
    nodes: [...depthById.entries()].map(([sourceId, depth]) => ({
      sourceId,
      depth,
      isCenter: sourceId === centerId,
    })),
    edges,
    truncated,
    sharedOriginalWarnings,
  }
}

/* ── 4. Publication Expectation Overdue Evaluator ── */

export function evaluatePublicationExpectation(
  exp: SourcePublicationExpectation | undefined,
  simulationNow: string,
): { status: 'on_schedule' | 'overdue' | 'not_expected' | 'unknown'; overdueDays: number } {
  if (!exp || exp.pattern === 'unknown') {
    return { status: 'unknown', overdueDays: 0 }
  }
  // Irregular, event-driven, and discontinued sources MUST NEVER trigger false overdue alerts!
  if (exp.pattern === 'irregular' || exp.pattern === 'event_driven' || exp.pattern === 'discontinued') {
    return { status: 'not_expected', overdueDays: 0 }
  }
  if (!exp.expectedNextReleaseAt) {
    return { status: 'unknown', overdueDays: 0 }
  }
  const nowMs = Date.parse(simulationNow)
  const expectedMs = Date.parse(exp.expectedNextReleaseAt)
  if (!Number.isFinite(nowMs) || !Number.isFinite(expectedMs)) {
    return { status: 'unknown', overdueDays: 0 }
  }
  const deadlineMs = expectedMs + (Math.max(0, exp.delayDays) + Math.max(0, exp.graceDays)) * 86_400_000
  if (nowMs > deadlineMs) {
    return { status: 'overdue', overdueDays: Math.floor((nowMs - deadlineMs) / 86_400_000) }
  }
  return { status: 'on_schedule', overdueDays: 0 }
}

/* ── 5. External Publication Release Comparison (FP-06.14) ── */

export interface PublicationFieldChange {
  fieldName: string
  changeKind: 'unit_changed' | 'type_changed' | 'classification_changed' | 'label_changed'
  fromValue: string
  toValue: string
}

export interface PublicationDiffResult {
  added: SourceDeclaredField[]
  removed: SourceDeclaredField[]
  changed: PublicationFieldChange[]
  potentialRenames: Array<{
    fromField: string
    toField: string
    reason: string
  }>
  isSamePeriodCorrection: boolean
}

export function comparePublicationReleases(
  basePub: SourcePublicationRecord,
  targetPub: SourcePublicationRecord,
): PublicationDiffResult {
  const baseByName = new Map(basePub.declaredFieldsSnapshot.map((f) => [f.originalName, f]))
  const targetByName = new Map(targetPub.declaredFieldsSnapshot.map((f) => [f.originalName, f]))

  const added: SourceDeclaredField[] = []
  const removed: SourceDeclaredField[] = []
  const changed: PublicationFieldChange[] = []

  for (const [name, tf] of targetByName.entries()) {
    const bf = baseByName.get(name)
    if (!bf) {
      added.push(tf)
      continue
    }
    if ((bf.unit ?? '') !== (tf.unit ?? '')) {
      changed.push({ fieldName: name, changeKind: 'unit_changed', fromValue: bf.unit ?? 'بدون واحد', toValue: tf.unit ?? 'بدون واحد' })
    }
    if (bf.dataType !== tf.dataType) {
      changed.push({ fieldName: name, changeKind: 'type_changed', fromValue: bf.dataType, toValue: tf.dataType })
    }
    if ((bf.classificationSystem ?? '') !== (tf.classificationSystem ?? '')) {
      changed.push({
        fieldName: name,
        changeKind: 'classification_changed',
        fromValue: bf.classificationSystem ?? 'ثبت‌نشده',
        toValue: tf.classificationSystem ?? 'ثبت‌نشده',
      })
    }
  }

  for (const [name, bf] of baseByName.entries()) {
    if (!targetByName.has(name)) removed.push(bf)
  }

  // Deterministic potential rename heuristic (same relatedVariable or closely matching Persian label)
  const potentialRenames: PublicationDiffResult['potentialRenames'] = []
  for (const rem of removed) {
    for (const add of added) {
      if (rem.relatedVariable && add.relatedVariable && rem.relatedVariable === add.relatedVariable) {
        potentialRenames.push({
          fromField: rem.originalName,
          toField: add.originalName,
          reason: `متغیر مرتبط مشترک (${rem.relatedVariable})`,
        })
      } else if (
        rem.persianLabel &&
        add.persianLabel &&
        normalizeSearchText(rem.persianLabel) === normalizeSearchText(add.persianLabel)
      ) {
        potentialRenames.push({
          fromField: rem.originalName,
          toField: add.originalName,
          reason: 'برچسب فارسی یکسان',
        })
      }
    }
  }

  return {
    added,
    removed,
    changed,
    potentialRenames,
    isSamePeriodCorrection: basePub.observationPeriod === targetPub.observationPeriod,
  }
}

/* ── 6. Acquisition Readiness Evaluator (FP-06.15) ── */

export interface ReadinessCheckItem {
  key: string
  label: string
  mandatory: boolean
  status: 'ready' | 'missing' | 'not_applicable'
  note: string
}

export function evaluateAcquisitionReadiness(
  plan: SourceAcquisitionPlan,
  method: SourceAccessMethod | undefined,
  assessment: SourceAssessment | undefined,
): { readyForApproval: boolean; items: ReadinessCheckItem[] } {
  const isManual =
    !method ||
    method.methodType === 'manual_request' ||
    method.methodType === 'direct_file' ||
    method.methodType === 'physical_transfer' ||
    method.methodType === 'internal_system'

  const assessmentApproved =
    assessment?.state === 'finalized' &&
    (assessment.conclusion === 'suitable' || assessment.conclusion === 'suitable_with_limits')

  const items: ReadinessCheckItem[] = [
    {
      key: 'purpose',
      label: 'شفافیت هدف و محدوده درخواست',
      mandatory: true,
      status: plan.purpose.trim() && plan.requestedInfo.trim() ? 'ready' : 'missing',
      note: plan.purpose.trim() ? 'هدف گردآوری ثبت شده است.' : 'هدف و داده مورد انتظار باید مشخص شود.',
    },
    {
      key: 'scope',
      label: 'تعریف محدوده جغرافیایی و زمانی',
      mandatory: true,
      status: plan.geoScope.trim() && plan.temporalScope.trim() ? 'ready' : 'missing',
      note: `${plan.geoScope || '—'} · ${plan.temporalScope || '—'}`,
    },
    {
      key: 'method',
      label: 'انتخاب روش دسترسی',
      mandatory: true,
      status: method ? 'ready' : 'missing',
      note: method ? method.displayName : 'روش دسترسی انتخاب نشده است.',
    },
    {
      key: 'owner',
      label: 'تعیین مسئول پیگیری',
      mandatory: true,
      status: plan.responsibleUserId ? 'ready' : 'missing',
      note: plan.responsibleUserId ? 'مسئول پیگیری تعیین شده است.' : 'تعیین مسئول برای ارجاع کاری الزامی است.',
    },
    {
      key: 'assessment',
      label: 'ارزیابی نهایی‌شده مناسب یا مشروط',
      mandatory: false,
      status: assessmentApproved ? 'ready' : 'missing',
      note: assessmentApproved
        ? `ارزیابی ${assessment?.id} نهایی شده است.`
        : assessment?.state === 'draft'
          ? 'ارزیابی هنوز در حالت پیش‌نویس است.'
          : 'ارزیابی نهایی‌شده مرتبط وجود ندارد.',
    },
    {
      key: 'api_auth',
      label: 'شفافیت محدودیت نرخ و احراز هویت فنی (مخصوص API/خزش)',
      mandatory: !isManual,
      status: isManual
        ? 'not_applicable'
        : method && method.authRequirement !== 'unknown'
          ? 'ready'
          : 'missing',
      note: isManual
        ? 'برای روش دستی یا مکاتبه‌ای الزامی نیست.'
        : method?.authRequirement === 'unknown'
          ? 'وضعیت احراز هویت روش فنی نامشخص است.'
          : 'نیاز احراز هویت بررسی شده است.',
    },
  ]

  const readyForApproval = items.every((it) => !it.mandatory || it.status === 'ready' || it.status === 'not_applicable')
  return { readyForApproval, items }
}
