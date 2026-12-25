import type {
  DataTaskType,
  Project,
  ProjectExtendedMeta,
  ProjectPhase,
  SimulationState,
  Task,
  TaskCriterion,
  TaskEntityKind,
  TaskEntityReference,
  TaskProjectMeta,
  TaskRelationKind,
  TaskStatus,
  TaskWorkflowMeta,
  WorkPackage,
} from '../domain/types'
import { canMutateProject, canViewProject, resolveActivePersona } from '../permissions/access'
import type { CommandResult } from './index'
import { instantiateTemplateIntoProject } from './planning'

let fp5Seq = 1200
function nextId(prefix: string): string {
  fp5Seq += 1
  return `${prefix}-fp5-${fp5Seq}`
}

function logActivity(
  state: SimulationState,
  actorId: string,
  action: string,
  entityKind: string,
  entityId: string,
  summary: string,
) {
  state.world.activityEvents.unshift({
    id: nextId('act'),
    actorId,
    action,
    entityKind,
    entityId,
    audience: 'internal',
    customerOrgId: null,
    summary,
    createdAt: state.world.simulationNow,
  })
}

function pushNotification(
  state: SimulationState,
  params: {
    kind: SimulationState['world']['notifications'][number]['kind']
    groupKey: string
    title: string
    summary: string
    entityKind: string
    entityId: string
    targetRoute: string
    recipientUserIds: string[]
    severity?: 'info' | 'warning' | 'critical'
  },
) {
  const unique = [...new Set(params.recipientUserIds)].filter(Boolean)
  if (unique.length === 0) return
  state.world.notifications.unshift({
    id: nextId('ntf'),
    kind: params.kind,
    groupKey: params.groupKey,
    title: params.title,
    summary: params.summary,
    entityKind: params.entityKind,
    entityId: params.entityId,
    targetRoute: params.targetRoute,
    recipientUserIds: unique,
    customerOrgId: null,
    audience: 'internal',
    severity: params.severity ?? 'info',
    createdAt: state.world.simulationNow,
    readByUserIds: [],
  })
}

function getOrCreateWorkflowMeta(state: SimulationState, task: Task): TaskWorkflowMeta {
  let meta = state.world.taskWorkflowMeta.find((m) => m.taskId === task.id)
  if (!meta) {
    meta = {
      taskId: task.id,
      workType: 'task',
      description: '',
      reviewerUserId: 'usr-22',
      acceptanceCriteria: [],
      isDateOnly: true,
      blockerState: 'none',
      blockerNote: null,
      blockerReportedByUserId: null,
      blockerResponseNote: null,
      correctionNote: null,
      requiresEvidence: false,
      evidenceNote: null,
      relatedSourceId: null,
    }
    state.world.taskWorkflowMeta.push(meta)
  }
  return meta
}

function getOrCreateProjectMeta(state: SimulationState, proj: Project): ProjectExtendedMeta {
  let meta = state.world.projectMeta.find((m) => m.projectId === proj.id)
  if (!meta) {
    meta = {
      projectId: proj.id,
      code: proj.id.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 4) || 'PRJ',
      purpose: proj.description,
      priority: 'medium',
      startDate: proj.createdAt,
      dataDomains: [],
      status: 'active',
      archivedAt: null,
      updatedAt: state.world.simulationNow,
      primaryOutputSummary: '',
      requiresReviewerForCompletion: proj.type === 'customer',
    }
    state.world.projectMeta.push(meta)
  }
  return meta
}

function getOrCreateTaskProjectMeta(state: SimulationState, task: Task, proj: Project): TaskProjectMeta {
  let meta = state.world.taskProjectMeta.find((m) => m.taskId === task.id)
  if (!meta) {
    const pMeta = getOrCreateProjectMeta(state, proj)
    const count = state.world.tasks.filter((t) => t.projectId === proj.id).length
    meta = {
      taskId: task.id,
      code: `${pMeta.code}-${String(count).padStart(3, '0')}`,
      phaseId: null,
      workPackageId: null,
      parentTaskId: null,
      sortOrder: count * 10,
      taskType: 'cleaning_normalization',
      collaboratorIds: [],
      teamId: proj.leadTeamId,
      plannedStartAt: null,
      estimatedHours: null,
      previousStatusBeforeBlock: null,
      criteria: [],
      cancellationReason: null,
      isExecutionDriven: false,
      linkedQualityIssueId: null,
      updatedAt: state.world.simulationNow,
      archivedAt: null,
    }
    state.world.taskProjectMeta.push(meta)
  }
  return meta
}

function wouldCreateSubtaskCycle(state: SimulationState, taskId: string, newParentId: string): boolean {
  if (taskId === newParentId) return true
  const tpmByTask = new Map(state.world.taskProjectMeta.map((m) => [m.taskId, m]))
  const visited = new Set<string>([taskId])
  let cur: string | null = newParentId
  while (cur) {
    if (visited.has(cur)) return true
    visited.add(cur)
    cur = tpmByTask.get(cur)?.parentTaskId ?? null
  }
  return false
}

function getSubtaskDepth(state: SimulationState, parentTaskId: string): number {
  const tpmByTask = new Map(state.world.taskProjectMeta.map((m) => [m.taskId, m]))
  let depth = 1
  let cur: string | null = tpmByTask.get(parentTaskId)?.parentTaskId ?? null
  while (cur && depth < 10) {
    depth += 1
    cur = tpmByTask.get(cur)?.parentTaskId ?? null
  }
  return depth
}

/* ---------- Project CRUD ---------- */

export interface CreateProjectV2Input {
  name: string
  workspaceId: string
  type: Project['type']
  code?: string
  purpose?: string
  description?: string
  managerUserId?: string
  teamIds?: string[]
  customerOrgId?: string | null
  priority?: ProjectExtendedMeta['priority']
  startDate?: string | null
  targetEndAt?: string | null
  dataDomains?: string[]
  initialMemberIds?: string[]
  assetIds?: string[]
  primaryOutputSummary?: string
  requiresReviewerForCompletion?: boolean
  templateId?: string | null
  isContinuous?: boolean
  cadenceLabel?: string | null
}

export function createProjectV2Command(
  state: SimulationState,
  input: CreateProjectV2Input,
): CommandResult<Project> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (ctx.isInactive || ctx.isExternal || ctx.isReadOnly) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }
  if (!ctx.isOrgAdmin && !ctx.user.permissions.includes('project:create')) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }
  const name = input.name.trim()
  if (!name) return { ok: false, status: 422, error: 'name_required', state }

  const ws = state.world.workspaces.find((w) => w.id === input.workspaceId)
  if (!ws) return { ok: false, status: 404, error: 'workspace_not_found', state }

  const managerId = input.managerUserId && state.world.internalUsers.some((u) => u.id === input.managerUserId)
    ? input.managerUserId
    : ctx.user.id
  const validTeamIds = (input.teamIds ?? [])
    .filter((tid) => state.world.teams.some((t) => t.id === tid))
  const teamIds = validTeamIds.length ? validTeamIds : (ctx.user.teamIds.length ? [...ctx.user.teamIds] : ['team-eng'])
  const validMembers = (input.initialMemberIds ?? []).filter((uid) => state.world.internalUsers.some((u) => u.id === uid))
  const memberUserIds = [...new Set([managerId, ctx.user.id, ...validMembers])]
  const validAssets = (input.assetIds ?? []).filter((aid) => state.world.assets.some((a) => a.id === aid))

  const id = nextId('proj')
  const rawCode = (input.code?.trim() || name.replace(/[^A-Za-z0-9]/g, '').slice(0, 3) || `P${state.world.projects.length + 1}`).toUpperCase()

  const created: Project = {
    id,
    workspaceId: input.workspaceId,
    name,
    description: input.description?.trim() ?? '',
    type: input.type,
    phase: 'discovery',
    executionStatus: 'planning',
    scheduleStatus: input.targetEndAt ? 'on_track' : 'unavailable',
    acceptanceStatus: input.type === 'customer' ? 'awaiting' : 'not_applicable',
    customerOrgId: input.customerOrgId ?? null,
    leadTeamId: teamIds[0],
    teamIds,
    managerUserId: managerId,
    memberUserIds,
    assetIds: validAssets,
    sourceIds: [],
    requirementIds: [],
    milestoneIds: [],
    riskNotes: [],
    blockerNotes: [],
    internalCostEstimate: 0,
    createdAt: state.world.simulationNow,
    targetEndAt: input.isContinuous ? null : (input.targetEndAt ?? null),
  }
  state.world.projects.push(created)
  state.world.projectMeta.push({
    projectId: id,
    code: rawCode,
    purpose: input.purpose?.trim() || created.description || name,
    priority: input.priority ?? 'medium',
    startDate: input.startDate ?? state.world.simulationNow,
    dataDomains: (input.dataDomains ?? []).map((d) => d.trim()).filter(Boolean),
    status: 'active',
    lifecycleStatus: input.templateId && input.templateId !== 'tpl-empty' ? 'planning' : 'draft',
    templateId: input.templateId ?? 'tpl-empty',
    isContinuous: Boolean(input.isContinuous),
    cadenceLabel: input.isContinuous ? (input.cadenceLabel?.trim() || 'دوره‌ای') : null,
    defaultWeightMethod: 'approved_task_weight',
    archivedAt: null,
    updatedAt: state.world.simulationNow,
    primaryOutputSummary: input.primaryOutputSummary?.trim() ?? '',
    requiresReviewerForCompletion: input.requiresReviewerForCompletion ?? input.type === 'customer',
  })

  // Apply template ONLY if user explicitly picked a non-empty template (mandatory correction 3.1)
  if (input.templateId && input.templateId !== 'tpl-empty') {
    instantiateTemplateIntoProject(state, id, input.templateId, ctx.user.id)
  }

  for (const uid of memberUserIds) {
    const u = state.world.internalUsers.find((user) => user.id === uid)
    if (u && !u.projectIds.includes(id)) u.projectIds.push(id)
  }

  state.dirty = true
  logActivity(state, ctx.user.id, 'project.created', 'project', id, `پروژه «${name}» (${rawCode}) ایجاد شد.`)
  return { ok: true, status: 201, data: created, state }
}

export function updateProjectV2Command(
  state: SimulationState,
  projectId: string,
  input: Partial<CreateProjectV2Input> & {
    executionStatus?: Project['executionStatus']
    scheduleStatus?: Project['scheduleStatus']
    status?: 'active' | 'archived'
  },
): CommandResult<Project> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  const proj = state.world.projects.find((p) => p.id === projectId)
  if (!proj) return { ok: false, status: 404, error: 'project_not_found', state }
  if (!canMutateProject(ctx, proj)) return { ok: false, status: 403, error: 'forbidden', state }

  const meta = getOrCreateProjectMeta(state, proj)
  if (input.name !== undefined) {
    const trimmed = input.name.trim()
    if (!trimmed) return { ok: false, status: 422, error: 'name_required', state }
    proj.name = trimmed
  }
  if (input.description !== undefined) proj.description = input.description.trim()
  if (input.type !== undefined) proj.type = input.type
  if (input.executionStatus !== undefined) proj.executionStatus = input.executionStatus
  if (input.scheduleStatus !== undefined) proj.scheduleStatus = input.scheduleStatus
  if (input.targetEndAt !== undefined) proj.targetEndAt = input.targetEndAt
  if (input.customerOrgId !== undefined) proj.customerOrgId = input.customerOrgId
  if (input.managerUserId && state.world.internalUsers.some((u) => u.id === input.managerUserId)) {
    proj.managerUserId = input.managerUserId
    if (!proj.memberUserIds.includes(input.managerUserId)) proj.memberUserIds.push(input.managerUserId)
  }
  if (input.teamIds) {
    const valid = input.teamIds.filter((tid) => state.world.teams.some((t) => t.id === tid))
    if (valid.length > 0) {
      proj.teamIds = valid
      proj.leadTeamId = valid[0]
    }
  }
  if (input.code !== undefined && input.code.trim()) meta.code = input.code.trim().toUpperCase().slice(0, 8)
  if (input.purpose !== undefined) meta.purpose = input.purpose.trim()
  if (input.priority !== undefined) meta.priority = input.priority
  if (input.startDate !== undefined) meta.startDate = input.startDate
  if (input.dataDomains !== undefined) meta.dataDomains = input.dataDomains.map((d) => d.trim()).filter(Boolean)
  if (input.primaryOutputSummary !== undefined) meta.primaryOutputSummary = input.primaryOutputSummary.trim()
  if (input.requiresReviewerForCompletion !== undefined) {
    meta.requiresReviewerForCompletion = input.requiresReviewerForCompletion
  }
  if (input.status === 'archived') {
    meta.status = 'archived'
    meta.archivedAt = state.world.simulationNow
  } else if (input.status === 'active') {
    meta.status = 'active'
    meta.archivedAt = null
  }
  meta.updatedAt = state.world.simulationNow
  state.dirty = true
  logActivity(state, ctx.user.id, 'project.updated', 'project', proj.id, `مشخصات پروژه «${proj.name}» به‌روزرسانی شد.`)
  return { ok: true, status: 200, data: proj, state }
}

/* ---------- WBS Commands (Phases & Work Packages) ---------- */

export function createPhaseCommand(
  state: SimulationState,
  projectId: string,
  input: { title: string; description?: string },
): CommandResult<ProjectPhase> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  const proj = state.world.projects.find((p) => p.id === projectId)
  if (!proj) return { ok: false, status: 404, error: 'project_not_found', state }
  if (!canMutateProject(ctx, proj)) return { ok: false, status: 403, error: 'forbidden', state }
  const title = input.title.trim()
  if (!title) return { ok: false, status: 422, error: 'title_required', state }

  const existing = state.world.projectPhases.filter((p) => p.projectId === projectId && !p.archivedAt)
  const created: ProjectPhase = {
    id: nextId('ph'),
    projectId,
    title,
    description: input.description?.trim() ?? '',
    sortOrder: existing.length * 10,
    archivedAt: null,
    createdAt: state.world.simulationNow,
  }
  state.world.projectPhases.push(created)
  state.dirty = true
  logActivity(state, ctx.user.id, 'phase.created', 'phase', created.id, `فاز «${title}» در پروژه «${proj.name}» ایجاد شد.`)
  return { ok: true, status: 201, data: created, state }
}

export function updatePhaseCommand(
  state: SimulationState,
  phaseId: string,
  input: { title?: string; description?: string; sortOrder?: number },
): CommandResult<ProjectPhase> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  const phase = state.world.projectPhases.find((p) => p.id === phaseId)
  if (!phase) return { ok: false, status: 404, error: 'phase_not_found', state }
  const proj = state.world.projects.find((p) => p.id === phase.projectId)
  if (!proj || !canMutateProject(ctx, proj)) return { ok: false, status: 403, error: 'forbidden', state }
  if (input.title !== undefined) {
    if (!input.title.trim()) return { ok: false, status: 422, error: 'title_required', state }
    phase.title = input.title.trim()
  }
  if (input.description !== undefined) phase.description = input.description.trim()
  if (input.sortOrder !== undefined) phase.sortOrder = input.sortOrder
  state.dirty = true
  return { ok: true, status: 200, data: phase, state }
}

export function archivePhaseCommand(
  state: SimulationState,
  phaseId: string,
  reassignToPhaseId?: string | null,
): CommandResult<{ id: string }> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  const phase = state.world.projectPhases.find((p) => p.id === phaseId)
  if (!phase) return { ok: false, status: 404, error: 'phase_not_found', state }
  const proj = state.world.projects.find((p) => p.id === phase.projectId)
  if (!proj || !canMutateProject(ctx, proj)) return { ok: false, status: 403, error: 'forbidden', state }

  const linkedWps = state.world.workPackages.filter((w) => w.phaseId === phaseId && !w.archivedAt)
  const linkedTasks = state.world.taskProjectMeta.filter((m) => m.phaseId === phaseId && !m.archivedAt)
  if ((linkedWps.length > 0 || linkedTasks.length > 0) && reassignToPhaseId === undefined) {
    return { ok: false, status: 409, error: 'phase_not_empty', state }
  }
  if (reassignToPhaseId) {
    const target = state.world.projectPhases.find((p) => p.id === reassignToPhaseId && p.projectId === proj.id && p.id !== phaseId)
    if (!target) return { ok: false, status: 422, error: 'invalid_target_phase', state }
  }
  for (const wp of linkedWps) wp.phaseId = reassignToPhaseId ?? null
  for (const tpm of linkedTasks) tpm.phaseId = reassignToPhaseId ?? null
  phase.archivedAt = state.world.simulationNow
  state.dirty = true
  logActivity(state, ctx.user.id, 'phase.archived', 'phase', phaseId, `فاز «${phase.title}» آرشیو شد.`)
  return { ok: true, status: 200, data: { id: phaseId }, state }
}

export function createWorkPackageCommand(
  state: SimulationState,
  projectId: string,
  input: { title: string; description?: string; phaseId?: string | null },
): CommandResult<WorkPackage> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  const proj = state.world.projects.find((p) => p.id === projectId)
  if (!proj) return { ok: false, status: 404, error: 'project_not_found', state }
  if (!canMutateProject(ctx, proj)) return { ok: false, status: 403, error: 'forbidden', state }
  const title = input.title.trim()
  if (!title) return { ok: false, status: 422, error: 'title_required', state }
  if (input.phaseId && !state.world.projectPhases.some((p) => p.id === input.phaseId && p.projectId === projectId)) {
    return { ok: false, status: 422, error: 'invalid_phase', state }
  }
  const existing = state.world.workPackages.filter((w) => w.projectId === projectId && !w.archivedAt)
  const created: WorkPackage = {
    id: nextId('wp'),
    projectId,
    phaseId: input.phaseId ?? null,
    title,
    description: input.description?.trim() ?? '',
    sortOrder: existing.length * 10,
    archivedAt: null,
    createdAt: state.world.simulationNow,
  }
  state.world.workPackages.push(created)
  state.dirty = true
  logActivity(state, ctx.user.id, 'work_package.created', 'work_package', created.id, `بسته کاری «${title}» ایجاد شد.`)
  return { ok: true, status: 201, data: created, state }
}

export function archiveWorkPackageCommand(
  state: SimulationState,
  wpId: string,
  reassignToWpId?: string | null,
): CommandResult<{ id: string }> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  const wp = state.world.workPackages.find((w) => w.id === wpId)
  if (!wp) return { ok: false, status: 404, error: 'work_package_not_found', state }
  const proj = state.world.projects.find((p) => p.id === wp.projectId)
  if (!proj || !canMutateProject(ctx, proj)) return { ok: false, status: 403, error: 'forbidden', state }

  const linkedTasks = state.world.taskProjectMeta.filter((m) => m.workPackageId === wpId && !m.archivedAt)
  if (linkedTasks.length > 0 && reassignToWpId === undefined) {
    return { ok: false, status: 409, error: 'work_package_not_empty', state }
  }
  if (reassignToWpId) {
    const target = state.world.workPackages.find((w) => w.id === reassignToWpId && w.projectId === proj.id && w.id !== wpId)
    if (!target) return { ok: false, status: 422, error: 'invalid_target_work_package', state }
  }
  for (const tpm of linkedTasks) tpm.workPackageId = reassignToWpId ?? null
  wp.archivedAt = state.world.simulationNow
  state.dirty = true
  logActivity(state, ctx.user.id, 'work_package.archived', 'work_package', wpId, `بسته کاری «${wp.title}» آرشیو شد.`)
  return { ok: true, status: 200, data: { id: wpId }, state }
}

/* ---------- Unified Task CRUD & Lifecycle ---------- */

export interface CreateProjectTaskInput {
  title: string
  description?: string
  status?: TaskStatus
  priority?: Task['priority']
  taskType?: DataTaskType
  phaseId?: string | null
  workPackageId?: string | null
  parentTaskId?: string | null
  assigneeIds?: string[]
  reviewerUserId?: string | null
  teamId?: string | null
  dueAt?: string | null
  plannedStartAt?: string | null
  estimatedHours?: number | null
  requiresEvidence?: boolean
}

export function createProjectTaskCommand(
  state: SimulationState,
  projectId: string,
  input: CreateProjectTaskInput,
): CommandResult<Task> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  const proj = state.world.projects.find((p) => p.id === projectId)
  if (!proj) return { ok: false, status: 404, error: 'project_not_found', state }
  if (!canMutateProject(ctx, proj)) return { ok: false, status: 403, error: 'forbidden', state }

  const title = input.title.trim()
  if (!title) return { ok: false, status: 422, error: 'title_required', state }

  if (input.phaseId && !state.world.projectPhases.some((p) => p.id === input.phaseId && p.projectId === projectId)) {
    return { ok: false, status: 422, error: 'invalid_phase', state }
  }
  if (input.workPackageId && !state.world.workPackages.some((w) => w.id === input.workPackageId && w.projectId === projectId)) {
    return { ok: false, status: 422, error: 'invalid_work_package', state }
  }
  if (input.parentTaskId) {
    const parent = state.world.tasks.find((t) => t.id === input.parentTaskId)
    if (!parent || parent.projectId !== projectId) {
      return { ok: false, status: 422, error: 'invalid_parent_task', state }
    }
    if (getSubtaskDepth(state, input.parentTaskId) >= 2) {
      return { ok: false, status: 422, error: 'max_nesting_depth', state }
    }
  }

  const id = nextId('tsk')
  const pMeta = getOrCreateProjectMeta(state, proj)
  const existingCount = state.world.tasks.filter((t) => t.projectId === projectId).length
  const code = `${pMeta.code}-${String(existingCount + 1).padStart(3, '0')}`
  const assigneeIds = (input.assigneeIds ?? []).filter((uid) => state.world.internalUsers.some((u) => u.id === uid))
  const status: TaskStatus = input.status ?? 'backlog'

  const task: Task = {
    id,
    projectId,
    title,
    status,
    weight: 1,
    priority: input.priority ?? 'medium',
    assigneeIds,
    dependsOnTaskIds: [],
    assetIds: [],
    requirementIds: [],
    dueAt: input.dueAt ?? null,
    createdAt: state.world.simulationNow,
    completedAt: status === 'completed' ? state.world.simulationNow : null,
    isInternalOnly: true,
  }
  state.world.tasks.push(task)

  state.world.taskWorkflowMeta.push({
    taskId: id,
    workType: 'task',
    description: input.description?.trim() ?? '',
    reviewerUserId: input.reviewerUserId ?? 'usr-22',
    acceptanceCriteria: [],
    isDateOnly: true,
    blockerState: status === 'blocked' ? 'open' : 'none',
    blockerNote: null,
    blockerReportedByUserId: null,
    blockerResponseNote: null,
    correctionNote: null,
    requiresEvidence: Boolean(input.requiresEvidence),
    evidenceNote: null,
    relatedSourceId: null,
  })

  state.world.taskProjectMeta.push({
    taskId: id,
    code,
    phaseId: input.phaseId ?? null,
    workPackageId: input.workPackageId ?? null,
    parentTaskId: input.parentTaskId ?? null,
    sortOrder: (existingCount + 1) * 10,
    taskType: input.taskType ?? 'cleaning_normalization',
    collaboratorIds: [],
    teamId: input.teamId ?? proj.leadTeamId,
    plannedStartAt: input.plannedStartAt ?? null,
    estimatedHours: input.estimatedHours === undefined ? null : input.estimatedHours,
    previousStatusBeforeBlock: status === 'blocked' ? 'in_progress' : null,
    criteria: [],
    cancellationReason: null,
    isExecutionDriven: false,
    linkedQualityIssueId: null,
    updatedAt: state.world.simulationNow,
    archivedAt: null,
  })

  if (assigneeIds.length > 0) {
    pushNotification(state, {
      kind: 'assignment_changed',
      groupKey: `assign:${id}`,
      title: 'فعالیت جدید به شما محول شد',
      summary: `${code} — ${title} (${proj.name})`,
      entityKind: 'task',
      entityId: id,
      targetRoute: `/my-work?inspect=${id}`,
      recipientUserIds: assigneeIds.filter((uid) => uid !== ctx.user.id),
    })
  }

  state.dirty = true
  logActivity(state, ctx.user.id, 'task.created', 'task', id, `فعالیت «${title}» (${code}) ایجاد شد.`)
  return { ok: true, status: 201, data: task, state }
}

export interface UpdateProjectTaskInput {
  title?: string
  description?: string
  priority?: Task['priority']
  taskType?: DataTaskType
  phaseId?: string | null
  workPackageId?: string | null
  parentTaskId?: string | null
  sortOrder?: number
  assigneeIds?: string[]
  reviewerUserId?: string | null
  teamId?: string | null
  dueAt?: string | null
  plannedStartAt?: string | null
  estimatedHours?: number | null
  requiresEvidence?: boolean
  evidenceNote?: string | null
  criteria?: TaskCriterion[]
}

export function updateProjectTaskCommand(
  state: SimulationState,
  taskId: string,
  input: UpdateProjectTaskInput,
): CommandResult<Task> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (ctx.isExternal || ctx.isInactive || ctx.isReadOnly) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }
  const task = state.world.tasks.find((t) => t.id === taskId)
  if (!task) return { ok: false, status: 404, error: 'task_not_found', state }
  const proj = state.world.projects.find((p) => p.id === task.projectId)
  if (!proj || !canViewProject(ctx, proj)) return { ok: false, status: 403, error: 'forbidden', state }

  const isAssignee = task.assigneeIds.includes(ctx.user.id)
  if (!canMutateProject(ctx, proj) && !isAssignee) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }

  const wf = getOrCreateWorkflowMeta(state, task)
  const tpm = getOrCreateTaskProjectMeta(state, task, proj)

  if (input.title !== undefined) {
    const trimmed = input.title.trim()
    if (!trimmed) return { ok: false, status: 422, error: 'title_required', state }
    task.title = trimmed
  }
  if (input.description !== undefined) wf.description = input.description.trim()
  if (input.priority !== undefined) task.priority = input.priority
  if (input.taskType !== undefined) tpm.taskType = input.taskType
  if (input.phaseId !== undefined) {
    if (input.phaseId && !state.world.projectPhases.some((p) => p.id === input.phaseId && p.projectId === proj.id)) {
      return { ok: false, status: 422, error: 'invalid_phase', state }
    }
    tpm.phaseId = input.phaseId
  }
  if (input.workPackageId !== undefined) {
    if (input.workPackageId && !state.world.workPackages.some((w) => w.id === input.workPackageId && w.projectId === proj.id)) {
      return { ok: false, status: 422, error: 'invalid_work_package', state }
    }
    tpm.workPackageId = input.workPackageId
  }
  if (input.parentTaskId !== undefined) {
    if (input.parentTaskId !== null) {
      if (wouldCreateSubtaskCycle(state, task.id, input.parentTaskId)) {
        return { ok: false, status: 422, error: 'circular_hierarchy', state }
      }
      const parent = state.world.tasks.find((t) => t.id === input.parentTaskId)
      if (!parent || parent.projectId !== proj.id) {
        return { ok: false, status: 422, error: 'invalid_parent_task', state }
      }
      if (getSubtaskDepth(state, input.parentTaskId) >= 2) {
        return { ok: false, status: 422, error: 'max_nesting_depth', state }
      }
    }
    tpm.parentTaskId = input.parentTaskId
  }
  if (input.sortOrder !== undefined) tpm.sortOrder = input.sortOrder
  if (input.assigneeIds !== undefined) {
    const valid = input.assigneeIds.filter((uid) => state.world.internalUsers.some((u) => u.id === uid))
    const prev = task.assigneeIds.join(',')
    const next = valid.join(',')
    task.assigneeIds = valid
    if (prev !== next) {
      const added = valid.filter((uid) => !prev.split(',').includes(uid) && uid !== ctx.user.id)
      pushNotification(state, {
        kind: 'assignment_changed',
        groupKey: `reassign:${task.id}`,
        title: 'تغییر مسئولیت فعالیت',
        summary: `${tpm.code} — ${task.title}`,
        entityKind: 'task',
        entityId: task.id,
        targetRoute: `/my-work?inspect=${task.id}`,
        recipientUserIds: added,
      })
      logActivity(state, ctx.user.id, 'task.reassigned', 'task', task.id, `مسئولیت «${task.title}» تغییر یافت.`)
    }
  }
  if (input.reviewerUserId !== undefined) wf.reviewerUserId = input.reviewerUserId
  if (input.teamId !== undefined) tpm.teamId = input.teamId
  if (input.dueAt !== undefined) task.dueAt = input.dueAt
  if (input.plannedStartAt !== undefined) tpm.plannedStartAt = input.plannedStartAt
  if (input.estimatedHours !== undefined) tpm.estimatedHours = input.estimatedHours
  if (input.requiresEvidence !== undefined) wf.requiresEvidence = input.requiresEvidence
  if (input.evidenceNote !== undefined) wf.evidenceNote = input.evidenceNote
  if (input.criteria !== undefined) {
    tpm.criteria = input.criteria
    wf.acceptanceCriteria = input.criteria.map((c) => c.label)
  }
  tpm.updatedAt = state.world.simulationNow
  state.dirty = true
  return { ok: true, status: 200, data: task, state }
}

export function transitionTaskStatusCommand(
  state: SimulationState,
  taskId: string,
  nextStatus: TaskStatus,
  options?: { note?: string; evidenceNote?: string; targetSortOrder?: number },
): CommandResult<Task> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (ctx.isExternal || ctx.isInactive || ctx.isReadOnly) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }
  const task = state.world.tasks.find((t) => t.id === taskId)
  if (!task) return { ok: false, status: 404, error: 'task_not_found', state }
  const proj = state.world.projects.find((p) => p.id === task.projectId)
  if (!proj || !canViewProject(ctx, proj)) return { ok: false, status: 403, error: 'forbidden', state }

  const wf = getOrCreateWorkflowMeta(state, task)
  const tpm = getOrCreateTaskProjectMeta(state, task, proj)
  const pMeta = getOrCreateProjectMeta(state, proj)

  const isManager = ctx.isOrgAdmin || proj.managerUserId === ctx.user.id
  const isAssignee = task.assigneeIds.includes(ctx.user.id)
  const isReviewer = wf.reviewerUserId === ctx.user.id || ctx.personas.includes('R12')

  if (!isManager && !isAssignee && !isReviewer) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }

  if (options?.targetSortOrder !== undefined) {
    tpm.sortOrder = options.targetSortOrder
  }
  if (task.status === nextStatus) {
    tpm.updatedAt = state.world.simulationNow
    state.dirty = true
    return { ok: true, status: 200, data: task, state }
  }

  // Reopen completed requires manager/admin
  if (task.status === 'completed' && !isManager) {
    return { ok: false, status: 403, error: 'reopen_requires_manager', state }
  }
  // Cancelled stays cancelled unless authorized manager restores to backlog
  if (task.status === 'cancelled' && (!isManager || nextStatus !== 'backlog')) {
    return { ok: false, status: 422, error: 'cancelled_task_locked', state }
  }

  // Blocker transitions preserve underlying workflow state
  if (nextStatus === 'blocked') {
    const note = options?.note?.trim() ?? ''
    if (!note) return { ok: false, status: 422, error: 'blocker_note_required', state }
    tpm.previousStatusBeforeBlock = task.status
    task.status = 'blocked'
    wf.blockerState = 'open'
    wf.blockerNote = note
    wf.blockerReportedByUserId = ctx.user.id
    tpm.updatedAt = state.world.simulationNow
    state.dirty = true
    logActivity(state, ctx.user.id, 'task.blocked', 'task', task.id, `مسدودیت روی «${task.title}»: ${note}`)
    return { ok: true, status: 200, data: task, state }
  }

  // Completing a task checks all data-engineering invariants
  if (nextStatus === 'completed') {
    if (tpm.isExecutionDriven) {
      return { ok: false, status: 422, error: 'execution_driven_task', state }
    }
    if (pMeta.requiresReviewerForCompletion && task.status !== 'in_review' && !isManager) {
      return { ok: false, status: 422, error: 'review_required', state }
    }
    if (task.status === 'in_review' && !isReviewer && !isManager) {
      return { ok: false, status: 403, error: 'reviewer_only', state }
    }
    const incompleteMandatory = tpm.criteria.some((c) => c.mandatory && !c.done)
    if (incompleteMandatory) {
      return { ok: false, status: 422, error: 'mandatory_criteria_incomplete', state }
    }
    const evidence = options?.evidenceNote?.trim() || wf.evidenceNote?.trim() || ''
    if (wf.requiresEvidence && !evidence) {
      return { ok: false, status: 422, error: 'evidence_required', state }
    }
    if (tpm.linkedQualityIssueId) {
      const q = state.world.qualityIssues.find((issue) => issue.id === tpm.linkedQualityIssueId)
      if (q && q.status === 'open') {
        return { ok: false, status: 422, error: 'open_quality_issue', state }
      }
    }
    const openSubtasks = state.world.tasks.filter((child) => {
      const cm = state.world.taskProjectMeta.find((m) => m.taskId === child.id)
      return cm?.parentTaskId === task.id && child.status !== 'completed' && child.status !== 'cancelled'
    })
    if (openSubtasks.length > 0) {
      return { ok: false, status: 422, error: 'incomplete_subtasks', state }
    }
    if (evidence) wf.evidenceNote = evidence
    task.completedAt = state.world.simulationNow
  } else {
    task.completedAt = null
  }

  if (nextStatus === 'in_review') {
    const evidence = options?.evidenceNote?.trim() || wf.evidenceNote?.trim() || ''
    if (wf.requiresEvidence && !evidence) {
      return { ok: false, status: 422, error: 'evidence_required', state }
    }
    if (evidence) wf.evidenceNote = evidence
    pushNotification(state, {
      kind: 'review_requested',
      groupKey: `review:${task.id}`,
      title: 'بازبینی فعالیت منتظر نظر شماست',
      summary: `${tpm.code} — ${task.title}`,
      entityKind: 'task',
      entityId: task.id,
      targetRoute: `/my-work?inspect=${task.id}`,
      recipientUserIds: [wf.reviewerUserId ?? proj.managerUserId],
    })
  }

  if (nextStatus === 'cancelled') {
    if (!isManager) return { ok: false, status: 403, error: 'forbidden', state }
    tpm.cancellationReason = options?.note?.trim() || 'لغو توسط مدیر پروژه.'
  } else if (task.status === 'cancelled' && nextStatus === 'backlog') {
    tpm.cancellationReason = null
  }

  if (wf.blockerState === 'open') {
    wf.blockerState = 'resolved'
    wf.blockerResponseNote = options?.note?.trim() || 'مانع برطرف شد.'
    tpm.previousStatusBeforeBlock = null
  }

  task.status = nextStatus
  tpm.updatedAt = state.world.simulationNow
  state.dirty = true
  logActivity(state, ctx.user.id, 'task.status_changed', 'task', task.id, `وضعیت «${task.title}» به ${nextStatus} تغییر یافت.`)
  return { ok: true, status: 200, data: task, state }
}

export function resolveTaskBlockerCommand(
  state: SimulationState,
  taskId: string,
  note?: string,
): CommandResult<Task> {
  const task = state.world.tasks.find((t) => t.id === taskId)
  if (!task) return { ok: false, status: 404, error: 'task_not_found', state }
  const tpm = state.world.taskProjectMeta.find((m) => m.taskId === taskId)
  const restoreStatus: TaskStatus = tpm?.previousStatusBeforeBlock && tpm.previousStatusBeforeBlock !== 'blocked'
    ? tpm.previousStatusBeforeBlock
    : 'in_progress'
  return transitionTaskStatusCommand(state, taskId, restoreStatus, { note })
}

export function reorderTasksCommand(
  state: SimulationState,
  projectId: string,
  orderedTaskIds: string[],
): CommandResult<{ count: number }> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  const proj = state.world.projects.find((p) => p.id === projectId)
  if (!proj || !canMutateProject(ctx, proj)) return { ok: false, status: 403, error: 'forbidden', state }

  let updated = 0
  orderedTaskIds.forEach((tid, idx) => {
    const task = state.world.tasks.find((t) => t.id === tid && t.projectId === projectId)
    if (!task) return
    const tpm = getOrCreateTaskProjectMeta(state, task, proj)
    tpm.sortOrder = (idx + 1) * 10
    tpm.updatedAt = state.world.simulationNow
    updated += 1
  })
  state.dirty = true
  return { ok: true, status: 200, data: { count: updated }, state }
}

export function bulkUpdateTasksCommand(
  state: SimulationState,
  taskIds: string[],
  action:
    | { kind: 'status'; status: TaskStatus; note?: string }
    | { kind: 'priority'; priority: Task['priority'] }
    | { kind: 'assign'; assigneeIds: string[] }
    | { kind: 'move_group'; phaseId?: string | null; workPackageId?: string | null },
): CommandResult<{ succeeded: string[]; rejected: Array<{ taskId: string; reason: string }> }> {
  const succeeded: string[] = []
  const rejected: Array<{ taskId: string; reason: string }> = []

  for (const taskId of taskIds) {
    let res: CommandResult<Task>
    if (action.kind === 'status') {
      res = transitionTaskStatusCommand(state, taskId, action.status, { note: action.note })
    } else if (action.kind === 'priority') {
      res = updateProjectTaskCommand(state, taskId, { priority: action.priority })
    } else if (action.kind === 'assign') {
      res = updateProjectTaskCommand(state, taskId, { assigneeIds: action.assigneeIds })
    } else {
      res = updateProjectTaskCommand(state, taskId, {
        phaseId: action.phaseId,
        workPackageId: action.workPackageId,
      })
    }
    if (res.ok) succeeded.push(taskId)
    else rejected.push({ taskId, reason: res.error ?? 'rejected' })
  }

  return { ok: true, status: 200, data: { succeeded, rejected }, state }
}

/* ---------- Typed Data References ---------- */

export function addTaskEntityRefCommand(
  state: SimulationState,
  taskId: string,
  input: {
    entityKind: TaskEntityKind
    entityId: string
    relationKind: TaskRelationKind
    label: string
    pinnedVersionLabel?: string | null
    note?: string | null
  },
): CommandResult<TaskEntityReference> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  const task = state.world.tasks.find((t) => t.id === taskId)
  if (!task) return { ok: false, status: 404, error: 'task_not_found', state }
  const proj = state.world.projects.find((p) => p.id === task.projectId)
  if (!proj || (!canMutateProject(ctx, proj) && !task.assigneeIds.includes(ctx.user.id))) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }
  if (!input.entityId.trim() || !input.label.trim()) {
    return { ok: false, status: 422, error: 'reference_invalid', state }
  }

  const ref: TaskEntityReference = {
    id: nextId('tref'),
    taskId,
    entityKind: input.entityKind,
    entityId: input.entityId.trim(),
    relationKind: input.relationKind,
    label: input.label.trim(),
    pinnedVersionLabel: input.pinnedVersionLabel ?? null,
    note: input.note?.trim() ?? null,
    createdByUserId: ctx.user.id,
    createdAt: state.world.simulationNow,
  }
  state.world.taskEntityReferences.push(ref)
  state.dirty = true
  logActivity(state, ctx.user.id, 'task.ref_added', 'task', taskId, `ارجاع «${ref.label}» به فعالیت افزوده شد.`)
  return { ok: true, status: 201, data: ref, state }
}

export function removeTaskEntityRefCommand(
  state: SimulationState,
  taskId: string,
  refId: string,
): CommandResult<{ id: string }> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  const task = state.world.tasks.find((t) => t.id === taskId)
  if (!task) return { ok: false, status: 404, error: 'task_not_found', state }
  const proj = state.world.projects.find((p) => p.id === task.projectId)
  if (!proj || (!canMutateProject(ctx, proj) && !task.assigneeIds.includes(ctx.user.id))) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }
  const idx = state.world.taskEntityReferences.findIndex((r) => r.id === refId && r.taskId === taskId)
  if (idx === -1) return { ok: false, status: 404, error: 'reference_not_found', state }
  state.world.taskEntityReferences.splice(idx, 1)
  state.dirty = true
  return { ok: true, status: 200, data: { id: refId }, state }
}

/* ---------- Project Membership Management ---------- */

export function manageProjectMemberCommand(
  state: SimulationState,
  projectId: string,
  payload:
    | { action: 'add'; userId: string }
    | { action: 'set_manager'; userId: string }
    | { action: 'remove'; userId: string; reassignToUserId?: string },
): CommandResult<{ projectId: string }> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  const proj = state.world.projects.find((p) => p.id === projectId)
  if (!proj) return { ok: false, status: 404, error: 'project_not_found', state }
  if (!ctx.isOrgAdmin && proj.managerUserId !== ctx.user.id) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }

  const targetUser = state.world.internalUsers.find((u) => u.id === payload.userId)
  if (!targetUser) return { ok: false, status: 404, error: 'user_not_found', state }

  if (payload.action === 'add') {
    if (!proj.memberUserIds.includes(payload.userId)) proj.memberUserIds.push(payload.userId)
    if (!targetUser.projectIds.includes(projectId)) targetUser.projectIds.push(projectId)
    state.dirty = true
    logActivity(state, ctx.user.id, 'project.member_added', 'project', projectId, `«${targetUser.displayName}» به پروژه افزوده شد.`)
    return { ok: true, status: 200, data: { projectId }, state }
  }

  if (payload.action === 'set_manager') {
    if (!proj.memberUserIds.includes(payload.userId)) proj.memberUserIds.push(payload.userId)
    if (!targetUser.projectIds.includes(projectId)) targetUser.projectIds.push(projectId)
    proj.managerUserId = payload.userId
    state.dirty = true
    logActivity(state, ctx.user.id, 'project.manager_changed', 'project', projectId, `مدیریت پروژه به «${targetUser.displayName}» واگذار شد.`)
    return { ok: true, status: 200, data: { projectId }, state }
  }

  // Remove member guard
  if (proj.managerUserId === payload.userId) {
    return { ok: false, status: 409, error: 'cannot_remove_manager', state }
  }

  const activeTasks = state.world.tasks.filter(
    (t) =>
      t.projectId === projectId &&
      t.assigneeIds.includes(payload.userId) &&
      t.status !== 'completed' &&
      t.status !== 'cancelled',
  )
  const pendingReviews = state.world.tasks.filter((t) => {
    if (t.projectId !== projectId || t.status !== 'in_review') return false
    return state.world.taskWorkflowMeta.find((m) => m.taskId === t.id)?.reviewerUserId === payload.userId
  })
  const pendingDecisions = state.world.decisionRequests.filter(
    (d) => d.projectId === projectId && d.status === 'pending' && d.assigneeUserIds.includes(payload.userId),
  )

  if ((activeTasks.length > 0 || pendingReviews.length > 0 || pendingDecisions.length > 0) && !payload.reassignToUserId) {
    return { ok: false, status: 409, error: 'member_has_unresolved_work', state }
  }

  if (payload.reassignToUserId) {
    const recipient = state.world.internalUsers.find((u) => u.id === payload.reassignToUserId)
    if (!recipient) return { ok: false, status: 422, error: 'invalid_reassign_target', state }
    for (const t of activeTasks) {
      t.assigneeIds = [...new Set([...t.assigneeIds.filter((id) => id !== payload.userId), recipient.id])]
    }
    for (const t of pendingReviews) {
      const wf = state.world.taskWorkflowMeta.find((m) => m.taskId === t.id)
      if (wf) wf.reviewerUserId = recipient.id
    }
    for (const d of pendingDecisions) {
      d.assigneeUserIds = [...new Set([...d.assigneeUserIds.filter((id) => id !== payload.userId), recipient.id])]
    }
  }

  proj.memberUserIds = proj.memberUserIds.filter((id) => id !== payload.userId)
  targetUser.projectIds = targetUser.projectIds.filter((id) => id !== projectId)
  state.dirty = true
  logActivity(state, ctx.user.id, 'project.member_removed', 'project', projectId, `«${targetUser.displayName}» از پروژه حذف شد.`)
  return { ok: true, status: 200, data: { projectId }, state }
}
