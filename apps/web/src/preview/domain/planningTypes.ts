/**
 * @proposed Product Baseline v1.0 domain extensions for FP-05B:
 * Advanced Data Project Planning, Scheduling, Dependencies, Milestones,
 * Risks/Issues/Blockers, Data Relationships, Baselines, Deliverables,
 * Scope Change Proposals, Templates, and Readable Project History.
 *
 * Used ONLY in Preview Mode (Vite mock-api middleware + isolated Vitest tests).
 * Reuses canonical FP-01/FP-03/FP-04/FP-05A collections without duplicating
 * tasks, members, calendars, permissions, notifications, or assets.
 */

export type DependencyType = 'FS' | 'SS' | 'FF'

export interface TaskDependency {
  id: string
  projectId: string
  predecessorTaskId: string
  successorTaskId: string
  type: DependencyType
  /** Signed offset in organization working days (e.g. +2 lag, -1 lead). */
  lagWorkingDays: number
  note?: string | null
  createdByUserId: string
  createdAt: string
}

export interface MilestoneExtendedMeta {
  milestoneId: string
  description: string
  ownerUserId: string
  requiredTaskIds: string[]
  expectedOutput: string
  evidenceNote: string | null
  riskNote: string | null
  /** Distinguishes internal milestone achievement from formal client acceptance. */
  acceptanceNote: string | null
  updatedAt: string
}

export interface ProjectTemplatePhase {
  key: string
  title: string
  description: string
}

export interface ProjectTemplateWorkPackage {
  key: string
  phaseKey: string | null
  title: string
  description: string
}

export interface ProjectTemplateTaskDef {
  key: string
  title: string
  taskType: string
  phaseKey: string | null
  workPackageKey: string | null
  offsetStartDays: number
  durationWorkingDays: number | null
  criteria: string[]
}

export interface ProjectTemplateMilestoneDef {
  title: string
  offsetDays: number
  expectedOutput: string
}

export interface ProjectTemplate {
  id: string
  name: string
  englishName: string
  description: string
  projectType: string
  isCustom: boolean
  scope: 'org' | 'personal'
  ownerUserId: string | null
  phases: ProjectTemplatePhase[]
  workPackages: ProjectTemplateWorkPackage[]
  taskDefs: ProjectTemplateTaskDef[]
  milestones: ProjectTemplateMilestoneDef[]
  requiredRoleLabels: string[]
}

export type RiskProbability = 'low' | 'medium' | 'high'
export type RiskImpact = 'low' | 'medium' | 'high' | 'critical'
export type RiskStatus = 'open' | 'monitoring' | 'mitigated' | 'converted_to_issue' | 'closed'

export interface EntityHistoryEntry {
  at: string
  actorId: string
  summary: string
}

export interface ProjectRisk {
  id: string
  projectId: string
  title: string
  description: string
  ownerUserId: string
  probability: RiskProbability
  impact: RiskImpact
  affectedTaskIds: string[]
  affectedAssetIds: string[]
  affectedDeliverableId: string | null
  mitigation: string
  contingency: string
  targetReviewDate: string | null
  status: RiskStatus
  convertedIssueId: string | null
  history: EntityHistoryEntry[]
  createdAt: string
  updatedAt: string
}

export type IssueSeverity = 'low' | 'medium' | 'high' | 'critical'
export type IssueStatus = 'open' | 'in_progress' | 'resolved' | 'reopened'

export interface ProjectIssue {
  id: string
  projectId: string
  title: string
  description: string
  ownerUserId: string
  severity: IssueSeverity
  relatedEntityKind: 'task' | 'asset' | 'source' | 'deliverable' | 'milestone' | 'project'
  relatedEntityId: string
  correctiveAction: string
  evidenceNote: string | null
  originRiskId: string | null
  status: IssueStatus
  resolvedAt: string | null
  history: EntityHistoryEntry[]
  createdAt: string
  updatedAt: string
}

export type BlockerCause =
  | 'missing_input'
  | 'delayed_source'
  | 'missing_access'
  | 'upstream_activity'
  | 'external_response'
  | 'quality_issue'
  | 'processing_failure'
  | 'resource_shortage'
  | 'other'

export interface TaskBlockerRecord {
  id: string
  taskId: string
  projectId: string
  cause: BlockerCause
  title: string
  note: string
  relatedEntityKind: 'task' | 'asset' | 'source' | 'quality_issue' | 'operation' | null
  relatedEntityId: string | null
  reportedByUserId: string
  reportedAt: string
  resolvedAt: string | null
  resolvedByUserId: string | null
  resolutionNote: string | null
}

export type ProjectDataRelationKind =
  | 'input_asset'
  | 'pinned_version'
  | 'reference_data'
  | 'external_source'
  | 'generated_output'
  | 'processing_dependency'
  | 'quality_evidence'
  | 'deliverable_input'
  | 'reused_asset'

export interface ProjectDataLink {
  id: string
  projectId: string
  entityKind: 'asset' | 'asset_version' | 'source' | 'product' | 'quality_issue'
  entityId: string
  relationKind: ProjectDataRelationKind
  pinnedVersionId: string | null
  pinnedVersionLabel: string | null
  linkedTaskIds: string[]
  note: string | null
  createdByUserId: string
  createdAt: string
}

export type BaselineWeightMethod = 'approved_task_weight' | 'approved_effort' | 'equal_weight'

export interface BaselineTaskSnapshot {
  taskId: string
  title: string
  plannedStartAt: string | null
  plannedEndAt: string | null
  dueAt: string | null
  durationWorkingDays: number | null
  weight: number | null
  estimatedHours: number | null
  mandatory: boolean
  statusAtBaseline: string
}

export interface ProjectBaseline {
  id: string
  projectId: string
  version: number
  label: string
  status: 'draft' | 'approved' | 'superseded'
  weightMethod: BaselineWeightMethod
  createdByUserId: string
  approvedByUserId: string | null
  approvedAt: string | null
  createdAt: string
  replacementReason: string | null
  baselineStartDate: string | null
  baselineEndDate: string | null
  taskSnapshots: Record<string, BaselineTaskSnapshot>
  milestoneSnapshots: Array<{ milestoneId: string; title: string; dueAt: string }>
  deliverableIds: string[]
  /** Null when requirement mapping evidence is unavailable. */
  requirementCoverageAtBaseline: number | null
}

export type DeliverableConditionKind =
  | 'work_completed'
  | 'input_available'
  | 'version_registered'
  | 'quality_passed'
  | 'docs_available'
  | 'review_completed'

export type DeliverableConditionState = 'met' | 'unmet' | 'unknown' | 'not_applicable'

export interface DeliverableCondition {
  id: string
  kind: DeliverableConditionKind
  label: string
  status: DeliverableConditionState
  mandatory: boolean
  evidenceNote: string | null
  linkedEntityId: string | null
}

export interface ProjectDeliverable {
  id: string
  projectId: string
  title: string
  description: string
  ownerUserId: string
  plannedDate: string | null
  recipientKind: 'internal' | 'customer'
  recipientLabel: string
  relatedTaskIds: string[]
  requiredAssetIds: string[]
  pinnedVersionId: string | null
  pinnedVersionLabel: string | null
  milestoneId: string | null
  conditions: DeliverableCondition[]
  /** Derived only from actual preview delivery/acceptance records (never fabricated). */
  linkedDeliveryId: string | null
  history: EntityHistoryEntry[]
  createdAt: string
  updatedAt: string
}

export type ScopeChangeStatus = 'proposed' | 'approved' | 'rejected' | 'withdrawn'

export interface ScopeChangeProposal {
  id: string
  projectId: string
  title: string
  proposedChange: string
  reason: string
  affectedTaskIds: string[]
  scheduleImpactDays: number | null
  effortImpactHours: number | null
  affectedDeliverableIds: string[]
  status: ScopeChangeStatus
  decisionRequestId: string | null
  proposedByUserId: string
  decidedByUserId: string | null
  decidedAt: string | null
  decisionNote: string | null
  createdAt: string
  updatedAt: string
}

export interface ProjectEventRecord {
  id: string
  projectId: string
  actorId: string
  action: string
  entityKind:
    | 'project'
    | 'task'
    | 'schedule'
    | 'dependency'
    | 'milestone'
    | 'baseline'
    | 'risk'
    | 'issue'
    | 'blocker'
    | 'data_link'
    | 'deliverable'
    | 'scope_change'
    | 'member'
    | 'allocation'
  entityId: string
  summary: string
  previousValue?: string | null
  newValue?: string | null
  reason?: string | null
  decisionId?: string | null
  createdAt: string
}

export type ProjectLifecycleStatus =
  | 'draft'
  | 'planning'
  | 'active'
  | 'paused'
  | 'completed'
  | 'cancelled'
  | 'archived'
