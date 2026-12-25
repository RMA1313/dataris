import type {
  CollaborationEntry,
  CollaborationEntryKind,
  DecisionRequest,
  NotificationPreferences,
  SimulationState,
  Task,
  TaskWorkflowMeta,
} from '../domain/types'
import { canViewProject, resolveActivePersona } from '../permissions/access'
import type { CommandResult } from './index'

let fp4Seq = 900
function nextId(prefix: string): string {
  fp4Seq += 1
  return `${prefix}-fp4-${fp4Seq}`
}

function logActivity(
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
    audience?: 'internal' | 'external'
    customerOrgId?: string | null
  },
) {
  const uniqueRecipients = [...new Set(params.recipientUserIds)].filter(Boolean)
  if (uniqueRecipients.length === 0) return
  state.world.notifications.unshift({
    id: nextId('ntf'),
    kind: params.kind,
    groupKey: params.groupKey,
    title: params.title,
    summary: params.summary,
    entityKind: params.entityKind,
    entityId: params.entityId,
    targetRoute: params.targetRoute,
    recipientUserIds: uniqueRecipients,
    customerOrgId: params.customerOrgId ?? null,
    audience: params.audience ?? 'internal',
    severity: params.severity ?? 'info',
    createdAt: state.world.simulationNow,
    readByUserIds: [],
  })
}

function getOrCreateMeta(state: SimulationState, task: Task): TaskWorkflowMeta {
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

export function performWorkItemActionCommand(
  state: SimulationState,
  taskId: string,
  payload: {
    action:
      | 'start'
      | 'continue'
      | 'submit_review'
      | 'request_correction'
      | 'complete'
      | 'report_blocker'
      | 'resolve_blocker'
      | 'reassign'
      | 'update_deadline'
    note?: string
    evidenceNote?: string
    assigneeId?: string
    dueAt?: string | null
  },
): CommandResult<Task> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (ctx.isExternal || ctx.isInactive || ctx.isReadOnly) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }
  const task = state.world.tasks.find((t) => t.id === taskId)
  if (!task) return { ok: false, status: 404, error: 'task_not_found', state }
  const proj = state.world.projects.find((p) => p.id === task.projectId)
  if (!proj || !canViewProject(ctx, proj)) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }

  const meta = getOrCreateMeta(state, task)
  const isAssignee = task.assigneeIds.includes(ctx.user.id)
  const isManager = ctx.isOrgAdmin || proj.managerUserId === ctx.user.id
  const isReviewer = meta.reviewerUserId === ctx.user.id || ctx.isOrgAdmin || ctx.personas.includes('R12')

  switch (payload.action) {
    case 'start':
    case 'continue': {
      if (!isAssignee && !isManager) return { ok: false, status: 403, error: 'forbidden', state }
      if (task.status === 'completed' || task.status === 'cancelled') {
        return { ok: false, status: 422, error: 'invalid_transition', state }
      }
      task.status = 'in_progress'
      state.dirty = true
      logActivity(state, ctx.user.id, 'task.started', 'task', task.id, `اجرای «${task.title}» آغاز/ادامه داده شد.`)
      return { ok: true, status: 200, data: task, state }
    }

    case 'report_blocker': {
      if (!isAssignee && !isManager) return { ok: false, status: 403, error: 'forbidden', state }
      const note = payload.note?.trim() ?? ''
      if (!note) return { ok: false, status: 422, error: 'blocker_note_required', state }
      task.status = 'blocked'
      meta.blockerState = 'open'
      meta.blockerNote = note
      meta.blockerReportedByUserId = ctx.user.id
      state.dirty = true

      state.world.inboxItems.unshift({
        id: nextId('inb'),
        kind: 'operational_exception',
        title: `مسدودیت جدید: ${task.title}`,
        summary: note,
        entityKind: 'task',
        entityId: task.id,
        senderId: ctx.user.id,
        recipientUserIds: [proj.managerUserId, 'usr-01', 'usr-03'],
        projectId: proj.id,
        workspaceId: proj.workspaceId,
        customerOrgId: null,
        audience: 'internal',
        actionRequired: true,
        status: 'open',
        createdAt: state.world.simulationNow,
        dueAt: task.dueAt,
        decisionId: null,
        readByUserIds: [],
        archivedByUserIds: [],
        resolvedByUserIds: [],
        snoozedUntilByUserId: {},
      })
      pushNotification(state, {
        kind: 'task_overdue',
        groupKey: `blocker:${task.id}`,
        title: 'مسدودیت روی فعالیت گزارش شد',
        summary: `${task.title}: ${note}`,
        entityKind: 'task',
        entityId: task.id,
        targetRoute: `/my-work?inspect=${task.id}`,
        recipientUserIds: [proj.managerUserId, 'usr-01'],
        severity: 'critical',
      })
      logActivity(state, ctx.user.id, 'task.blocked', 'task', task.id, `مسدودیت روی «${task.title}» ثبت شد.`)
      return { ok: true, status: 200, data: task, state }
    }

    case 'resolve_blocker': {
      if (!isManager && !isAssignee) return { ok: false, status: 403, error: 'forbidden', state }
      const response = payload.note?.trim() ?? 'مانع برطرف و ادامه کار مجاز شد.'
      task.status = 'in_progress'
      meta.blockerState = 'resolved'
      meta.blockerResponseNote = response
      state.dirty = true
      pushNotification(state, {
        kind: 'assignment_changed',
        groupKey: `blocker-resolved:${task.id}`,
        title: 'مسدودیت فعالیت برطرف شد',
        summary: `${task.title}: ${response}`,
        entityKind: 'task',
        entityId: task.id,
        targetRoute: `/my-work?inspect=${task.id}`,
        recipientUserIds: task.assigneeIds,
        severity: 'info',
      })
      logActivity(state, ctx.user.id, 'task.unblocked', 'task', task.id, `مسدودیت «${task.title}» برطرف شد.`)
      return { ok: true, status: 200, data: task, state }
    }

    case 'submit_review': {
      if (!isAssignee && !isManager) return { ok: false, status: 403, error: 'forbidden', state }
      if (task.status !== 'in_progress') {
        return { ok: false, status: 422, error: 'must_be_in_progress', state }
      }
      task.status = 'in_review'
      const reviewerId = meta.reviewerUserId ?? proj.managerUserId
      state.dirty = true

      // Ensure linked review decision exists or is resubmitted
      let decision = state.world.decisionRequests.find((d) => d.entityKind === 'task' && d.entityId === task.id && d.kind === 'review')
      if (!decision) {
        decision = {
          id: nextId('dec'),
          kind: 'review',
          title: `بازبینی فعالیت: ${task.title}`,
          contextSummary: payload.note?.trim() || 'خروجی جهت بررسی و پذیرش داخلی ارسال شده است.',
          requestedByUserId: ctx.user.id,
          assigneeUserIds: [reviewerId],
          entityKind: 'task',
          entityId: task.id,
          projectId: proj.id,
          workspaceId: proj.workspaceId,
          customerOrgId: null,
          audience: 'internal',
          evidenceSummary: payload.evidenceNote?.trim() || meta.evidenceNote,
          dueAt: task.dueAt,
          isDateOnly: true,
          status: 'pending',
          requiresExplanation: true,
          createdAt: state.world.simulationNow,
          updatedAt: state.world.simulationNow,
          history: [
            {
              id: nextId('dh'),
              actorId: ctx.user.id,
              action: 'requested',
              note: payload.note?.trim() || 'ارسال برای بازبینی کیفیت.',
              createdAt: state.world.simulationNow,
            },
          ],
        }
        state.world.decisionRequests.unshift(decision)
      } else {
        decision.status = 'pending'
        decision.updatedAt = state.world.simulationNow
        decision.history.push({
          id: nextId('dh'),
          actorId: ctx.user.id,
          action: 'resubmitted',
          note: payload.note?.trim() || 'پس از اصلاح مجدداً برای بازبینی ارسال شد.',
          createdAt: state.world.simulationNow,
        })
      }

      if (payload.evidenceNote?.trim()) meta.evidenceNote = payload.evidenceNote.trim()

      state.world.inboxItems.unshift({
        id: nextId('inb'),
        kind: 'review_request',
        title: `درخواست بازبینی: ${task.title}`,
        summary: payload.note?.trim() || 'خروجی جدید آماده بازبینی است.',
        entityKind: 'decision',
        entityId: decision.id,
        senderId: ctx.user.id,
        recipientUserIds: [reviewerId],
        projectId: proj.id,
        workspaceId: proj.workspaceId,
        customerOrgId: null,
        audience: 'internal',
        actionRequired: true,
        status: 'open',
        createdAt: state.world.simulationNow,
        dueAt: task.dueAt,
        decisionId: decision.id,
        readByUserIds: [],
        archivedByUserIds: [],
        resolvedByUserIds: [],
        snoozedUntilByUserId: {},
      })
      pushNotification(state, {
        kind: 'review_requested',
        groupKey: `review:${task.id}`,
        title: 'درخواست بازبینی ثبت شد',
        summary: task.title,
        entityKind: 'decision',
        entityId: decision.id,
        targetRoute: `/inbox?tab=decisions&item=${decision.id}`,
        recipientUserIds: [reviewerId],
        severity: 'warning',
      })
      logActivity(state, ctx.user.id, 'task.review_requested', 'task', task.id, `«${task.title}» برای بازبینی ارسال شد.`)
      return { ok: true, status: 200, data: task, state }
    }

    case 'request_correction': {
      if (!isReviewer) return { ok: false, status: 403, error: 'forbidden', state }
      const note = payload.note?.trim() ?? ''
      if (!note) return { ok: false, status: 422, error: 'explanation_required', state }
      task.status = 'in_progress'
      meta.correctionNote = note
      state.dirty = true

      const decision = state.world.decisionRequests.find((d) => d.entityKind === 'task' && d.entityId === task.id && d.kind === 'review')
      if (decision) {
        decision.status = 'correction_requested'
        decision.updatedAt = state.world.simulationNow
        decision.history.push({
          id: nextId('dh'),
          actorId: ctx.user.id,
          action: 'correction_requested',
          note,
          createdAt: state.world.simulationNow,
        })
      }
      state.world.inboxItems.unshift({
        id: nextId('inb'),
        kind: 'correction_request',
        title: `درخواست اصلاح: ${task.title}`,
        summary: note,
        entityKind: 'task',
        entityId: task.id,
        senderId: ctx.user.id,
        recipientUserIds: task.assigneeIds,
        projectId: proj.id,
        workspaceId: proj.workspaceId,
        customerOrgId: null,
        audience: 'internal',
        actionRequired: true,
        status: 'open',
        createdAt: state.world.simulationNow,
        dueAt: task.dueAt,
        decisionId: decision?.id ?? null,
        readByUserIds: [],
        archivedByUserIds: [],
        resolvedByUserIds: [],
        snoozedUntilByUserId: {},
      })
      pushNotification(state, {
        kind: 'quality_issue_assigned',
        groupKey: `correction:${task.id}`,
        title: 'درخواست اصلاح توسط بازبین ثبت شد',
        summary: `${task.title}: ${note}`,
        entityKind: 'task',
        entityId: task.id,
        targetRoute: `/my-work?inspect=${task.id}`,
        recipientUserIds: task.assigneeIds,
        severity: 'warning',
      })
      logActivity(state, ctx.user.id, 'task.correction_requested', 'task', task.id, `درخواست اصلاح برای «${task.title}» ثبت شد.`)
      return { ok: true, status: 200, data: task, state }
    }

    case 'complete': {
      // Processing operations cannot be marked succeeded through manual task completion!
      if (meta.workType === 'processing') {
        return { ok: false, status: 422, error: 'processing_requires_execution', state }
      }
      if (task.status === 'in_review' && !isReviewer) {
        return { ok: false, status: 403, error: 'reviewer_required', state }
      }
      if (task.status !== 'in_review' && !isAssignee && !isManager) {
        return { ok: false, status: 403, error: 'forbidden', state }
      }
      // Quality issues/investigations require evidence before closing!
      if (meta.requiresEvidence && !(payload.evidenceNote?.trim() || meta.evidenceNote)) {
        return { ok: false, status: 422, error: 'evidence_required', state }
      }
      if (payload.evidenceNote?.trim()) meta.evidenceNote = payload.evidenceNote.trim()
      task.status = 'completed'
      task.completedAt = state.world.simulationNow
      state.dirty = true

      const decision = state.world.decisionRequests.find((d) => d.entityKind === 'task' && d.entityId === task.id && d.kind === 'review')
      if (decision) {
        decision.status = 'approved'
        decision.updatedAt = state.world.simulationNow
        decision.history.push({
          id: nextId('dh'),
          actorId: ctx.user.id,
          action: 'approved',
          note: payload.note?.trim() || 'بازبینی با موفقیت تکمیل شد.',
          createdAt: state.world.simulationNow,
        })
      }
      logActivity(state, ctx.user.id, 'task.completed', 'task', task.id, `«${task.title}» تکمیل شد.`)
      return { ok: true, status: 200, data: task, state }
    }

    case 'reassign': {
      if (!isManager) return { ok: false, status: 403, error: 'forbidden', state }
      if (!payload.assigneeId || !state.world.internalUsers.some((u) => u.id === payload.assigneeId && u.active)) {
        return { ok: false, status: 422, error: 'invalid_assignee', state }
      }
      task.assigneeIds = [payload.assigneeId]
      state.dirty = true
      pushNotification(state, {
        kind: 'task_assigned',
        groupKey: `task:${task.id}`,
        title: 'فعالیت به شما واگذار شد',
        summary: task.title,
        entityKind: 'task',
        entityId: task.id,
        targetRoute: `/my-work?inspect=${task.id}`,
        recipientUserIds: [payload.assigneeId],
      })
      logActivity(state, ctx.user.id, 'task.reassigned', 'task', task.id, `مسئولیت «${task.title}» تغییر یافت.`)
      return { ok: true, status: 200, data: task, state }
    }

    case 'update_deadline': {
      if (!isManager && !isAssignee) return { ok: false, status: 403, error: 'forbidden', state }
      const nextDue = payload.dueAt?.trim() || null
      if (nextDue && !/^\d{4}-\d{2}-\d{2}/.test(nextDue)) {
        return { ok: false, status: 422, error: 'invalid_date', state }
      }
      task.dueAt = nextDue ? nextDue.slice(0, 10) : null
      state.dirty = true
      logActivity(state, ctx.user.id, 'task.deadline_updated', 'task', task.id, `موعد «${task.title}» به‌روزرسانی شد.`)
      return { ok: true, status: 200, data: task, state }
    }
  }
}

export function updateInboxPersonalStateCommand(
  state: SimulationState,
  inboxId: string,
  action: 'read' | 'unread' | 'archive' | 'restore' | 'resolve' | 'snooze',
  snoozeUntil?: string,
): CommandResult<{ id: string }> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (ctx.isInactive) return { ok: false, status: 403, error: 'forbidden', state }
  const item = state.world.inboxItems.find((i) => i.id === inboxId)
  if (!item) return { ok: false, status: 404, error: 'inbox_item_not_found', state }

  if (ctx.isExternal && (item.audience !== 'external' || item.customerOrgId !== ctx.user.customerOrgId)) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }
  const uid = ctx.user.id
  // CRITICAL: Reading, archiving, snoozing, or resolving personal attention NEVER alters underlying business entity state!
  if (action === 'read') {
    if (!item.readByUserIds.includes(uid)) item.readByUserIds.push(uid)
  } else if (action === 'unread') {
    item.readByUserIds = item.readByUserIds.filter((id) => id !== uid)
  } else if (action === 'archive') {
    if (!item.archivedByUserIds.includes(uid)) item.archivedByUserIds.push(uid)
  } else if (action === 'restore') {
    item.archivedByUserIds = item.archivedByUserIds.filter((id) => id !== uid)
  } else if (action === 'resolve') {
    if (!item.resolvedByUserIds.includes(uid)) item.resolvedByUserIds.push(uid)
    if (!item.readByUserIds.includes(uid)) item.readByUserIds.push(uid)
  } else if (action === 'snooze') {
    if (!snoozeUntil) return { ok: false, status: 422, error: 'snooze_date_required', state }
    item.snoozedUntilByUserId[uid] = snoozeUntil
  }
  state.dirty = true
  return { ok: true, status: 200, data: { id: item.id }, state }
}

export function decideRequestCommand(
  state: SimulationState,
  decisionId: string,
  action: 'approved' | 'rejected' | 'correction_requested' | 'resolved',
  note: string,
): CommandResult<DecisionRequest> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (ctx.isInactive || ctx.isReadOnly) return { ok: false, status: 403, error: 'forbidden', state }
  const dec = state.world.decisionRequests.find((d) => d.id === decisionId)
  if (!dec) return { ok: false, status: 404, error: 'decision_not_found', state }

  if (ctx.isExternal) {
    if (dec.audience !== 'external' || dec.customerOrgId !== ctx.user.customerOrgId) {
      return { ok: false, status: 403, error: 'forbidden', state }
    }
    if (!ctx.customerContact?.canApproveDelivery && dec.kind === 'delivery_decision') {
      return { ok: false, status: 403, error: 'forbidden', state }
    }
  } else {
    const authorized = dec.assigneeUserIds.includes(ctx.user.id) || ctx.isOrgAdmin
    if (!authorized) return { ok: false, status: 403, error: 'forbidden', state }
  }

  const trimmed = note.trim()
  if ((action === 'rejected' || action === 'correction_requested') && !trimmed) {
    return { ok: false, status: 422, error: 'explanation_required', state }
  }

  dec.status = action
  dec.updatedAt = state.world.simulationNow
  dec.history.push({
    id: nextId('dh'),
    actorId: ctx.user.id,
    action,
    note: trimmed || 'تصمیم ثبت شد.',
    createdAt: state.world.simulationNow,
  })

  // Sync linked task lifecycle cleanly when this is a task review decision
  if (dec.entityKind === 'task') {
    const task = state.world.tasks.find((t) => t.id === dec.entityId)
    if (task) {
      const meta = getOrCreateMeta(state, task)
      if (action === 'approved' && meta.workType !== 'processing') {
        task.status = 'completed'
        task.completedAt = state.world.simulationNow
      } else if (action === 'correction_requested' || action === 'rejected') {
        task.status = 'in_progress'
        meta.correctionNote = trimmed
      }
    }
  }

  pushNotification(state, {
    kind: action === 'correction_requested' ? 'quality_issue_assigned' : 'assignment_changed',
    groupKey: `decision:${dec.id}`,
    title:
      action === 'approved'
        ? 'درخواست تأیید شد'
        : action === 'correction_requested'
          ? 'درخواست اصلاح ثبت شد'
          : action === 'rejected'
            ? 'درخواست رد شد'
            : 'درخواست تعیین تکلیف شد',
    summary: trimmed || dec.title,
    entityKind: dec.entityKind,
    entityId: dec.entityId,
    targetRoute: dec.audience === 'external' ? '/overview' : `/inbox?tab=decisions&item=${dec.id}`,
    recipientUserIds: [dec.requestedByUserId],
    audience: dec.audience,
    customerOrgId: dec.customerOrgId,
  })

  state.dirty = true
  logActivity(state, ctx.user.id, `decision.${action}`, 'decision', dec.id, `تصمیم «${dec.title}» ثبت شد.`, dec.audience, dec.customerOrgId)
  return { ok: true, status: 200, data: dec, state }
}

export function markNotificationsReadCommand(
  state: SimulationState,
  notificationIds: string[] | 'all',
): CommandResult<{ updated: number }> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (ctx.isInactive) return { ok: false, status: 403, error: 'forbidden', state }
  const uid = ctx.user.id
  let updated = 0

  for (const n of state.world.notifications) {
    const allowed = ctx.isExternal
      ? n.audience === 'external' && ctx.user.customerOrgId !== null && n.customerOrgId === ctx.user.customerOrgId
      : n.audience === 'internal' && (n.recipientUserIds.includes(uid) || (ctx.isOrgAdmin && n.severity === 'critical'))
    if (!allowed) continue
    if (notificationIds === 'all' || notificationIds.includes(n.id)) {
      if (!n.readByUserIds.includes(uid)) {
        n.readByUserIds.push(uid)
        updated += 1
      }
    }
  }
  state.dirty = true
  return { ok: true, status: 200, data: { updated }, state }
}

export function updateNotificationPreferencesCommand(
  state: SimulationState,
  patch: Partial<NotificationPreferences>,
): CommandResult<NotificationPreferences> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (ctx.isInactive) return { ok: false, status: 403, error: 'forbidden', state }
  const current = state.world.notificationPreferencesByUser[ctx.user.id] ?? {
    taskAssigned: true,
    mentions: true,
    reviews: true,
    deadlines: true,
    operations: true,
    quality: true,
    deliveries: true,
  }
  const next = { ...current, ...patch }
  state.world.notificationPreferencesByUser[ctx.user.id] = next
  state.dirty = true
  return { ok: true, status: 200, data: next, state }
}

export function addCollaborationEntryCommand(
  state: SimulationState,
  input: {
    entityKind: string
    entityId: string
    parentId?: string | null
    kind: CollaborationEntryKind
    audience?: 'internal' | 'external'
    body: string
    mentionedUserIds?: string[]
  },
): CommandResult<CollaborationEntry> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (ctx.isInactive || ctx.isReadOnly) return { ok: false, status: 403, error: 'forbidden', state }
  const body = input.body.trim()
  if (!body) return { ok: false, status: 422, error: 'body_required', state }

  // Safe default: internal communication! External users can ONLY post external to their own org.
  const isExternalPost = ctx.isExternal || input.audience === 'external'
  const effectiveKind: CollaborationEntryKind = ctx.isExternal && input.kind === 'internal_note' ? 'comment' : input.kind
  const customerOrgId = ctx.isExternal
    ? ctx.user.customerOrgId
    : isExternalPost
      ? (state.world.requests.find((r) => r.id === input.entityId)?.customerOrgId ??
        state.world.deliveries.find((d) => d.id === input.entityId)?.customerOrgId ??
        null)
      : null

  // Validate mentions strictly against authorized active internal users (external users cannot mention internal staff list)
  const validMentions = ctx.isExternal
    ? []
    : [...new Set(input.mentionedUserIds ?? [])].filter((id) =>
        state.world.internalUsers.some((u) => u.id === id && u.active),
      )

  const entry: CollaborationEntry = {
    id: nextId('col'),
    entityKind: input.entityKind,
    entityId: input.entityId,
    parentId: input.parentId ?? null,
    kind: effectiveKind,
    audience: isExternalPost && effectiveKind !== 'internal_note' ? 'external' : 'internal',
    customerOrgId,
    authorId: ctx.user.id,
    authorName: ctx.user.displayName,
    body,
    mentionedUserIds: validMentions,
    decisionId: null,
    editedAt: null,
    resolvedAt: null,
    resolvedByUserId: null,
    createdAt: state.world.simulationNow,
  }
  state.world.collaborationEntries.push(entry)
  state.dirty = true

  // Generate authorized notifications & inbox mentions for mentioned users
  if (validMentions.length > 0 && entry.audience === 'internal') {
    const targetRoute = input.entityKind === 'task' ? `/my-work?inspect=${input.entityId}` : '/inbox'
    pushNotification(state, {
      kind: 'mention',
      groupKey: `mention:${input.entityKind}:${input.entityId}`,
      title: `${ctx.user.displayName} در گفت‌وگو به شما اشاره کرد`,
      summary: body.slice(0, 120),
      entityKind: input.entityKind,
      entityId: input.entityId,
      targetRoute,
      recipientUserIds: validMentions,
      severity: 'info',
    })
    state.world.inboxItems.unshift({
      id: nextId('inb'),
      kind: 'mention',
      title: `اشاره جدید از طرف ${ctx.user.displayName}`,
      summary: body.slice(0, 140),
      entityKind: (['task', 'decision', 'asset', 'source', 'project', 'delivery', 'request', 'responsibility', 'operation', 'quality_issue'].includes(input.entityKind)
        ? input.entityKind
        : 'task') as SimulationState['world']['inboxItems'][number]['entityKind'],
      entityId: input.entityId,
      senderId: ctx.user.id,
      recipientUserIds: validMentions,
      projectId: state.world.tasks.find((t) => t.id === input.entityId)?.projectId ?? null,
      workspaceId: null,
      customerOrgId: null,
      audience: 'internal',
      actionRequired: false,
      status: 'open',
      createdAt: state.world.simulationNow,
      dueAt: null,
      decisionId: null,
      readByUserIds: [],
      archivedByUserIds: [],
      resolvedByUserIds: [],
      snoozedUntilByUserId: {},
    })
  }

  return { ok: true, status: 201, data: entry, state }
}

export function resolveCollaborationEntryCommand(
  state: SimulationState,
  entryId: string,
): CommandResult<CollaborationEntry> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (ctx.isInactive || ctx.isReadOnly) return { ok: false, status: 403, error: 'forbidden', state }
  const entry = state.world.collaborationEntries.find((e) => e.id === entryId)
  if (!entry) return { ok: false, status: 404, error: 'entry_not_found', state }
  if (ctx.isExternal && (entry.audience !== 'external' || entry.customerOrgId !== ctx.user.customerOrgId)) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }
  entry.resolvedAt = entry.resolvedAt ? null : state.world.simulationNow
  entry.resolvedByUserId = entry.resolvedAt ? ctx.user.id : null
  state.dirty = true
  return { ok: true, status: 200, data: entry, state }
}
