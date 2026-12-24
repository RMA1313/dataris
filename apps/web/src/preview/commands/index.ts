import type {
  CustomerRequest,
  Project,
  ScenarioKey,
  SimulationState,
  SupplyResolution,
  TaskStatus,
  Workspace,
} from '../domain/types'
import { canMutateProject, resolveActivePersona } from '../permissions/access'
import { applyScenarioOverlay } from '../scenarios'
import { createSeedWorld } from '../seed/world'

export interface CommandResult<T = unknown> {
  ok: boolean
  status: number
  error?: string
  data?: T
  state: SimulationState
}

let seqCounter = 100
function nextId(prefix: string): string {
  seqCounter += 1
  return `${prefix}-sim-${seqCounter}`
}

function appendEvent(
  state: SimulationState,
  actorId: string,
  action: string,
  entityKind: string,
  entityId: string,
  summary: string,
  audience: 'internal' | 'external' = 'internal',
  customerOrgId: string | null = null,
) {
  state.world.activityEvents.unshift({
    id: nextId('act'),
    actorId,
    action,
    entityKind,
    entityId,
    audience,
    customerOrgId,
    summary,
    createdAt: state.world.simulationNow,
  })
}

export function switchPersonaCommand(state: SimulationState, userId: string): CommandResult<{ userId: string }> {
  const internalExists = state.world.internalUsers.some((u) => u.id === userId)
  const contactExists = state.world.customerContacts.some((c) => c.id === userId)
  if (!internalExists && !contactExists) {
    return { ok: false, status: 404, error: 'persona_not_found', state }
  }
  const next: SimulationState = {
    ...state,
    activePersonaUserId: userId,
  }
  return { ok: true, status: 200, data: { userId }, state: next }
}

export function switchScenarioCommand(state: SimulationState, scenario: ScenarioKey): CommandResult<{ scenario: ScenarioKey }> {
  const next = applyScenarioOverlay(state, scenario)
  return { ok: true, status: 200, data: { scenario }, state: next }
}

export function resetWorldCommand(): SimulationState {
  const world = createSeedWorld()
  return {
    world,
    activePersonaUserId: 'usr-01',
    activeScenario: 'default',
    dirty: false,
  }
}

export function createWorkspaceCommand(
  state: SimulationState,
  input: { name: string; description?: string | null },
): CommandResult<Workspace> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (ctx.isInactive || ctx.isExternal || ctx.isReadOnly || !ctx.isOrgAdmin) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }
  const name = input.name.trim()
  if (!name) {
    return { ok: false, status: 422, error: 'validation_failed', state }
  }
  const created: Workspace = {
    id: nextId('ws'),
    organizationId: state.world.organization.id,
    name,
    description: input.description?.trim() || null,
    status: 'active',
    createdAt: state.world.simulationNow,
  }
  state.world.workspaces.push(created)
  ctx.user.workspaceIds.push(created.id)
  state.dirty = true
  appendEvent(state, ctx.user.id, 'workspace.created', 'workspace', created.id, `فضای کاری «${name}» ایجاد شد.`)
  return { ok: true, status: 201, data: created, state }
}

export function createProjectCommand(
  state: SimulationState,
  workspaceId: string,
  input: { name: string; description?: string | null },
): CommandResult<Project> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (ctx.isInactive || ctx.isExternal || ctx.isReadOnly) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }
  if (!ctx.user.permissions.includes('project:create')) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }
  const ws = state.world.workspaces.find((w) => w.id === workspaceId)
  if (!ws) return { ok: false, status: 404, error: 'workspace_not_found', state }
  const name = input.name.trim()
  if (!name) return { ok: false, status: 422, error: 'validation_failed', state }

  const created: Project = {
    id: nextId('proj'),
    workspaceId,
    name,
    description: input.description?.trim() || '',
    type: 'internal_asset',
    phase: 'discovery',
    executionStatus: 'planning',
    scheduleStatus: 'unavailable',
    acceptanceStatus: 'not_applicable',
    customerOrgId: null,
    leadTeamId: ctx.user.teamIds[0] ?? 'team-eng',
    teamIds: ctx.user.teamIds.length ? [...ctx.user.teamIds] : ['team-eng'],
    managerUserId: ctx.user.id,
    memberUserIds: [ctx.user.id],
    assetIds: [],
    sourceIds: [],
    requirementIds: [],
    milestoneIds: [],
    riskNotes: [],
    blockerNotes: [],
    internalCostEstimate: 0,
    createdAt: state.world.simulationNow,
    targetEndAt: null,
  }
  state.world.projects.push(created)
  ctx.user.projectIds.push(created.id)
  state.dirty = true
  appendEvent(state, ctx.user.id, 'project.created', 'project', created.id, `پروژه «${name}» ایجاد شد.`)
  return { ok: true, status: 201, data: created, state }
}

const VALID_TASK_TRANSITIONS: Record<TaskStatus, TaskStatus[]> = {
  backlog: ['ready', 'in_progress', 'cancelled'],
  ready: ['in_progress', 'blocked', 'cancelled'],
  in_progress: ['blocked', 'in_review', 'completed', 'cancelled'],
  blocked: ['ready', 'in_progress', 'cancelled'],
  in_review: ['in_progress', 'completed', 'blocked'],
  completed: ['in_progress'],
  cancelled: ['backlog'],
}

export function updateTaskStatusCommand(
  state: SimulationState,
  taskId: string,
  nextStatus: TaskStatus,
): CommandResult<{ id: string; status: TaskStatus }> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  const task = state.world.tasks.find((t) => t.id === taskId)
  if (!task) return { ok: false, status: 404, error: 'task_not_found', state }
  const project = state.world.projects.find((p) => p.id === task.projectId)
  if (!project || !canMutateProject(ctx, project)) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }
  const allowed = VALID_TASK_TRANSITIONS[task.status] ?? []
  if (task.status !== nextStatus && !allowed.includes(nextStatus)) {
    return { ok: false, status: 422, error: 'invalid_task_transition', state }
  }
  task.status = nextStatus
  task.completedAt = nextStatus === 'completed' ? state.world.simulationNow : null
  state.dirty = true
  appendEvent(
    state,
    ctx.user.id,
    'task.status_changed',
    'task',
    task.id,
    `وضعیت فعالیت «${task.title}» به ${nextStatus} تغییر یافت.`,
  )
  return { ok: true, status: 200, data: { id: task.id, status: task.status }, state }
}

export function createRequestCommand(
  state: SimulationState,
  input: { title: string; description: string; supplyResolution?: SupplyResolution; customerOrgId?: string | null },
): CommandResult<CustomerRequest> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (ctx.isInactive || ctx.isReadOnly) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }
  const title = input.title.trim()
  if (!title) return { ok: false, status: 422, error: 'validation_failed', state }

  const customerOrgId = ctx.isExternal ? ctx.user.customerOrgId : (input.customerOrgId ?? null)
  const created: CustomerRequest = {
    id: nextId('req'),
    customerOrgId,
    title,
    description: input.description.trim(),
    supplyResolution: input.supplyResolution ?? 'needs_clarification',
    operationalStatus: 'submitted',
    linkedProjectId: null,
    linkedAssetIds: [],
    linkedProductIds: [],
    requirementIds: [],
    internalNotes: '',
    submittedAt: state.world.simulationNow,
    updatedAt: state.world.simulationNow,
  }
  state.world.requests.push(created)
  state.dirty = true
  appendEvent(
    state,
    ctx.user.id,
    'request.created',
    'request',
    created.id,
    `درخواست «${title}» ثبت شد.`,
    customerOrgId ? 'external' : 'internal',
    customerOrgId,
  )
  return { ok: true, status: 201, data: created, state }
}

export function recordQualityEvaluationCommand(
  state: SimulationState,
  assetId: string,
  status: 'passed' | 'warning' | 'failed',
  summary: string,
): CommandResult<{ id: string; status: string }> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (ctx.isInactive || ctx.isExternal || ctx.isReadOnly) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }
  const asset = state.world.assets.find((a) => a.id === assetId)
  if (!asset) return { ok: false, status: 404, error: 'asset_not_found', state }

  const id = nextId('qev')
  state.world.qualityEvaluations.push({
    id,
    assetId,
    assetVersionId: asset.latestVersionId,
    ruleSetId: 'qrs-base',
    status,
    passedChecks: status === 'passed' ? 3 : 1,
    failedChecks: status === 'passed' ? 0 : 2,
    summary,
    evaluatedAt: state.world.simulationNow,
  })
  asset.qualityStatus = status
  state.dirty = true
  appendEvent(state, ctx.user.id, 'quality.evaluated', 'asset', assetId, `ارزیابی کیفیت برای ${asset.name} ثبت شد: ${status}.`)
  return { ok: true, status: 201, data: { id, status }, state }
}

export function recordAcceptanceCommand(
  state: SimulationState,
  deliveryId: string,
  decision: 'accepted' | 'partial' | 'rejected',
  note: string,
): CommandResult<{ id: string; decision: string }> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (ctx.isInactive || !ctx.isExternal || !ctx.customerContact?.canApproveDelivery) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }
  const delivery = state.world.deliveries.find((d) => d.id === deliveryId)
  if (!delivery || delivery.customerOrgId !== ctx.customerOrg?.id) {
    return { ok: false, status: 404, error: 'delivery_not_found', state }
  }
  const id = nextId('acc')
  state.world.acceptances.push({
    id,
    deliveryId,
    customerOrgId: delivery.customerOrgId,
    decision,
    note,
    decidedByContactId: ctx.customerContact.id,
    decidedAt: state.world.simulationNow,
  })
  delivery.status =
    decision === 'accepted' ? 'accepted'
      : decision === 'partial' ? 'partial_accepted'
        : 'revision_requested'
  delivery.feedbackNote = note
  state.dirty = true
  appendEvent(
    state,
    ctx.customerContact.id,
    `delivery.${decision}`,
    'delivery',
    deliveryId,
    `تصمیم پذیرش برای تحویل «${delivery.title}» ثبت شد: ${decision}.`,
    'external',
    delivery.customerOrgId,
  )
  return { ok: true, status: 201, data: { id, decision }, state }
}
