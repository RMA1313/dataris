import { addDaysYmd } from '../../shared/calendar/jalali'
import type {
  BaselineTaskSnapshot,
  BaselineWeightMethod,
  BlockerCause,
  DataTaskType,
  DeliverableCondition,
  DeliverableConditionState,
  DependencyType,
  IssueSeverity,
  Milestone,
  Project,
  ProjectBaseline,
  ProjectDataLink,
  ProjectDataRelationKind,
  ProjectDeliverable,
  ProjectEventRecord,
  ProjectIssue,
  ProjectLifecycleStatus,
  ProjectRisk,
  ProjectTemplate,
  RiskImpact,
  RiskProbability,
  RiskStatus,
  ScopeChangeProposal,
  SimulationState,
  Task,
  TaskBlockerRecord,
  TaskDependency,
} from '../domain/types'
import { canMutateProject, canViewProject, resolveActivePersona } from '../permissions/access'
import {
  addWorkingDays,
  computeScheduleChangeImpact,
  endDateForWorkingDuration,
  evaluateDeliverableReadiness,
  workingDaysInclusive,
  wouldCreateCycle,
  type SchedulableTaskNode,
} from '../selectors/schedulingEngine'
import type { CommandResult } from './index'

let fp5bSeq = 5000
function nextId(prefix: string): string {
  fp5bSeq += 1
  return `${prefix}-5b-${fp5bSeq}`
}

function logProjectEvent(
  state: SimulationState,
  params: Omit<ProjectEventRecord, 'id' | 'createdAt'>,
) {
  state.world.projectEvents.unshift({
    id: nextId('pev'),
    createdAt: state.world.simulationNow,
    ...params,
  })
  state.world.activityEvents.unshift({
    id: nextId('act'),
    actorId: params.actorId,
    action: params.action,
    entityKind: params.entityKind,
    entityId: params.entityId,
    audience: 'internal',
    customerOrgId: null,
    summary: params.summary,
    createdAt: state.world.simulationNow,
  })
}

function getSchedNodes(state: SimulationState, projectId: string): SchedulableTaskNode[] {
  const tpmByTask = new Map(state.world.taskProjectMeta.map((m) => [m.taskId, m]))
  return state.world.tasks
    .filter((t) => t.projectId === projectId)
    .map((t) => {
      const m = tpmByTask.get(t.id)
      return {
        taskId: t.id,
        title: t.title,
        parentTaskId: m?.parentTaskId ?? null,
        plannedStart: m?.plannedStartAt ? m.plannedStartAt.slice(0, 10) : null,
        plannedEnd: m?.plannedEndAt ? m.plannedEndAt.slice(0, 10) : t.dueAt ? t.dueAt.slice(0, 10) : null,
        durationWorkingDays: m?.durationWorkingDays ?? null,
        status: t.status,
      }
    })
}

function ensureProjectAuth(state: SimulationState, projectId: string, requireApprove = false) {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  const proj = state.world.projects.find((p) => p.id === projectId)
  if (!proj) return { ok: false as const, status: 404, error: 'project_not_found' }
  if (ctx.isExternal || !canViewProject(ctx, proj)) return { ok: false as const, status: 403, error: 'forbidden' }
  const allowed = requireApprove
    ? !ctx.isReadOnly && (ctx.isOrgAdmin || proj.managerUserId === ctx.user.id)
    : canMutateProject(ctx, proj)
  if (!allowed) return { ok: false as const, status: 403, error: 'forbidden' }
  return { ok: true as const, ctx, proj }
}

/**
 * Instantiate an explicit template (never duplicates historical completion,
 * user assignments, client info, comments, approvals, or execution IDs).
 */
export function instantiateTemplateIntoProject(
  state: SimulationState,
  projectId: string,
  templateId: string,
  actorId: string,
): { phasesCreated: number; workPackagesCreated: number; tasksCreated: number; milestonesCreated: number } {
  const tpl = state.world.projectTemplates.find((t) => t.id === templateId)
  const proj = state.world.projects.find((p) => p.id === projectId)
  const pMeta = state.world.projectMeta.find((m) => m.projectId === projectId)
  if (!tpl || !proj || !pMeta) {
    return { phasesCreated: 0, workPackagesCreated: 0, tasksCreated: 0, milestonesCreated: 0 }
  }

  pMeta.templateId = tpl.id
  const phaseIdByKey = new Map<string, string>()
  tpl.phases.forEach((ph, idx) => {
    const pid = nextId('ph')
    phaseIdByKey.set(ph.key, pid)
    state.world.projectPhases.push({
      id: pid,
      projectId,
      title: ph.title,
      description: ph.description,
      sortOrder: idx,
      archivedAt: null,
      createdAt: state.world.simulationNow,
    })
  })

  const wpIdByKey = new Map<string, string>()
  tpl.workPackages.forEach((wp, idx) => {
    const wpid = nextId('wp')
    wpIdByKey.set(wp.key, wpid)
    state.world.workPackages.push({
      id: wpid,
      projectId,
      phaseId: wp.phaseKey ? phaseIdByKey.get(wp.phaseKey) ?? null : null,
      title: wp.title,
      description: wp.description,
      sortOrder: idx,
      archivedAt: null,
      createdAt: state.world.simulationNow,
    })
  })

  const baseDate = (pMeta.startDate ?? state.world.simulationNow).slice(0, 10)
  tpl.taskDefs.forEach((td, idx) => {
    const tid = nextId('tsk')
    const startYmd = addWorkingDays(baseDate, td.offsetStartDays, state.world.orgProfile)
    const endYmd = td.durationWorkingDays
      ? endDateForWorkingDuration(startYmd, td.durationWorkingDays, state.world.orgProfile)
      : null
    const newTask: Task = {
      id: tid,
      projectId,
      title: td.title,
      status: 'backlog',
      weight: 1,
      priority: 'medium',
      assigneeIds: [],
      dependsOnTaskIds: [],
      assetIds: [],
      requirementIds: [],
      dueAt: endYmd ? `${endYmd}T00:00:00Z` : null,
      createdAt: state.world.simulationNow,
      completedAt: null,
      isInternalOnly: true,
    }
    state.world.tasks.push(newTask)
    state.world.taskWorkflowMeta.push({
      taskId: tid,
      workType: 'task',
      description: '',
      reviewerUserId: null,
      acceptanceCriteria: td.criteria,
      isDateOnly: true,
      blockerState: 'none',
      blockerNote: null,
      blockerReportedByUserId: null,
      blockerResponseNote: null,
      correctionNote: null,
      requiresEvidence: false,
      evidenceNote: null,
      relatedSourceId: null,
    })
    state.world.taskProjectMeta.push({
      taskId: tid,
      code: `${pMeta.code}-${String(idx + 1).padStart(3, '0')}`,
      phaseId: td.phaseKey ? phaseIdByKey.get(td.phaseKey) ?? null : null,
      workPackageId: td.workPackageKey ? wpIdByKey.get(td.workPackageKey) ?? null : null,
      parentTaskId: null,
      sortOrder: idx * 10,
      taskType: (td.taskType as DataTaskType) || 'cleaning_normalization',
      collaboratorIds: [],
      teamId: proj.leadTeamId,
      plannedStartAt: `${startYmd}T00:00:00Z`,
      plannedEndAt: endYmd ? `${endYmd}T00:00:00Z` : null,
      durationWorkingDays: td.durationWorkingDays,
      actualStartAt: null,
      estimatedHours: null,
      weightApproved: false,
      isBaselineScopeAddition: false,
      previousStatusBeforeBlock: null,
      criteria: td.criteria.map((label, ci) => ({
        id: `crt-${tid}-${ci + 1}`,
        label,
        done: false,
        mandatory: true,
      })),
      cancellationReason: null,
      isExecutionDriven: false,
      linkedQualityIssueId: null,
      updatedAt: state.world.simulationNow,
      archivedAt: null,
    })
  })

  tpl.milestones.forEach((msDef) => {
    const mid = nextId('ms')
    const dueYmd = addWorkingDays(baseDate, msDef.offsetDays, state.world.orgProfile)
    state.world.milestones.push({
      id: mid,
      projectId,
      title: msDef.title,
      dueAt: `${dueYmd}T00:00:00Z`,
      completedAt: null,
    })
    proj.milestoneIds.push(mid)
    state.world.milestoneMeta.push({
      milestoneId: mid,
      description: '',
      ownerUserId: proj.managerUserId,
      requiredTaskIds: [],
      expectedOutput: msDef.expectedOutput,
      evidenceNote: null,
      riskNote: null,
      acceptanceNote: null,
      updatedAt: state.world.simulationNow,
    })
  })

  logProjectEvent(state, {
    projectId,
    actorId,
    action: 'template.instantiated',
    entityKind: 'project',
    entityId: projectId,
    summary: `الگوی «${tpl.name}» روی پروژه اعمال شد (${tpl.phases.length} فاز، ${tpl.taskDefs.length} فعالیت).`,
  })

  return {
    phasesCreated: tpl.phases.length,
    workPackagesCreated: tpl.workPackages.length,
    tasksCreated: tpl.taskDefs.length,
    milestonesCreated: tpl.milestones.length,
  }
}

export function saveProjectAsTemplateCommand(
  state: SimulationState,
  projectId: string,
  input: { name: string; description?: string; scope: 'org' | 'personal' },
): CommandResult<ProjectTemplate> {
  const auth = ensureProjectAuth(state, projectId, true)
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }
  const name = input.name.trim()
  if (!name) return { ok: false, status: 422, error: 'name_required', state }

  const phases = state.world.projectPhases.filter((p) => p.projectId === projectId && !p.archivedAt)
  const wps = state.world.workPackages.filter((w) => w.projectId === projectId && !w.archivedAt)
  const tpmByTask = new Map(state.world.taskProjectMeta.map((m) => [m.taskId, m]))
  const pTasks = state.world.tasks.filter((t) => t.projectId === projectId)
  const baseDate = (state.world.projectMeta.find((m) => m.projectId === projectId)?.startDate ?? state.world.simulationNow).slice(0, 10)

  const tpl: ProjectTemplate = {
    id: nextId('tpl'),
    name,
    englishName: name,
    description: input.description?.trim() ?? `الگوی ذخیره‌شده از ساختار «${auth.proj.name}» بدون سوابق اجرا یا اطلاعات کارفرما.`,
    projectType: auth.proj.type,
    isCustom: true,
    scope: input.scope,
    ownerUserId: auth.ctx.user.id,
    phases: phases.map((p) => ({ key: p.id, title: p.title, description: p.description })),
    workPackages: wps.map((w) => ({ key: w.id, phaseKey: w.phaseId, title: w.title, description: w.description })),
    taskDefs: pTasks.slice(0, 30).map((t, i) => {
      const m = tpmByTask.get(t.id)
      const startYmd = m?.plannedStartAt ? m.plannedStartAt.slice(0, 10) : baseDate
      const offsetDays = Math.max(0, Math.round((new Date(startYmd).getTime() - new Date(baseDate).getTime()) / 86_400_000))
      return {
        key: `td-${i + 1}`,
        title: t.title,
        taskType: m?.taskType ?? 'cleaning_normalization',
        phaseKey: m?.phaseId ?? null,
        workPackageKey: m?.workPackageId ?? null,
        offsetStartDays: offsetDays,
        durationWorkingDays: m?.durationWorkingDays ?? null,
        criteria: m?.criteria.map((c) => c.label) ?? [],
      }
    }),
    milestones: state.world.milestones
      .filter((m) => m.projectId === projectId)
      .map((m) => ({
        title: m.title,
        offsetDays: Math.max(0, Math.round((new Date(m.dueAt.slice(0, 10)).getTime() - new Date(baseDate).getTime()) / 86_400_000)),
        expectedOutput: state.world.milestoneMeta.find((mm) => mm.milestoneId === m.id)?.expectedOutput ?? '',
      })),
    requiredRoleLabels: ['مدیر پروژه'],
  }
  state.world.projectTemplates.push(tpl)
  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: 'template.saved',
    entityKind: 'project',
    entityId: tpl.id,
    summary: `ساختار پروژه به‌عنوان الگوی «${tpl.name}» ذخیره شد (بدون کپی سوابق یا اطلاعات کارفرما).`,
  })
  return { ok: true, status: 201, data: tpl, state }
}

/** Schedule preview without mutating state. */
export function previewTaskScheduleChange(
  state: SimulationState,
  projectId: string,
  taskId: string,
  newStartYmd: string,
  newEndYmd: string,
) {
  const nodes = getSchedNodes(state, projectId)
  const deps = state.world.taskDependencies.filter((d) => d.projectId === projectId)
  return computeScheduleChangeImpact(taskId, newStartYmd, newEndYmd, nodes, deps, state.world.orgProfile)
}

/** Commit schedule edit for a task (and optionally confirmed downstream shifts). Never alters actual timestamps. */
export function updateTaskScheduleCommand(
  state: SimulationState,
  projectId: string,
  taskId: string,
  input: {
    plannedStart: string | null
    plannedEnd: string | null
    applyDownstreamShifts?: boolean
  },
): CommandResult<{ updatedTaskIds: string[] }> {
  const auth = ensureProjectAuth(state, projectId)
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }

  const task = state.world.tasks.find((t) => t.id === taskId && t.projectId === projectId)
  const meta = state.world.taskProjectMeta.find((m) => m.taskId === taskId)
  if (!task || !meta) return { ok: false, status: 404, error: 'task_not_found', state }

  if (input.plannedStart && input.plannedEnd && input.plannedEnd < input.plannedStart) {
    return { ok: false, status: 422, error: 'invalid_date_range', state }
  }

  const oldStart = meta.plannedStartAt ? meta.plannedStartAt.slice(0, 10) : null
  const oldEnd = meta.plannedEndAt ? meta.plannedEndAt.slice(0, 10) : null
  const updatedTaskIds: string[] = [taskId]

  if (input.plannedStart && input.plannedEnd) {
    const impact = input.applyDownstreamShifts
      ? previewTaskScheduleChange(state, projectId, taskId, input.plannedStart, input.plannedEnd)
      : { shifts: [{ taskId, title: task.title, oldStart, oldEnd, newStart: input.plannedStart, newEnd: input.plannedEnd, shiftWorkingDays: 0, isPrimary: true }], conflicts: [] }

    for (const shift of impact.shifts) {
      const t = state.world.tasks.find((x) => x.id === shift.taskId)
      const m = state.world.taskProjectMeta.find((x) => x.taskId === shift.taskId)
      if (!t || !m) continue
      m.plannedStartAt = `${shift.newStart}T00:00:00Z`
      m.plannedEndAt = `${shift.newEnd}T00:00:00Z`
      m.durationWorkingDays = Math.max(1, workingDaysInclusive(shift.newStart, shift.newEnd, state.world.orgProfile))
      m.updatedAt = state.world.simulationNow
      t.dueAt = `${shift.newEnd}T00:00:00Z`
      if (!updatedTaskIds.includes(shift.taskId)) updatedTaskIds.push(shift.taskId)
    }
  } else {
    meta.plannedStartAt = input.plannedStart ? `${input.plannedStart}T00:00:00Z` : null
    meta.plannedEndAt = input.plannedEnd ? `${input.plannedEnd}T00:00:00Z` : null
    meta.durationWorkingDays =
      input.plannedStart && input.plannedEnd
        ? Math.max(1, workingDaysInclusive(input.plannedStart, input.plannedEnd, state.world.orgProfile))
        : null
    meta.updatedAt = state.world.simulationNow
    task.dueAt = input.plannedEnd ? `${input.plannedEnd}T00:00:00Z` : task.dueAt
  }

  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: 'schedule.updated',
    entityKind: 'schedule',
    entityId: taskId,
    summary: `زمان‌بندی «${task.title}» به‌روزرسانی شد${updatedTaskIds.length > 1 ? ` (همراه با ${updatedTaskIds.length - 1} فعالیت وابسته)` : ''}.`,
    previousValue: oldStart && oldEnd ? `${oldStart} تا ${oldEnd}` : 'زمان‌بندی‌نشده',
    newValue: input.plannedStart && input.plannedEnd ? `${input.plannedStart} تا ${input.plannedEnd}` : 'زمان‌بندی‌نشده',
  })
  return { ok: true, status: 200, data: { updatedTaskIds }, state }
}

export function addDependencyCommand(
  state: SimulationState,
  projectId: string,
  input: {
    predecessorTaskId: string
    successorTaskId: string
    type: DependencyType
    lagWorkingDays: number
    note?: string
  },
): CommandResult<TaskDependency> {
  const auth = ensureProjectAuth(state, projectId)
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }

  if (input.predecessorTaskId === input.successorTaskId) {
    return { ok: false, status: 422, error: 'self_dependency', state }
  }
  const pred = state.world.tasks.find((t) => t.id === input.predecessorTaskId && t.projectId === projectId)
  const succ = state.world.tasks.find((t) => t.id === input.successorTaskId && t.projectId === projectId)
  if (!pred || !succ) return { ok: false, status: 404, error: 'task_not_found', state }

  const existing = state.world.taskDependencies.filter((d) => d.projectId === projectId)
  if (
    existing.some(
      (d) =>
        d.predecessorTaskId === input.predecessorTaskId &&
        d.successorTaskId === input.successorTaskId &&
        d.type === input.type,
    )
  ) {
    return { ok: false, status: 409, error: 'duplicate_dependency', state }
  }
  if (wouldCreateCycle(existing, input.predecessorTaskId, input.successorTaskId)) {
    return { ok: false, status: 422, error: 'dependency_cycle', state }
  }

  const created: TaskDependency = {
    id: nextId('dep'),
    projectId,
    predecessorTaskId: input.predecessorTaskId,
    successorTaskId: input.successorTaskId,
    type: input.type,
    lagWorkingDays: Math.round(input.lagWorkingDays || 0),
    note: input.note?.trim() ?? null,
    createdByUserId: auth.ctx.user.id,
    createdAt: state.world.simulationNow,
  }
  state.world.taskDependencies.push(created)
  if (!succ.dependsOnTaskIds.includes(pred.id)) succ.dependsOnTaskIds.push(pred.id)
  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: 'dependency.created',
    entityKind: 'dependency',
    entityId: created.id,
    summary: `وابستگی ${created.type}${created.lagWorkingDays ? ` (${created.lagWorkingDays > 0 ? '+' : ''}${created.lagWorkingDays} روز کاری)` : ''} میان «${pred.title}» و «${succ.title}» ثبت شد.`,
  })
  return { ok: true, status: 201, data: created, state }
}

export function deleteDependencyCommand(
  state: SimulationState,
  projectId: string,
  dependencyId: string,
): CommandResult<{ deleted: true }> {
  const auth = ensureProjectAuth(state, projectId)
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }
  const idx = state.world.taskDependencies.findIndex((d) => d.id === dependencyId && d.projectId === projectId)
  if (idx === -1) return { ok: false, status: 404, error: 'dependency_not_found', state }
  const [removed] = state.world.taskDependencies.splice(idx, 1)
  const succ = state.world.tasks.find((t) => t.id === removed.successorTaskId)
  if (succ) {
    succ.dependsOnTaskIds = succ.dependsOnTaskIds.filter((id) => id !== removed.predecessorTaskId)
  }
  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: 'dependency.deleted',
    entityKind: 'dependency',
    entityId: dependencyId,
    summary: 'وابستگی زمان‌بندی حذف شد.',
  })
  return { ok: true, status: 200, data: { deleted: true }, state }
}

export function createMilestoneCommand(
  state: SimulationState,
  projectId: string,
  input: {
    title: string
    dueAt: string
    ownerUserId?: string
    expectedOutput?: string
    description?: string
    requiredTaskIds?: string[]
  },
): CommandResult<Milestone> {
  const auth = ensureProjectAuth(state, projectId)
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }
  const title = input.title.trim()
  if (!title || !input.dueAt) return { ok: false, status: 422, error: 'invalid_milestone', state }

  const id = nextId('ms')
  const ms: Milestone = {
    id,
    projectId,
    title,
    dueAt: `${input.dueAt.slice(0, 10)}T00:00:00Z`,
    completedAt: null,
  }
  state.world.milestones.push(ms)
  auth.proj.milestoneIds.push(id)
  state.world.milestoneMeta.push({
    milestoneId: id,
    description: input.description?.trim() ?? '',
    ownerUserId: input.ownerUserId || auth.proj.managerUserId,
    requiredTaskIds: (input.requiredTaskIds ?? []).filter((tid) =>
      state.world.tasks.some((t) => t.id === tid && t.projectId === projectId),
    ),
    expectedOutput: input.expectedOutput?.trim() ?? '',
    evidenceNote: null,
    riskNote: null,
    acceptanceNote: auth.proj.type === 'customer' ? 'تحقق نقطه عطف معادل پذیرش کارفرما نیست.' : 'داخلی',
    updatedAt: state.world.simulationNow,
  })
  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: 'milestone.created',
    entityKind: 'milestone',
    entityId: id,
    summary: `نقطه عطف «${title}» برای تاریخ ${input.dueAt.slice(0, 10)} ثبت شد.`,
  })
  return { ok: true, status: 201, data: ms, state }
}

export function achieveMilestoneCommand(
  state: SimulationState,
  projectId: string,
  milestoneId: string,
  evidenceNote?: string,
): CommandResult<Milestone> {
  const auth = ensureProjectAuth(state, projectId, true)
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }
  const ms = state.world.milestones.find((m) => m.id === milestoneId && m.projectId === projectId)
  if (!ms) return { ok: false, status: 404, error: 'milestone_not_found', state }
  const mm = state.world.milestoneMeta.find((x) => x.milestoneId === milestoneId)
  const required = mm?.requiredTaskIds ?? []
  const incomplete = required.filter((tid) => state.world.tasks.find((t) => t.id === tid)?.status !== 'completed')
  if (incomplete.length > 0) {
    return { ok: false, status: 422, error: 'milestone_prerequisites_incomplete', state }
  }
  ms.completedAt = state.world.simulationNow
  if (mm) {
    mm.evidenceNote = evidenceNote?.trim() || 'تأیید تحقق نقطه عطف توسط مدیر پروژه.'
    mm.updatedAt = state.world.simulationNow
  }
  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: 'milestone.achieved',
    entityKind: 'milestone',
    entityId: milestoneId,
    summary: `نقطه عطف «${ms.title}» محقق شد (مجزا از پذیرش رسمی کارفرما).`,
    newValue: 'محقق‌شده',
  })
  return { ok: true, status: 200, data: ms, state }
}

export function createRiskCommand(
  state: SimulationState,
  projectId: string,
  input: {
    title: string
    description?: string
    ownerUserId?: string
    probability: RiskProbability
    impact: RiskImpact
    mitigation?: string
    contingency?: string
    targetReviewDate?: string | null
    affectedTaskIds?: string[]
  },
): CommandResult<ProjectRisk> {
  const auth = ensureProjectAuth(state, projectId)
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }
  const title = input.title.trim()
  if (!title) return { ok: false, status: 422, error: 'title_required', state }
  const risk: ProjectRisk = {
    id: nextId('risk'),
    projectId,
    title,
    description: input.description?.trim() ?? '',
    ownerUserId: input.ownerUserId || auth.ctx.user.id,
    probability: input.probability,
    impact: input.impact,
    affectedTaskIds: input.affectedTaskIds ?? [],
    affectedAssetIds: [],
    affectedDeliverableId: null,
    mitigation: input.mitigation?.trim() ?? '',
    contingency: input.contingency?.trim() ?? '',
    targetReviewDate: input.targetReviewDate ?? null,
    status: 'open',
    convertedIssueId: null,
    history: [{ at: state.world.simulationNow, actorId: auth.ctx.user.id, summary: 'ثبت ریسک جدید.' }],
    createdAt: state.world.simulationNow,
    updatedAt: state.world.simulationNow,
  }
  state.world.projectRisks.unshift(risk)
  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: 'risk.created',
    entityKind: 'risk',
    entityId: risk.id,
    summary: `ریسک «${title}» ثبت شد.`,
  })
  return { ok: true, status: 201, data: risk, state }
}

export function convertRiskToIssueCommand(
  state: SimulationState,
  projectId: string,
  riskId: string,
): CommandResult<{ risk: ProjectRisk; issue: ProjectIssue }> {
  const auth = ensureProjectAuth(state, projectId)
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }
  const risk = state.world.projectRisks.find((r) => r.id === riskId && r.projectId === projectId)
  if (!risk) return { ok: false, status: 404, error: 'risk_not_found', state }
  if (risk.convertedIssueId) return { ok: false, status: 409, error: 'already_converted', state }

  const issue: ProjectIssue = {
    id: nextId('iss'),
    projectId,
    title: risk.title,
    description: risk.description,
    ownerUserId: risk.ownerUserId,
    severity: risk.impact === 'critical' ? 'critical' : risk.impact === 'high' ? 'high' : risk.impact === 'medium' ? 'medium' : 'low',
    relatedEntityKind: risk.affectedTaskIds[0] ? 'task' : 'project',
    relatedEntityId: risk.affectedTaskIds[0] ?? projectId,
    correctiveAction: risk.contingency || risk.mitigation || 'نیازمند برنامه اقدام اصلاحی',
    evidenceNote: null,
    originRiskId: risk.id,
    status: 'open',
    resolvedAt: null,
    history: [{ at: state.world.simulationNow, actorId: auth.ctx.user.id, summary: `ایجاد‌شده از تبدیل ریسک ${risk.id}.` }],
    createdAt: state.world.simulationNow,
    updatedAt: state.world.simulationNow,
  }
  risk.status = 'converted_to_issue' as RiskStatus
  risk.convertedIssueId = issue.id
  risk.updatedAt = state.world.simulationNow
  risk.history.push({ at: state.world.simulationNow, actorId: auth.ctx.user.id, summary: `به مسئله ${issue.id} تبدیل شد.` })
  state.world.projectIssues.unshift(issue)
  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: 'risk.converted_to_issue',
    entityKind: 'issue',
    entityId: issue.id,
    summary: `ریسک «${risk.title}» با حفظ سابقه به مسئله تبدیل شد.`,
    previousValue: 'ریسک باز',
    newValue: 'مسئله باز',
  })
  return { ok: true, status: 201, data: { risk, issue }, state }
}

export function createIssueCommand(
  state: SimulationState,
  projectId: string,
  input: {
    title: string
    description?: string
    severity: IssueSeverity
    correctiveAction?: string
    relatedEntityKind?: ProjectIssue['relatedEntityKind']
    relatedEntityId?: string
  },
): CommandResult<ProjectIssue> {
  const auth = ensureProjectAuth(state, projectId)
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }
  const title = input.title.trim()
  if (!title) return { ok: false, status: 422, error: 'title_required', state }
  const issue: ProjectIssue = {
    id: nextId('iss'),
    projectId,
    title,
    description: input.description?.trim() ?? '',
    ownerUserId: auth.ctx.user.id,
    severity: input.severity,
    relatedEntityKind: input.relatedEntityKind ?? 'project',
    relatedEntityId: input.relatedEntityId ?? projectId,
    correctiveAction: input.correctiveAction?.trim() ?? '',
    evidenceNote: null,
    originRiskId: null,
    status: 'open',
    resolvedAt: null,
    history: [{ at: state.world.simulationNow, actorId: auth.ctx.user.id, summary: 'ثبت مسئله جدید.' }],
    createdAt: state.world.simulationNow,
    updatedAt: state.world.simulationNow,
  }
  state.world.projectIssues.unshift(issue)
  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: 'issue.created',
    entityKind: 'issue',
    entityId: issue.id,
    summary: `مسئله «${title}» ثبت شد.`,
  })
  return { ok: true, status: 201, data: issue, state }
}

export function updateIssueStatusCommand(
  state: SimulationState,
  projectId: string,
  issueId: string,
  status: ProjectIssue['status'],
  note?: string,
): CommandResult<ProjectIssue> {
  const auth = ensureProjectAuth(state, projectId)
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }
  const issue = state.world.projectIssues.find((i) => i.id === issueId && i.projectId === projectId)
  if (!issue) return { ok: false, status: 404, error: 'issue_not_found', state }
  const prev = issue.status
  issue.status = status
  issue.resolvedAt = status === 'resolved' ? state.world.simulationNow : null
  if (note?.trim()) issue.evidenceNote = note.trim()
  issue.updatedAt = state.world.simulationNow
  issue.history.push({ at: state.world.simulationNow, actorId: auth.ctx.user.id, summary: `وضعیت از ${prev} به ${status} تغییر یافت.` })
  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: 'issue.status_changed',
    entityKind: 'issue',
    entityId: issueId,
    summary: `وضعیت مسئله «${issue.title}» تغییر کرد.`,
    previousValue: prev,
    newValue: status,
  })
  return { ok: true, status: 200, data: issue, state }
}

export function addTaskBlockerCommand(
  state: SimulationState,
  projectId: string,
  taskId: string,
  input: { cause: BlockerCause; title: string; note?: string },
): CommandResult<TaskBlockerRecord> {
  const auth = ensureProjectAuth(state, projectId)
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }
  const task = state.world.tasks.find((t) => t.id === taskId && t.projectId === projectId)
  if (!task) return { ok: false, status: 404, error: 'task_not_found', state }
  const title = input.title.trim()
  if (!title) return { ok: false, status: 422, error: 'title_required', state }

  const rec: TaskBlockerRecord = {
    id: nextId('blk'),
    taskId,
    projectId,
    cause: input.cause,
    title,
    note: input.note?.trim() ?? '',
    relatedEntityKind: null,
    relatedEntityId: null,
    reportedByUserId: auth.ctx.user.id,
    reportedAt: state.world.simulationNow,
    resolvedAt: null,
    resolvedByUserId: null,
    resolutionNote: null,
  }
  state.world.taskBlockers.unshift(rec)

  // Preserve previous workflow state beneath blocker on the canonical task
  const tpm = state.world.taskProjectMeta.find((m) => m.taskId === taskId)
  if (task.status !== 'blocked' && task.status !== 'completed' && task.status !== 'cancelled') {
    if (tpm) tpm.previousStatusBeforeBlock = task.status
    task.status = 'blocked'
  }
  const wf = state.world.taskWorkflowMeta.find((m) => m.taskId === taskId)
  if (wf) {
    wf.blockerState = 'open'
    wf.blockerNote = title
    wf.blockerReportedByUserId = auth.ctx.user.id
  }
  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: 'blocker.added',
    entityKind: 'blocker',
    entityId: rec.id,
    summary: `مانع «${title}» روی فعالیت «${task.title}» ثبت شد.`,
  })
  return { ok: true, status: 201, data: rec, state }
}

/** Resolve ONE blocker without clearing unrelated unresolved blockers on the same task! */
export function resolveTaskBlockerRecordCommand(
  state: SimulationState,
  projectId: string,
  blockerId: string,
  resolutionNote?: string,
): CommandResult<{ blocker: TaskBlockerRecord; remainingOpenCount: number }> {
  const auth = ensureProjectAuth(state, projectId)
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }
  const blk = state.world.taskBlockers.find((b) => b.id === blockerId && b.projectId === projectId)
  if (!blk) return { ok: false, status: 404, error: 'blocker_not_found', state }
  blk.resolvedAt = state.world.simulationNow
  blk.resolvedByUserId = auth.ctx.user.id
  blk.resolutionNote = resolutionNote?.trim() || 'برطرف شد.'

  const remaining = state.world.taskBlockers.filter((b) => b.taskId === blk.taskId && !b.resolvedAt)
  const task = state.world.tasks.find((t) => t.id === blk.taskId)
  const wf = state.world.taskWorkflowMeta.find((m) => m.taskId === blk.taskId)
  const tpm = state.world.taskProjectMeta.find((m) => m.taskId === blk.taskId)
  if (remaining.length === 0) {
    if (wf) {
      wf.blockerState = 'resolved'
      wf.blockerResponseNote = blk.resolutionNote
    }
    if (task && task.status === 'blocked') {
      task.status = tpm?.previousStatusBeforeBlock ?? 'in_progress'
    }
  } else if (wf) {
    // Keep blocker state open because unrelated blockers remain!
    wf.blockerState = 'open'
    wf.blockerNote = remaining[0].title
  }
  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: 'blocker.resolved',
    entityKind: 'blocker',
    entityId: blockerId,
    summary: `مانع «${blk.title}» برطرف شد${remaining.length > 0 ? ` (${remaining.length} مانع دیگر همچنان باز است).` : '.'}`,
  })
  return { ok: true, status: 200, data: { blocker: blk, remainingOpenCount: remaining.length }, state }
}

export function addProjectDataLinkCommand(
  state: SimulationState,
  projectId: string,
  input: {
    entityKind: ProjectDataLink['entityKind']
    entityId: string
    relationKind: ProjectDataRelationKind
    pinnedVersionId?: string | null
    note?: string
  },
): CommandResult<ProjectDataLink> {
  const auth = ensureProjectAuth(state, projectId)
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }

  let pinnedVersionLabel: string | null = null
  if (input.pinnedVersionId) {
    const ver = state.world.assetVersions.find((v) => v.id === input.pinnedVersionId)
    if (!ver) return { ok: false, status: 404, error: 'version_not_found', state }
    pinnedVersionLabel = ver.versionLabel
  }

  const link: ProjectDataLink = {
    id: nextId('pdl'),
    projectId,
    entityKind: input.entityKind,
    entityId: input.entityId,
    relationKind: input.relationKind,
    pinnedVersionId: input.pinnedVersionId ?? null,
    pinnedVersionLabel,
    linkedTaskIds: [],
    note: input.note?.trim() ?? null,
    createdByUserId: auth.ctx.user.id,
    createdAt: state.world.simulationNow,
  }
  state.world.projectDataLinks.unshift(link)
  if ((input.entityKind === 'asset' || input.entityKind === 'asset_version') && !auth.proj.assetIds.includes(input.entityId)) {
    auth.proj.assetIds.push(input.entityId)
  }
  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: 'data_link.added',
    entityKind: 'data_link',
    entityId: link.id,
    summary: `ارتباط داده (${input.relationKind}) با شناسه ${input.entityId}${pinnedVersionLabel ? ` در نسخه قفل‌شده ${pinnedVersionLabel}` : ''} ثبت شد.`,
  })
  return { ok: true, status: 201, data: link, state }
}

/** Remove project relationship WITHOUT deleting the underlying shared asset! */
export function removeProjectDataLinkCommand(
  state: SimulationState,
  projectId: string,
  linkId: string,
): CommandResult<{ deleted: true }> {
  const auth = ensureProjectAuth(state, projectId)
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }
  const idx = state.world.projectDataLinks.findIndex((l) => l.id === linkId && l.projectId === projectId)
  if (idx === -1) return { ok: false, status: 404, error: 'link_not_found', state }
  const [removed] = state.world.projectDataLinks.splice(idx, 1)
  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: 'data_link.removed',
    entityKind: 'data_link',
    entityId: linkId,
    summary: `ارتباط پروژه با ${removed.entityId} حذف شد (دارایی اصلی دست‌نخورده باقی ماند).`,
  })
  return { ok: true, status: 200, data: { deleted: true }, state }
}

/** Create immutable approved baseline snapshot (supersedes previous approved baseline without rewriting history). */
export function createBaselineCommand(
  state: SimulationState,
  projectId: string,
  input: { label: string; weightMethod: BaselineWeightMethod; replacementReason?: string },
): CommandResult<ProjectBaseline> {
  const auth = ensureProjectAuth(state, projectId, true)
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }

  const existing = state.world.projectBaselines.filter((b) => b.projectId === projectId)
  const nextVersion = existing.reduce((max, b) => Math.max(max, b.version), 0) + 1
  for (const prev of existing) {
    if (prev.status === 'approved') prev.status = 'superseded'
  }

  const pTasks = state.world.tasks.filter((t) => t.projectId === projectId)
  const tpmByTask = new Map(state.world.taskProjectMeta.map((m) => [m.taskId, m]))
  const snapshots: Record<string, BaselineTaskSnapshot> = {}
  let minStart: string | null = null
  let maxEnd: string | null = null
  for (const t of pTasks) {
    const m = tpmByTask.get(t.id)
    const start = m?.plannedStartAt ? m.plannedStartAt.slice(0, 10) : null
    const end = m?.plannedEndAt ? m.plannedEndAt.slice(0, 10) : t.dueAt ? t.dueAt.slice(0, 10) : null
    if (start && (!minStart || start < minStart)) minStart = start
    if (end && (!maxEnd || end > maxEnd)) maxEnd = end
    snapshots[t.id] = {
      taskId: t.id,
      title: t.title,
      plannedStartAt: start ? `${start}T00:00:00Z` : null,
      plannedEndAt: end ? `${end}T00:00:00Z` : null,
      dueAt: t.dueAt,
      durationWorkingDays: m?.durationWorkingDays ?? null,
      weight: t.weight > 0 ? t.weight : null,
      estimatedHours: m?.estimatedHours ?? null,
      mandatory: true,
      statusAtBaseline: t.status,
    }
    if (m) m.isBaselineScopeAddition = false
  }

  const baseline: ProjectBaseline = {
    id: nextId('bsl'),
    projectId,
    version: nextVersion,
    label: input.label.trim() || `خط مبنای نسخه ${nextVersion}`,
    status: 'approved',
    weightMethod: input.weightMethod,
    createdByUserId: auth.ctx.user.id,
    approvedByUserId: auth.ctx.user.id,
    approvedAt: state.world.simulationNow,
    createdAt: state.world.simulationNow,
    replacementReason: input.replacementReason?.trim() ?? null,
    baselineStartDate: minStart,
    baselineEndDate: maxEnd,
    taskSnapshots: snapshots,
    milestoneSnapshots: state.world.milestones
      .filter((m) => m.projectId === projectId)
      .map((m) => ({ milestoneId: m.id, title: m.title, dueAt: m.dueAt })),
    deliverableIds: state.world.projectDeliverables.filter((d) => d.projectId === projectId).map((d) => d.id),
    requirementCoverageAtBaseline: null,
  }
  state.world.projectBaselines.unshift(baseline)
  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: 'baseline.approved',
    entityKind: 'baseline',
    entityId: baseline.id,
    summary: `خط مبنای جدید «${baseline.label}» تصویب شد (نسخه‌های قبلی حفظ شدند).`,
    newValue: `نسخه ${nextVersion}`,
    reason: baseline.replacementReason,
  })
  return { ok: true, status: 201, data: baseline, state }
}

export function createDeliverableCommand(
  state: SimulationState,
  projectId: string,
  input: {
    title: string
    description?: string
    plannedDate?: string | null
    recipientKind: 'internal' | 'customer'
    recipientLabel: string
    pinnedVersionId?: string | null
  },
): CommandResult<ProjectDeliverable> {
  const auth = ensureProjectAuth(state, projectId)
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }
  const title = input.title.trim()
  if (!title) return { ok: false, status: 422, error: 'title_required', state }
  const ver = input.pinnedVersionId ? state.world.assetVersions.find((v) => v.id === input.pinnedVersionId) : null

  const deliv: ProjectDeliverable = {
    id: nextId('deliv'),
    projectId,
    title,
    description: input.description?.trim() ?? '',
    ownerUserId: auth.ctx.user.id,
    plannedDate: input.plannedDate || null,
    recipientKind: input.recipientKind,
    recipientLabel: input.recipientLabel.trim() || (input.recipientKind === 'internal' ? 'مصرف داخلی' : 'کارفرما'),
    relatedTaskIds: [],
    requiredAssetIds: ver ? [ver.assetId] : [],
    pinnedVersionId: ver?.id ?? null,
    pinnedVersionLabel: ver?.versionLabel ?? null,
    milestoneId: null,
    conditions: [
      { id: nextId('dc'), kind: 'work_completed', label: 'تکمیل فعالیت‌های تولید خروجی', status: 'unmet', mandatory: true, evidenceNote: null, linkedEntityId: null },
      { id: nextId('dc'), kind: 'quality_passed', label: 'گذر از کنترل کیفیت اجباری', status: 'unknown', mandatory: true, evidenceNote: null, linkedEntityId: null },
    ],
    linkedDeliveryId: null,
    history: [{ at: state.world.simulationNow, actorId: auth.ctx.user.id, summary: 'ثبت خروجی برنامه‌ریزی‌شده جدید.' }],
    createdAt: state.world.simulationNow,
    updatedAt: state.world.simulationNow,
  }
  state.world.projectDeliverables.unshift(deliv)
  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: 'deliverable.created',
    entityKind: 'deliverable',
    entityId: deliv.id,
    summary: `خروجی «${title}» برنامه‌ریزی شد.`,
  })
  return { ok: true, status: 201, data: deliv, state }
}

export function updateDeliverableConditionCommand(
  state: SimulationState,
  projectId: string,
  deliverableId: string,
  conditionId: string,
  status: DeliverableConditionState,
  evidenceNote?: string,
): CommandResult<ProjectDeliverable> {
  const auth = ensureProjectAuth(state, projectId)
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }
  const deliv = state.world.projectDeliverables.find((d) => d.id === deliverableId && d.projectId === projectId)
  if (!deliv) return { ok: false, status: 404, error: 'deliverable_not_found', state }
  const cond: DeliverableCondition | undefined = deliv.conditions.find((c) => c.id === conditionId)
  if (!cond) return { ok: false, status: 404, error: 'condition_not_found', state }
  cond.status = status
  if (evidenceNote !== undefined) cond.evidenceNote = evidenceNote.trim() || null
  deliv.updatedAt = state.world.simulationNow
  const readiness = evaluateDeliverableReadiness(deliv)
  deliv.history.push({ at: state.world.simulationNow, actorId: auth.ctx.user.id, summary: `وضعیت شرط «${cond.label}» به ${status} تغییر یافت.` })
  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: 'deliverable.condition_updated',
    entityKind: 'deliverable',
    entityId: deliverableId,
    summary: `شرط آمادگی خروجی «${deliv.title}» به‌روزرسانی شد (وضعیت: ${readiness}).`,
  })
  return { ok: true, status: 200, data: deliv, state }
}

export function proposeScopeChangeCommand(
  state: SimulationState,
  projectId: string,
  input: {
    title: string
    proposedChange: string
    reason: string
    scheduleImpactDays?: number | null
    effortImpactHours?: number | null
  },
): CommandResult<ScopeChangeProposal> {
  const auth = ensureProjectAuth(state, projectId)
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }
  const title = input.title.trim()
  if (!title || !input.proposedChange.trim()) return { ok: false, status: 422, error: 'invalid_proposal', state }

  const prop: ScopeChangeProposal = {
    id: nextId('scp'),
    projectId,
    title,
    proposedChange: input.proposedChange.trim(),
    reason: input.reason.trim(),
    affectedTaskIds: [],
    scheduleImpactDays: input.scheduleImpactDays ?? null,
    effortImpactHours: input.effortImpactHours ?? null,
    affectedDeliverableIds: [],
    status: 'proposed',
    decisionRequestId: null,
    proposedByUserId: auth.ctx.user.id,
    decidedByUserId: null,
    decidedAt: null,
    decisionNote: null,
    createdAt: state.world.simulationNow,
    updatedAt: state.world.simulationNow,
  }
  state.world.scopeChangeProposals.unshift(prop)
  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: 'scope_change.proposed',
    entityKind: 'scope_change',
    entityId: prop.id,
    summary: `پیشنهاد تغییر دامنه «${title}» ثبت شد (پیش از تصویب اعمال نمی‌شود).`,
  })
  return { ok: true, status: 201, data: prop, state }
}

export function decideScopeChangeCommand(
  state: SimulationState,
  projectId: string,
  proposalId: string,
  decision: 'approved' | 'rejected' | 'withdrawn',
  decisionNote?: string,
): CommandResult<ScopeChangeProposal> {
  const auth = ensureProjectAuth(state, projectId, decision !== 'withdrawn')
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }
  const prop = state.world.scopeChangeProposals.find((s) => s.id === proposalId && s.projectId === projectId)
  if (!prop) return { ok: false, status: 404, error: 'proposal_not_found', state }
  prop.status = decision
  prop.decidedByUserId = auth.ctx.user.id
  prop.decidedAt = state.world.simulationNow
  prop.decisionNote = decisionNote?.trim() ?? null
  prop.updatedAt = state.world.simulationNow
  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: `scope_change.${decision}`,
    entityKind: 'scope_change',
    entityId: proposalId,
    summary: `پیشنهاد تغییر دامنه «${prop.title}» با وضعیت ${decision} ثبت شد.`,
    reason: prop.decisionNote,
  })
  return { ok: true, status: 200, data: prop, state }
}

export function updateProjectLifecycleCommand(
  state: SimulationState,
  projectId: string,
  nextStatus: ProjectLifecycleStatus,
  reason?: string,
): CommandResult<Project> {
  const auth = ensureProjectAuth(state, projectId, true)
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }
  const meta = state.world.projectMeta.find((m) => m.projectId === projectId)
  if (!meta) return { ok: false, status: 404, error: 'project_not_found', state }

  // Prevent silently declaring a project completed with unfinished mandatory work
  if (nextStatus === 'completed') {
    const openTasks = state.world.tasks.filter(
      (t) => t.projectId === projectId && t.status !== 'completed' && t.status !== 'cancelled',
    )
    if (openTasks.length > 0 && !reason?.trim()) {
      return { ok: false, status: 422, error: 'incomplete_mandatory_work', state }
    }
  }

  const prev = meta.lifecycleStatus ?? meta.status
  meta.lifecycleStatus = nextStatus
  if (nextStatus === 'archived') {
    meta.status = 'archived'
    meta.archivedAt = state.world.simulationNow
  } else {
    meta.status = 'active'
    meta.archivedAt = null
    if (nextStatus === 'completed') auth.proj.executionStatus = 'completed'
    else if (nextStatus === 'active') auth.proj.executionStatus = 'active'
    else if (nextStatus === 'paused') auth.proj.executionStatus = 'paused'
  }
  meta.updatedAt = state.world.simulationNow
  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: 'project.lifecycle_changed',
    entityKind: 'project',
    entityId: projectId,
    summary: `وضعیت چرخه عمر پروژه از ${prev} به ${nextStatus} تغییر یافت (دارایی‌های مشترک حفظ شدند).`,
    previousValue: prev,
    newValue: nextStatus,
    reason: reason?.trim() ?? null,
  })
  return { ok: true, status: 200, data: auth.proj, state }
}

/** Update or create a project resource allocation reusing FP-03 capacityAllocations. */
export function reassignTaskResourceCommand(
  state: SimulationState,
  projectId: string,
  taskId: string,
  newAssigneeUserId: string,
): CommandResult<Task> {
  const auth = ensureProjectAuth(state, projectId)
  if (!auth.ok) return { ok: false, status: auth.status, error: auth.error, state }
  const task = state.world.tasks.find((t) => t.id === taskId && t.projectId === projectId)
  if (!task) return { ok: false, status: 404, error: 'task_not_found', state }
  const user = state.world.internalUsers.find((u) => u.id === newAssigneeUserId && u.active)
  if (!user) return { ok: false, status: 404, error: 'user_not_found', state }

  const prev = task.assigneeIds.join(', ')
  task.assigneeIds = [newAssigneeUserId]
  if (!auth.proj.memberUserIds.includes(newAssigneeUserId)) {
    auth.proj.memberUserIds.push(newAssigneeUserId)
  }

  // Update matching FP-03 capacityAllocation if present
  const existingAlloc = state.world.capacityAllocations.find((a) => a.taskId === taskId && a.status !== 'cancelled')
  if (existingAlloc) {
    existingAlloc.userId = newAssigneeUserId
    existingAlloc.updatedAt = state.world.simulationNow
  } else {
    const tpm = state.world.taskProjectMeta.find((m) => m.taskId === taskId)
    const start = (tpm?.plannedStartAt ?? state.world.simulationNow).slice(0, 10)
    const end = (tpm?.plannedEndAt ?? task.dueAt ?? addDaysYmd(start, 4)).slice(0, 10)
    state.world.capacityAllocations.push({
      id: nextId('alc'),
      userId: newAssigneeUserId,
      projectId,
      taskId,
      title: task.title,
      startDate: start,
      endDate: end >= start ? end : start,
      hoursPerWeek: tpm?.estimatedHours ? Math.min(40, Math.max(4, tpm.estimatedHours)) : 8,
      status: 'planned',
      effortKnown: tpm?.estimatedHours !== null && tpm?.estimatedHours !== undefined,
      note: 'تخصیص از نمای ظرفیت پروژه',
      createdByUserId: auth.ctx.user.id,
      updatedAt: state.world.simulationNow,
    })
  }
  state.dirty = true
  logProjectEvent(state, {
    projectId,
    actorId: auth.ctx.user.id,
    action: 'allocation.reassigned',
    entityKind: 'allocation',
    entityId: taskId,
    summary: `فعالیت «${task.title}» به ${user.displayName} بازتخصیص داده شد.`,
    previousValue: prev || 'بدون مسئول',
    newValue: user.displayName,
  })
  return { ok: true, status: 200, data: task, state }
}
