/**
 * Compile-time preview-gated client API for FP-06B.
 * In Connected Mode production builds (`__DATARIS_PREVIEW_MODE__ === false`),
 * every preview URL and query key root is stripped at compile time.
 */

import type { QueryClient } from '@tanstack/react-query'
import type { PrimaryModality } from '../../preview/domain/types'
import type {
  AcquisitionPlanState,
  AssessmentConclusion,
  AssessmentCriterionEntry,
  ComparisonConclusionKind,
  DuplicateReviewOutcome,
  MonitoringObservationResult,
  MonitoringObservationType,
  PublicationPattern,
  SourceFallbackMeta,
  SourceRelationshipType,
} from '../../preview/domain/sourceIntelTypes'
import type { SourceQueueView } from '../../preview/selectors/sourceIntel'
import { IS_SOURCE_PREVIEW_BUILD, sourceAtlasQueryKey } from './source-atlas-api'

const IBASE = IS_SOURCE_PREVIEW_BUILD ? '/api/v1/_preview/sources-v2' : ''

function iv(suffix: string): string {
  if (!IS_SOURCE_PREVIEW_BUILD) {
    throw new Error('Source intelligence preview API called outside preview build')
  }
  return `${IBASE}${suffix}`
}

async function reqJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    ...init,
  })
  const data = (await res.json().catch(() => ({}))) as T & { error?: { message?: string; code?: string } }
  if (!res.ok) {
    throw new Error(data?.error?.message || `HTTP ${res.status}`)
  }
  return data
}

export function invalidateSourceIntelQueries(queryClient: QueryClient) {
  void queryClient.invalidateQueries({ queryKey: sourceAtlasQueryKey('list').slice(0, 1) })
  if (IS_SOURCE_PREVIEW_BUILD) {
    void queryClient.invalidateQueries({ queryKey: ['personal'] })
    void queryClient.invalidateQueries({ queryKey: ['project-v2'] })
  }
}

/* ── Assessments ── */

export function fetchSourceAssessments<T = Record<string, unknown>>(sourceId: string) {
  return reqJson<T>(iv(`/${encodeURIComponent(sourceId)}/assessments`))
}

export function createAssessmentDraft(
  sourceId: string,
  payload: {
    purpose: string
    projectId?: string | null
    previousAssessmentId?: string | null
    criteria?: AssessmentCriterionEntry[]
    findings?: string
    limitations?: string
    recommendation?: string
    nextReviewDate?: string | null
    conclusion?: AssessmentConclusion | null
  },
) {
  return reqJson(iv(`/${encodeURIComponent(sourceId)}/assessments`), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function updateAssessmentDraft(
  assessmentId: string,
  payload: Partial<{
    purpose: string
    criteria: AssessmentCriterionEntry[]
    conclusion: AssessmentConclusion | null
    findings: string
    limitations: string
    recommendation: string
    nextReviewDate: string | null
  }>,
) {
  return reqJson(iv(`/assessments/${encodeURIComponent(assessmentId)}`), {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function finalizeAssessment(assessmentId: string, conclusion?: AssessmentConclusion) {
  return reqJson(iv(`/assessments/${encodeURIComponent(assessmentId)}/finalize`), {
    method: 'POST',
    body: JSON.stringify({ conclusion }),
  })
}

/* ── Comparison ── */

export function fetchSourceComparison<T = Record<string, unknown>>(sourceIds: string[]) {
  const qs = sourceIds.length > 0 ? `?ids=${encodeURIComponent(sourceIds.join(','))}` : ''
  return reqJson<T>(iv(`/compare${qs}`))
}

export function saveSourceComparison(payload: {
  title: string
  purpose: string
  projectId?: string | null
  sourceIds: string[]
  pinnedSourceId?: string | null
  conclusion: ComparisonConclusionKind
  selectedSourceIds?: string[]
  fallbackSourceId?: string | null
  reasoning: string
}) {
  return reqJson(iv('/compare'), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

/* ── Relationships & Duplicates ── */

export function fetchSourceRelationships<T = Record<string, unknown>>(sourceId: string) {
  return reqJson<T>(iv(`/${encodeURIComponent(sourceId)}/relationships`))
}

export function createSourceRelationship(payload: {
  type: SourceRelationshipType
  sourceId: string
  targetSourceId: string
  purposeScope?: string | null
  evidenceRef?: string | null
  note?: string | null
  verificationStatus?: 'unverified' | 'verified' | 'disputed'
  fallbackMeta?: SourceFallbackMeta | null
}) {
  return reqJson(iv('/relationships'), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function deleteSourceRelationship(relationshipId: string) {
  return reqJson(iv(`/relationships/${encodeURIComponent(relationshipId)}`), {
    method: 'DELETE',
  })
}

export function recordDuplicateReview(payload: {
  sourceAId: string
  sourceBId: string
  outcome: DuplicateReviewOutcome
  canonicalSourceId?: string | null
  reasons?: string[]
  note?: string
}) {
  return reqJson(iv('/duplicates/review'), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

/* ── Monitoring ── */

export function fetchSourceMonitoring<T = Record<string, unknown>>(filters: { status?: string; kind?: string; severity?: string; q?: string } = {}) {
  const sp = new URLSearchParams()
  if (filters.status) sp.set('status', filters.status)
  if (filters.kind) sp.set('kind', filters.kind)
  if (filters.severity) sp.set('severity', filters.severity)
  if (filters.q) sp.set('q', filters.q)
  const qs = sp.toString()
  return reqJson<T>(iv(`/monitoring${qs ? `?${qs}` : ''}`))
}

export function recordMonitoringObservation(payload: {
  sourceId: string
  accessMethodId?: string | null
  observationType: MonitoringObservationType
  result: MonitoringObservationResult
  evidenceNote: string
}) {
  return reqJson(iv('/monitoring/observations'), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function upsertPublicationExpectation(
  sourceId: string,
  payload: {
    pattern: PublicationPattern
    expectedCadenceLabel: string
    delayDays?: number
    graceDays?: number
    expectedNextReleaseAt?: string | null
    notes?: string | null
  },
) {
  return reqJson(iv(`/${encodeURIComponent(sourceId)}/expectation`), {
    method: 'PUT',
    body: JSON.stringify(payload),
  })
}

export function updateMonitoringFinding(
  findingId: string,
  payload: { action: 'acknowledge' | 'resolve' | 'reopen'; reason?: string; assignedUserId?: string | null },
) {
  return reqJson(iv(`/monitoring/findings/${encodeURIComponent(findingId)}`), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

/* ── Publications ── */

export function fetchSourcePublications<T = Record<string, unknown>>(sourceId: string, baseId?: string, targetId?: string) {
  const sp = new URLSearchParams()
  if (baseId) sp.set('baseId', baseId)
  if (targetId) sp.set('targetId', targetId)
  const qs = sp.toString()
  return reqJson<T>(iv(`/${encodeURIComponent(sourceId)}/publications${qs ? `?${qs}` : ''}`))
}

export function recordSourcePublication(
  sourceId: string,
  payload: {
    externalReleaseId: string
    versionLabel: string
    observationPeriod: string
    publicationDate: string
    fileFormatSummary?: string | null
    evidenceNote?: string
    supersedesPublicationId?: string | null
    correctionForPublicationId?: string | null
  },
) {
  return reqJson(iv(`/${encodeURIComponent(sourceId)}/publications`), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

/* ── Acquisition Planning ── */

export function fetchAcquisitionPlans<T = Record<string, unknown>>() {
  return reqJson<T>(iv('/planning'))
}

export function createAcquisitionPlan(payload: {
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
}) {
  return reqJson(iv('/planning'), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function transitionAcquisitionPlan(planId: string, state: AcquisitionPlanState, reason?: string) {
  return reqJson(iv(`/planning/${encodeURIComponent(planId)}/state`), {
    method: 'POST',
    body: JSON.stringify({ state, reason }),
  })
}

export function createTaskFromAcquisitionPlan(planId: string, fallbackProjectId?: string) {
  return reqJson<{ task: { id: string; title: string }; reused: boolean }>(
    iv(`/planning/${encodeURIComponent(planId)}/task`),
    {
      method: 'POST',
      body: JSON.stringify({ fallbackProjectId }),
    },
  )
}

/* ── Queue ── */

export function fetchSourceQueue<T = Record<string, unknown>>(params: { view?: SourceQueueView; q?: string; priority?: string; sort?: 'priority' | 'updated' | 'title' } = {}) {
  const sp = new URLSearchParams()
  if (params.view) sp.set('view', params.view)
  if (params.q) sp.set('q', params.q)
  if (params.priority) sp.set('priority', params.priority)
  if (params.sort) sp.set('sort', params.sort)
  const qs = sp.toString()
  return reqJson<T>(iv(`/queue${qs ? `?${qs}` : ''}`))
}

export function updateSourceQueueState(
  sourceId: string,
  payload: {
    priority?: 'low' | 'medium' | 'high' | 'critical' | null
    priorityReason?: string | null
    deferredUntil?: string | null
    deferralReason?: string | null
    nextReviewDate?: string | null
    assignedUserId?: string | null
  },
) {
  return reqJson(iv(`/queue/${encodeURIComponent(sourceId)}`), {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function runBulkQueueAction(payload: {
  sourceIds: string[]
  action: 'assign' | 'defer' | 'priority'
  assignedUserId?: string | null
  deferredUntil?: string | null
  deferralReason?: string | null
  priority?: 'low' | 'medium' | 'high' | 'critical' | null
  priorityReason?: string | null
}) {
  return reqJson<{ results: Array<{ sourceId: string; ok: boolean; error?: string }> }>(iv('/queue/bulk'), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}
