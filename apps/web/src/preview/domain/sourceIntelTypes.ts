/**
 * @proposed Product Baseline v1.0 domain extensions for FP-06B:
 * Source Assessment (FP-06.09), Comparison (FP-06.10),
 * Duplicate Investigation (FP-06.11), Typed Relationships & Alternatives (FP-06.12),
 * Monitoring & Publication Expectations (FP-06.13),
 * External Publication History & Structural Changes (FP-06.14),
 * Acquisition Planning & Readiness (FP-06.15),
 * and Review / Prioritization Queue (FP-06.16).
 *
 * Strictly Preview Mode sidecar records keyed to canonical `sources` (45).
 * NEVER creates a second source registry or duplicates source identities.
 */

import type { PrimaryModality } from './types'
import type { SourceDeclaredField } from './sourceAtlasTypes'

/* ── FP-06.09: Evidence-based purpose-specific Source Assessment ── */

export type AssessmentDimensionKey =
  | 'credibility'
  | 'content_suitability'
  | 'acquisition_usability'
  | 'reliability'

export type CriterionOutcome =
  | 'meets'
  | 'partially_meets'
  | 'does_not_meet'
  | 'insufficient_evidence'
  | 'not_applicable'

export type AssessmentState = 'draft' | 'finalized'

export type AssessmentConclusion =
  | 'suitable'
  | 'suitable_with_limits'
  | 'needs_investigation'
  | 'unsuitable'

export interface AssessmentCriterionEntry {
  key: string
  dimension: AssessmentDimensionKey
  label: string
  mandatory: boolean
  outcome: CriterionOutcome
  evidenceRef: string | null
  note: string
}

export interface SourceAssessment {
  id: string
  sourceId: string
  offeringRef: string | null
  accessMethodId: string | null
  purpose: string
  projectId: string | null
  requirementId: string | null
  evaluatorUserId: string
  evaluatedAt: string
  state: AssessmentState
  conclusion: AssessmentConclusion | null
  findings: string
  limitations: string
  recommendation: string
  nextReviewDate: string | null
  followUpTaskIds: string[]
  previousAssessmentId: string | null
  criteria: AssessmentCriterionEntry[]
  finalizedAt: string | null
  createdAt: string
  updatedAt: string
}

/* ── FP-06.10: Source Comparison & Saved Decision Snapshots ── */

export type ComparisonConclusionKind =
  | 'single_preferred'
  | 'complementary_set'
  | 'preferred_with_fallback'
  | 'investigate_further'
  | 'deferred'
  | 'reject_for_purpose'

export type VariableComparisonState =
  | 'confirmed_equivalent'
  | 'potentially_related'
  | 'present'
  | 'missing_verified'
  | 'unknown'

export interface SourceComparisonSnapshotItem {
  sourceId: string
  code: string
  name: string
  publisherName: string | null
  temporalSummary: string
  geoSummary: string
  accessMethods: string[]
  researchStatus: string
  capturedAt: string
}

export interface SavedSourceComparison {
  id: string
  title: string
  purpose: string
  projectId: string | null
  sourceIds: string[]
  pinnedSourceId: string | null
  conclusion: ComparisonConclusionKind
  selectedSourceIds: string[]
  fallbackSourceId: string | null
  reasoning: string
  authorId: string
  createdAt: string
  /** Immutable point-in-time snapshot; filtered by current visibility on read! */
  evidenceSnapshot: SourceComparisonSnapshotItem[]
}

/* ── FP-06.11: Explainable Duplicate & Overlap Investigation ── */

export type DuplicateReviewOutcome =
  | 'confirmed_duplicate'
  | 'potential_duplicate'
  | 'related_distinct'
  | 'different_edition'
  | 'different_geo'
  | 'different_temporal'
  | 'republished'
  | 'complementary'
  | 'not_related'
  | 'insufficient_evidence'

export interface DuplicateReviewHistoryEntry {
  outcome: DuplicateReviewOutcome
  canonicalSourceId: string | null
  note: string
  actorId: string
  at: string
}

export interface SourceDuplicateReview {
  id: string
  /** Ordered canonically (sourceAId < sourceBId) to avoid duplicate pairs. */
  sourceAId: string
  sourceBId: string
  outcome: DuplicateReviewOutcome
  canonicalSourceId: string | null
  reasons: string[]
  note: string
  reviewerId: string
  reviewedAt: string
  history: DuplicateReviewHistoryEntry[]
}

/* ── FP-06.12: Typed Source-to-Source Relationships & Fallbacks ── */

export type SourceRelationshipType =
  | 'original_of'
  | 'republishes'
  | 'derived_from'
  | 'alternative_to'
  | 'complementary_to'
  | 'overlaps_with'
  | 'duplicate_of'
  | 'supersedes'
  | 'predecessor_of'
  | 'alternate_access_of'

export interface SourceFallbackMeta {
  isPartial: boolean
  missingFields: string[]
  geoLimitations: string | null
  temporalLimitations: string | null
  accessDifferences: string | null
  verified: boolean
}

export interface SourceRelationship {
  id: string
  type: SourceRelationshipType
  sourceId: string
  targetSourceId: string
  purposeScope: string | null
  evidenceRef: string | null
  authorId: string
  recordedAt: string
  verificationStatus: 'unverified' | 'verified' | 'disputed'
  validFrom: string | null
  validTo: string | null
  note: string | null
  fallbackMeta: SourceFallbackMeta | null
}

/* ── FP-06.13: Source Monitoring, Expectations & Observations ── */

export type PublicationPattern =
  | 'daily'
  | 'weekly'
  | 'monthly'
  | 'quarterly'
  | 'annual'
  | 'irregular'
  | 'event_driven'
  | 'unknown'
  | 'discontinued'

export interface SourcePublicationExpectation {
  sourceId: string
  pattern: PublicationPattern
  expectedCadenceLabel: string
  delayDays: number
  graceDays: number
  lastExpectedPeriod: string | null
  expectedNextReleaseAt: string | null
  notes: string | null
  updatedAt: string
}

export type MonitoringObservationType =
  | 'accessibility'
  | 'publication'
  | 'schema_check'
  | 'freshness'

export type MonitoringObservationResult =
  | 'observed_accessible'
  | 'observed_degraded'
  | 'observed_inaccessible'
  | 'observation_outdated'
  | 'new_release_detected'
  | 'schema_change_detected'
  | 'unchanged'
  | 'fresh_for_purpose'
  | 'stale_for_purpose'
  | 'not_applicable'

export interface SourceMonitoringObservation {
  id: string
  sourceId: string
  accessMethodId: string | null
  observationType: MonitoringObservationType
  result: MonitoringObservationResult
  observedAt: string
  observerUserId: string | null
  observerLabel: string
  evidenceNote: string
  publicationId: string | null
  acquisitionRunId: string | null
  isSimulated: true
  followUpStatus: 'none' | 'open' | 'acknowledged' | 'resolved'
}

export type MonitoringFindingKind =
  | 'new_publication'
  | 'publication_overdue'
  | 'inaccessible_method'
  | 'recent_failures'
  | 'schema_change'
  | 'assessment_due'
  | 'missing_owner'
  | 'stale_review'
  | 'newly_identified'

export interface SourceMonitoringFinding {
  id: string
  dedupKey: string
  sourceId: string
  accessMethodId: string | null
  kind: MonitoringFindingKind
  severity: 'info' | 'warning' | 'critical'
  summary: string
  evidenceNote: string
  detectedAt: string
  status: 'open' | 'acknowledged' | 'resolved'
  assignedUserId: string | null
  acknowledgedByUserId: string | null
  acknowledgedAt: string | null
  resolvedByUserId: string | null
  resolvedAt: string | null
  resolutionReason: string | null
  linkedTaskId: string | null
  publicationId: string | null
}

/* ── FP-06.14: External Publication History & Structural Changes ── */

export interface SourcePublicationRecord {
  id: string
  sourceId: string
  externalReleaseId: string
  versionLabel: string
  observationPeriod: string
  publicationDate: string
  discoveryDate: string
  retrievalDate: string | null
  accessMethodId: string | null
  schemaOrigin: 'source_declared' | 'internally_observed'
  declaredFieldsSnapshot: SourceDeclaredField[]
  fileFormatSummary: string | null
  evidenceNote: string
  supersedesPublicationId: string | null
  correctionForPublicationId: string | null
  linkedAcquisitionRunIds: string[]
  isSimulated: true
  recordedByUserId: string
  createdAt: string
}

/* ── FP-06.15: Acquisition Preparation & Intent Planning ── */

export type AcquisitionPlanState =
  | 'draft'
  | 'needs_investigation'
  | 'ready_for_review'
  | 'approved'
  | 'scheduled_intent'
  | 'deferred'
  | 'cancelled'
  | 'handed_off'

export interface SourceAcquisitionPlan {
  id: string
  sourceId: string
  offeringRef: string | null
  accessMethodId: string | null
  requestedInfo: string
  geoScope: string
  temporalScope: string
  requiredVariables: string[]
  expectedModality: PrimaryModality
  purpose: string
  projectId: string | null
  requirementId: string | null
  priority: 'low' | 'medium' | 'high' | 'critical'
  teamId: string | null
  responsibleUserId: string | null
  targetDate: string | null
  effortEstimate: string | null
  dependenciesNote: string | null
  feasibilityNote: string | null
  restrictionsNote: string | null
  assessmentId: string | null
  comparisonId: string | null
  cadence: 'one_time' | 'recurring'
  recurrenceNote: string | null
  state: AcquisitionPlanState
  linkedTaskIds: string[]
  approvedByUserId: string | null
  approvedAt: string | null
  deferralReason: string | null
  createdByUserId: string
  createdAt: string
  updatedAt: string
}

/* ── FP-06.16: Operational Source Review & Prioritization Queue ── */

export interface SourceQueueState {
  sourceId: string
  priority: 'low' | 'medium' | 'high' | 'critical' | null
  priorityReason: string | null
  deferredUntil: string | null
  deferralReason: string | null
  nextReviewDate: string | null
  assignedUserId: string | null
  updatedByUserId: string
  updatedAt: string
}
