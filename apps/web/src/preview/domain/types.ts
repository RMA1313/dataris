/**
 * @proposed Product Baseline v1.0 domain contracts for Dataris Preview Simulation.
 * These types describe the target integrated domain model and are used ONLY in
 * Preview Mode (Vite mock-api middleware + isolated Vitest tests).
 * They are NEVER imported by Connected Mode production code.
 */

import type {
  CapacityAllocation,
  DataResponsibility,
  OrgInvitation,
  OrgProfile,
  OrgUnit,
  PersonProfileExt,
  PersonSkill,
  RoleDefinition,
  ScopedRoleAssignment,
  SkillDefinition,
  TeamExtendedMeta,
  UnavailableTimeBlock,
  WorkspaceExtendedMeta,
} from './organizationTypes'
import type {
  CollaborationEntry,
  DecisionRequest,
  InboxItem,
  NotificationPreferences,
  NotificationRecord,
  TaskWorkflowMeta,
} from './personalTypes'

import type {
  ProjectExtendedMeta,
  ProjectPhase,
  TaskEntityReference,
  TaskProjectMeta,
  WorkPackage,
} from './projectTypes'

import type {
  MilestoneExtendedMeta,
  ProjectBaseline,
  ProjectDataLink,
  ProjectDeliverable,
  ProjectEventRecord,
  ProjectIssue,
  ProjectRisk,
  ProjectTemplate,
  ScopeChangeProposal,
  TaskBlockerRecord,
  TaskDependency,
} from './planningTypes'
import type {
  PublisherExtendedMeta,
  PublishingPlatform,
  SourceAccessMethod,
  SourceCollection,
  SourceEventRecord,
  SourceExtendedMeta,
  SourceSavedView,
} from './sourceAtlasTypes'
import type {
  SavedSourceComparison,
  SourceAcquisitionPlan,
  SourceAssessment,
  SourceDuplicateReview,
  SourceMonitoringFinding,
  SourceMonitoringObservation,
  SourcePublicationExpectation,
  SourcePublicationRecord,
  SourceQueueState,
  SourceRelationship,
} from './sourceIntelTypes'

export * from './organizationTypes'
export * from './personalTypes'
export * from './projectTypes'
export * from './planningTypes'
export * from './sourceAtlasTypes'
export * from './sourceIntelTypes'

export type PersonaId =
  | 'R01' | 'R02' | 'R03' | 'R04' | 'R05' | 'R06'
  | 'R07' | 'R08' | 'R09' | 'R10' | 'R11' | 'R12'
  | 'R13' | 'R14' | 'R15' | 'R16' | 'R17'

export type ExperienceProfileId = 'E01' | 'E02' | 'E03' | 'E04' | 'E05' | 'E06' | 'E07'
export type Audience = 'internal' | 'external'

export type PrimaryModality =
  | 'tabular'
  | 'document'
  | 'geospatial'
  | 'audio'
  | 'image'
  | 'video'
  | 'time_series'
  | 'graph'
  | 'streaming'
  | 'semi_structured'
  | 'web'

export type AssetLifecycleStage =
  | 'registered'
  | 'processing'
  | 'validated'
  | 'pending_review'
  | 'approved'
  | 'archived'
  | 'superseded'

export type ReuseStatus = 'reusable' | 'restricted' | 'exception_recorded'
export type FreshnessStatus = 'fresh' | 'aging' | 'stale' | 'unknown'
export type QualityStatus = 'passed' | 'warning' | 'failed' | 'unassessed'

export type ProjectType =
  | 'internal_asset'
  | 'customer'
  | 'rnd'
  | 'maintenance'
  | 'acquisition'
  | 'quality_improvement'
  | 'product_development'

export type ProjectPhaseKey =
  | 'discovery'
  | 'analysis'
  | 'acquisition'
  | 'processing'
  | 'quality_control'
  | 'delivery'
  | 'maintenance'
  | 'closed'

export type ProjectExecutionStatus =
  | 'planning'
  | 'active'
  | 'paused'
  | 'remediation'
  | 'completed'

export type ScheduleStatus = 'on_track' | 'at_risk' | 'delayed' | 'completed' | 'unavailable'
export type AcceptanceStatus = 'accepted' | 'partial' | 'rejected' | 'awaiting' | 'not_applicable'

export type TaskStatus =
  | 'backlog'
  | 'ready'
  | 'in_progress'
  | 'blocked'
  | 'in_review'
  | 'completed'
  | 'cancelled'

export type SourceType =
  | 'website'
  | 'data_portal'
  | 'periodic_file'
  | 'report'
  | 'api_service'
  | 'database'
  | 'document_repository'
  | 'multimedia'
  | 'external_vendor'
  | 'internal_collection'

export type SourceStatus =
  | 'identified'
  | 'active'
  | 'needs_review'
  | 'schema_changed'
  | 'discontinued'
  | 'fetch_error'

export type SupplyResolution =
  | 'complete_reuse'
  | 'partial_reuse'
  | 'new_acquisition'
  | 'transform_existing'
  | 'refresh_stale'
  | 'needs_clarification'
  | 'currently_infeasible'

export type RequestOperationalStatus =
  | 'submitted'
  | 'clarifying'
  | 'in_analysis'
  | 'responded'
  | 'in_execution'
  | 'delivered'
  | 'closed'

export type CoverageState = 'full' | 'partial' | 'missing' | 'unreviewed'

export type ProductStatus =
  | 'preparing'
  | 'published'
  | 'needs_remediation'
  | 'discontinued'
  | 'continuous'

export type DeliveryStatus = 'staged' | 'delivered' | 'partial_accepted' | 'accepted' | 'revision_requested'

export type ScenarioKey =
  | 'default'
  | 'new_organization'
  | 'empty_inventory'
  | 'empty_project'
  | 'limited_access'
  | 'read_only'
  | 'customer_a'
  | 'customer_b'
  | 'partial_coverage'
  | 'complete_reuse'
  | 'delayed_project'
  | 'failed_operation'
  | 'stale_dataset'
  | 'quality_rejection'
  | 'incomplete_metadata'
  | 'delivery_awaiting'
  | 'partial_acceptance'
  | 'unavailable_capability'
  | 'loading_state'
  | 'recoverable_error'
  | 'permission_denied'
  | 'partial_response'

export type MeasurementResult<T> =
  | { status: 'available'; value: T }
  | { status: 'unavailable'; reason: string }

export interface Organization {
  id: string
  name: string
  englishName: string
  createdAt: string
}

export interface Workspace {
  id: string
  organizationId: string
  name: string
  description: string | null
  status: 'active' | 'archived'
  createdAt: string
}

export interface Team {
  id: string
  organizationId: string
  name: string
  description: string
  leadUserId: string
}

export interface PreviewUser {
  id: string
  displayName: string
  email: string
  title: string
  audience: Audience
  organizationId: string
  customerOrgId: string | null
  teamIds: string[]
  personas: PersonaId[]
  experienceProfile: ExperienceProfileId
  roles: string[]
  workspaceIds: string[]
  projectIds: string[]
  permissions: string[]
  readOnly: boolean
  active: boolean
}

export interface CustomerOrganization {
  id: string
  name: string
  sector: string
  contactIds: string[]
  createdAt: string
}

export interface CustomerContact {
  id: string
  customerOrgId: string
  displayName: string
  email: string
  title: string
  persona: PersonaId
  canManageOrg: boolean
  canApproveDelivery: boolean
}

export interface AiUsageFacet {
  taskType: 'asr' | 'ocr' | 'ner' | 'classification' | 'entity_resolution' | 'forecasting'
  annotationSchema: string
  splits: { train: number; validation: number; evaluation: number }
  labelDistribution: string
  provenanceSummary: string
}

export type ModalityMetadata =
  | {
      kind: 'tabular'
      rowCount: number
      columnCount: number
      columns: string[]
      nullRatio: number
      candidateKeys: string[]
    }
  | {
      kind: 'document'
      documentCount: number
      pageCount: number
      languages: string[]
      textExtractionState: 'extracted' | 'partial' | 'pending'
      formats: string[]
    }
  | {
      kind: 'geospatial'
      geometryType: 'point' | 'line' | 'polygon' | 'mixed'
      crs: string
      bbox: [number, number, number, number]
      featureCount: number
      spatialResolution: string
      geographicCoverage: string
    }
  | {
      kind: 'audio'
      durationSeconds: number
      clipCount: number
      languages: string[]
      sampleRateHz: number
      channels: number
      codec: string
      annotationAvailability: 'full' | 'partial' | 'none'
    }
  | {
      kind: 'image'
      dimensions: string
      imageCount: number
      formats: string[]
      annotationCoverage: 'full' | 'partial' | 'none'
    }
  | {
      kind: 'video'
      durationSeconds: number
      clipCount: number
      resolution: string
      frameRate: number
      codec: string
      annotationCoverage: 'full' | 'partial' | 'none'
    }
  | {
      kind: 'time_series'
      timeRange: { from: string; to: string }
      samplingInterval: string
      measurementUnits: string[]
      missingIntervals: number
    }
  | {
      kind: 'graph'
      nodeCount: number
      edgeCount: number
      nodeTypes: string[]
      relationshipTypes: string[]
    }
  | {
      kind: 'streaming'
      eventRatePerMin: number
      schemaFormat: string
      retentionWindow: string
      partitionKey: string
    }
  | {
      kind: 'semi_structured'
      documentCount: number
      rootFormat: 'json' | 'xml' | 'yaml'
      nestingDepth: number
      schemaStability: 'stable' | 'evolving'
    }
  | {
      kind: 'web'
      pageCount: number
      crawlScope: string
      languages: string[]
      captureWindow: { from: string; to: string }
      contentHashSummary: string
    }

export interface DataAsset {
  id: string
  workspaceId: string
  name: string
  description: string
  modality: PrimaryModality
  modalityMetadata: ModalityMetadata
  aiUsage: AiUsageFacet | null
  lifecycleStage: AssetLifecycleStage
  reuseStatus: ReuseStatus
  reuseExceptionNote: string | null
  classification: 'internal' | 'restricted' | 'customer_facing'
  freshnessStatus: FreshnessStatus
  expectedCadenceDays: number | null
  qualityStatus: QualityStatus
  metadataComplete: boolean
  ownerTeamId: string
  stewardUserId: string
  projectIds: string[]
  sourceIds: string[]
  derivedFromAssetIds: string[]
  supersededByAssetId: string | null
  latestVersionId: string
  logicalSizeBytes: number
  sampleRecordCount: number
  internalCostEstimate: number
  createdAt: string
  updatedAt: string
}

export interface AssetVersion {
  id: string
  assetId: string
  versionLabel: string
  producedAt: string
  producedByOperationId: string | null
  fileIds: string[]
  rowOrItemCount: number
  checksumSha256: string
  status: 'active' | 'rejected' | 'superseded' | 'archived'
}

export interface DataFile {
  id: string
  assetId: string
  versionId: string
  filename: string
  format: string
  mediaType: string
  byteSize: number
  storagePath: string
  storageLocationId: string
  checksumSha256: string
  createdAt: string
}

export interface StorageLocation {
  id: string
  type: 'local_filesystem' | 's3_compatible' | 'object_archive'
  role: 'preserved_data' | 'processed_data' | 'publication'
  enabled: boolean
  active: boolean
  readOnly: boolean
}

export interface Publisher {
  id: string
  name: string
  sector: string
  website: string
}

export interface DataSource {
  id: string
  publisherId: string
  name: string
  description: string
  type: SourceType
  status: SourceStatus
  accessMethod: 'upload' | 'url' | 'api' | 'crawl' | 'database' | 'vendor' | 'manual'
  endpointUrl: string
  reliabilityScoreNote: string
  updateCadence: string
  acquisitionCostNote: string
  outputAssetIds: string[]
  createdAt: string
  lastFetchedAt: string | null
  schemaChangedAt: string | null
}

export interface AcquisitionRun {
  id: string
  sourceId: string
  projectId: string | null
  outputAssetId: string | null
  outputVersionId: string | null
  status: 'queued' | 'running' | 'succeeded' | 'failed'
  startedAt: string
  completedAt: string | null
  errorMessage: string | null
}

export interface Project {
  id: string
  workspaceId: string
  name: string
  description: string
  type: ProjectType
  phase: ProjectPhaseKey
  executionStatus: ProjectExecutionStatus
  scheduleStatus: ScheduleStatus
  acceptanceStatus: AcceptanceStatus
  customerOrgId: string | null
  leadTeamId: string
  teamIds: string[]
  managerUserId: string
  memberUserIds: string[]
  assetIds: string[]
  sourceIds: string[]
  requirementIds: string[]
  milestoneIds: string[]
  riskNotes: string[]
  blockerNotes: string[]
  internalCostEstimate: number
  createdAt: string
  targetEndAt: string | null
}

export interface Milestone {
  id: string
  projectId: string
  title: string
  dueAt: string
  completedAt: string | null
}

export interface Task {
  id: string
  projectId: string
  title: string
  status: TaskStatus
  weight: number
  priority: 'low' | 'medium' | 'high'
  assigneeIds: string[]
  dependsOnTaskIds: string[]
  assetIds: string[]
  requirementIds: string[]
  dueAt: string | null
  createdAt: string
  completedAt: string | null
  isInternalOnly: boolean
}

export interface CustomerRequest {
  id: string
  customerOrgId: string | null
  title: string
  description: string
  supplyResolution: SupplyResolution
  operationalStatus: RequestOperationalStatus
  linkedProjectId: string | null
  linkedAssetIds: string[]
  linkedProductIds: string[]
  requirementIds: string[]
  internalNotes: string
  submittedAt: string
  updatedAt: string
}

export interface Requirement {
  id: string
  title: string
  description: string
  ownerKind: 'request' | 'internal' | 'project' | 'product'
  ownerId: string
  projectId: string | null
  elementIds: string[]
  createdAt: string
}

export interface InformationElement {
  id: string
  requirementId: string
  name: string
  expectedType: string
  coverageState: CoverageState
  matchedAssetVersionId: string | null
  evidenceSummary: string | null
  gapId: string | null
}

export interface DataGap {
  id: string
  requirementId: string
  elementId: string
  description: string
  resolutionPlan: string
  linkedTaskIds: string[]
  status: 'open' | 'in_progress' | 'resolved'
}

export interface QualityRule {
  id: string
  name: string
  description: string
  ruleType: 'not_null' | 'uniqueness' | 'freshness' | 'schema' | 'range' | 'regex'
  severity: 'error' | 'warning'
  columnName: string | null
  enabled: boolean
  archivedAt: string | null
}

export interface QualityRuleSet {
  id: string
  name: string
  description: string
  ruleIds: string[]
  enabled: boolean
  archivedAt: string | null
}

export interface QualityEvaluation {
  id: string
  assetId: string
  assetVersionId: string
  ruleSetId: string
  status: 'passed' | 'warning' | 'failed'
  passedChecks: number
  failedChecks: number
  summary: string
  evaluatedAt: string
}

export interface QualityIssue {
  id: string
  evaluationId: string
  assetId: string
  assetVersionId: string
  title: string
  severity: 'high' | 'medium' | 'low'
  ownerUserId: string
  remediationTaskId: string | null
  resolvedByVersionId: string | null
  status: 'open' | 'remediating' | 'resolved'
  createdAt: string
}

export interface DataProduct {
  id: string
  workspaceId: string
  name: string
  description: string
  status: ProductStatus
  assetIds: string[]
  latestVersionId: string
  formats: string[]
  continuous: boolean
  authorizedCustomerOrgIds: string[]
  internalOnly: boolean
  createdAt: string
}

export interface ProductVersion {
  id: string
  productId: string
  versionLabel: string
  assetVersionIds: string[]
  summary: string
  createdAt: string
}

export interface Publication {
  id: string
  productId: string
  productVersionId: string
  customerOrgId: string | null
  channel: 'local_package' | 'portal' | 's3_gated'
  publishedAt: string
  status: 'published' | 'gated' | 'retired'
}

export interface Delivery {
  id: string
  projectId: string | null
  customerOrgId: string
  productVersionId: string
  title: string
  status: DeliveryStatus
  deliveredAt: string
  supersedesDeliveryId: string | null
  feedbackNote: string | null
  reworkTaskId: string | null
}

export interface AcceptanceRecord {
  id: string
  deliveryId: string
  customerOrgId: string
  decision: 'accepted' | 'partial' | 'rejected'
  note: string
  decidedByContactId: string
  decidedAt: string
}

export interface LineageEdge {
  id: string
  fromKind: 'source' | 'acquisition_run' | 'asset_version' | 'pipeline'
  fromId: string
  toKind: 'acquisition_run' | 'pipeline' | 'asset_version' | 'product'
  toId: string
  label: string
}

export interface PipelineSummary {
  id: string
  projectId: string
  name: string
  description: string
  revision: number
  sourceAssetIds: string[]
  outputAssetIds: string[]
  status: 'active' | 'impacted_by_drift' | 'paused'
}

export interface OperationRecord {
  id: string
  projectId: string
  type: 'bronze' | 'silver' | 'gold' | 'acquisition' | 'quality'
  status: 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'
  assetId: string | null
  createdAt: string
  updatedAt: string
  failureMessage: string | null
}

export interface ScheduleRecord {
  id: string
  projectId: string
  name: string
  cronExpression: string
  enabled: boolean
  lastRunAt: string | null
}

export interface ConversationMessage {
  id: string
  contextKind: 'project' | 'request' | 'delivery' | 'asset'
  contextId: string
  customerOrgId: string | null
  audience: Audience
  authorName: string
  body: string
  createdAt: string
}

export interface InternalNote {
  id: string
  contextKind: 'project' | 'request' | 'asset' | 'delivery'
  contextId: string
  authorUserId: string
  body: string
  createdAt: string
}

export interface ActivityEvent {
  id: string
  actorId: string
  action: string
  entityKind: string
  entityId: string
  audience: Audience
  customerOrgId: string | null
  summary: string
  createdAt: string
}

export interface SimulationWorld {
  schemaVersion: number
  simulationNow: string
  organization: Organization
  workspaces: Workspace[]
  teams: Team[]
  internalUsers: PreviewUser[]
  customerOrganizations: CustomerOrganization[]
  customerContacts: CustomerContact[]
  projects: Project[]
  milestones: Milestone[]
  tasks: Task[]
  publishers: Publisher[]
  sources: DataSource[]
  acquisitionRuns: AcquisitionRun[]
  storageLocations: StorageLocation[]
  assets: DataAsset[]
  assetVersions: AssetVersion[]
  dataFiles: DataFile[]
  requests: CustomerRequest[]
  requirements: Requirement[]
  informationElements: InformationElement[]
  dataGaps: DataGap[]
  qualityRules: QualityRule[]
  qualityRuleSets: QualityRuleSet[]
  qualityEvaluations: QualityEvaluation[]
  qualityIssues: QualityIssue[]
  products: DataProduct[]
  productVersions: ProductVersion[]
  publications: Publication[]
  deliveries: Delivery[]
  acceptances: AcceptanceRecord[]
  lineageEdges: LineageEdge[]
  pipelines: PipelineSummary[]
  operations: OperationRecord[]
  schedules: ScheduleRecord[]
  messages: ConversationMessage[]
  internalNotes: InternalNote[]
  activityEvents: ActivityEvent[]
  orgProfile: OrgProfile
  orgUnits: OrgUnit[]
  workspaceMeta: WorkspaceExtendedMeta[]
  teamMeta: TeamExtendedMeta[]
  personProfiles: PersonProfileExt[]
  skills: SkillDefinition[]
  personSkills: PersonSkill[]
  dataResponsibilities: DataResponsibility[]
  roleDefinitions: RoleDefinition[]
  roleAssignments: ScopedRoleAssignment[]
  invitations: OrgInvitation[]
  unavailableBlocks: UnavailableTimeBlock[]
  capacityAllocations: CapacityAllocation[]
  taskWorkflowMeta: TaskWorkflowMeta[]
  inboxItems: InboxItem[]
  decisionRequests: DecisionRequest[]
  notifications: NotificationRecord[]
  notificationPreferencesByUser: Record<string, NotificationPreferences>
  collaborationEntries: CollaborationEntry[]
  projectMeta: ProjectExtendedMeta[]
  projectPhases: ProjectPhase[]
  workPackages: WorkPackage[]
  taskProjectMeta: TaskProjectMeta[]
  taskEntityReferences: TaskEntityReference[]
  taskDependencies: TaskDependency[]
  milestoneMeta: MilestoneExtendedMeta[]
  projectTemplates: ProjectTemplate[]
  projectRisks: ProjectRisk[]
  projectIssues: ProjectIssue[]
  taskBlockers: TaskBlockerRecord[]
  projectDataLinks: ProjectDataLink[]
  projectBaselines: ProjectBaseline[]
  projectDeliverables: ProjectDeliverable[]
  scopeChangeProposals: ScopeChangeProposal[]
  projectEvents: ProjectEventRecord[]
  publisherMeta: PublisherExtendedMeta[]
  publishingPlatforms: PublishingPlatform[]
  sourceMeta: SourceExtendedMeta[]
  sourceAccessMethods: SourceAccessMethod[]
  sourceCollections: SourceCollection[]
  sourceSavedViews: SourceSavedView[]
  sourceEvents: SourceEventRecord[]
  sourceAssessments: SourceAssessment[]
  sourceComparisons: SavedSourceComparison[]
  sourceDuplicateReviews: SourceDuplicateReview[]
  sourceRelationships: SourceRelationship[]
  sourceMonitoringExpectations: SourcePublicationExpectation[]
  sourceMonitoringObservations: SourceMonitoringObservation[]
  sourceMonitoringFindings: SourceMonitoringFinding[]
  sourcePublications: SourcePublicationRecord[]
  sourceAcquisitionPlans: SourceAcquisitionPlan[]
  sourceQueueStates: SourceQueueState[]
}

export interface SimulationState {
  world: SimulationWorld
  activePersonaUserId: string
  activeScenario: ScenarioKey
  dirty: boolean
}

/* Explicit Allowlist External Projections (ZERO internal fields!) */

export interface ExternalProjectView {
  id: string
  name: string
  description: string
  phase: ProjectPhaseKey
  scheduleStatus: ScheduleStatus
  acceptanceStatus: AcceptanceStatus
  targetEndAt: string | null
}

export interface ExternalRequestView {
  id: string
  title: string
  description: string
  operationalStatus: RequestOperationalStatus
  resolutionSummary: string
  submittedAt: string
  updatedAt: string
}

export interface ExternalProductView {
  id: string
  name: string
  description: string
  versionLabel: string
  formats: string[]
  status: ProductStatus
}

export interface ExternalDeliveryView {
  id: string
  title: string
  status: DeliveryStatus
  deliveredAt: string
  feedbackNote: string | null
  acceptanceDecision: 'accepted' | 'partial' | 'rejected' | 'awaiting'
}

export interface ExternalCustomerPortalView {
  customerOrgId: string
  customerOrgName: string
  contactName: string
  contactTitle: string
  projects: ExternalProjectView[]
  requests: ExternalRequestView[]
  products: ExternalProductView[]
  deliveries: ExternalDeliveryView[]
  messages: { id: string; contextKind: string; contextId: string; authorName: string; body: string; createdAt: string }[]
}
