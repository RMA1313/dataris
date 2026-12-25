import type { QueryClient } from '@tanstack/react-query'
import { apiRequest } from '../../shared/api/http'

/**
 * Compile-time preview guard. In Connected Mode production builds Vite replaces
 * `__DATARIS_PREVIEW_MODE__` with `false`, stripping every `_preview/` URL literal.
 */
export const IS_PROJECT_PREVIEW_BUILD =
  typeof __DATARIS_PREVIEW_MODE__ !== 'undefined' && __DATARIS_PREVIEW_MODE__ === true

function pv(sub: string): string {
  return IS_PROJECT_PREVIEW_BUILD ? `/_preview/projects-v2${sub}` : ''
}

export function projectV2QueryKey(scope: string, ...parts: unknown[]) {
  return ['project-v2', scope, ...parts] as const
}

/**
 * Invalidates both FP-05A project queries AND FP-04 personal workspace queries
 * so cross-view updates (My Work, Inbox, Decisions, Calendar, Notifications) stay live-synced.
 */
export function invalidateProjectAndPersonalQueries(queryClient: QueryClient) {
  void queryClient.invalidateQueries({ queryKey: ['project-v2'] })
  void queryClient.invalidateQueries({ queryKey: ['personal'] })
  void queryClient.invalidateQueries({ queryKey: ['projects'] })
}

export interface ProjectPortfolioItemDTO {
  id: string
  code: string
  workspaceId: string
  workspaceName: string
  name: string
  description: string
  purpose: string
  type: string
  phase: string
  executionStatus: string
  scheduleStatus: string
  acceptanceStatus: string
  priority: 'low' | 'medium' | 'high' | 'critical'
  status: 'active' | 'archived'
  customerOrgId: string | null
  customerOrgName: string | null
  leadTeamId: string
  leadTeamName: string
  teamIds: string[]
  teamNames: string[]
  managerUserId: string
  managerName: string
  memberCount: number
  dataDomains: string[]
  startDate: string | null
  targetEndAt: string | null
  updatedAt: string
  totalTasks: number
  completedTasks: number
  cancelledTasks: number
  inReviewTasks: number
  blockedTasks: number
  overdueTasks: number
  primaryOutputSummary: string
  canEdit: boolean
}

export interface ProjectTaskCriterionDTO {
  id: string
  label: string
  done: boolean
  mandatory: boolean
}

export interface ProjectTaskEntityRefDTO {
  id: string
  taskId: string
  entityKind: 'source' | 'publisher' | 'asset' | 'asset_version' | 'operation' | 'quality_issue' | 'product' | 'requirement'
  entityId: string
  relationKind: 'input' | 'output' | 'reference' | 'evidence' | 'dependency'
  label: string
  pinnedVersionLabel?: string | null
  note?: string | null
  createdByUserId: string
  createdAt: string
}

export interface ProjectTaskDTO {
  id: string
  code: string
  projectId: string
  projectName: string
  workspaceId: string
  title: string
  description: string
  status: 'backlog' | 'ready' | 'in_progress' | 'blocked' | 'in_review' | 'completed' | 'cancelled'
  priority: 'low' | 'medium' | 'high'
  taskType: string
  phaseId: string | null
  phaseTitle: string | null
  workPackageId: string | null
  workPackageTitle: string | null
  parentTaskId: string | null
  sortOrder: number
  assigneeIds: string[]
  assigneeNames: string[]
  collaboratorIds: string[]
  reviewerUserId: string | null
  reviewerName: string | null
  teamId: string | null
  teamName: string | null
  plannedStartAt: string | null
  dueAt: string | null
  estimatedHours: number | null
  blockerState: 'none' | 'open' | 'responded' | 'resolved'
  blockerNote: string | null
  blockerResponseNote: string | null
  previousStatusBeforeBlock: string | null
  requiresEvidence: boolean
  evidenceNote: string | null
  criteria: ProjectTaskCriterionDTO[]
  cancellationReason: string | null
  isExecutionDriven: boolean
  linkedQualityIssueId: string | null
  linkedQualityIssueOpen: boolean
  subtaskCount: number
  completedSubtaskCount: number
  incompleteMandatorySubtaskCount: number
  entityRefs: ProjectTaskEntityRefDTO[]
  isOverdue: boolean
  dependsOnTaskIds: string[]
  updatedAt: string
  createdAt: string
  completedAt: string | null
  canEdit: boolean
}

export interface ProjectTaskWithSubsDTO extends ProjectTaskDTO {
  subtasks: ProjectTaskDTO[]
}

export interface ProjectWbsDTO {
  phases: Array<{
    id: string
    title: string
    description: string
    sortOrder: number
    archivedAt: string | null
    workPackages: Array<{
      id: string
      phaseId: string | null
      title: string
      description: string
      sortOrder: number
      archivedAt: string | null
      tasks: ProjectTaskWithSubsDTO[]
    }>
    unassignedTasks: ProjectTaskWithSubsDTO[]
  }>
  unassignedWorkPackages: Array<{
    id: string
    phaseId: string | null
    title: string
    description: string
    sortOrder: number
    archivedAt: string | null
    tasks: ProjectTaskWithSubsDTO[]
  }>
  unassignedTasks: ProjectTaskWithSubsDTO[]
}

export interface ProjectMemberOverviewDTO {
  userId: string
  displayName: string
  title: string
  roleLabel: string
  isManager: boolean
  teamNames: string[]
  activeTaskCount: number
  pendingReviewCount: number
  pendingDecisionCount: number
  canRemove: boolean
  removalBlockReason: string | null
}

export interface ProjectHistoryItemDTO {
  id: string
  actorId: string
  actorName: string
  action: string
  entityKind: string
  entityId: string
  summary: string
  createdAt: string
}

export interface ProjectFilterOptionsDTO {
  workspaces: Array<{ id: string; name: string }>
  users: Array<{ id: string; displayName: string; title: string }>
  teams: Array<{ id: string; name: string }>
  customers: Array<{ id: string; name: string }>
  assets: Array<{ id: string; title: string; latestVersionId?: string | null; latestVersionLabel?: string | null }>
  sources?: Array<{ id: string; name: string }>
  products?: Array<{ id: string; name: string }>
  qualityIssues?: Array<{ id: string; summary: string; status: string }>
  operations?: Array<{ id: string; title: string }>
}

export interface ProjectWorkspaceSnapshotDTO {
  project: ProjectPortfolioItemDTO
  requiresReviewerForCompletion: boolean
  fiveStates: {
    execution: string
    schedule: string
    blocking: { state: 'clear' | 'blocked'; openCount: number }
    review: { state: string; inReviewCount: number; acceptanceStatus: string }
    availableOutput: { assetCount: number; productCount: number; sourceCount: number; summary: string }
  }
  counts: {
    totalTasks: number
    completedTasks: number
    inProgressTasks: number
    readyTasks: number
    backlogTasks: number
    inReviewTasks: number
    blockedTasks: number
    cancelledTasks: number
    overdueTasks: number
    phaseCount: number
    workPackageCount: number
  }
  criticalBlockers: ProjectTaskDTO[]
  awaitingReview: ProjectTaskDTO[]
  upcomingCommitments: ProjectTaskDTO[]
  currentFocus: ProjectTaskDTO[]
  teamResponsibilities: Array<{ teamId: string; teamName: string; memberCount: number; activeTaskCount: number; blockedCount: number }>
  linkedAssets: Array<{ id: string; title: string; modality: string; latestVersionLabel: string | null }>
  linkedSources: Array<{ id: string; name: string; status: string }>
  linkedProducts: Array<{ id: string; name: string; status: string }>
  recentActivity: ProjectHistoryItemDTO[]
  eligibleOptions: ProjectFilterOptionsDTO
}

export function fetchProjectPortfolio(includeArchived = false) {
  return apiRequest<{ items: ProjectPortfolioItemDTO[]; options: ProjectFilterOptionsDTO }>(
    pv(`/portfolio?includeArchived=${includeArchived ? 'true' : 'false'}`),
  )
}

export function createProjectV2(payload: Record<string, unknown>) {
  return apiRequest<{ id: string; workspaceId: string; name: string }>(pv('/portfolio'), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function updateProjectV2(projectId: string, payload: Record<string, unknown>) {
  return apiRequest<{ id: string; name: string }>(pv(`/${encodeURIComponent(projectId)}`), {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function fetchProjectSnapshot(projectId: string) {
  return apiRequest<ProjectWorkspaceSnapshotDTO>(pv(`/${encodeURIComponent(projectId)}`))
}

export function fetchProjectTasks(projectId: string) {
  return apiRequest<{ items: ProjectTaskDTO[] }>(pv(`/${encodeURIComponent(projectId)}/tasks`))
}

export function createProjectTask(projectId: string, payload: Record<string, unknown>) {
  return apiRequest<ProjectTaskDTO>(pv(`/${encodeURIComponent(projectId)}/tasks`), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function updateProjectTask(taskId: string, payload: Record<string, unknown>) {
  return apiRequest<ProjectTaskDTO>(pv(`/tasks/${encodeURIComponent(taskId)}`), {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function transitionProjectTask(
  taskId: string,
  payload: { status: string; note?: string; evidenceNote?: string; targetSortOrder?: number },
) {
  return apiRequest<ProjectTaskDTO>(pv(`/tasks/${encodeURIComponent(taskId)}/transition`), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function resolveProjectTaskBlocker(taskId: string, note?: string) {
  return apiRequest<ProjectTaskDTO>(pv(`/tasks/${encodeURIComponent(taskId)}/resolve-blocker`), {
    method: 'POST',
    body: JSON.stringify({ note }),
  })
}

export function reorderProjectTasks(projectId: string, orderedTaskIds: string[]) {
  return apiRequest<{ count: number }>(pv(`/${encodeURIComponent(projectId)}/tasks/reorder`), {
    method: 'POST',
    body: JSON.stringify({ orderedTaskIds }),
  })
}

export function bulkUpdateProjectTasks(taskIds: string[], action: Record<string, unknown>) {
  return apiRequest<{ succeeded: string[]; rejected: Array<{ taskId: string; reason: string }> }>(
    pv('/tasks/bulk'),
    {
      method: 'POST',
      body: JSON.stringify({ taskIds, action }),
    },
  )
}

export function addProjectTaskRef(taskId: string, payload: Record<string, unknown>) {
  return apiRequest<ProjectTaskEntityRefDTO>(pv(`/tasks/${encodeURIComponent(taskId)}/refs`), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function removeProjectTaskRef(taskId: string, refId: string) {
  return apiRequest<{ id: string }>(
    pv(`/tasks/${encodeURIComponent(taskId)}/refs/${encodeURIComponent(refId)}`),
    { method: 'DELETE' },
  )
}

export function fetchProjectWbs(projectId: string) {
  return apiRequest<ProjectWbsDTO>(pv(`/${encodeURIComponent(projectId)}/wbs`))
}

export function createProjectPhase(projectId: string, payload: { title: string; description?: string }) {
  return apiRequest<{ id: string; title: string }>(pv(`/${encodeURIComponent(projectId)}/phases`), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function updateProjectPhase(phaseId: string, payload: { title?: string; description?: string; sortOrder?: number }) {
  return apiRequest<{ id: string }>(pv(`/phases/${encodeURIComponent(phaseId)}`), {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function archiveProjectPhase(phaseId: string, reassignTo?: string | null) {
  const qs = reassignTo !== undefined ? `?reassignTo=${encodeURIComponent(reassignTo ?? '')}` : ''
  return apiRequest<{ id: string }>(pv(`/phases/${encodeURIComponent(phaseId)}${qs}`), { method: 'DELETE' })
}

export function createProjectWorkPackage(
  projectId: string,
  payload: { title: string; description?: string; phaseId?: string | null },
) {
  return apiRequest<{ id: string; title: string }>(pv(`/${encodeURIComponent(projectId)}/work-packages`), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function archiveProjectWorkPackage(wpId: string, reassignTo?: string | null) {
  const qs = reassignTo !== undefined ? `?reassignTo=${encodeURIComponent(reassignTo ?? '')}` : ''
  return apiRequest<{ id: string }>(pv(`/work-packages/${encodeURIComponent(wpId)}${qs}`), { method: 'DELETE' })
}

export function fetchProjectMembers(projectId: string) {
  return apiRequest<{ items: ProjectMemberOverviewDTO[] }>(pv(`/${encodeURIComponent(projectId)}/members`))
}

export function manageProjectMember(projectId: string, payload: Record<string, unknown>) {
  return apiRequest<{ projectId: string }>(pv(`/${encodeURIComponent(projectId)}/members`), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function fetchProjectHistory(projectId: string) {
  return apiRequest<{ items: ProjectHistoryItemDTO[] }>(pv(`/${encodeURIComponent(projectId)}/history`))
}

/** Persian normalization helper for multi-word search across project titles, codes, and tasks. */
export function normalizePersian(input: string): string {
  return input
    .trim()
    .toLowerCase()
    .replace(/ي/g, 'ی')
    .replace(/ك/g, 'ک')
    .replace(/\u200c/g, ' ')
    .replace(/\s+/g, ' ')
}

export function matchesMultiWordSearch(haystack: string, query: string): boolean {
  const cleanQuery = normalizePersian(query)
  if (!cleanQuery) return true
  const cleanHay = normalizePersian(haystack)
  return cleanQuery.split(' ').every((token) => cleanHay.includes(token))
}
