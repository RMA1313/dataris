/**
 * @proposed Product Baseline v1.0 domain extensions for FP-05A:
 * Data Project Management, WBS, Lists, Kanban and typed data references.
 * Used ONLY in Preview Mode (Vite mock-api middleware + isolated Vitest tests).
 */

import type { BaselineWeightMethod, ProjectLifecycleStatus } from './planningTypes'
import type { TaskStatus } from './types'

export type DataTaskType =
  | 'requirements_analysis'
  | 'source_discovery'
  | 'source_evaluation'
  | 'data_acquisition'
  | 'ingestion'
  | 'extraction_ocr_transcription'
  | 'cleaning_normalization'
  | 'schema_mapping'
  | 'transformation'
  | 'annotation_labeling'
  | 'entity_resolution'
  | 'quality_review'
  | 'remediation'
  | 'documentation'
  | 'packaging'
  | 'internal_review'
  | 'decision_required'
  | 'external_coordination'

export type TaskRelationKind = 'input' | 'output' | 'reference' | 'evidence' | 'dependency'

export type TaskEntityKind =
  | 'source'
  | 'publisher'
  | 'asset'
  | 'asset_version'
  | 'operation'
  | 'quality_issue'
  | 'product'
  | 'requirement'

export interface ProjectExtendedMeta {
  projectId: string
  code: string
  purpose: string
  priority: 'low' | 'medium' | 'high' | 'critical'
  startDate: string | null
  dataDomains: string[]
  status: 'active' | 'archived'
  lifecycleStatus?: ProjectLifecycleStatus
  templateId?: string | null
  isContinuous?: boolean
  cadenceLabel?: string | null
  defaultWeightMethod?: BaselineWeightMethod
  archivedAt: string | null
  updatedAt: string
  primaryOutputSummary: string
  requiresReviewerForCompletion: boolean
}

export interface ProjectPhase {
  id: string
  projectId: string
  title: string
  description: string
  sortOrder: number
  archivedAt: string | null
  createdAt: string
}

export interface WorkPackage {
  id: string
  projectId: string
  phaseId: string | null
  title: string
  description: string
  sortOrder: number
  archivedAt: string | null
  createdAt: string
}

export interface TaskCriterion {
  id: string
  label: string
  done: boolean
  mandatory: boolean
}

export interface TaskEntityReference {
  id: string
  taskId: string
  entityKind: TaskEntityKind
  entityId: string
  relationKind: TaskRelationKind
  label: string
  pinnedVersionLabel?: string | null
  note?: string | null
  createdByUserId: string
  createdAt: string
}

/**
 * Companion metadata record keyed by canonical Task.id.
 * Preserves the single authoritative Task collection shared with FP-04.
 */
export interface TaskProjectMeta {
  taskId: string
  code: string
  phaseId: string | null
  workPackageId: string | null
  parentTaskId: string | null
  sortOrder: number
  taskType: DataTaskType
  collaboratorIds: string[]
  teamId: string | null
  plannedStartAt: string | null
  /** Inclusive planned finish date (YYYY-MM-DD or ISO). Null means unscheduled finish. */
  plannedEndAt?: string | null
  /** Duration in organization working days (distinct from effort hours). */
  durationWorkingDays?: number | null
  /** Actual work start timestamp recorded separately from schedule edits. */
  actualStartAt?: string | null
  /** Null represents genuinely unknown effort (never converted to 0). */
  estimatedHours: number | null
  /** Whether task weight was explicitly approved for baseline earned-progress. */
  weightApproved?: boolean
  /** True if created after the currently approved baseline without revision approval. */
  isBaselineScopeAddition?: boolean
  /** Preserves workflow state underneath a blocker without destroying history. */
  previousStatusBeforeBlock: TaskStatus | null
  criteria: TaskCriterion[]
  cancellationReason: string | null
  /** When true, task completion is driven by automated operation execution, not manual override. */
  isExecutionDriven: boolean
  /** When true, task cannot be silently closed while linked quality issue remains open. */
  linkedQualityIssueId: string | null
  updatedAt: string
  archivedAt: string | null
}
