import type { QueryClient } from '@tanstack/react-query'
import { invalidateProjectAndPersonalQueries, IS_PROJECT_PREVIEW_BUILD } from './project-api'

const PBASE = IS_PROJECT_PREVIEW_BUILD ? '/api/v1/_preview/projects-v2' : ''

function pv(suffix: string): string {
  if (!IS_PROJECT_PREVIEW_BUILD) {
    throw new Error('Planning preview API called outside preview build')
  }
  return `${PBASE}${suffix}`
}

async function reqJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    ...init,
  })
  const data = (await res.json().catch(() => ({}))) as T & { error?: { message?: string } }
  if (!res.ok) {
    throw new Error(data?.error?.message || `HTTP ${res.status}`)
  }
  return data
}

export interface ProjectTemplateDTO {
  id: string
  name: string
  englishName: string
  description: string
  projectType: string
  isCustom: boolean
  scope: 'org' | 'personal'
  phases: Array<{ key: string; title: string; description: string }>
  workPackages: Array<{ key: string; phaseKey: string | null; title: string; description: string }>
  taskDefs: Array<{ key: string; title: string; taskType: string; durationWorkingDays: number | null }>
  milestones: Array<{ title: string; offsetDays: number; expectedOutput: string }>
  requiredRoleLabels: string[]
}

export interface TimelineRowDTO {
  taskId: string
  code: string
  title: string
  status: string
  priority: string
  phaseId: string | null
  phaseTitle: string | null
  workPackageId: string | null
  workPackageTitle: string | null
  parentTaskId: string | null
  isSummaryRow: boolean
  teamId: string | null
  teamName: string | null
  assigneeIds: string[]
  assigneeNames: string[]
  plannedStart: string | null
  plannedEnd: string | null
  deadline: string | null
  actualStart: string | null
  actualEnd: string | null
  durationWorkingDays: number | null
  estimatedHours: number | null
  baselineStart: string | null
  baselineEnd: string | null
  varianceWorkingDays: number | null
  isCritical: boolean
  totalFloat: number | null
  isUnscheduled: boolean
  isOverdue: boolean
  isScopeAddition: boolean
  blockerCount: number
}

export interface DependencyDTO {
  id: string
  projectId: string
  predecessorTaskId: string
  successorTaskId: string
  type: 'FS' | 'SS' | 'FF'
  lagWorkingDays: number
  note?: string | null
}

export interface ScheduleConflictDTO {
  dependencyId: string
  predecessorTaskId: string
  successorTaskId: string
  type: 'FS' | 'SS' | 'FF'
  lagWorkingDays: number
  violationWorkingDays: number
  message: string
}

export interface ProposedShiftDTO {
  taskId: string
  title: string
  oldStart: string | null
  oldEnd: string | null
  newStart: string
  newEnd: string
  shiftWorkingDays: number
  isPrimary: boolean
}

export interface PlanningBundleDTO {
  projectId: string
  projectName: string
  projectType: string
  lifecycleStatus: string
  isContinuous: boolean
  cadenceLabel: string | null
  simulationToday: string
  orgCalendar: {
    workingDays: string[]
    holidays: Array<{ date: string; title: string }>
    timezone: string
    weekStartsOn: string
  }
  canEdit: boolean
  canApprove: boolean
  timelineRows: TimelineRowDTO[]
  dependencies: DependencyDTO[]
  cpm: {
    available: boolean
    reason: string | null
    assumesUnlimitedResources: true
    anchorYmd: string | null
    projectDurationWorkingDays: number | null
    items: Record<string, { taskId: string; totalFloat: number; isCritical: boolean; earliestStartYmd: string; earliestFinishYmd: string }>
    criticalPathTaskIds: string[]
    conflicts: ScheduleConflictDTO[]
    missingDurationCount: number
  }
  milestones: Array<{
    id: string
    title: string
    dueAt: string
    completedAt: string | null
    description: string
    ownerUserId: string
    ownerName: string
    expectedOutput: string
    evidenceNote: string | null
    riskNote: string | null
    acceptanceNote: string | null
    requiredTasks: Array<{ taskId: string; title: string; status: string; completed: boolean }>
    canMarkAchieved: boolean
    isAtRisk: boolean
    isPastDueUnachieved: boolean
  }>
  calendarEvents: Array<{
    id: string
    kind: 'task_due' | 'task_span' | 'milestone' | 'deliverable' | 'absence' | 'review'
    title: string
    date: string
    endDate: string | null
    entityKind: 'task' | 'milestone' | 'deliverable' | 'user'
    entityId: string
    status: string
    assigneeNames: string[]
    canReschedule: boolean
  }>
  resourceWindow: { windowStart: string; windowEnd: string; windowDays: number }
  resources: Array<{
    userId: string
    displayName: string
    title: string
    teamIds: string[]
    teamNames: string[]
    skillNames: string[]
    baseCapacityHours: number
    unavailableHours: number
    availableCapacityHours: number
    currentProjectHours: number
    otherAuthorizedProjectHours: number
    restrictedOtherHours: number
    plannedAllocationHours: number
    remainingCapacityHours: number
    overAllocationHours: number
    utilizationRatio: number | null
    status: 'available' | 'balanced' | 'over_allocated' | 'unavailable' | 'zero_capacity'
    unknownEffortTaskCount: number
    assignedTaskIds: string[]
    allocations: Array<{
      id: string
      title: string
      projectId: string | null
      projectLabel: string
      isCurrentProject: boolean
      isAuthorized: boolean
      startDate: string
      endDate: string
      hoursPerWeek: number
      effortKnown: boolean
    }>
  }>
  unassignedTasksCount: number
  risks: Array<{
    id: string
    title: string
    description: string
    ownerName: string
    probability: 'low' | 'medium' | 'high'
    impact: 'low' | 'medium' | 'high' | 'critical'
    mitigation: string
    contingency: string
    targetReviewDate: string | null
    status: string
    convertedIssueId: string | null
    affectedTaskIds: string[]
  }>
  issues: Array<{
    id: string
    title: string
    description: string
    ownerName: string
    severity: 'low' | 'medium' | 'high' | 'critical'
    relatedEntityKind: string
    relatedEntityId: string
    correctiveAction: string
    evidenceNote: string | null
    originRiskId: string | null
    status: 'open' | 'in_progress' | 'resolved' | 'reopened'
  }>
  blockers: Array<{
    id: string
    taskId: string
    taskTitle: string
    cause: string
    title: string
    note: string
    reportedByName: string
    reportedAt: string
    resolvedAt: string | null
    resolutionNote: string | null
  }>
  dataLinks: Array<{
    id: string
    entityKind: string
    entityId: string
    relationKind: string
    label: string
    modality: string | null
    pinnedVersionId: string | null
    pinnedVersionLabel: string | null
    latestVersionLabel: string | null
    hasNewerVersion: boolean
    sharedProjectCount: number
    linkedTaskIds: string[]
    note: string | null
  }>
  linkableAssets: Array<{ id: string; name: string; modality: string; versions: Array<{ id: string; label: string }> }>
  linkableSources: Array<{ id: string; name: string; status: string }>
  baselines: Array<{
    id: string
    version: number
    label: string
    status: 'draft' | 'approved' | 'superseded'
    weightMethod: 'approved_task_weight' | 'approved_effort' | 'equal_weight'
    approvedAt: string | null
    replacementReason: string | null
    baselineStartDate: string | null
    baselineEndDate: string | null
    taskSnapshots: Record<string, { taskId: string; title: string; plannedStartAt: string | null; plannedEndAt: string | null }>
    milestoneSnapshots: Array<{ milestoneId: string; title: string; dueAt: string }>
  }>
  approvedBaseline: PlanningBundleDTO['baselines'][number] | null
  controlDimensions: {
    executionProgress: {
      available: boolean
      weightMethod: string
      earnedWeight: number
      totalEligibleWeight: number
      measurableRatio: number | null
      measurableTaskCount: number
      missingWeightTaskCount: number
      postBaselineAdditionCount: number
      cancelledExcludedCount: number
      isPartialMeasurement: boolean
      summary: string
    }
    requirementCoverage: {
      available: boolean
      baselineRatio: number | null
      currentRatio: number | null
      totalElements: number
      coveredElements: number
    }
    outputReadiness: { total: number; ready: number; notReady: number; unknown: number }
    formalAcceptance: { applicable: boolean; state: string; recordCount: number }
    scheduleVariance: {
      state: string
      varianceWorkingDays: number | null
      baselineEnd: string | null
      currentEnd: string | null
      overdueCount: number
    }
  }
  deliverables: Array<{
    id: string
    title: string
    description: string
    ownerName: string
    plannedDate: string | null
    recipientKind: 'internal' | 'customer'
    recipientLabel: string
    pinnedVersionLabel: string | null
    readiness: 'ready' | 'not_ready' | 'partial_unknown'
    mandatoryUnmetCount: number
    mandatoryUnknownCount: number
    linkedDeliveryId: string | null
    conditions: Array<{
      id: string
      kind: string
      label: string
      status: 'met' | 'unmet' | 'unknown' | 'not_applicable'
      mandatory: boolean
      evidenceNote: string | null
    }>
  }>
  scopeChanges: Array<{
    id: string
    title: string
    proposedChange: string
    reason: string
    scheduleImpactDays: number | null
    effortImpactHours: number | null
    status: 'proposed' | 'approved' | 'rejected' | 'withdrawn'
    proposedByName: string
    decidedByName: string | null
    decisionNote: string | null
    createdAt: string
  }>
  events: Array<{
    id: string
    actorName: string
    action: string
    entityKind: string
    entityId: string
    summary: string
    previousValue?: string | null
    newValue?: string | null
    reason?: string | null
    createdAt: string
  }>
  archivePreflight: {
    activeTasksCount: number
    pendingReviewsCount: number
    pendingDecisionsCount: number
    openDeliverablesCount: number
    activeSchedulesCount: number
    linkedAssetsCount: number
    reusableOutputsCount: number
    openDependenciesCount: number
    hasWarnings: boolean
  }
  templates: ProjectTemplateDTO[]
}

const PLANNING_KEY_ROOT = IS_PROJECT_PREVIEW_BUILD ? 'projects-v2' : 'projects'

export const templatesQueryKey = () => [PLANNING_KEY_ROOT, 'templates'] as const

export const planningQueryKey = (projectId: string, windowDays = 7, windowStart?: string) =>
  [PLANNING_KEY_ROOT, 'planning', projectId, windowDays, windowStart ?? 'default'] as const

export function invalidatePlanningQueries(qc: QueryClient, projectId?: string) {
  invalidateProjectAndPersonalQueries(qc)
  if (projectId) {
    void qc.invalidateQueries({ queryKey: [PLANNING_KEY_ROOT, 'planning', projectId] })
  } else {
    void qc.invalidateQueries({ queryKey: [PLANNING_KEY_ROOT, 'planning'] })
  }
}

export const fetchProjectTemplates = () =>
  reqJson<{ items: ProjectTemplateDTO[] }>(pv('/templates'))

export const fetchPlanningBundle = (projectId: string, windowDays = 7, windowStart?: string) => {
  const qs = new URLSearchParams({ windowDays: String(windowDays) })
  if (windowStart) qs.set('windowStart', windowStart)
  return reqJson<PlanningBundleDTO>(pv(`/${encodeURIComponent(projectId)}/planning?${qs.toString()}`))
}

export const previewScheduleMove = (projectId: string, payload: { taskId: string; plannedStart: string; plannedEnd: string }) =>
  reqJson<{ shifts: ProposedShiftDTO[]; conflicts: ScheduleConflictDTO[] }>(
    pv(`/${encodeURIComponent(projectId)}/planning/schedule/preview`),
    { method: 'POST', body: JSON.stringify(payload) },
  )

export const commitScheduleMove = (projectId: string, taskId: string, payload: { plannedStart: string | null; plannedEnd: string | null; applyDownstreamShifts?: boolean }) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/schedule/${encodeURIComponent(taskId)}`), {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })

export const addProjectDependency = (projectId: string, payload: { predecessorTaskId: string; successorTaskId: string; type: 'FS' | 'SS' | 'FF'; lagWorkingDays: number; note?: string }) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/dependencies`), { method: 'POST', body: JSON.stringify(payload) })

export const removeProjectDependency = (projectId: string, dependencyId: string) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/dependencies/${encodeURIComponent(dependencyId)}`), { method: 'DELETE' })

export const createProjectMilestone = (projectId: string, payload: { title: string; dueAt: string; expectedOutput?: string; description?: string; requiredTaskIds?: string[] }) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/milestones`), { method: 'POST', body: JSON.stringify(payload) })

export const achieveProjectMilestone = (projectId: string, milestoneId: string, evidenceNote?: string) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/milestones/${encodeURIComponent(milestoneId)}/achieve`), {
    method: 'POST',
    body: JSON.stringify({ evidenceNote }),
  })

export const reassignResource = (projectId: string, payload: { taskId: string; newAssigneeUserId: string }) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/resources/reassign`), { method: 'POST', body: JSON.stringify(payload) })

export const createProjectRisk = (projectId: string, payload: Record<string, unknown>) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/risks`), { method: 'POST', body: JSON.stringify(payload) })

export const convertRiskToIssue = (projectId: string, riskId: string) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/risks/${encodeURIComponent(riskId)}/convert`), { method: 'POST' })

export const createProjectIssue = (projectId: string, payload: Record<string, unknown>) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/issues`), { method: 'POST', body: JSON.stringify(payload) })

export const updateIssueStatus = (projectId: string, issueId: string, status: string, note?: string) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/issues/${encodeURIComponent(issueId)}/status`), {
    method: 'POST',
    body: JSON.stringify({ status, note }),
  })

export const addTaskBlocker = (projectId: string, payload: { taskId: string; cause: string; title: string; note?: string }) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/blockers`), { method: 'POST', body: JSON.stringify(payload) })

export const resolveTaskBlocker = (projectId: string, blockerId: string, resolutionNote?: string) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/blockers/${encodeURIComponent(blockerId)}/resolve`), {
    method: 'POST',
    body: JSON.stringify({ resolutionNote }),
  })

export const addProjectDataLink = (projectId: string, payload: Record<string, unknown>) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/data-links`), { method: 'POST', body: JSON.stringify(payload) })

export const removeProjectDataLink = (projectId: string, linkId: string) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/data-links/${encodeURIComponent(linkId)}`), { method: 'DELETE' })

export const createProjectBaseline = (projectId: string, payload: { label: string; weightMethod: string; replacementReason?: string }) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/baselines`), { method: 'POST', body: JSON.stringify(payload) })

export const createProjectDeliverable = (projectId: string, payload: Record<string, unknown>) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/deliverables`), { method: 'POST', body: JSON.stringify(payload) })

export const updateDeliverableCondition = (projectId: string, deliverableId: string, conditionId: string, status: string, evidenceNote?: string) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/deliverables/${encodeURIComponent(deliverableId)}/conditions/${encodeURIComponent(conditionId)}`), {
    method: 'PATCH',
    body: JSON.stringify({ status, evidenceNote }),
  })

export const proposeScopeChange = (projectId: string, payload: Record<string, unknown>) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/scope-changes`), { method: 'POST', body: JSON.stringify(payload) })

export const decideScopeChange = (projectId: string, proposalId: string, decision: string, decisionNote?: string) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/scope-changes/${encodeURIComponent(proposalId)}/decide`), {
    method: 'POST',
    body: JSON.stringify({ decision, decisionNote }),
  })

export const updateProjectLifecycle = (projectId: string, status: string, reason?: string) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/lifecycle`), { method: 'POST', body: JSON.stringify({ status, reason }) })

export const saveProjectAsTemplate = (projectId: string, payload: { name: string; description?: string; scope: 'org' | 'personal' }) =>
  reqJson(pv(`/${encodeURIComponent(projectId)}/planning/save-template`), { method: 'POST', body: JSON.stringify(payload) })
