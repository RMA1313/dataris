import type {
  ActivityEvent,
  DataTaskType,
  Project,
  ProjectExtendedMeta,
  SimulationWorld,
  Task,
  TaskEntityReference,
  TaskProjectMeta,
  TaskStatus,
  TaskWorkflowMeta,
} from '../domain/types'
import { canMutateProject, canViewProject, type ActivePersonaContext } from '../permissions/access'

export interface ProjectPortfolioItem {
  id: string
  code: string
  workspaceId: string
  workspaceName: string
  name: string
  description: string
  purpose: string
  type: Project['type']
  phase: Project['phase']
  executionStatus: Project['executionStatus']
  scheduleStatus: Project['scheduleStatus']
  acceptanceStatus: Project['acceptanceStatus']
  priority: ProjectExtendedMeta['priority']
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

export interface ProjectTaskView {
  id: string
  code: string
  projectId: string
  projectName: string
  workspaceId: string
  title: string
  description: string
  status: TaskStatus
  priority: Task['priority']
  taskType: DataTaskType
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
  blockerState: TaskWorkflowMeta['blockerState']
  blockerNote: string | null
  blockerResponseNote: string | null
  previousStatusBeforeBlock: TaskStatus | null
  requiresEvidence: boolean
  evidenceNote: string | null
  criteria: TaskProjectMeta['criteria']
  cancellationReason: string | null
  isExecutionDriven: boolean
  linkedQualityIssueId: string | null
  linkedQualityIssueOpen: boolean
  subtaskCount: number
  completedSubtaskCount: number
  incompleteMandatorySubtaskCount: number
  entityRefs: TaskEntityReference[]
  isOverdue: boolean
  dependsOnTaskIds: string[]
  updatedAt: string
  createdAt: string
  completedAt: string | null
  canEdit: boolean
}

export interface ProjectWbsNode {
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
      tasks: Array<ProjectTaskView & { subtasks: ProjectTaskView[] }>
    }>
    unassignedTasks: Array<ProjectTaskView & { subtasks: ProjectTaskView[] }>
  }>
  unassignedWorkPackages: Array<{
    id: string
    phaseId: string | null
    title: string
    description: string
    sortOrder: number
    archivedAt: string | null
    tasks: Array<ProjectTaskView & { subtasks: ProjectTaskView[] }>
  }>
  unassignedTasks: Array<ProjectTaskView & { subtasks: ProjectTaskView[] }>
}

export interface ProjectMemberOverview {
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

export interface ProjectWorkspaceSnapshot {
  project: ProjectPortfolioItem
  requiresReviewerForCompletion: boolean
  fiveStates: {
    execution: Project['executionStatus']
    schedule: Project['scheduleStatus']
    blocking: { state: 'clear' | 'blocked'; openCount: number }
    review: { state: 'none' | 'awaiting' | 'partial' | 'rejected' | 'accepted'; inReviewCount: number; acceptanceStatus: Project['acceptanceStatus'] }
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
  criticalBlockers: ProjectTaskView[]
  awaitingReview: ProjectTaskView[]
  upcomingCommitments: ProjectTaskView[]
  currentFocus: ProjectTaskView[]
  teamResponsibilities: Array<{ teamId: string; teamName: string; memberCount: number; activeTaskCount: number; blockedCount: number }>
  linkedAssets: Array<{ id: string; title: string; modality: string; latestVersionLabel: string | null }>
  linkedSources: Array<{ id: string; name: string; status: string }>
  linkedProducts: Array<{ id: string; name: string; status: string }>
  recentActivity: Array<ActivityEvent & { actorName: string }>
  eligibleOptions: {
    workspaces: Array<{ id: string; name: string }>
    users: Array<{ id: string; displayName: string; title: string }>
    teams: Array<{ id: string; name: string }>
    customers: Array<{ id: string; name: string }>
    assets: Array<{ id: string; title: string; latestVersionId: string | null; latestVersionLabel: string | null }>
    sources: Array<{ id: string; name: string }>
    products: Array<{ id: string; name: string }>
    qualityIssues: Array<{ id: string; summary: string; status: string }>
    operations: Array<{ id: string; title: string }>
  }
}

function getUserNameMap(world: SimulationWorld): Map<string, string> {
  const m = new Map<string, string>()
  for (const u of world.internalUsers) m.set(u.id, u.displayName)
  for (const c of world.customerContacts) m.set(c.id, c.displayName)
  return m
}

function defaultProjectMeta(proj: Project, now: string): ProjectExtendedMeta {
  return {
    projectId: proj.id,
    code: proj.id.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 4) || 'PRJ',
    purpose: proj.description,
    priority: 'medium',
    startDate: proj.createdAt,
    dataDomains: [],
    status: 'active',
    archivedAt: null,
    updatedAt: now,
    primaryOutputSummary: '',
    requiresReviewerForCompletion: proj.type === 'customer',
  }
}

export function selectProjectPortfolio(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
  options?: { includeArchived?: boolean },
): ProjectPortfolioItem[] {
  if (ctx.isInactive) return []
  const nowDay = world.simulationNow.slice(0, 10)
  const wsMap = new Map(world.workspaces.map((w) => [w.id, w.name]))
  const teamMap = new Map(world.teams.map((t) => [t.id, t.name]))
  const custMap = new Map(world.customerOrganizations.map((c) => [c.id, c.name]))
  const userMap = getUserNameMap(world)
  const metaMap = new Map(world.projectMeta.map((m) => [m.projectId, m]))
  const wfMap = new Map(world.taskWorkflowMeta.map((m) => [m.taskId, m]))

  const includeArchived = Boolean(options?.includeArchived)

  return world.projects
    .filter((p) => canViewProject(ctx, p))
    .map((proj) => {
      const meta = metaMap.get(proj.id) ?? defaultProjectMeta(proj, world.simulationNow)
      const pTasks = world.tasks.filter((t) => t.projectId === proj.id)
      const completedTasks = pTasks.filter((t) => t.status === 'completed').length
      const cancelledTasks = pTasks.filter((t) => t.status === 'cancelled').length
      const inReviewTasks = pTasks.filter((t) => t.status === 'in_review').length
      const blockedTasks = pTasks.filter(
        (t) => t.status === 'blocked' || wfMap.get(t.id)?.blockerState === 'open',
      ).length
      const overdueTasks = pTasks.filter(
        (t) =>
          t.dueAt &&
          t.dueAt.slice(0, 10) < nowDay &&
          t.status !== 'completed' &&
          t.status !== 'cancelled',
      ).length

      return {
        id: proj.id,
        code: meta.code,
        workspaceId: proj.workspaceId,
        workspaceName: wsMap.get(proj.workspaceId) ?? proj.workspaceId,
        name: proj.name,
        description: proj.description,
        purpose: meta.purpose,
        type: proj.type,
        phase: proj.phase,
        executionStatus: proj.executionStatus,
        scheduleStatus: proj.scheduleStatus,
        acceptanceStatus: proj.acceptanceStatus,
        priority: meta.priority,
        status: meta.status,
        customerOrgId: proj.customerOrgId,
        customerOrgName: proj.customerOrgId ? (custMap.get(proj.customerOrgId) ?? null) : null,
        leadTeamId: proj.leadTeamId,
        leadTeamName: teamMap.get(proj.leadTeamId) ?? proj.leadTeamId,
        teamIds: proj.teamIds,
        teamNames: proj.teamIds.map((id) => teamMap.get(id) ?? id),
        managerUserId: proj.managerUserId,
        managerName: userMap.get(proj.managerUserId) ?? proj.managerUserId,
        memberCount: proj.memberUserIds.length,
        dataDomains: meta.dataDomains,
        startDate: meta.startDate,
        targetEndAt: proj.targetEndAt,
        updatedAt: meta.updatedAt,
        totalTasks: pTasks.length,
        completedTasks,
        cancelledTasks,
        inReviewTasks,
        blockedTasks,
        overdueTasks,
        primaryOutputSummary: meta.primaryOutputSummary,
        canEdit: canMutateProject(ctx, proj),
      }
    })
    .filter((item) => includeArchived || item.status === 'active')
}

export function selectProjectTasks(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
  projectId: string,
): ProjectTaskView[] | null {
  const proj = world.projects.find((p) => p.id === projectId)
  if (!proj || !canViewProject(ctx, proj) || ctx.isExternal) return null

  const nowDay = world.simulationNow.slice(0, 10)
  const userMap = getUserNameMap(world)
  const teamMap = new Map(world.teams.map((t) => [t.id, t.name]))
  const phaseMap = new Map(world.projectPhases.filter((p) => p.projectId === projectId).map((p) => [p.id, p.title]))
  const wpMap = new Map(world.workPackages.filter((w) => w.projectId === projectId).map((w) => [w.id, w.title]))
  const wfMap = new Map(world.taskWorkflowMeta.map((m) => [m.taskId, m]))
  const tpmMap = new Map(world.taskProjectMeta.map((m) => [m.taskId, m]))
  const issueMap = new Map(world.qualityIssues.map((q) => [q.id, q]))
  const refsByTask = new Map<string, TaskEntityReference[]>()
  for (const r of world.taskEntityReferences) {
    const arr = refsByTask.get(r.taskId) ?? []
    arr.push(r)
    refsByTask.set(r.taskId, arr)
  }

  const rawTasks = world.tasks.filter((t) => t.projectId === projectId)
  const childrenByParent = new Map<string, Task[]>()
  for (const t of rawTasks) {
    const pId = tpmMap.get(t.id)?.parentTaskId
    if (pId) {
      const list = childrenByParent.get(pId) ?? []
      list.push(t)
      childrenByParent.set(pId, list)
    }
  }

  const editable = canMutateProject(ctx, proj)
  const projMeta = world.projectMeta.find((m) => m.projectId === projectId)
  const codePrefix = projMeta?.code ?? 'TSK'

  return rawTasks
    .map((task, idx): ProjectTaskView => {
      const wf = wfMap.get(task.id)
      const tpm = tpmMap.get(task.id)
      const children = childrenByParent.get(task.id) ?? []
      const completedSubtaskCount = children.filter((c) => c.status === 'completed').length
      const incompleteMandatorySubtaskCount = children.filter(
        (c) => c.status !== 'completed' && c.status !== 'cancelled',
      ).length
      const linkedIssueId = tpm?.linkedQualityIssueId ?? null
      const linkedIssue = linkedIssueId ? issueMap.get(linkedIssueId) : undefined
      const isOverdue = Boolean(
        task.dueAt &&
          task.dueAt.slice(0, 10) < nowDay &&
          task.status !== 'completed' &&
          task.status !== 'cancelled',
      )

      return {
        id: task.id,
        code: tpm?.code ?? `${codePrefix}-${String(idx + 1).padStart(3, '0')}`,
        projectId: task.projectId,
        projectName: proj.name,
        workspaceId: proj.workspaceId,
        title: task.title,
        description: wf?.description ?? '',
        status: task.status,
        priority: task.priority,
        taskType: tpm?.taskType ?? 'cleaning_normalization',
        phaseId: tpm?.phaseId ?? null,
        phaseTitle: tpm?.phaseId ? (phaseMap.get(tpm.phaseId) ?? null) : null,
        workPackageId: tpm?.workPackageId ?? null,
        workPackageTitle: tpm?.workPackageId ? (wpMap.get(tpm.workPackageId) ?? null) : null,
        parentTaskId: tpm?.parentTaskId ?? null,
        sortOrder: tpm?.sortOrder ?? idx * 10,
        assigneeIds: task.assigneeIds,
        assigneeNames: task.assigneeIds.map((id) => userMap.get(id) ?? id),
        collaboratorIds: tpm?.collaboratorIds ?? [],
        reviewerUserId: wf?.reviewerUserId ?? null,
        reviewerName: wf?.reviewerUserId ? (userMap.get(wf.reviewerUserId) ?? wf.reviewerUserId) : null,
        teamId: tpm?.teamId ?? null,
        teamName: tpm?.teamId ? (teamMap.get(tpm.teamId) ?? tpm.teamId) : null,
        plannedStartAt: tpm?.plannedStartAt ?? null,
        dueAt: task.dueAt,
        estimatedHours: tpm?.estimatedHours ?? null,
        blockerState: wf?.blockerState ?? 'none',
        blockerNote: wf?.blockerNote ?? null,
        blockerResponseNote: wf?.blockerResponseNote ?? null,
        previousStatusBeforeBlock: tpm?.previousStatusBeforeBlock ?? null,
        requiresEvidence: wf?.requiresEvidence ?? false,
        evidenceNote: wf?.evidenceNote ?? null,
        criteria: tpm?.criteria ?? [],
        cancellationReason: tpm?.cancellationReason ?? null,
        isExecutionDriven: tpm?.isExecutionDriven ?? false,
        linkedQualityIssueId: linkedIssueId,
        linkedQualityIssueOpen: Boolean(linkedIssue && linkedIssue.status === 'open'),
        subtaskCount: children.length,
        completedSubtaskCount,
        incompleteMandatorySubtaskCount,
        entityRefs: refsByTask.get(task.id) ?? [],
        isOverdue,
        dependsOnTaskIds: task.dependsOnTaskIds,
        updatedAt: tpm?.updatedAt ?? task.createdAt,
        createdAt: task.createdAt,
        completedAt: task.completedAt,
        canEdit: editable || task.assigneeIds.includes(ctx.user.id) || wf?.reviewerUserId === ctx.user.id,
      }
    })
    .sort((a, b) => a.sortOrder - b.sortOrder || a.code.localeCompare(b.code))
}

export function selectProjectWbs(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
  projectId: string,
): ProjectWbsNode | null {
  const tasks = selectProjectTasks(world, ctx, projectId)
  if (!tasks) return null

  const phases = world.projectPhases
    .filter((p) => p.projectId === projectId && !p.archivedAt)
    .sort((a, b) => a.sortOrder - b.sortOrder)
  const wps = world.workPackages
    .filter((w) => w.projectId === projectId && !w.archivedAt)
    .sort((a, b) => a.sortOrder - b.sortOrder)

  const taskById = new Map(tasks.map((t) => [t.id, t]))
  const subtasksByParent = new Map<string, ProjectTaskView[]>()
  for (const t of tasks) {
    if (t.parentTaskId && taskById.has(t.parentTaskId)) {
      const list = subtasksByParent.get(t.parentTaskId) ?? []
      list.push(t)
      subtasksByParent.set(t.parentTaskId, list)
    }
  }

  const topLevel = tasks.filter((t) => !t.parentTaskId || !taskById.has(t.parentTaskId))
  const attachSubs = (list: ProjectTaskView[]) =>
    list.map((t) => ({
      ...t,
      subtasks: (subtasksByParent.get(t.id) ?? []).sort((a, b) => a.sortOrder - b.sortOrder),
    }))

  return {
    phases: phases.map((ph) => {
      const phWps = wps.filter((w) => w.phaseId === ph.id)
      const wpIds = new Set(phWps.map((w) => w.id))
      return {
        id: ph.id,
        title: ph.title,
        description: ph.description,
        sortOrder: ph.sortOrder,
        archivedAt: ph.archivedAt,
        workPackages: phWps.map((wp) => ({
          id: wp.id,
          phaseId: wp.phaseId,
          title: wp.title,
          description: wp.description,
          sortOrder: wp.sortOrder,
          archivedAt: wp.archivedAt,
          tasks: attachSubs(topLevel.filter((t) => t.workPackageId === wp.id)),
        })),
        unassignedTasks: attachSubs(
          topLevel.filter((t) => t.phaseId === ph.id && (!t.workPackageId || !wpIds.has(t.workPackageId))),
        ),
      }
    }),
    unassignedWorkPackages: wps
      .filter((w) => !w.phaseId || !phases.some((p) => p.id === w.phaseId))
      .map((wp) => ({
        id: wp.id,
        phaseId: wp.phaseId,
        title: wp.title,
        description: wp.description,
        sortOrder: wp.sortOrder,
        archivedAt: wp.archivedAt,
        tasks: attachSubs(topLevel.filter((t) => t.workPackageId === wp.id)),
      })),
    unassignedTasks: attachSubs(
      topLevel.filter(
        (t) =>
          (!t.phaseId || !phases.some((p) => p.id === t.phaseId)) &&
          (!t.workPackageId || !wps.some((w) => w.id === t.workPackageId)),
      ),
    ),
  }
}

export function selectProjectMembersOverview(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
  projectId: string,
): ProjectMemberOverview[] | null {
  const proj = world.projects.find((p) => p.id === projectId)
  if (!proj || !canViewProject(ctx, proj) || ctx.isExternal) return null

  const teamMap = new Map(world.teams.map((t) => [t.id, t.name]))
  const wfMap = new Map(world.taskWorkflowMeta.map((m) => [m.taskId, m]))
  const pTasks = world.tasks.filter((t) => t.projectId === projectId)
  const memberIds = [...new Set([proj.managerUserId, ...proj.memberUserIds])]

  return memberIds
    .map((uid): ProjectMemberOverview | null => {
      const u = world.internalUsers.find((user) => user.id === uid)
      if (!u) return null
      const isManager = proj.managerUserId === uid
      const activeTaskCount = pTasks.filter(
        (t) =>
          t.assigneeIds.includes(uid) &&
          t.status !== 'completed' &&
          t.status !== 'cancelled',
      ).length
      const pendingReviewCount = pTasks.filter(
        (t) =>
          t.status === 'in_review' &&
          wfMap.get(t.id)?.reviewerUserId === uid,
      ).length
      const pendingDecisionCount = world.decisionRequests.filter(
        (d) =>
          d.projectId === projectId &&
          d.status === 'pending' &&
          d.assigneeUserIds.includes(uid),
      ).length

      const blockReasons: string[] = []
      if (isManager) blockReasons.push('مدیر پروژه قابل حذف نیست.')
      if (activeTaskCount > 0) blockReasons.push(`${activeTaskCount} فعالیت باز`)
      if (pendingReviewCount > 0) blockReasons.push(`${pendingReviewCount} بازبینی معلق`)
      if (pendingDecisionCount > 0) blockReasons.push(`${pendingDecisionCount} تصمیم منتظر`)

      return {
        userId: u.id,
        displayName: u.displayName,
        title: u.title,
        roleLabel: isManager ? 'مدیر پروژه' : u.personas.includes('R12') ? 'بازبین کیفیت' : 'عضو پروژه',
        isManager,
        teamNames: u.teamIds.map((tid) => teamMap.get(tid) ?? tid),
        activeTaskCount,
        pendingReviewCount,
        pendingDecisionCount,
        canRemove: !isManager && activeTaskCount === 0 && pendingReviewCount === 0 && pendingDecisionCount === 0,
        removalBlockReason: blockReasons.length ? blockReasons.join('، ') : null,
      }
    })
    .filter((item): item is ProjectMemberOverview => item !== null)
}

export function selectProjectHistory(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
  projectId: string,
): Array<ActivityEvent & { actorName: string }> | null {
  const proj = world.projects.find((p) => p.id === projectId)
  if (!proj || !canViewProject(ctx, proj) || ctx.isExternal) return null

  const userMap = getUserNameMap(world)
  const taskIdSet = new Set(world.tasks.filter((t) => t.projectId === projectId).map((t) => t.id))
  const phaseIdSet = new Set(world.projectPhases.filter((p) => p.projectId === projectId).map((p) => p.id))
  const wpIdSet = new Set(world.workPackages.filter((w) => w.projectId === projectId).map((w) => w.id))

  return world.activityEvents
    .filter((ev) => {
      if (ev.entityKind === 'project' && ev.entityId === projectId) return true
      if (ev.entityKind === 'task' && taskIdSet.has(ev.entityId)) return true
      if (ev.entityKind === 'phase' && phaseIdSet.has(ev.entityId)) return true
      if (ev.entityKind === 'work_package' && wpIdSet.has(ev.entityId)) return true
      return false
    })
    .slice(0, 80)
    .map((ev) => ({
      ...ev,
      actorName: userMap.get(ev.actorId) ?? ev.actorId,
    }))
}

export function selectProjectWorkspaceSnapshot(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
  projectId: string,
): ProjectWorkspaceSnapshot | null {
  const proj = world.projects.find((p) => p.id === projectId)
  if (!proj || !canViewProject(ctx, proj) || ctx.isExternal) return null

  const portfolio = selectProjectPortfolio(world, ctx, { includeArchived: true })
  const item = portfolio.find((p) => p.id === projectId)
  if (!item) return null
  const tasks = selectProjectTasks(world, ctx, projectId) ?? []
  const meta = world.projectMeta.find((m) => m.projectId === projectId)
  const history = selectProjectHistory(world, ctx, projectId) ?? []
  const nowDay = world.simulationNow.slice(0, 10)

  const linkedAssets = world.assets
    .filter((a) => proj.assetIds.includes(a.id) || a.projectIds.includes(proj.id))
    .slice(0, 12)
    .map((a) => {
      const ver = world.assetVersions.find((v) => v.id === a.latestVersionId)
      return { id: a.id, title: a.name, modality: a.modality, latestVersionLabel: ver?.versionLabel ?? null }
    })

  const linkedSources = world.sources
    .filter((s) => proj.sourceIds.includes(s.id))
    .slice(0, 12)
    .map((s) => ({ id: s.id, name: s.name, status: s.status }))

  const linkedAssetIdSet = new Set(linkedAssets.map((a) => a.id))
  const linkedProducts = world.products
    .filter((pr) => pr.workspaceId === proj.workspaceId && pr.assetIds.some((aid) => linkedAssetIdSet.has(aid)))
    .map((pr) => ({ id: pr.id, name: pr.name, status: pr.status }))

  const criticalBlockers = tasks.filter((t) => t.status === 'blocked' || t.blockerState === 'open').slice(0, 6)
  const awaitingReview = tasks.filter((t) => t.status === 'in_review').slice(0, 6)
  const upcomingCommitments = tasks
    .filter((t) => t.dueAt && t.status !== 'completed' && t.status !== 'cancelled')
    .sort((a, b) => (a.dueAt ?? '').localeCompare(b.dueAt ?? ''))
    .slice(0, 6)
  const currentFocus = tasks
    .filter((t) => t.status === 'in_progress')
    .sort((a, b) => (a.dueAt ?? '9999').localeCompare(b.dueAt ?? '9999'))
    .slice(0, 6)

  const teamResponsibilities = proj.teamIds.map((tid) => {
    const team = world.teams.find((t) => t.id === tid)
    const teamTasks = tasks.filter((t) => t.teamId === tid && t.status !== 'completed' && t.status !== 'cancelled')
    const memberCount = world.internalUsers.filter(
      (u) => u.teamIds.includes(tid) && proj.memberUserIds.includes(u.id),
    ).length
    return {
      teamId: tid,
      teamName: team?.name ?? tid,
      memberCount,
      activeTaskCount: teamTasks.length,
      blockedCount: teamTasks.filter((t) => t.status === 'blocked' || t.blockerState === 'open').length,
    }
  })

  return {
    project: item,
    requiresReviewerForCompletion: meta?.requiresReviewerForCompletion ?? proj.type === 'customer',
    fiveStates: {
      execution: proj.executionStatus,
      schedule: proj.scheduleStatus,
      blocking: {
        state: criticalBlockers.length > 0 ? 'blocked' : 'clear',
        openCount: criticalBlockers.length,
      },
      review: {
        state:
          proj.acceptanceStatus === 'rejected'
            ? 'rejected'
            : proj.acceptanceStatus === 'accepted'
              ? 'accepted'
              : awaitingReview.length > 0
                ? 'awaiting'
                : proj.acceptanceStatus === 'partial'
                  ? 'partial'
                  : 'none',
        inReviewCount: awaitingReview.length,
        acceptanceStatus: proj.acceptanceStatus,
      },
      availableOutput: {
        assetCount: linkedAssets.length,
        productCount: linkedProducts.length,
        sourceCount: linkedSources.length,
        summary: meta?.primaryOutputSummary ?? '',
      },
    },
    counts: {
      totalTasks: tasks.length,
      completedTasks: tasks.filter((t) => t.status === 'completed').length,
      inProgressTasks: tasks.filter((t) => t.status === 'in_progress').length,
      readyTasks: tasks.filter((t) => t.status === 'ready').length,
      backlogTasks: tasks.filter((t) => t.status === 'backlog').length,
      inReviewTasks: tasks.filter((t) => t.status === 'in_review').length,
      blockedTasks: tasks.filter((t) => t.status === 'blocked' || t.blockerState === 'open').length,
      cancelledTasks: tasks.filter((t) => t.status === 'cancelled').length,
      overdueTasks: tasks.filter((t) => t.dueAt && t.dueAt.slice(0, 10) < nowDay && t.status !== 'completed' && t.status !== 'cancelled').length,
      phaseCount: world.projectPhases.filter((p) => p.projectId === projectId && !p.archivedAt).length,
      workPackageCount: world.workPackages.filter((w) => w.projectId === projectId && !w.archivedAt).length,
    },
    criticalBlockers,
    awaitingReview,
    upcomingCommitments,
    currentFocus,
    teamResponsibilities,
    linkedAssets,
    linkedSources,
    linkedProducts,
    recentActivity: history.slice(0, 10),
    eligibleOptions: {
      workspaces: world.workspaces.filter((w) => w.status === 'active').map((w) => ({ id: w.id, name: w.name })),
      users: world.internalUsers.filter((u) => u.active).map((u) => ({ id: u.id, displayName: u.displayName, title: u.title })),
      teams: world.teams.map((t) => ({ id: t.id, name: t.name })),
      customers: world.customerOrganizations.map((c) => ({ id: c.id, name: c.name })),
      assets: world.assets.slice(0, 30).map((a) => ({
        id: a.id,
        title: a.name,
        latestVersionId: a.latestVersionId,
        latestVersionLabel: world.assetVersions.find((v) => v.id === a.latestVersionId)?.versionLabel ?? null,
      })),
      sources: world.sources.slice(0, 30).map((s) => ({ id: s.id, name: s.name })),
      products: world.products.map((p) => ({ id: p.id, name: p.name })),
      qualityIssues: world.qualityIssues.filter((q) => q.status === 'open').slice(0, 20).map((q) => ({ id: q.id, summary: q.title, status: q.status })),
      operations: world.operations.slice(0, 20).map((o) => ({ id: o.id, title: `${o.type} (${o.status})` })),
    },
  }
}

export function selectPortfolioFilterOptions(world: SimulationWorld, ctx: ActivePersonaContext) {
  if (ctx.isInactive || ctx.isExternal) {
    return { workspaces: [], users: [], teams: [], customers: [], assets: [] }
  }
  return {
    workspaces: world.workspaces.filter((w) => w.status === 'active').map((w) => ({ id: w.id, name: w.name })),
    users: world.internalUsers.filter((u) => u.active).map((u) => ({ id: u.id, displayName: u.displayName, title: u.title })),
    teams: world.teams.map((t) => ({ id: t.id, name: t.name })),
    customers: world.customerOrganizations.map((c) => ({ id: c.id, name: c.name })),
    assets: world.assets.slice(0, 25).map((a) => ({ id: a.id, title: a.name })),
  }
}
