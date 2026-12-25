import type {
  BlockerState,
  CollaborationEntry,
  DecisionRequest,
  ExperienceProfileId,
  InboxItem,
  NotificationRecord,
  PersonalCalendarEvent,
  PersonalWorkType,
  SimulationWorld,
  Task,
  TaskStatus,
} from '../domain/types'
import { canViewAsset, canViewProject, canViewRequest, type ActivePersonaContext } from '../permissions/access'
import { addDaysYmd, extractLocalYmdInTimezone } from '../../shared/calendar/jalali'

export type MyWorkGroupKey =
  | 'today'
  | 'overdue'
  | 'this_week'
  | 'in_progress'
  | 'awaiting_review'
  | 'blocked'
  | 'no_due_date'
  | 'completed'

export interface UnifiedWorkItemDTO {
  id: string
  originKind: 'task' | 'decision'
  originId: string
  workType: PersonalWorkType
  title: string
  description: string
  status: TaskStatus
  priority: 'low' | 'medium' | 'high'
  group: MyWorkGroupKey
  projectId: string | null
  projectName: string
  workspaceId: string | null
  workspaceName: string
  teamIds: string[]
  assigneeIds: string[]
  assigneeNames: string[]
  reviewerUserId: string | null
  reviewerName: string | null
  dueAt: string | null
  isDateOnly: boolean
  blockerState: BlockerState
  blockerNote: string | null
  blockerResponseNote: string | null
  correctionNote: string | null
  acceptanceCriteria: string[]
  requiresEvidence: boolean
  evidenceNote: string | null
  relatedAssetIds: string[]
  relatedAssetNames: string[]
  relatedSourceId: string | null
  relatedSourceName: string | null
  dependencies: Array<{ id: string; title: string; status: TaskStatus }>
  targetRoute: string
  canStart: boolean
  canSubmitReview: boolean
  canRequestCorrection: boolean
  canComplete: boolean
  canReportBlocker: boolean
  canResolveBlocker: boolean
  canReassign: boolean
  canEditDeadline: boolean
  decisionId: string | null
  createdAt: string
}

export interface InboxItemDTO {
  id: string
  kind: InboxItem['kind']
  title: string
  summary: string
  entityKind: InboxItem['entityKind']
  entityId: string
  senderId: string
  senderName: string
  recipientUserIds: string[]
  projectId: string | null
  projectName: string | null
  workspaceId: string | null
  actionRequired: boolean
  status: InboxItem['status']
  createdAt: string
  dueAt: string | null
  decisionId: string | null
  isRead: boolean
  isArchived: boolean
  isResolved: boolean
  isSentByMe: boolean
  snoozedUntil: string | null
  decision: DecisionRequest | null
  targetRoute: string
}

export function classifyWorkGroup(task: Task, todayYmd: string): MyWorkGroupKey {
  if (task.status === 'completed' || task.status === 'cancelled') return 'completed'
  if (task.status === 'blocked') return 'blocked'
  if (task.status === 'in_review') return 'awaiting_review'
  if (!task.dueAt) {
    return task.status === 'in_progress' ? 'in_progress' : 'no_due_date'
  }
  const dueYmd = task.dueAt.slice(0, 10)
  if (dueYmd < todayYmd) return 'overdue'
  if (dueYmd === todayYmd) return 'today'
  const weekEndYmd = addDaysYmd(todayYmd, 7)
  if (task.status === 'in_progress') return 'in_progress'
  if (dueYmd <= weekEndYmd) return 'this_week'
  return 'no_due_date'
}

export function resolveEntityTargetRoute(
  entityKind: string,
  entityId: string,
  projectId: string | null,
  workspaceId: string | null,
  isExternal: boolean,
): string {
  if (isExternal) return '/overview'
  if (entityKind === 'task') return `/my-work?inspect=${entityId}`
  if (entityKind === 'decision') return `/inbox?tab=decisions&item=${entityId}`
  if (entityKind === 'source') return '/sources'
  if (entityKind === 'asset') return '/catalog'
  if (entityKind === 'project' && workspaceId) return `/workspaces/${workspaceId}/projects/${entityId}`
  if (entityKind === 'operation' && workspaceId && projectId) return `/workspaces/${workspaceId}/projects/${projectId}/operations`
  return '/my-work'
}

function getUserDisplayName(world: SimulationWorld, userId: string): string {
  return (
    world.internalUsers.find((u) => u.id === userId)?.displayName ??
    world.customerContacts.find((c) => c.id === userId)?.displayName ??
    'کاربر'
  )
}

export function canUserAccessTask(world: SimulationWorld, ctx: ActivePersonaContext, task: Task): boolean {
  if (ctx.isExternal || ctx.isInactive) return false
  const proj = world.projects.find((p) => p.id === task.projectId)
  if (!proj) return false
  return canViewProject(ctx, proj)
}

export function buildUnifiedWorkItems(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
  opts?: { scope?: 'mine' | 'team' | 'all' },
): UnifiedWorkItemDTO[] {
  if (ctx.isExternal || ctx.isInactive) return []
  const scope = opts?.scope ?? 'mine'
  const todayYmd = extractLocalYmdInTimezone(world.simulationNow, world.orgProfile.timezone)
  const metaMap = new Map(world.taskWorkflowMeta.map((m) => [m.taskId, m]))
  const projMap = new Map(world.projects.map((p) => [p.id, p]))
  const wsMap = new Map(world.workspaces.map((w) => [w.id, w]))
  const assetMap = new Map(world.assets.map((a) => [a.id, a]))
  const sourceMap = new Map(world.sources.map((s) => [s.id, s]))
  const taskMap = new Map(world.tasks.map((t) => [t.id, t]))

  const decisionByTaskId = new Map<string, DecisionRequest>()
  for (const d of world.decisionRequests) {
    if (d.entityKind === 'task' && d.audience === 'internal') {
      decisionByTaskId.set(d.entityId, d)
    }
  }

  const canManageProjectTask = (projectId: string) => {
    if (ctx.isReadOnly) return false
    if (ctx.isOrgAdmin) return true
    const p = projMap.get(projectId)
    return Boolean(p && p.managerUserId === ctx.user.id)
  }

  const visibleTasks = world.tasks.filter((t) => {
    if (!canUserAccessTask(world, ctx, t)) return false
    const meta = metaMap.get(t.id)
    if (scope === 'mine') {
      return (
        t.assigneeIds.includes(ctx.user.id) ||
        meta?.reviewerUserId === ctx.user.id ||
        (ctx.isOrgAdmin && (t.status === 'blocked' || t.status === 'in_review'))
      )
    }
    if (scope === 'team') {
      const teamMembers = new Set(
        world.internalUsers.filter((u) => u.teamIds.some((tid) => ctx.user.teamIds.includes(tid))).map((u) => u.id),
      )
      return t.assigneeIds.some((id) => teamMembers.has(id))
    }
    return true
  })

  return visibleTasks.map((t) => {
    const meta = metaMap.get(t.id)
    const proj = projMap.get(t.projectId)
    const ws = proj ? wsMap.get(proj.workspaceId) : undefined
    const isAssignee = t.assigneeIds.includes(ctx.user.id)
    const isReviewer = meta?.reviewerUserId === ctx.user.id || ctx.isOrgAdmin || ctx.personas.includes('R12')
    const isManager = canManageProjectTask(t.projectId)
    const isProcessing = meta?.workType === 'processing'
    const writable = !ctx.isReadOnly && (isAssignee || isManager || isReviewer)
    const decision = decisionByTaskId.get(t.id)

    return {
      id: t.id,
      originKind: 'task',
      originId: t.id,
      workType: meta?.workType ?? 'task',
      title: t.title,
      description: meta?.description ?? '',
      status: t.status,
      priority: t.priority,
      group: classifyWorkGroup(t, todayYmd),
      projectId: proj?.id ?? null,
      projectName: proj?.name ?? '',
      workspaceId: ws?.id ?? null,
      workspaceName: ws?.name ?? '',
      teamIds: proj?.teamIds ?? [],
      assigneeIds: [...t.assigneeIds],
      assigneeNames: t.assigneeIds.map((id) => getUserDisplayName(world, id)),
      reviewerUserId: meta?.reviewerUserId ?? null,
      reviewerName: meta?.reviewerUserId ? getUserDisplayName(world, meta.reviewerUserId) : null,
      dueAt: t.dueAt,
      isDateOnly: meta?.isDateOnly ?? true,
      blockerState: meta?.blockerState ?? (t.status === 'blocked' ? 'open' : 'none'),
      blockerNote: meta?.blockerNote ?? null,
      blockerResponseNote: meta?.blockerResponseNote ?? null,
      correctionNote: meta?.correctionNote ?? null,
      acceptanceCriteria: meta?.acceptanceCriteria ?? [],
      requiresEvidence: meta?.requiresEvidence ?? false,
      evidenceNote: meta?.evidenceNote ?? null,
      relatedAssetIds: [...t.assetIds],
      relatedAssetNames: t.assetIds.map((id) => assetMap.get(id)?.name ?? id),
      relatedSourceId: meta?.relatedSourceId ?? null,
      relatedSourceName: meta?.relatedSourceId ? (sourceMap.get(meta.relatedSourceId)?.name ?? null) : null,
      dependencies: t.dependsOnTaskIds
        .map((depId) => taskMap.get(depId))
        .filter((d): d is Task => Boolean(d))
        .map((d) => ({ id: d.id, title: d.title, status: d.status })),
      targetRoute: proj ? `/workspaces/${proj.workspaceId}/projects/${proj.id}` : '/my-work',
      canStart: writable && (t.status === 'backlog' || t.status === 'ready'),
      canSubmitReview: writable && t.status === 'in_progress',
      canRequestCorrection: !ctx.isReadOnly && isReviewer && (t.status === 'in_review'),
      // Processing operations must NOT be falsely completed via manual task check!
      canComplete:
        !ctx.isReadOnly &&
        !isProcessing &&
        (t.status === 'in_review' ? isReviewer : (writable && t.status === 'in_progress' && !meta?.requiresEvidence)),
      canReportBlocker: writable && (t.status === 'ready' || t.status === 'in_progress'),
      canResolveBlocker: !ctx.isReadOnly && (isManager || isAssignee) && t.status === 'blocked',
      canReassign: isManager,
      canEditDeadline: isManager || (!ctx.isReadOnly && isAssignee),
      decisionId: decision?.id ?? null,
      createdAt: t.createdAt,
    }
  })
}

export function selectRoleExperienceSnapshot(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
  requestedProfile?: ExperienceProfileId,
) {
  // Presentation context NEVER expands permissions!
  const effectiveProfile: ExperienceProfileId = ctx.isExternal ? 'E07' : (requestedProfile && requestedProfile !== 'E07' ? requestedProfile : ctx.experienceProfile)
  const todayYmd = extractLocalYmdInTimezone(world.simulationNow, world.orgProfile.timezone)

  if (effectiveProfile === 'E07' || ctx.isExternal) {
    const custOrgId = ctx.user.customerOrgId
    const myRequests = world.requests
      .filter((r) => custOrgId !== null && r.customerOrgId === custOrgId)
      .map((r) => ({ id: r.id, title: r.title, status: r.operationalStatus, updatedAt: r.updatedAt }))
    const myProjects = world.projects
      .filter((p) => custOrgId !== null && p.customerOrgId === custOrgId)
      .map((p) => ({ id: p.id, name: p.name, phase: p.phase, scheduleStatus: p.scheduleStatus, acceptanceStatus: p.acceptanceStatus, targetEndAt: p.targetEndAt }))
    const myDeliveries = world.deliveries
      .filter((d) => custOrgId !== null && d.customerOrgId === custOrgId)
      .map((d) => ({ id: d.id, title: d.title, status: d.status, deliveredAt: d.deliveredAt }))
    const myDecisions = world.decisionRequests
      .filter((d) => d.audience === 'external' && custOrgId !== null && d.customerOrgId === custOrgId)
      .map((d) => ({ id: d.id, kind: d.kind, title: d.title, status: d.status, dueAt: d.dueAt, contextSummary: d.contextSummary }))
    const myMessages = world.collaborationEntries
      .filter((c) => c.audience === 'external' && custOrgId !== null && c.customerOrgId === custOrgId)
      .map((c) => ({ id: c.id, entityKind: c.entityKind, entityId: c.entityId, authorName: c.authorName, body: c.body, createdAt: c.createdAt }))
    return {
      profile: 'E07' as ExperienceProfileId,
      todayYmd,
      timezone: world.orgProfile.timezone,
      customer: {
        orgName: ctx.customerOrg?.name ?? '',
        requests: myRequests,
        projects: myProjects,
        deliveries: myDeliveries,
        pendingDecisions: myDecisions,
        messages: myMessages,
      },
    }
  }

  const workItems = buildUnifiedWorkItems(world, ctx, { scope: 'mine' })
  const visibleProjects = world.projects.filter((p) => canViewProject(ctx, p))
  const visibleAssets = world.assets.filter((a) => canViewAsset(ctx, a))
  const visibleSources = world.sources.filter((s) =>
    ctx.isOrgAdmin || ctx.personas.includes('R03') || ctx.personas.includes('R07') || ctx.personas.includes('R08') || s.outputAssetIds.some((id) => visibleAssets.some((a) => a.id === id)),
  )
  const visibleRequests = world.requests.filter((r) => canViewRequest(ctx, r))
  const decisions = selectVisibleDecisions(world, ctx)
  const inbox = selectVisibleInboxItems(world, ctx)
  const recentActivity = world.activityEvents
    .filter((e) => e.audience === 'internal')
    .slice(0, 8)
    .map((e) => ({
      id: e.id,
      actorName: getUserDisplayName(world, e.actorId),
      action: e.action,
      summary: e.summary,
      entityKind: e.entityKind,
      entityId: e.entityId,
      createdAt: e.createdAt,
    }))

  const counts = {
    today: workItems.filter((w) => w.group === 'today').length,
    overdue: workItems.filter((w) => w.group === 'overdue').length,
    blocked: workItems.filter((w) => w.group === 'blocked').length,
    awaitingReview: workItems.filter((w) => w.group === 'awaiting_review').length,
    inProgress: workItems.filter((w) => w.group === 'in_progress').length,
    pendingDecisions: decisions.filter((d) => d.status === 'pending').length,
    unreadInbox: inbox.filter((i) => !i.isRead && !i.isArchived).length,
    actionInbox: inbox.filter((i) => i.actionRequired && !i.isResolved && !i.isArchived).length,
  }

  const upcomingCommitments = [
    ...world.milestones
      .filter((m) => !m.completedAt && visibleProjects.some((p) => p.id === m.projectId) && m.dueAt.slice(0, 10) >= todayYmd)
      .slice(0, 4)
      .map((m) => ({
        id: m.id,
        kind: 'milestone' as const,
        title: m.title,
        dueAt: m.dueAt.slice(0, 10),
        subtitle: world.projects.find((p) => p.id === m.projectId)?.name ?? '',
        to: '/calendar',
      })),
    ...world.deliveries
      .filter((d) => visibleProjects.some((p) => p.id === d.projectId))
      .slice(0, 3)
      .map((d) => ({
        id: d.id,
        kind: 'delivery' as const,
        title: d.title,
        dueAt: d.deliveredAt.slice(0, 10),
        subtitle: d.status,
        to: '/calendar',
      })),
  ].sort((a, b) => a.dueAt.localeCompare(b.dueAt)).slice(0, 6)

  // Experience-specific prioritized focus streams (genuinely distinct per profile!)
  const focusByProfile: Array<{ id: string; title: string; subtitle: string; meta: string; tone: 'neutral' | 'warning' | 'danger'; to: string }> = []

  if (effectiveProfile === 'E01') {
    for (const p of visibleProjects.filter((x) => x.scheduleStatus === 'at_risk' || x.scheduleStatus === 'delayed' || x.blockerNotes.length > 0).slice(0, 5)) {
      focusByProfile.push({
        id: `e1-${p.id}`,
        title: p.name,
        subtitle: p.blockerNotes[0] ?? p.riskNotes[0] ?? 'نیازمند توجه مدیریتی',
        meta: p.scheduleStatus === 'delayed' ? 'دارای تأخیر' : 'در معرض ریسک',
        tone: p.scheduleStatus === 'delayed' ? 'danger' : 'warning',
        to: `/workspaces/${p.workspaceId}/projects/${p.id}`,
      })
    }
  } else if (effectiveProfile === 'E02') {
    for (const s of visibleSources.filter((x) => x.status === 'schema_changed' || x.status === 'fetch_error' || x.status === 'needs_review').slice(0, 3)) {
      focusByProfile.push({
        id: `e2-src-${s.id}`,
        title: s.name,
        subtitle: s.status === 'schema_changed' ? 'تغییر ساختار شناسایی شده؛ ارزیابی مجدد لازم است' : 'منبع نیازمند پایش و تازه‌سازی',
        meta: 'منبع داده',
        tone: 'warning',
        to: '/sources',
      })
    }
    const stewarded = new Set(world.dataResponsibilities.filter((r) => r.entityKind === 'asset' && r.status !== 'ended').map((r) => r.entityId))
    for (const a of visibleAssets.filter((x) => !stewarded.has(x.id) || x.freshnessStatus === 'stale').slice(0, 3)) {
      focusByProfile.push({
        id: `e2-ast-${a.id}`,
        title: a.name,
        subtitle: !stewarded.has(a.id) ? 'دارایی فاقد متولی فعال' : 'نیازمند به‌روزرسانی تازگی داده',
        meta: 'دارایی داده',
        tone: 'warning',
        to: '/catalog',
      })
    }
    for (const g of world.dataGaps.slice(0, 2)) {
      focusByProfile.push({
        id: `e2-gap-${g.id}`,
        title: g.description,
        subtitle: 'شکاف موجودی ثبت‌شده در ارزیابی نیازمندی',
        meta: 'شکاف داده',
        tone: 'neutral',
        to: '/projects',
      })
    }
  } else if (effectiveProfile === 'E03') {
    for (const w of workItems.filter((x) => x.group === 'blocked' || x.group === 'overdue' || x.group === 'awaiting_review').slice(0, 6)) {
      focusByProfile.push({
        id: `e3-${w.id}`,
        title: w.title,
        subtitle: `${w.projectName} · ${w.assigneeNames.join('، ')}`,
        meta: w.group === 'blocked' ? 'متوقف' : w.group === 'overdue' ? 'عقب‌افتاده' : 'منتظر بررسی',
        tone: w.group === 'blocked' || w.group === 'overdue' ? 'danger' : 'warning',
        to: `/my-work?inspect=${w.id}`,
      })
    }
  } else if (effectiveProfile === 'E04') {
    for (const w of workItems.filter((x) => x.group !== 'completed').slice(0, 6)) {
      focusByProfile.push({
        id: `e4-${w.id}`,
        title: w.title,
        subtitle: w.projectName,
        meta: w.dueAt ? w.dueAt.slice(0, 10) : 'بدون موعد',
        tone: w.group === 'blocked' || w.group === 'overdue' ? 'danger' : 'neutral',
        to: `/my-work?inspect=${w.id}`,
      })
    }
  } else if (effectiveProfile === 'E05') {
    for (const qi of world.qualityIssues.filter((x) => x.status !== 'resolved').slice(0, 4)) {
      const ast = world.assets.find((a) => a.id === qi.assetId)
      focusByProfile.push({
        id: `e5-qi-${qi.id}`,
        title: qi.title,
        subtitle: ast?.name ?? qi.assetId,
        meta: qi.severity === 'high' ? 'اولویت بالا' : 'کیفیت',
        tone: qi.severity === 'high' ? 'danger' : 'warning',
        to: '/catalog',
      })
    }
    for (const a of visibleAssets.filter((x) => !x.metadataComplete).slice(0, 2)) {
      focusByProfile.push({
        id: `e5-meta-${a.id}`,
        title: a.name,
        subtitle: 'فراداده اجباری ناقص است',
        meta: 'حاکمیت داده',
        tone: 'warning',
        to: '/catalog',
      })
    }
  } else if (effectiveProfile === 'E06') {
    for (const op of world.operations.filter((x) => x.status === 'failed' || x.status === 'running').slice(0, 4)) {
      const p = world.projects.find((pr) => pr.id === op.projectId)
      focusByProfile.push({
        id: `e6-op-${op.id}`,
        title: `عملیات ${op.type}`,
        subtitle: op.failureMessage ?? p?.name ?? 'پایش اجرا',
        meta: op.status === 'failed' ? 'ناموفق' : 'در حال اجرا',
        tone: op.status === 'failed' ? 'danger' : 'neutral',
        to: p ? `/workspaces/${p.workspaceId}/projects/${p.id}/operations` : '/my-work',
      })
    }
    for (const st of world.storageLocations.filter((x) => !x.enabled || x.readOnly).slice(0, 2)) {
      focusByProfile.push({
        id: `e6-st-${st.id}`,
        title: st.role,
        subtitle: st.readOnly ? 'مقصد فقط‌خواندنی است' : 'مقصد ذخیره‌سازی غیرفعال',
        meta: 'ذخیره‌سازی',
        tone: 'warning',
        to: '/admin',
      })
    }
  }

  return {
    profile: effectiveProfile,
    todayYmd,
    timezone: world.orgProfile.timezone,
    counts,
    focusItems: focusByProfile,
    immediateWork: workItems.filter((w) => w.group === 'overdue' || w.group === 'blocked' || w.group === 'today').slice(0, 8),
    pendingDecisions: decisions.filter((d) => d.status === 'pending').slice(0, 6),
    upcomingCommitments,
    recentActivity,
    requestsOpenCount: visibleRequests.filter((r) => r.operationalStatus !== 'delivered' && r.operationalStatus !== 'closed').length,
    isReadOnly: ctx.isReadOnly,
  }
}

export function selectVisibleInboxItems(world: SimulationWorld, ctx: ActivePersonaContext): InboxItemDTO[] {
  if (ctx.isInactive) return []
  const projMap = new Map(world.projects.map((p) => [p.id, p]))
  const decisionMap = new Map(world.decisionRequests.map((d) => [d.id, d]))
  const uid = ctx.user.id

  return world.inboxItems
    .filter((item) => {
      if (ctx.isExternal) {
        return item.audience === 'external' && ctx.user.customerOrgId !== null && item.customerOrgId === ctx.user.customerOrgId
      }
      if (item.audience === 'external') return false
      return (
        item.recipientUserIds.includes(uid) ||
        item.senderId === uid ||
        (ctx.isOrgAdmin && item.actionRequired && item.kind === 'approval_request')
      )
    })
    .map((item) => {
      const dec = item.decisionId ? (decisionMap.get(item.decisionId) ?? null) : null
      const safeDec = dec && (!ctx.isExternal || (dec.audience === 'external' && dec.customerOrgId === ctx.user.customerOrgId)) ? dec : null
      return {
        id: item.id,
        kind: item.kind,
        title: item.title,
        summary: item.summary,
        entityKind: item.entityKind,
        entityId: item.entityId,
        senderId: item.senderId,
        senderName: getUserDisplayName(world, item.senderId),
        recipientUserIds: [...item.recipientUserIds],
        projectId: item.projectId,
        projectName: item.projectId ? (projMap.get(item.projectId)?.name ?? null) : null,
        workspaceId: item.workspaceId,
        actionRequired: item.actionRequired,
        status: item.status,
        createdAt: item.createdAt,
        dueAt: item.dueAt,
        decisionId: item.decisionId,
        isRead: item.readByUserIds.includes(uid),
        isArchived: item.archivedByUserIds.includes(uid),
        isResolved: item.resolvedByUserIds.includes(uid),
        isSentByMe: item.senderId === uid,
        snoozedUntil: item.snoozedUntilByUserId[uid] ?? null,
        decision: safeDec,
        targetRoute: resolveEntityTargetRoute(item.entityKind, item.entityId, item.projectId, item.workspaceId, ctx.isExternal),
      }
    })
    .sort((a, b) => b.createdAt.localeCompare(a.createdAt))
}

export function selectVisibleDecisions(world: SimulationWorld, ctx: ActivePersonaContext): DecisionRequest[] {
  if (ctx.isInactive) return []
  const uid = ctx.user.id
  return world.decisionRequests.filter((d) => {
    if (ctx.isExternal) {
      return d.audience === 'external' && ctx.user.customerOrgId !== null && d.customerOrgId === ctx.user.customerOrgId
    }
    if (d.audience === 'external') return false
    return d.assigneeUserIds.includes(uid) || d.requestedByUserId === uid || ctx.isOrgAdmin
  })
}

export function selectVisibleNotifications(world: SimulationWorld, ctx: ActivePersonaContext): Array<NotificationRecord & { isRead: boolean; groupCount: number }> {
  if (ctx.isInactive) return []
  const uid = ctx.user.id
  const visible = world.notifications.filter((n) => {
    if (ctx.isExternal) {
      return n.audience === 'external' && ctx.user.customerOrgId !== null && n.customerOrgId === ctx.user.customerOrgId
    }
    if (n.audience === 'external') return false
    return n.recipientUserIds.includes(uid) || (ctx.isOrgAdmin && n.severity === 'critical')
  })

  // Group repeated events by groupKey without losing underlying unread state
  const grouped = new Map<string, NotificationRecord & { isRead: boolean; groupCount: number }>()
  for (const n of visible.sort((a, b) => b.createdAt.localeCompare(a.createdAt))) {
    const isRead = n.readByUserIds.includes(uid)
    const existing = grouped.get(n.groupKey)
    if (existing) {
      existing.groupCount += 1
      if (!isRead) existing.isRead = false
    } else {
      grouped.set(n.groupKey, { ...n, isRead, groupCount: 1 })
    }
  }
  return [...grouped.values()].sort((a, b) => b.createdAt.localeCompare(a.createdAt))
}

export function selectAuthorizedCollaboration(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
  entityKind: string,
  entityId: string,
): CollaborationEntry[] {
  if (ctx.isInactive) return []
  return world.collaborationEntries
    .filter((entry) => {
      if (entry.entityKind !== entityKind || entry.entityId !== entityId) return false
      if (ctx.isExternal) {
        return (
          entry.audience === 'external' &&
          entry.kind !== 'internal_note' &&
          ctx.user.customerOrgId !== null &&
          entry.customerOrgId === ctx.user.customerOrgId
        )
      }
      return true
    })
    .sort((a, b) => a.createdAt.localeCompare(b.createdAt))
}

export function selectMentionableUsers(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
): Array<{ id: string; displayName: string; title: string }> {
  if (ctx.isExternal || ctx.isInactive) return []
  return world.internalUsers
    .filter((u) => u.active)
    .map((u) => ({ id: u.id, displayName: u.displayName, title: u.title }))
}

export function selectPersonalCalendarEvents(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
): PersonalCalendarEvent[] {
  if (ctx.isInactive) return []
  const tz = world.orgProfile.timezone
  const events: PersonalCalendarEvent[] = []
  const projMap = new Map(world.projects.map((p) => [p.id, p]))

  if (ctx.isExternal) {
    const custOrgId = ctx.user.customerOrgId
    for (const d of world.deliveries.filter((x) => custOrgId !== null && x.customerOrgId === custOrgId)) {
      events.push({
        id: `cal-del-${d.id}`,
        kind: 'delivery',
        title: d.title,
        date: d.deliveredAt.slice(0, 10),
        endDate: d.deliveredAt.slice(0, 10),
        timestamp: d.deliveredAt,
        isDateOnly: false,
        isNonWorking: false,
        entityKind: 'delivery',
        entityId: d.id,
        projectId: d.projectId,
        projectName: null,
        workspaceId: null,
        status: d.status,
        priority: null,
        canReschedule: false,
        targetRoute: '/overview',
      })
    }
    return events
  }

  const workItems = buildUnifiedWorkItems(world, ctx, { scope: 'mine' })
  for (const w of workItems) {
    if (!w.dueAt) continue
    const ymd = w.isDateOnly ? w.dueAt.slice(0, 10) : extractLocalYmdInTimezone(w.dueAt, tz)
    events.push({
      id: `cal-task-${w.id}`,
      kind: w.workType === 'review' ? 'review_deadline' : 'task_deadline',
      title: w.title,
      date: ymd,
      endDate: ymd,
      timestamp: w.isDateOnly ? null : w.dueAt,
      isDateOnly: w.isDateOnly,
      isNonWorking: false,
      entityKind: 'task',
      entityId: w.id,
      projectId: w.projectId,
      projectName: w.projectName,
      workspaceId: w.workspaceId,
      status: w.status,
      priority: w.priority,
      canReschedule: w.canEditDeadline,
      targetRoute: `/my-work?inspect=${w.id}`,
    })
  }

  const visibleProjects = world.projects.filter((p) => canViewProject(ctx, p))
  for (const m of world.milestones) {
    const proj = projMap.get(m.projectId)
    if (!proj || !visibleProjects.some((vp) => vp.id === proj.id)) continue
    events.push({
      id: `cal-ms-${m.id}`,
      kind: 'milestone',
      title: m.title,
      date: m.dueAt.slice(0, 10),
      endDate: m.dueAt.slice(0, 10),
      timestamp: null,
      isDateOnly: true,
      isNonWorking: false,
      entityKind: 'milestone',
      entityId: m.id,
      projectId: proj.id,
      projectName: proj.name,
      workspaceId: proj.workspaceId,
      status: m.completedAt ? 'completed' : 'scheduled',
      priority: 'high',
      canReschedule: false,
      targetRoute: `/workspaces/${proj.workspaceId}/projects/${proj.id}`,
    })
  }

  for (const d of world.deliveries) {
    if (!d.projectId) continue
    const proj = projMap.get(d.projectId)
    if (!proj || !visibleProjects.some((vp) => vp.id === proj.id)) continue
    events.push({
      id: `cal-del-${d.id}`,
      kind: 'delivery',
      title: d.title,
      date: extractLocalYmdInTimezone(d.deliveredAt, tz),
      endDate: extractLocalYmdInTimezone(d.deliveredAt, tz),
      timestamp: d.deliveredAt,
      isDateOnly: false,
      isNonWorking: false,
      entityKind: 'delivery',
      entityId: d.id,
      projectId: proj.id,
      projectName: proj.name,
      workspaceId: proj.workspaceId,
      status: d.status,
      priority: 'medium',
      canReschedule: false,
      targetRoute: `/workspaces/${proj.workspaceId}/projects/${proj.id}/products`,
    })
  }

  for (const op of world.operations.filter((o) => o.status === 'failed' || o.status === 'running')) {
    const proj = projMap.get(op.projectId)
    if (!proj || !visibleProjects.some((vp) => vp.id === proj.id)) continue
    events.push({
      id: `cal-op-${op.id}`,
      kind: 'operation',
      title: `عملیات ${op.type}`,
      date: extractLocalYmdInTimezone(op.updatedAt, tz),
      endDate: extractLocalYmdInTimezone(op.updatedAt, tz),
      timestamp: op.updatedAt,
      isDateOnly: false,
      isNonWorking: false,
      entityKind: 'operation',
      entityId: op.id,
      projectId: proj.id,
      projectName: proj.name,
      workspaceId: proj.workspaceId,
      status: op.status,
      priority: op.status === 'failed' ? 'high' : 'low',
      canReschedule: false,
      targetRoute: `/workspaces/${proj.workspaceId}/projects/${proj.id}/operations`,
    })
  }

  // Integrate FP-03 unavailable blocks (authorized: own or org admin / manager)
  for (const ub of world.unavailableBlocks) {
    if (ub.userId !== ctx.user.id && !ctx.isOrgAdmin && !ctx.personas.includes('R05')) continue
    events.push({
      id: `cal-abs-${ub.id}`,
      kind: 'absence',
      title: `${getUserDisplayName(world, ub.userId)} — ${ub.reason}`,
      date: ub.startDate,
      endDate: ub.endDate,
      timestamp: null,
      isDateOnly: true,
      isNonWorking: true,
      entityKind: 'absence',
      entityId: ub.id,
      projectId: null,
      projectName: null,
      workspaceId: null,
      status: 'scheduled',
      priority: null,
      canReschedule: false,
      targetRoute: '/calendar',
    })
  }

  for (const h of world.orgProfile.holidays) {
    events.push({
      id: `cal-hol-${h.date}`,
      kind: 'holiday',
      title: h.title,
      date: h.date,
      endDate: h.date,
      timestamp: null,
      isDateOnly: true,
      isNonWorking: true,
      entityKind: 'holiday',
      entityId: h.date,
      projectId: null,
      projectName: null,
      workspaceId: null,
      status: 'holiday',
      priority: null,
      canReschedule: false,
      targetRoute: '/calendar',
    })
  }

  return events.sort((a, b) => a.date.localeCompare(b.date) || a.title.localeCompare(b.title))
}
