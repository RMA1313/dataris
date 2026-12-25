/**
 * Command mutations for FP-06B.
 * Enforces RBAC, read-only/external 403, mandatory assessment gates, immutable finalized assessments,
 * non-destructive canonical duplicate marking w/ circular/chain guards, selective DAG cycles,
 * deduped monitoring notifications, idempotent acquisition task handoff, and per-item bulk queue updates.
 */

import type {
  AcquisitionPlanState,
  AssessmentConclusion,
  AssessmentCriterionEntry,
  ComparisonConclusionKind,
  DuplicateReviewOutcome,
  MonitoringObservationResult,
  MonitoringObservationType,
  PrimaryModality,
  PublicationPattern,
  SimulationState,
  SourceAcquisitionPlan,
  SourceAssessment,
  SourceDeclaredField,
  SourceDuplicateReview,
  SourceFallbackMeta,
  SourceMonitoringFinding,
  SourceMonitoringObservation,
  SourcePublicationExpectation,
  SourcePublicationRecord,
  SourceQueueState,
  SourceRelationship,
  SourceRelationshipType,
  SavedSourceComparison,
} from '../domain/types'
import { canViewProject, resolveActivePersona } from '../permissions/access'
import { canMutateSourceAtlas, canSeeSource } from '../selectors/sourceAtlas'
import {
  evaluateAcquisitionReadiness,
  validateAssessmentFinalization,
  validateSourceRelationship,
} from '../selectors/sourceIntelEngine'
import { createProjectTaskCommand } from './projects'
import type { CommandResult } from './index'

let siSeq = 9100
function nextId(prefix: string): string {
  siSeq += 1
  return `${prefix}-si-${siSeq}`
}

function logIntelEvent(state: SimulationState, sourceId: string, actorId: string, action: string, summary: string) {
  state.world.sourceEvents.unshift({
    id: nextId('sev'),
    sourceId,
    publisherId: null,
    actorId,
    action,
    summary,
    createdAt: state.world.simulationNow,
  })
  state.world.activityEvents.unshift({
    id: nextId('act'),
    actorId,
    action,
    entityKind: 'source',
    entityId: sourceId,
    audience: 'internal',
    customerOrgId: null,
    summary,
    createdAt: state.world.simulationNow,
  })
}

function emitDedupedNotification(
  state: SimulationState,
  groupKey: string,
  sourceId: string,
  title: string,
  summary: string,
  recipientUserIds: string[],
  severity: 'info' | 'warning' | 'critical',
) {
  const existing = state.world.notifications.find((n) => n.groupKey === groupKey)
  if (existing) {
    existing.summary = summary
    existing.createdAt = state.world.simulationNow
    return
  }
  if (recipientUserIds.length === 0) return
  state.world.notifications.unshift({
    id: nextId('ntf'),
    kind: 'dataset_updated',
    groupKey,
    title,
    summary,
    entityKind: 'source',
    entityId: sourceId,
    targetRoute: `/sources/${encodeURIComponent(sourceId)}`,
    recipientUserIds: [...new Set(recipientUserIds)],
    customerOrgId: null,
    audience: 'internal',
    severity,
    createdAt: state.world.simulationNow,
    readByUserIds: [],
  })
}

function checkAuthorizedSource(state: SimulationState, sourceId: string) {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false as const, status: 403, error: 'forbidden', ctx }
  const src = state.world.sources.find((s) => s.id === sourceId)
  const meta = state.world.sourceMeta.find((m) => m.sourceId === sourceId)
  if (!src || !canSeeSource(ctx, meta)) return { ok: false as const, status: 404, error: 'source_not_found', ctx }
  return { ok: true as const, status: 200, ctx, src, meta }
}

/* ── FP-06.09: Assessments ── */

export function createAssessmentDraftCommand(
  state: SimulationState,
  sourceId: string,
  input: {
    purpose: string
    projectId?: string | null
    accessMethodId?: string | null
    previousAssessmentId?: string | null
    criteria?: AssessmentCriterionEntry[]
    findings?: string
    limitations?: string
    recommendation?: string
    nextReviewDate?: string | null
    conclusion?: AssessmentConclusion | null
  },
): CommandResult<SourceAssessment> {
  const guard = checkAuthorizedSource(state, sourceId)
  if (!guard.ok) return { ok: false, status: guard.status, error: guard.error, state }
  const purpose = input.purpose?.trim() ?? ''
  if (!purpose) return { ok: false, status: 400, error: 'purpose_required', state }

  const defaultCriteria: AssessmentCriterionEntry[] =
    input.criteria && input.criteria.length > 0
      ? input.criteria
      : [
          { key: 'cred_producer', dimension: 'credibility', label: 'شناسایی تولیدکننده اصلی', mandatory: true, outcome: 'insufficient_evidence', evidenceRef: null, note: '' },
          { key: 'cont_fit', dimension: 'content_suitability', label: 'تناسب پوشش با هدف', mandatory: true, outcome: 'insufficient_evidence', evidenceRef: null, note: '' },
          { key: 'acq_access', dimension: 'acquisition_usability', label: 'امکان‌پذیری روش دسترسی', mandatory: true, outcome: 'insufficient_evidence', evidenceRef: null, note: '' },
          { key: 'rel_cadence', dimension: 'reliability', label: 'ثبات و تداوم انتشار', mandatory: false, outcome: 'insufficient_evidence', evidenceRef: null, note: '' },
        ]

  const rec: SourceAssessment = {
    id: nextId('asmt'),
    sourceId,
    offeringRef: null,
    accessMethodId: input.accessMethodId ?? null,
    purpose,
    projectId: input.projectId ?? null,
    requirementId: null,
    evaluatorUserId: guard.ctx.user.id,
    evaluatedAt: state.world.simulationNow,
    state: 'draft',
    conclusion: input.conclusion ?? null,
    findings: input.findings?.trim() ?? '',
    limitations: input.limitations?.trim() ?? '',
    recommendation: input.recommendation?.trim() ?? '',
    nextReviewDate: input.nextReviewDate ?? null,
    followUpTaskIds: [],
    previousAssessmentId: input.previousAssessmentId ?? null,
    criteria: defaultCriteria,
    finalizedAt: null,
    createdAt: state.world.simulationNow,
    updatedAt: state.world.simulationNow,
  }
  state.world.sourceAssessments.unshift(rec)
  state.dirty = true
  logIntelEvent(state, sourceId, guard.ctx.user.id, 'source.assessment_drafted', `پیش‌نویس ارزیابی برای هدف «${purpose}» ثبت شد.`)
  return { ok: true, status: 201, data: rec, state }
}

export function updateAssessmentDraftCommand(
  state: SimulationState,
  assessmentId: string,
  patch: Partial<{
    purpose: string
    criteria: AssessmentCriterionEntry[]
    conclusion: AssessmentConclusion | null
    findings: string
    limitations: string
    recommendation: string
    nextReviewDate: string | null
  }>,
): CommandResult<SourceAssessment> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false, status: 403, error: 'forbidden', state }
  const rec = state.world.sourceAssessments.find((a) => a.id === assessmentId)
  if (!rec) return { ok: false, status: 404, error: 'assessment_not_found', state }
  const meta = state.world.sourceMeta.find((m) => m.sourceId === rec.sourceId)
  if (!canSeeSource(ctx, meta)) return { ok: false, status: 404, error: 'assessment_not_found', state }
  // Finalized assessments are strictly immutable!
  if (rec.state === 'finalized') return { ok: false, status: 409, error: 'assessment_immutable', state }

  if (patch.purpose !== undefined && patch.purpose.trim()) rec.purpose = patch.purpose.trim()
  if (patch.criteria !== undefined) rec.criteria = patch.criteria
  if (patch.conclusion !== undefined) rec.conclusion = patch.conclusion
  if (patch.findings !== undefined) rec.findings = patch.findings
  if (patch.limitations !== undefined) rec.limitations = patch.limitations
  if (patch.recommendation !== undefined) rec.recommendation = patch.recommendation
  if (patch.nextReviewDate !== undefined) rec.nextReviewDate = patch.nextReviewDate
  rec.updatedAt = state.world.simulationNow
  state.dirty = true
  return { ok: true, status: 200, data: rec, state }
}

export function finalizeAssessmentCommand(
  state: SimulationState,
  assessmentId: string,
  conclusionOverride?: AssessmentConclusion,
): CommandResult<SourceAssessment> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false, status: 403, error: 'forbidden', state }
  const rec = state.world.sourceAssessments.find((a) => a.id === assessmentId)
  if (!rec) return { ok: false, status: 404, error: 'assessment_not_found', state }
  const meta = state.world.sourceMeta.find((m) => m.sourceId === rec.sourceId)
  if (!canSeeSource(ctx, meta)) return { ok: false, status: 404, error: 'assessment_not_found', state }
  if (rec.state === 'finalized') return { ok: false, status: 409, error: 'assessment_immutable', state }

  const targetConclusion = conclusionOverride ?? rec.conclusion
  const check = validateAssessmentFinalization(rec.criteria, targetConclusion)
  if (!check.ok) return { ok: false, status: 400, error: check.errorCode ?? 'validation_failed', state }

  rec.conclusion = targetConclusion
  rec.state = 'finalized'
  rec.finalizedAt = state.world.simulationNow
  rec.updatedAt = state.world.simulationNow
  if (meta) {
    meta.researchStatus = targetConclusion === 'unsuitable' ? 'rejected_for_purpose' : 'assessed'
    meta.evaluatorUserId = ctx.user.id
    meta.updatedAt = state.world.simulationNow
  }
  state.dirty = true
  logIntelEvent(state, rec.sourceId, ctx.user.id, 'source.assessment_finalized', `ارزیابی «${rec.purpose}» با نتیجه ${targetConclusion} نهایی و قفل شد.`)
  return { ok: true, status: 200, data: rec, state }
}

/* ── FP-06.10: Save Comparison Decision & Immutable Evidence Snapshot ── */

export function saveSourceComparisonCommand(
  state: SimulationState,
  input: {
    title: string
    purpose: string
    projectId?: string | null
    sourceIds: string[]
    pinnedSourceId?: string | null
    conclusion: ComparisonConclusionKind
    selectedSourceIds?: string[]
    fallbackSourceId?: string | null
    reasoning: string
  },
): CommandResult<SavedSourceComparison> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false, status: 403, error: 'forbidden', state }
  const uniqueIds = [...new Set(input.sourceIds)]
  if (uniqueIds.length < 2 || uniqueIds.length > 5) {
    return { ok: false, status: 400, error: 'comparison_source_count_invalid', state }
  }
  const metaMap = new Map(state.world.sourceMeta.map((m) => [m.sourceId, m]))
  for (const sid of uniqueIds) {
    if (!state.world.sources.some((s) => s.id === sid) || !canSeeSource(ctx, metaMap.get(sid))) {
      return { ok: false, status: 403, error: 'forbidden', state }
    }
  }
  const title = input.title?.trim() ?? ''
  if (!title) return { ok: false, status: 400, error: 'title_required', state }

  const snapshot = uniqueIds.map((sid) => {
    const src = state.world.sources.find((s) => s.id === sid)!
    const m = metaMap.get(sid)
    const pub = m?.publisherUnknown ? null : state.world.publishers.find((p) => p.id === src.publisherId)?.name ?? null
    return {
      sourceId: sid,
      code: m?.code ?? sid,
      name: src.name,
      publisherName: pub,
      temporalSummary: m?.temporalCoverage.intervals[0]
        ? `${m.temporalCoverage.intervals[0].startRaw} تا ${m.temporalCoverage.intervals[0].isOpenEnded ? 'اکنون' : m.temporalCoverage.intervals[0].endRaw ?? 'نامشخص'}`
        : 'نامشخص',
      geoSummary: m?.geoScope.areas.map((a) => a.label).join('، ') || 'نامشخص',
      accessMethods: state.world.sourceAccessMethods.filter((am) => am.sourceId === sid).map((am) => am.methodType),
      researchStatus: m?.researchStatus ?? 'newly_identified',
      capturedAt: state.world.simulationNow,
    }
  })

  const rec: SavedSourceComparison = {
    id: nextId('cmp'),
    title,
    purpose: input.purpose?.trim() ?? '',
    projectId: input.projectId ?? null,
    sourceIds: uniqueIds,
    pinnedSourceId: input.pinnedSourceId ?? uniqueIds[0],
    conclusion: input.conclusion,
    selectedSourceIds: (input.selectedSourceIds ?? []).filter((sid) => uniqueIds.includes(sid)),
    fallbackSourceId: input.fallbackSourceId && uniqueIds.includes(input.fallbackSourceId) ? input.fallbackSourceId : null,
    reasoning: input.reasoning?.trim() ?? '',
    authorId: ctx.user.id,
    createdAt: state.world.simulationNow,
    evidenceSnapshot: snapshot,
  }
  state.world.sourceComparisons.unshift(rec)
  state.dirty = true
  return { ok: true, status: 201, data: rec, state }
}

/* ── FP-06.11: Duplicate Investigation & Non-Destructive Canonical Reference ── */

export function recordDuplicateReviewCommand(
  state: SimulationState,
  input: {
    sourceAId: string
    sourceBId: string
    outcome: DuplicateReviewOutcome
    canonicalSourceId?: string | null
    reasons?: string[]
    note?: string
  },
): CommandResult<SourceDuplicateReview> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false, status: 403, error: 'forbidden', state }
  if (!input.sourceAId || !input.sourceBId || input.sourceAId === input.sourceBId) {
    return { ok: false, status: 400, error: 'self_reference_forbidden', state }
  }
  const metaMap = new Map(state.world.sourceMeta.map((m) => [m.sourceId, m]))
  if (
    !state.world.sources.some((s) => s.id === input.sourceAId) ||
    !state.world.sources.some((s) => s.id === input.sourceBId) ||
    !canSeeSource(ctx, metaMap.get(input.sourceAId)) ||
    !canSeeSource(ctx, metaMap.get(input.sourceBId))
  ) {
    return { ok: false, status: 404, error: 'source_not_found', state }
  }

  const [a, b] = input.sourceAId < input.sourceBId ? [input.sourceAId, input.sourceBId] : [input.sourceBId, input.sourceAId]
  const canonical = input.canonicalSourceId || null

  if (input.outcome === 'confirmed_duplicate' && canonical) {
    if (canonical !== a && canonical !== b) {
      return { ok: false, status: 400, error: 'invalid_canonical_source', state }
    }
    const duplicateId = canonical === a ? b : a
    // Guard against circular canonical references or chaining to a source that is already marked duplicate!
    const canonicalAlreadyDuplicate = state.world.sourceRelationships.some(
      (r) => r.type === 'duplicate_of' && r.sourceId === canonical,
    )
    if (canonicalAlreadyDuplicate) {
      return { ok: false, status: 409, error: 'canonical_chain_forbidden', state }
    }
    const relCheck = validateSourceRelationship(state.world.sourceRelationships, {
      type: 'duplicate_of',
      sourceId: duplicateId,
      targetSourceId: canonical,
    })
    if (!relCheck.ok && relCheck.errorCode !== 'duplicate_relationship') {
      return { ok: false, status: 409, error: relCheck.errorCode ?? 'relationship_cycle_detected', state }
    }
    if (relCheck.ok) {
      state.world.sourceRelationships.unshift({
        id: nextId('rel'),
        type: 'duplicate_of',
        sourceId: duplicateId,
        targetSourceId: canonical,
        purposeScope: 'ارجاع غیرتخریبی به منبع مرجع',
        evidenceRef: canonical,
        authorId: ctx.user.id,
        recordedAt: state.world.simulationNow,
        verificationStatus: 'verified',
        validFrom: null,
        validTo: null,
        note: input.note?.trim() || 'ثبت غیرتخریبی منبع تکراری با حفظ تاریخچه و دارایی‌ها.',
        fallbackMeta: null,
      })
    }
  }

  let rec = state.world.sourceDuplicateReviews.find((d) => d.sourceAId === a && d.sourceBId === b)
  const historyEntry = {
    outcome: input.outcome,
    canonicalSourceId: canonical,
    note: input.note?.trim() ?? '',
    actorId: ctx.user.id,
    at: state.world.simulationNow,
  }
  if (rec) {
    rec.outcome = input.outcome
    rec.canonicalSourceId = canonical
    rec.note = input.note?.trim() ?? rec.note
    rec.reviewerId = ctx.user.id
    rec.reviewedAt = state.world.simulationNow
    rec.history.push(historyEntry)
  } else {
    rec = {
      id: nextId('dup'),
      sourceAId: a,
      sourceBId: b,
      outcome: input.outcome,
      canonicalSourceId: canonical,
      reasons: input.reasons ?? ['بررسی دستی پژوهشگر'],
      note: input.note?.trim() ?? '',
      reviewerId: ctx.user.id,
      reviewedAt: state.world.simulationNow,
      history: [historyEntry],
    }
    state.world.sourceDuplicateReviews.unshift(rec)
  }
  state.dirty = true
  logIntelEvent(state, a, ctx.user.id, 'source.duplicate_reviewed', `بررسی هم‌پوشانی/تکراری میان ${a} و ${b} با نتیجه ${input.outcome} ثبت شد.`)
  return { ok: true, status: 200, data: rec, state }
}

/* ── FP-06.12: Typed Relationships ── */

export function createSourceRelationshipCommand(
  state: SimulationState,
  input: {
    type: SourceRelationshipType
    sourceId: string
    targetSourceId: string
    purposeScope?: string | null
    evidenceRef?: string | null
    note?: string | null
    verificationStatus?: 'unverified' | 'verified' | 'disputed'
    fallbackMeta?: SourceFallbackMeta | null
  },
): CommandResult<SourceRelationship> {
  const guard = checkAuthorizedSource(state, input.sourceId)
  if (!guard.ok) return { ok: false, status: guard.status, error: guard.error, state }
  const targetMeta = state.world.sourceMeta.find((m) => m.sourceId === input.targetSourceId)
  if (!state.world.sources.some((s) => s.id === input.targetSourceId) || !canSeeSource(guard.ctx, targetMeta)) {
    return { ok: false, status: 404, error: 'source_not_found', state }
  }

  const check = validateSourceRelationship(state.world.sourceRelationships, input)
  if (!check.ok) return { ok: false, status: 409, error: check.errorCode ?? 'invalid_relationship', state }

  const rec: SourceRelationship = {
    id: nextId('rel'),
    type: input.type,
    sourceId: input.sourceId,
    targetSourceId: input.targetSourceId,
    purposeScope: input.purposeScope?.trim() || null,
    evidenceRef: input.evidenceRef?.trim() || null,
    authorId: guard.ctx.user.id,
    recordedAt: state.world.simulationNow,
    verificationStatus: input.verificationStatus ?? 'unverified',
    validFrom: null,
    validTo: null,
    note: input.note?.trim() || null,
    fallbackMeta: input.fallbackMeta ?? null,
  }
  state.world.sourceRelationships.unshift(rec)
  state.dirty = true
  logIntelEvent(state, input.sourceId, guard.ctx.user.id, 'source.relationship_added', `ارتباط ${input.type} با منبع ${input.targetSourceId} ثبت شد.`)
  return { ok: true, status: 201, data: rec, state }
}

export function deleteSourceRelationshipCommand(
  state: SimulationState,
  relationshipId: string,
): CommandResult<{ deleted: string }> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false, status: 403, error: 'forbidden', state }
  const idx = state.world.sourceRelationships.findIndex((r) => r.id === relationshipId)
  if (idx === -1) return { ok: false, status: 404, error: 'relationship_not_found', state }
  state.world.sourceRelationships.splice(idx, 1)
  state.dirty = true
  return { ok: true, status: 200, data: { deleted: relationshipId }, state }
}

/* ── FP-06.13: Monitoring Observations, Expectations & Findings ── */

export function recordMonitoringObservationCommand(
  state: SimulationState,
  input: {
    sourceId: string
    accessMethodId?: string | null
    observationType: MonitoringObservationType
    result: MonitoringObservationResult
    evidenceNote: string
  },
): CommandResult<SourceMonitoringObservation> {
  const guard = checkAuthorizedSource(state, input.sourceId)
  if (!guard.ok) return { ok: false, status: guard.status, error: guard.error, state }

  const obs: SourceMonitoringObservation = {
    id: nextId('obs'),
    sourceId: input.sourceId,
    accessMethodId: input.accessMethodId ?? null,
    observationType: input.observationType,
    result: input.result,
    observedAt: state.world.simulationNow,
    observerUserId: guard.ctx.user.id,
    observerLabel: `${guard.ctx.user.displayName} (مشاهده شبیه‌سازی‌شده)`,
    evidenceNote: input.evidenceNote?.trim() || 'ثبت مشاهده دستی در پیش‌نمایش (بدون کاوش زنده شبکه).',
    publicationId: null,
    acquisitionRunId: null,
    isSimulated: true,
    followUpStatus:
      input.result === 'observed_inaccessible' ||
      input.result === 'schema_change_detected' ||
      input.result === 'stale_for_purpose'
        ? 'open'
        : 'none',
  }
  state.world.sourceMonitoringObservations.unshift(obs)

  // Update technical accessibility dimension ONLY on accessibility observations (never touch quality/assets!)
  if (input.observationType === 'accessibility' && guard.meta) {
    if (input.result === 'observed_accessible') guard.meta.technicalAccessibility = 'observed_accessible'
    else if (input.result === 'observed_degraded') guard.meta.technicalAccessibility = 'observed_degraded'
    else if (input.result === 'observed_inaccessible') guard.meta.technicalAccessibility = 'observed_unavailable'
    guard.meta.updatedAt = state.world.simulationNow
  }

  // Generate deduped monitoring finding when observation warrants follow-up
  if (input.result === 'observed_inaccessible' || input.result === 'schema_change_detected') {
    const kind = input.result === 'observed_inaccessible' ? 'inaccessible_method' : 'schema_change'
    const dedupKey = `${kind}:${input.sourceId}:${input.accessMethodId ?? 'any'}`
    const existing = state.world.sourceMonitoringFindings.find((f) => f.dedupKey === dedupKey && f.status !== 'resolved')
    if (!existing) {
      const fnd: SourceMonitoringFinding = {
        id: nextId('fnd'),
        dedupKey,
        sourceId: input.sourceId,
        accessMethodId: input.accessMethodId ?? null,
        kind,
        severity: input.result === 'schema_change_detected' ? 'critical' : 'warning',
        summary:
          input.result === 'observed_inaccessible'
            ? `اختلال دسترسی گزارش‌شده برای «${guard.src.name}» (شبیه‌سازی).`
            : `تغییر ساختاری گزارش‌شده برای «${guard.src.name}» (شبیه‌سازی).`,
        evidenceNote: obs.evidenceNote,
        detectedAt: state.world.simulationNow,
        status: 'open',
        assignedUserId: guard.meta?.maintainerUserId ?? guard.meta?.researcherUserId ?? null,
        acknowledgedByUserId: null,
        acknowledgedAt: null,
        resolvedByUserId: null,
        resolvedAt: null,
        resolutionReason: null,
        linkedTaskId: null,
        publicationId: null,
      }
      state.world.sourceMonitoringFindings.unshift(fnd)
      const recipients = [guard.meta?.maintainerUserId, guard.meta?.researcherUserId].filter(
        (x): x is string => Boolean(x),
      )
      emitDedupedNotification(
        state,
        dedupKey,
        input.sourceId,
        fnd.summary,
        fnd.evidenceNote,
        recipients,
        fnd.severity,
      )
    }
  }

  state.dirty = true
  return { ok: true, status: 201, data: obs, state }
}

export function upsertPublicationExpectationCommand(
  state: SimulationState,
  sourceId: string,
  input: {
    pattern: PublicationPattern
    expectedCadenceLabel: string
    delayDays?: number
    graceDays?: number
    expectedNextReleaseAt?: string | null
    notes?: string | null
  },
): CommandResult<SourcePublicationExpectation> {
  const guard = checkAuthorizedSource(state, sourceId)
  if (!guard.ok) return { ok: false, status: guard.status, error: guard.error, state }

  let rec = state.world.sourceMonitoringExpectations.find((e) => e.sourceId === sourceId)
  if (rec) {
    rec.pattern = input.pattern
    rec.expectedCadenceLabel = input.expectedCadenceLabel.trim() || input.pattern
    rec.delayDays = Math.max(0, Number(input.delayDays ?? rec.delayDays))
    rec.graceDays = Math.max(0, Number(input.graceDays ?? rec.graceDays))
    rec.expectedNextReleaseAt = input.expectedNextReleaseAt ?? null
    rec.notes = input.notes ?? null
    rec.updatedAt = state.world.simulationNow
  } else {
    rec = {
      sourceId,
      pattern: input.pattern,
      expectedCadenceLabel: input.expectedCadenceLabel.trim() || input.pattern,
      delayDays: Math.max(0, Number(input.delayDays ?? 0)),
      graceDays: Math.max(0, Number(input.graceDays ?? 0)),
      lastExpectedPeriod: null,
      expectedNextReleaseAt: input.expectedNextReleaseAt ?? null,
      notes: input.notes ?? null,
      updatedAt: state.world.simulationNow,
    }
    state.world.sourceMonitoringExpectations.push(rec)
  }
  state.dirty = true
  return { ok: true, status: 200, data: rec, state }
}

export function updateMonitoringFindingCommand(
  state: SimulationState,
  findingId: string,
  input: { action: 'acknowledge' | 'resolve' | 'reopen'; reason?: string; assignedUserId?: string | null },
): CommandResult<SourceMonitoringFinding> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false, status: 403, error: 'forbidden', state }
  const fnd = state.world.sourceMonitoringFindings.find((f) => f.id === findingId)
  if (!fnd) return { ok: false, status: 404, error: 'finding_not_found', state }
  const meta = state.world.sourceMeta.find((m) => m.sourceId === fnd.sourceId)
  if (!canSeeSource(ctx, meta)) return { ok: false, status: 404, error: 'finding_not_found', state }

  if (input.assignedUserId !== undefined) fnd.assignedUserId = input.assignedUserId
  if (input.action === 'acknowledge') {
    fnd.status = 'acknowledged'
    fnd.acknowledgedByUserId = ctx.user.id
    fnd.acknowledgedAt = state.world.simulationNow
  } else if (input.action === 'resolve') {
    const reason = input.reason?.trim() ?? ''
    if (!reason) return { ok: false, status: 400, error: 'resolution_reason_required', state }
    fnd.status = 'resolved'
    fnd.resolvedByUserId = ctx.user.id
    fnd.resolvedAt = state.world.simulationNow
    fnd.resolutionReason = reason
  } else if (input.action === 'reopen') {
    fnd.status = 'open'
    fnd.resolvedByUserId = null
    fnd.resolvedAt = null
  }
  state.dirty = true
  return { ok: true, status: 200, data: fnd, state }
}

/* ── FP-06.14: External Publication History ── */

export function recordSourcePublicationCommand(
  state: SimulationState,
  sourceId: string,
  input: {
    externalReleaseId: string
    versionLabel: string
    observationPeriod: string
    publicationDate: string
    fileFormatSummary?: string | null
    evidenceNote?: string
    supersedesPublicationId?: string | null
    correctionForPublicationId?: string | null
    declaredFieldsSnapshot?: SourceDeclaredField[]
  },
): CommandResult<SourcePublicationRecord> {
  const guard = checkAuthorizedSource(state, sourceId)
  if (!guard.ok) return { ok: false, status: guard.status, error: guard.error, state }
  if (!input.versionLabel?.trim() || !input.observationPeriod?.trim()) {
    return { ok: false, status: 400, error: 'version_and_period_required', state }
  }

  const rec: SourcePublicationRecord = {
    id: nextId('pubrec'),
    sourceId,
    externalReleaseId: input.externalReleaseId?.trim() || input.versionLabel.trim(),
    versionLabel: input.versionLabel.trim(),
    observationPeriod: input.observationPeriod.trim(),
    publicationDate: input.publicationDate || state.world.simulationNow.slice(0, 10),
    discoveryDate: state.world.simulationNow.slice(0, 10),
    retrievalDate: null,
    accessMethodId: state.world.sourceAccessMethods.find((m) => m.sourceId === sourceId)?.id ?? null,
    schemaOrigin: 'source_declared',
    declaredFieldsSnapshot:
      input.declaredFieldsSnapshot ??
      guard.meta?.declaredStructure?.fields.map((f) => ({ ...f })) ??
      [],
    fileFormatSummary: input.fileFormatSummary ?? null,
    evidenceNote: input.evidenceNote?.trim() || 'ثبت نسخه بیرونی (شبیه‌سازی پیش‌نمایش).',
    supersedesPublicationId: input.supersedesPublicationId ?? null,
    correctionForPublicationId: input.correctionForPublicationId ?? null,
    linkedAcquisitionRunIds: [],
    isSimulated: true,
    recordedByUserId: guard.ctx.user.id,
    createdAt: state.world.simulationNow,
  }
  state.world.sourcePublications.unshift(rec)
  state.dirty = true
  logIntelEvent(state, sourceId, guard.ctx.user.id, 'source.publication_recorded', `نسخه بیرونی ${rec.versionLabel} برای دوره ${rec.observationPeriod} ثبت شد.`)
  return { ok: true, status: 201, data: rec, state }
}

/* ── FP-06.15: Acquisition Intent Planning & Idempotent Task Handoff ── */

export function createAcquisitionPlanCommand(
  state: SimulationState,
  input: {
    sourceId: string
    accessMethodId?: string | null
    requestedInfo: string
    geoScope: string
    temporalScope: string
    requiredVariables?: string[]
    expectedModality?: PrimaryModality
    purpose: string
    projectId?: string | null
    priority?: 'low' | 'medium' | 'high' | 'critical'
    teamId?: string | null
    responsibleUserId?: string | null
    targetDate?: string | null
    effortEstimate?: string | null
    assessmentId?: string | null
    cadence?: 'one_time' | 'recurring'
    recurrenceNote?: string | null
    dependenciesNote?: string | null
  },
): CommandResult<SourceAcquisitionPlan> {
  const guard = checkAuthorizedSource(state, input.sourceId)
  if (!guard.ok) return { ok: false, status: guard.status, error: guard.error, state }
  if (!input.purpose?.trim() || !input.requestedInfo?.trim()) {
    return { ok: false, status: 400, error: 'purpose_required', state }
  }
  const rec: SourceAcquisitionPlan = {
    id: nextId('acqplan'),
    sourceId: input.sourceId,
    offeringRef: null,
    accessMethodId: input.accessMethodId ?? null,
    requestedInfo: input.requestedInfo.trim(),
    geoScope: input.geoScope?.trim() || 'نامشخص',
    temporalScope: input.temporalScope?.trim() || 'نامشخص',
    requiredVariables: (input.requiredVariables ?? []).filter(Boolean),
    expectedModality: input.expectedModality ?? 'tabular',
    purpose: input.purpose.trim(),
    projectId: input.projectId || null,
    requirementId: null,
    priority: input.priority ?? 'medium',
    teamId: input.teamId ?? 'team-acq',
    responsibleUserId: input.responsibleUserId ?? guard.ctx.user.id,
    targetDate: input.targetDate ?? null,
    effortEstimate: input.effortEstimate ?? null,
    dependenciesNote: input.dependenciesNote ?? null,
    feasibilityNote: null,
    restrictionsNote: null,
    assessmentId: input.assessmentId ?? null,
    comparisonId: null,
    cadence: input.cadence ?? 'one_time',
    recurrenceNote: input.recurrenceNote ?? null,
    state: 'ready_for_review',
    linkedTaskIds: [],
    approvedByUserId: null,
    approvedAt: null,
    deferralReason: null,
    createdByUserId: guard.ctx.user.id,
    createdAt: state.world.simulationNow,
    updatedAt: state.world.simulationNow,
  }
  state.world.sourceAcquisitionPlans.unshift(rec)
  state.dirty = true
  logIntelEvent(state, input.sourceId, guard.ctx.user.id, 'source.acquisition_planned', `برنامه گردآوری «${rec.requestedInfo}» ثبت شد (قصد اجرا، بدون شروع خودکار).`)
  return { ok: true, status: 201, data: rec, state }
}

export function transitionAcquisitionPlanCommand(
  state: SimulationState,
  planId: string,
  input: { state: AcquisitionPlanState; reason?: string },
): CommandResult<SourceAcquisitionPlan> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false, status: 403, error: 'forbidden', state }
  const plan = state.world.sourceAcquisitionPlans.find((p) => p.id === planId)
  if (!plan) return { ok: false, status: 404, error: 'plan_not_found', state }

  if (input.state === 'approved') {
    const method = plan.accessMethodId
      ? state.world.sourceAccessMethods.find((m) => m.id === plan.accessMethodId)
      : undefined
    const assessment = plan.assessmentId
      ? state.world.sourceAssessments.find((a) => a.id === plan.assessmentId)
      : undefined
    const readiness = evaluateAcquisitionReadiness(plan, method, assessment)
    if (!readiness.readyForApproval) {
      return { ok: false, status: 400, error: 'readiness_incomplete', state }
    }
    plan.approvedByUserId = ctx.user.id
    plan.approvedAt = state.world.simulationNow
  }
  if (input.state === 'deferred') {
    plan.deferralReason = input.reason?.trim() || 'تعویق ثبت‌شده توسط مسئول'
  }
  plan.state = input.state
  plan.updatedAt = state.world.simulationNow
  state.dirty = true
  return { ok: true, status: 200, data: plan, state }
}

/**
 * Idempotent handoff: creates (or reuses existing) canonical FP-05A task linked to this plan
 * so it flows naturally into Personal Workspace, Team Inbox, and Calendar.
 */
export function createTaskFromAcquisitionPlanCommand(
  state: SimulationState,
  planId: string,
  fallbackProjectId?: string,
) {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false as const, status: 403, error: 'forbidden', state }
  const plan = state.world.sourceAcquisitionPlans.find((p) => p.id === planId)
  if (!plan) return { ok: false as const, status: 404, error: 'plan_not_found', state }

  // Idempotency guard: if a linked task already exists, return it without duplicating!
  const existingTaskId = plan.linkedTaskIds.find((tid) => state.world.tasks.some((t) => t.id === tid))
  if (existingTaskId) {
    const existingTask = state.world.tasks.find((t) => t.id === existingTaskId)!
    return { ok: true as const, status: 200, data: { task: existingTask, reused: true }, state }
  }

  const targetProjId =
    plan.projectId ||
    fallbackProjectId ||
    state.world.projects.find((p) => canViewProject(ctx, p))?.id
  if (!targetProjId) {
    return { ok: false as const, status: 400, error: 'project_required_for_task', state }
  }

  const src = state.world.sources.find((s) => s.id === plan.sourceId)
  const taskRes = createProjectTaskCommand(state, targetProjId, {
    title: `آماده‌سازی گردآوری: ${src?.name ?? plan.sourceId}`,
    description: `${plan.requestedInfo} — محدوده: ${plan.geoScope} / ${plan.temporalScope} (ارجاع از برنامه ${plan.id})`,
    taskType: 'data_acquisition',
    assigneeIds: plan.responsibleUserId ? [plan.responsibleUserId] : [ctx.user.id],
    dueAt: plan.targetDate ? `${plan.targetDate}T12:00:00Z` : null,
  })
  if (!taskRes.ok || !taskRes.data) return taskRes

  plan.linkedTaskIds.push(taskRes.data.id)
  if (plan.state === 'approved') plan.state = 'scheduled_intent'
  plan.updatedAt = state.world.simulationNow

  state.world.taskEntityReferences.push({
    id: nextId('ter'),
    taskId: taskRes.data.id,
    entityKind: 'source',
    entityId: plan.sourceId,
    relationKind: 'reference',
    label: src?.name ?? plan.sourceId,
    note: `ارجاع از برنامه گردآوری ${plan.id}`,
    createdByUserId: ctx.user.id,
    createdAt: state.world.simulationNow,
  })
  state.dirty = true
  logIntelEvent(state, plan.sourceId, ctx.user.id, 'source.plan_task_created', `فعالیت اجرایی «${taskRes.data.title}» به‌صورت یکتا ایجاد شد.`)
  return { ok: true as const, status: 201, data: { task: taskRes.data, reused: false }, state }
}

/* ── FP-06.16: Queue State & Bulk Operations w/ Per-Item Outcomes ── */

export function updateSourceQueueStateCommand(
  state: SimulationState,
  sourceId: string,
  input: {
    priority?: 'low' | 'medium' | 'high' | 'critical' | null
    priorityReason?: string | null
    deferredUntil?: string | null
    deferralReason?: string | null
    nextReviewDate?: string | null
    assignedUserId?: string | null
  },
): CommandResult<SourceQueueState> {
  const guard = checkAuthorizedSource(state, sourceId)
  if (!guard.ok) return { ok: false, status: guard.status, error: guard.error, state }

  let qs = state.world.sourceQueueStates.find((q) => q.sourceId === sourceId)
  if (!qs) {
    qs = {
      sourceId,
      priority: null,
      priorityReason: null,
      deferredUntil: null,
      deferralReason: null,
      nextReviewDate: null,
      assignedUserId: null,
      updatedByUserId: guard.ctx.user.id,
      updatedAt: state.world.simulationNow,
    }
    state.world.sourceQueueStates.push(qs)
  }
  if (input.priority !== undefined) qs.priority = input.priority
  if (input.priorityReason !== undefined) qs.priorityReason = input.priorityReason
  if (input.deferredUntil !== undefined) qs.deferredUntil = input.deferredUntil
  if (input.deferralReason !== undefined) qs.deferralReason = input.deferralReason
  if (input.nextReviewDate !== undefined) qs.nextReviewDate = input.nextReviewDate
  if (input.assignedUserId !== undefined) {
    qs.assignedUserId = input.assignedUserId
    if (guard.meta) guard.meta.researcherUserId = input.assignedUserId
  }
  qs.updatedByUserId = guard.ctx.user.id
  qs.updatedAt = state.world.simulationNow
  state.dirty = true
  return { ok: true, status: 200, data: qs, state }
}

export function bulkQueueActionCommand(
  state: SimulationState,
  input: {
    sourceIds: string[]
    action: 'assign' | 'defer' | 'priority'
    assignedUserId?: string | null
    deferredUntil?: string | null
    deferralReason?: string | null
    priority?: 'low' | 'medium' | 'high' | 'critical' | null
    priorityReason?: string | null
  },
): CommandResult<{ results: Array<{ sourceId: string; ok: boolean; error?: string }> }> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false, status: 403, error: 'forbidden', state }

  const results: Array<{ sourceId: string; ok: boolean; error?: string }> = []
  for (const sid of input.sourceIds) {
    if (input.action === 'assign') {
      const r = updateSourceQueueStateCommand(state, sid, { assignedUserId: input.assignedUserId ?? null })
      results.push({ sourceId: sid, ok: r.ok, error: r.error })
    } else if (input.action === 'defer') {
      const r = updateSourceQueueStateCommand(state, sid, {
        deferredUntil: input.deferredUntil ?? null,
        deferralReason: input.deferralReason ?? 'تعویق گروهی',
      })
      results.push({ sourceId: sid, ok: r.ok, error: r.error })
    } else if (input.action === 'priority') {
      const r = updateSourceQueueStateCommand(state, sid, {
        priority: input.priority ?? null,
        priorityReason: input.priorityReason ?? null,
      })
      results.push({ sourceId: sid, ok: r.ok, error: r.error })
    }
  }
  return { ok: true, status: 200, data: { results }, state }
}
