import type {
  ProjectDeliverable,
  SimulationWorld,
} from '../domain/types'
import { canViewProject, type ActivePersonaContext } from '../permissions/access'
import { addUtcDays, computePersonCapacity, getDefaultWeekWindow } from './capacity'
import {
  computeScheduleCpm,
  computeWeightedExecutionProgress,
  evaluateDeliverableReadiness,
  signedWorkingDayDiff,
  type CpmResult,
  type ExecutionProgressResult,
  type SchedulableTaskNode,
} from './schedulingEngine'

export interface ProjectTimelineRowDTO {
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

export interface ProjectCalendarEventDTO {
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
}

export interface ProjectResourceRowDTO {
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
  /** Sensitive/unauthorized project hours aggregated without revealing project names. */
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
}

export interface ArchivePreflightDTO {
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

export function selectProjectTemplates(world: SimulationWorld, ctx: ActivePersonaContext) {
  return world.projectTemplates.filter(
    (tpl) => tpl.scope === 'org' || tpl.ownerUserId === ctx.user.id || ctx.isOrgAdmin,
  )
}

export function selectProjectArchivePreflight(
  world: SimulationWorld,
  projectId: string,
): ArchivePreflightDTO {
  const pTasks = world.tasks.filter((t) => t.projectId === projectId)
  const activeTasksCount = pTasks.filter((t) => t.status !== 'completed' && t.status !== 'cancelled').length
  const pendingReviewsCount = pTasks.filter((t) => t.status === 'in_review').length
  const pendingDecisionsCount = world.decisionRequests.filter(
    (d) => d.projectId === projectId && d.status === 'pending',
  ).length
  const openDeliverablesCount = world.projectDeliverables.filter(
    (d) => d.projectId === projectId && evaluateDeliverableReadiness(d) !== 'ready',
  ).length
  const activeSchedulesCount = world.schedules.filter((s) => s.projectId === projectId && s.enabled).length
  const dataLinks = world.projectDataLinks.filter((l) => l.projectId === projectId)
  const linkedAssetsCount = dataLinks.filter((l) => l.entityKind === 'asset' || l.entityKind === 'asset_version').length
  const reusableOutputsCount = dataLinks.filter((l) => l.relationKind === 'generated_output').length
  const openDependenciesCount = world.taskDependencies.filter((d) => d.projectId === projectId).length
  return {
    activeTasksCount,
    pendingReviewsCount,
    pendingDecisionsCount,
    openDeliverablesCount,
    activeSchedulesCount,
    linkedAssetsCount,
    reusableOutputsCount,
    openDependenciesCount,
    hasWarnings:
      activeTasksCount > 0 || pendingReviewsCount > 0 || pendingDecisionsCount > 0 || openDeliverablesCount > 0,
  }
}

export function selectProjectPlanningBundle(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
  projectId: string,
  options?: { windowDays?: number; windowStart?: string },
) {
  const proj = world.projects.find((p) => p.id === projectId)
  if (!proj || ctx.isExternal || !canViewProject(ctx, proj)) return null

  const projMeta = world.projectMeta.find((m) => m.projectId === projectId)
  const todayYmd = world.simulationNow.slice(0, 10)
  const canEdit = !ctx.isReadOnly && (ctx.isOrgAdmin || proj.managerUserId === ctx.user.id || proj.memberUserIds.includes(ctx.user.id))
  const canApprove = !ctx.isReadOnly && (ctx.isOrgAdmin || proj.managerUserId === ctx.user.id)
  const userMap = new Map(world.internalUsers.map((u) => [u.id, u]))
  const teamMap = new Map(world.teams.map((t) => [t.id, t]))
  const phaseMap = new Map(world.projectPhases.filter((p) => p.projectId === projectId && !p.archivedAt).map((p) => [p.id, p]))
  const wpMap = new Map(world.workPackages.filter((w) => w.projectId === projectId && !w.archivedAt).map((w) => [w.id, w]))
  const tpmMap = new Map(world.taskProjectMeta.map((m) => [m.taskId, m]))
  const assetMap = new Map(world.assets.map((a) => [a.id, a]))
  const verMap = new Map(world.assetVersions.map((v) => [v.id, v]))
  const sourceMap = new Map(world.sources.map((s) => [s.id, s]))

  const projTasks = world.tasks.filter((t) => t.projectId === projectId)
  const parentIds = new Set(
    projTasks.map((t) => tpmMap.get(t.id)?.parentTaskId).filter((x): x is string => Boolean(x)),
  )

  const blockersByTask = new Map<string, typeof world.taskBlockers>()
  for (const blk of world.taskBlockers) {
    if (blk.projectId !== projectId) continue
    const arr = blockersByTask.get(blk.taskId) ?? []
    arr.push(blk)
    blockersByTask.set(blk.taskId, arr)
  }

  const baselines = world.projectBaselines
    .filter((b) => b.projectId === projectId)
    .sort((a, b) => b.version - a.version)
  const approvedBaseline = baselines.find((b) => b.status === 'approved') ?? null

  const deps = world.taskDependencies.filter((d) => d.projectId === projectId)
  const schedNodes: SchedulableTaskNode[] = projTasks.map((t) => {
    const m = tpmMap.get(t.id)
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
  const cpm: CpmResult = computeScheduleCpm(schedNodes, deps, world.orgProfile)

  const timelineRows: ProjectTimelineRowDTO[] = projTasks.map((t) => {
    const m = tpmMap.get(t.id)
    const plannedStart = m?.plannedStartAt ? m.plannedStartAt.slice(0, 10) : null
    const plannedEnd = m?.plannedEndAt ? m.plannedEndAt.slice(0, 10) : t.dueAt ? t.dueAt.slice(0, 10) : null
    const deadline = t.dueAt ? t.dueAt.slice(0, 10) : null
    const bSnap = approvedBaseline?.taskSnapshots[t.id]
    const baselineStart = bSnap?.plannedStartAt ? bSnap.plannedStartAt.slice(0, 10) : null
    const baselineEnd = bSnap?.plannedEndAt ? bSnap.plannedEndAt.slice(0, 10) : null
    const varianceWorkingDays =
      plannedEnd && baselineEnd
        ? signedWorkingDayDiff(baselineEnd, plannedEnd, world.orgProfile)
        : null
    const cpmItem = cpm.items[t.id]
    const openBlockers = (blockersByTask.get(t.id) ?? []).filter((b) => !b.resolvedAt).length
    return {
      taskId: t.id,
      code: m?.code ?? t.id,
      title: t.title,
      status: t.status,
      priority: t.priority,
      phaseId: m?.phaseId ?? null,
      phaseTitle: m?.phaseId ? phaseMap.get(m.phaseId)?.title ?? null : null,
      workPackageId: m?.workPackageId ?? null,
      workPackageTitle: m?.workPackageId ? wpMap.get(m.workPackageId)?.title ?? null : null,
      parentTaskId: m?.parentTaskId ?? null,
      isSummaryRow: parentIds.has(t.id),
      teamId: m?.teamId ?? null,
      teamName: m?.teamId ? teamMap.get(m.teamId)?.name ?? null : null,
      assigneeIds: t.assigneeIds,
      assigneeNames: t.assigneeIds.map((uid) => userMap.get(uid)?.displayName ?? uid),
      plannedStart,
      plannedEnd,
      deadline,
      actualStart: m?.actualStartAt ? m.actualStartAt.slice(0, 10) : null,
      actualEnd: t.completedAt ? t.completedAt.slice(0, 10) : null,
      durationWorkingDays: m?.durationWorkingDays ?? null,
      estimatedHours: m?.estimatedHours ?? null,
      baselineStart,
      baselineEnd,
      varianceWorkingDays,
      isCritical: Boolean(cpmItem?.isCritical),
      totalFloat: cpmItem ? cpmItem.totalFloat : null,
      isUnscheduled: !plannedStart || !plannedEnd,
      isOverdue: Boolean(deadline && deadline < todayYmd && t.status !== 'completed' && t.status !== 'cancelled'),
      isScopeAddition: Boolean(approvedBaseline && !bSnap && t.status !== 'cancelled'),
      blockerCount: openBlockers,
    }
  })

  // Milestones with readiness verification
  const milestones = world.milestones
    .filter((m) => m.projectId === projectId)
    .map((m) => {
      const mm = world.milestoneMeta.find((x) => x.milestoneId === m.id)
      const requiredTasks = (mm?.requiredTaskIds ?? []).map((tid) => {
        const tk = projTasks.find((t) => t.id === tid)
        return {
          taskId: tid,
          title: tk?.title ?? tid,
          status: tk?.status ?? 'backlog',
          completed: tk?.status === 'completed',
        }
      })
      const allRequiredDone = requiredTasks.length > 0 && requiredTasks.every((rt) => rt.completed)
      const dueYmd = m.dueAt.slice(0, 10)
      return {
        id: m.id,
        title: m.title,
        dueAt: dueYmd,
        completedAt: m.completedAt ? m.completedAt.slice(0, 10) : null,
        description: mm?.description ?? '',
        ownerUserId: mm?.ownerUserId ?? proj.managerUserId,
        ownerName: userMap.get(mm?.ownerUserId ?? proj.managerUserId)?.displayName ?? '—',
        expectedOutput: mm?.expectedOutput ?? '',
        evidenceNote: mm?.evidenceNote ?? null,
        riskNote: mm?.riskNote ?? null,
        acceptanceNote: mm?.acceptanceNote ?? null,
        requiredTasks,
        canMarkAchieved: canApprove && !m.completedAt && allRequiredDone,
        isAtRisk: !m.completedAt && (dueYmd < todayYmd || Boolean(mm?.riskNote)),
        isPastDueUnachieved: !m.completedAt && dueYmd < todayYmd,
      }
    })

  // Deliverables & readiness (never conflating ready / delivered / accepted)
  const deliverables: Array<ProjectDeliverable & { ownerName: string; readiness: 'ready' | 'not_ready' | 'partial_unknown'; mandatoryUnmetCount: number; mandatoryUnknownCount: number }> =
    world.projectDeliverables
      .filter((d) => d.projectId === projectId)
      .map((d) => {
        const readiness = evaluateDeliverableReadiness(d)
        const mandatory = d.conditions.filter((c) => c.mandatory)
        return {
          ...d,
          ownerName: userMap.get(d.ownerUserId)?.displayName ?? '—',
          readiness,
          mandatoryUnmetCount: mandatory.filter((c) => c.status === 'unmet').length,
          mandatoryUnknownCount: mandatory.filter((c) => c.status === 'unknown').length,
        }
      })

  // Project calendar events (projected from canonical entities — zero duplication!)
  const calendarEvents: ProjectCalendarEventDTO[] = []
  for (const row of timelineRows) {
    if (row.plannedStart && row.plannedEnd) {
      calendarEvents.push({
        id: `cal-span-${row.taskId}`,
        kind: row.status === 'in_review' ? 'review' : 'task_span',
        title: row.title,
        date: row.plannedStart,
        endDate: row.plannedEnd,
        entityKind: 'task',
        entityId: row.taskId,
        status: row.status,
        assigneeNames: row.assigneeNames,
        canReschedule: canEdit && row.status !== 'completed' && row.status !== 'cancelled',
      })
    } else if (row.deadline) {
      calendarEvents.push({
        id: `cal-due-${row.taskId}`,
        kind: 'task_due',
        title: row.title,
        date: row.deadline,
        endDate: null,
        entityKind: 'task',
        entityId: row.taskId,
        status: row.status,
        assigneeNames: row.assigneeNames,
        canReschedule: canEdit && row.status !== 'completed' && row.status !== 'cancelled',
      })
    }
  }
  for (const ms of milestones) {
    calendarEvents.push({
      id: `cal-ms-${ms.id}`,
      kind: 'milestone',
      title: `نقطه عطف: ${ms.title}`,
      date: ms.dueAt,
      endDate: null,
      entityKind: 'milestone',
      entityId: ms.id,
      status: ms.completedAt ? 'completed' : ms.isAtRisk ? 'at_risk' : 'planned',
      assigneeNames: [ms.ownerName],
      canReschedule: canApprove && !ms.completedAt,
    })
  }
  for (const deliv of deliverables) {
    if (deliv.plannedDate) {
      calendarEvents.push({
        id: `cal-deliv-${deliv.id}`,
        kind: 'deliverable',
        title: `خروجی: ${deliv.title}`,
        date: deliv.plannedDate,
        endDate: null,
        entityKind: 'deliverable',
        entityId: deliv.id,
        status: deliv.readiness,
        assigneeNames: [deliv.ownerName],
        canReschedule: false,
      })
    }
  }
  // Authorized member absence blocks
  for (const ub of world.unavailableBlocks) {
    if (!proj.memberUserIds.includes(ub.userId)) continue
    calendarEvents.push({
      id: `cal-abs-${ub.id}`,
      kind: 'absence',
      title: `عدم دسترس: ${userMap.get(ub.userId)?.displayName ?? 'عضو'}`,
      date: ub.startDate,
      endDate: ub.endDate,
      entityKind: 'user',
      entityId: ub.userId,
      status: 'unavailable',
      assigneeNames: [userMap.get(ub.userId)?.displayName ?? ''],
      canReschedule: false,
    })
  }

  // FP-03 integrated capacity (NEVER double-counts multi-team or leaks restricted project names!)
  const defaultWin = getDefaultWeekWindow(world)
  const windowStart = options?.windowStart ?? defaultWin.windowStart
  const windowDays = options?.windowDays ?? 7
  const windowEnd = addUtcDays(windowStart, windowDays - 1)
  const seenMemberIds = new Set(proj.memberUserIds)
  const skillNameMap = new Map(world.skills.map((s) => [s.id, s.name]))
  const authorizedProjectIds = new Set(
    world.projects.filter((p) => !ctx.isExternal && canViewProject(ctx, p)).map((p) => p.id),
  )

  const resources: ProjectResourceRowDTO[] = [...seenMemberIds]
    .map((uid) => {
      const user = userMap.get(uid)
      if (!user) return null
      const cap = computePersonCapacity(world, uid, windowStart, windowEnd)
      const userAllocs = world.capacityAllocations.filter(
        (a) =>
          a.userId === uid &&
          a.status !== 'cancelled' &&
          a.startDate <= windowEnd &&
          a.endDate >= windowStart,
      )
      const workDaysPerWeek = Math.max(world.orgProfile.workingDays.length, 1)
      let currentProjectHours = 0
      let otherAuthorizedProjectHours = 0
      let restrictedOtherHours = 0
      const mappedAllocs = userAllocs.map((a) => {
        const isCurrent = a.projectId === projectId
        const isAuth = !a.projectId || authorizedProjectIds.has(a.projectId)
        const prj = a.projectId ? world.projects.find((p) => p.id === a.projectId) : null
        const proRated = Number(((a.hoursPerWeek / workDaysPerWeek) * Math.min(cap.workingDaysCount, workDaysPerWeek)).toFixed(1))
        if (isCurrent) currentProjectHours += proRated
        else if (isAuth) otherAuthorizedProjectHours += proRated
        else restrictedOtherHours += proRated
        return {
          id: a.id,
          title: isAuth ? a.title : 'تعهد مجاز در پروژه دیگر',
          projectId: isAuth ? a.projectId : null,
          projectLabel: isAuth ? (prj?.name ?? 'تعهد عمومی') : 'پروژه محدودشده',
          isCurrentProject: isCurrent,
          isAuthorized: isAuth,
          startDate: a.startDate,
          endDate: a.endDate,
          hoursPerWeek: a.hoursPerWeek,
          effortKnown: a.effortKnown,
        }
      })

      // Avoid double-counting parent + child task counts for unknown effort
      const assignedLeafUnknown = projTasks.filter(
        (t) =>
          !parentIds.has(t.id) &&
          t.status !== 'completed' &&
          t.status !== 'cancelled' &&
          t.assigneeIds.includes(uid) &&
          tpmMap.get(t.id)?.estimatedHours === null,
      )
      const skillNames = world.personSkills
        .filter((ps) => ps.userId === uid)
        .map((ps) => skillNameMap.get(ps.skillId) ?? ps.skillId)

      return {
        userId: uid,
        displayName: user.displayName,
        title: user.title,
        teamIds: user.teamIds,
        teamNames: user.teamIds.map((tid) => teamMap.get(tid)?.name ?? tid),
        skillNames,
        baseCapacityHours: cap.baseCapacityHours,
        unavailableHours: cap.unavailableHours,
        availableCapacityHours: cap.availableCapacityHours,
        currentProjectHours: Number(currentProjectHours.toFixed(1)),
        otherAuthorizedProjectHours: Number(otherAuthorizedProjectHours.toFixed(1)),
        restrictedOtherHours: Number(restrictedOtherHours.toFixed(1)),
        plannedAllocationHours: cap.plannedAllocationHours,
        remainingCapacityHours: cap.remainingCapacityHours,
        overAllocationHours: cap.overAllocationHours,
        utilizationRatio: cap.utilizationRatio,
        status: cap.status,
        unknownEffortTaskCount: assignedLeafUnknown.length,
        assignedTaskIds: projTasks
          .filter((t) => t.status !== 'completed' && t.status !== 'cancelled' && t.assigneeIds.includes(uid))
          .map((t) => t.id),
        allocations: mappedAllocs,
      }
    })
    .filter((x): x is ProjectResourceRowDTO => Boolean(x))

  // Project control & 5 independent dimensions (NO synthetic overall %!)
  const executionProgress: ExecutionProgressResult = computeWeightedExecutionProgress({
    baseline: approvedBaseline,
    currentTasks: projTasks.map((t) => {
      const m = tpmMap.get(t.id)
      return {
        id: t.id,
        status: t.status,
        weight: t.weight,
        estimatedHours: m?.estimatedHours ?? null,
        parentTaskId: m?.parentTaskId ?? null,
        mandatoryCriteriaUnmet: Boolean(m?.criteria.some((c) => c.mandatory && !c.done)),
        reviewPending: t.status === 'in_review',
      }
    }),
  })

  // Requirement coverage dimension (honest unavailable when FP-08 data absent)
  const projReqs = world.requirements.filter((r) => r.projectId === projectId)
  const reqElements = world.informationElements.filter((el) => projReqs.some((r) => r.id === el.requirementId))
  const requirementCoverage =
    reqElements.length > 0
      ? {
          available: true,
          baselineRatio: approvedBaseline?.requirementCoverageAtBaseline ?? null,
          currentRatio: Number(
            (reqElements.filter((e) => e.coverageState === 'full').length / reqElements.length).toFixed(3),
          ),
          totalElements: reqElements.length,
          coveredElements: reqElements.filter((e) => e.coverageState === 'full').length,
        }
      : { available: false, baselineRatio: null, currentRatio: null, totalElements: 0, coveredElements: 0 }

  // Formal acceptance dimension (not_applicable for internal projects!)
  const projDeliveries = world.deliveries.filter((d) => d.projectId === projectId)
  const projAcceptances = world.acceptances.filter((a) => projDeliveries.some((d) => d.id === a.deliveryId))
  const formalAcceptance =
    proj.type === 'customer'
      ? {
          applicable: true,
          state: projAcceptances.length > 0 ? projAcceptances[0].decision : 'awaiting',
          recordCount: projAcceptances.length,
        }
      : { applicable: false, state: 'not_applicable' as const, recordCount: 0 }

  // Schedule variance dimension vs approved baseline
  const maxCurrentEnd = timelineRows
    .map((r) => r.plannedEnd)
    .filter((x): x is string => Boolean(x))
    .sort()
    .slice(-1)[0] ?? null
  const baselineEnd = approvedBaseline?.baselineEndDate ?? null
  const overallVarianceDays =
    maxCurrentEnd && baselineEnd
      ? signedWorkingDayDiff(baselineEnd, maxCurrentEnd, world.orgProfile)
      : null
  const overdueCount = timelineRows.filter((r) => r.isOverdue).length
  const scheduleState: 'behind_schedule' | 'overdue' | 'ahead' | 'on_track' | 'unscheduled' | 'unable_to_forecast' | 'continuous' =
    projMeta?.isContinuous
      ? 'continuous'
      : overdueCount > 0
        ? 'overdue'
        : overallVarianceDays !== null && overallVarianceDays > 0
          ? 'behind_schedule'
          : overallVarianceDays !== null && overallVarianceDays < 0
            ? 'ahead'
            : maxCurrentEnd && baselineEnd
              ? 'on_track'
              : !maxCurrentEnd
                ? 'unscheduled'
                : 'unable_to_forecast'

  // Project data links with cross-client safety (never disclose other customers!)
  const dataLinks = world.projectDataLinks
    .filter((l) => l.projectId === projectId)
    .map((l) => {
      let label = l.entityId
      let latestVersionLabel: string | null = null
      let modality: string | null = null
      let sharedProjectCount = 1
      if (l.entityKind === 'asset' || l.entityKind === 'asset_version') {
        const a = assetMap.get(l.entityId)
        label = a?.name ?? l.entityId
        modality = a?.modality ?? null
        const latestVer = a ? verMap.get(a.latestVersionId) : null
        latestVersionLabel = latestVer?.versionLabel ?? null
        // Count how many projects reuse it WITHOUT disclosing unauthorized client names
        sharedProjectCount = new Set(
          world.projectDataLinks.filter((other) => other.entityId === l.entityId).map((other) => other.projectId),
        ).size
      } else if (l.entityKind === 'source') {
        label = sourceMap.get(l.entityId)?.name ?? l.entityId
      } else if (l.entityKind === 'product') {
        label = world.products.find((p) => p.id === l.entityId)?.name ?? l.entityId
      }
      return {
        ...l,
        label,
        modality,
        latestVersionLabel,
        hasNewerVersion: Boolean(l.pinnedVersionLabel && latestVersionLabel && l.pinnedVersionLabel !== latestVersionLabel),
        sharedProjectCount,
      }
    })

  // Available authorized assets & sources for linking picker
  const linkableAssets = world.assets.slice(0, 40).map((a) => ({
    id: a.id,
    name: a.name,
    modality: a.modality,
    versions: world.assetVersions
      .filter((v) => v.assetId === a.id)
      .map((v) => ({ id: v.id, label: v.versionLabel })),
  }))

  const linkableSources = world.sources.slice(0, 25).map((s) => ({
    id: s.id,
    name: s.name,
    status: s.status,
  }))

  const risks = world.projectRisks
    .filter((r) => r.projectId === projectId)
    .map((r) => ({ ...r, ownerName: userMap.get(r.ownerUserId)?.displayName ?? '—' }))
  const issues = world.projectIssues
    .filter((i) => i.projectId === projectId)
    .map((i) => ({ ...i, ownerName: userMap.get(i.ownerUserId)?.displayName ?? '—' }))
  const blockers = world.taskBlockers
    .filter((b) => b.projectId === projectId)
    .map((b) => ({
      ...b,
      taskTitle: projTasks.find((t) => t.id === b.taskId)?.title ?? b.taskId,
      reportedByName: userMap.get(b.reportedByUserId)?.displayName ?? '—',
    }))
  const scopeChanges = world.scopeChangeProposals
    .filter((s) => s.projectId === projectId)
    .map((s) => ({
      ...s,
      proposedByName: userMap.get(s.proposedByUserId)?.displayName ?? '—',
      decidedByName: s.decidedByUserId ? userMap.get(s.decidedByUserId)?.displayName ?? '—' : null,
    }))
  const events = world.projectEvents
    .filter((e) => e.projectId === projectId)
    .sort((a, b) => (a.createdAt < b.createdAt ? 1 : -1))
    .map((e) => ({
      ...e,
      actorName: userMap.get(e.actorId)?.displayName ?? 'سیستم',
    }))

  return {
    projectId,
    projectName: proj.name,
    projectType: proj.type,
    lifecycleStatus: projMeta?.lifecycleStatus ?? (projMeta?.status === 'archived' ? 'archived' : 'active'),
    isContinuous: Boolean(projMeta?.isContinuous),
    cadenceLabel: projMeta?.cadenceLabel ?? null,
    simulationToday: todayYmd,
    orgCalendar: {
      workingDays: world.orgProfile.workingDays,
      holidays: world.orgProfile.holidays,
      timezone: world.orgProfile.timezone,
      weekStartsOn: world.orgProfile.weekStartsOn,
    },
    canEdit,
    canApprove,
    timelineRows,
    dependencies: deps,
    cpm,
    milestones,
    calendarEvents,
    resourceWindow: { windowStart, windowEnd, windowDays },
    resources,
    unassignedTasksCount: projTasks.filter((t) => !parentIds.has(t.id) && t.status !== 'completed' && t.status !== 'cancelled' && t.assigneeIds.length === 0).length,
    risks,
    issues,
    blockers,
    dataLinks,
    linkableAssets,
    linkableSources,
    baselines,
    approvedBaseline,
    controlDimensions: {
      executionProgress,
      requirementCoverage,
      outputReadiness: {
        total: deliverables.length,
        ready: deliverables.filter((d) => d.readiness === 'ready').length,
        notReady: deliverables.filter((d) => d.readiness === 'not_ready').length,
        unknown: deliverables.filter((d) => d.readiness === 'partial_unknown').length,
      },
      formalAcceptance,
      scheduleVariance: {
        state: scheduleState,
        varianceWorkingDays: overallVarianceDays,
        baselineEnd,
        currentEnd: maxCurrentEnd,
        overdueCount,
      },
    },
    deliverables,
    scopeChanges,
    events,
    archivePreflight: selectProjectArchivePreflight(world, projectId),
    templates: selectProjectTemplates(world, ctx),
  }
}
