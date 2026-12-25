import type { IncomingMessage, ServerResponse } from 'node:http'
import type { PreviewSimulationEngine } from './src/preview/engine.ts'
import type {
  CollaborationEntryKind,
  ExperienceProfileId,
  NotificationPreferences,
} from './src/preview/domain/types.ts'
import {
  buildUnifiedWorkItems,
  selectAuthorizedCollaboration,
  selectMentionableUsers,
  selectPersonalCalendarEvents,
  selectRoleExperienceSnapshot,
  selectVisibleDecisions,
  selectVisibleInboxItems,
  selectVisibleNotifications,
} from './src/preview/selectors/personal.ts'
import {
  addCollaborationEntryCommand,
  decideRequestCommand,
  markNotificationsReadCommand,
  performWorkItemActionCommand,
  resolveCollaborationEntryCommand,
  updateInboxPersonalStateCommand,
  updateNotificationPreferencesCommand,
} from './src/preview/commands/personal.ts'

interface HandlerHelpers {
  sendJson: (res: ServerResponse, status: number, payload: unknown) => void
  readBody: (req: IncomingMessage) => Promise<Record<string, unknown>>
  errorEnvelope: (code: string, message: string) => { error: { code: string; message: string } }
}

export async function handlePersonalPreviewRequest(
  pathname: string,
  method: string,
  url: URL,
  req: IncomingMessage,
  res: ServerResponse,
  sim: PreviewSimulationEngine,
  helpers: HandlerHelpers,
): Promise<boolean> {
  if (!pathname.startsWith('/api/v1/_preview/personal')) return false

  const { sendJson, readBody, errorEnvelope } = helpers
  const state = sim.getState()
  const world = state.world
  const ctx = sim.getActiveContext()
  const sub = pathname.slice('/api/v1/_preview/personal'.length)

  // Daily role-based workspace snapshot (E01-E07)
  if (sub === '/daily' && method === 'GET') {
    const profileParam = url.searchParams.get('profile') as ExperienceProfileId | null
    const snapshot = selectRoleExperienceSnapshot(world, ctx, profileParam ?? undefined)
    sendJson(res, 200, snapshot)
    return true
  }

  // Unified My Work items
  if (sub === '/work' && method === 'GET') {
    if (ctx.isExternal || ctx.isInactive) {
      sendJson(res, 403, errorEnvelope('forbidden', 'Internal work items are unavailable for external personas'))
      return true
    }
    const scopeParam = url.searchParams.get('scope')
    const scope = scopeParam === 'team' || scopeParam === 'all' ? scopeParam : 'mine'
    const items = buildUnifiedWorkItems(world, ctx, { scope })
    const projects = [...new Map(items.filter((i) => i.projectId).map((i) => [i.projectId!, { id: i.projectId!, name: i.projectName }])).values()]
    const workspaces = [...new Map(items.filter((i) => i.workspaceId).map((i) => [i.workspaceId!, { id: i.workspaceId!, name: i.workspaceName }])).values()]
    const activeUsers = world.internalUsers.filter((u) => u.active).map((u) => ({ id: u.id, displayName: u.displayName, title: u.title }))
    sendJson(res, 200, {
      items,
      total: items.length,
      today: world.simulationNow.slice(0, 10),
      timezone: world.orgProfile.timezone,
      projects,
      workspaces,
      assignees: activeUsers,
      can_manage_team: ctx.isOrgAdmin || ctx.personas.includes('R05') || ctx.personas.includes('R03'),
    })
    return true
  }

  // Work item lifecycle action (start / submit_review / request_correction / blocker / complete / reassign / deadline)
  const workActionMatch = sub.match(/^\/work\/([^/]+)\/action$/)
  if (workActionMatch && method === 'POST') {
    const taskId = decodeURIComponent(workActionMatch[1])
    const body = await readBody(req)
    const result = performWorkItemActionCommand(state, taskId, {
      action: String(body.action ?? '') as Parameters<typeof performWorkItemActionCommand>[2]['action'],
      note: typeof body.note === 'string' ? body.note : undefined,
      evidenceNote: typeof body.evidenceNote === 'string' ? body.evidenceNote : undefined,
      assigneeId: typeof body.assigneeId === 'string' ? body.assigneeId : undefined,
      dueAt: body.dueAt === null ? null : (typeof body.dueAt === 'string' ? body.dueAt : undefined),
    })
    if (!result.ok) {
      sendJson(res, result.status, errorEnvelope(result.error ?? 'error', result.error ?? 'Action failed'))
      return true
    }
    sendJson(res, 200, { ok: true, id: taskId, status: result.data?.status })
    return true
  }

  // Unified Inbox
  if (sub === '/inbox' && method === 'GET') {
    const items = selectVisibleInboxItems(world, ctx)
    const decisions = selectVisibleDecisions(world, ctx)
    sendJson(res, 200, {
      items,
      decisions,
      unread_count: items.filter((i) => !i.isRead && !i.isArchived).length,
      action_count: items.filter((i) => i.actionRequired && !i.isResolved && !i.isArchived).length,
      pending_decisions_count: decisions.filter((d) => d.status === 'pending').length,
      is_external: ctx.isExternal,
      today: world.simulationNow.slice(0, 10),
    })
    return true
  }

  const inboxStateMatch = sub.match(/^\/inbox\/([^/]+)\/state$/)
  if (inboxStateMatch && method === 'POST') {
    const inboxId = decodeURIComponent(inboxStateMatch[1])
    const body = await readBody(req)
    const action = String(body.action ?? '') as Parameters<typeof updateInboxPersonalStateCommand>[2]
    const result = updateInboxPersonalStateCommand(
      state,
      inboxId,
      action,
      typeof body.snoozeUntil === 'string' ? body.snoozeUntil : undefined,
    )
    if (!result.ok) {
      sendJson(res, result.status, errorEnvelope(result.error ?? 'error', result.error ?? 'Update failed'))
      return true
    }
    sendJson(res, 200, { ok: true, id: inboxId })
    return true
  }

  // Decisions
  if (sub === '/decisions' && method === 'GET') {
    const items = selectVisibleDecisions(world, ctx)
    sendJson(res, 200, { items, total: items.length })
    return true
  }

  const decisionActMatch = sub.match(/^\/decisions\/([^/]+)\/decide$/)
  if (decisionActMatch && method === 'POST') {
    const decisionId = decodeURIComponent(decisionActMatch[1])
    const body = await readBody(req)
    const action = String(body.action ?? '') as Parameters<typeof decideRequestCommand>[2]
    const result = decideRequestCommand(state, decisionId, action, typeof body.note === 'string' ? body.note : '')
    if (!result.ok) {
      sendJson(res, result.status, errorEnvelope(result.error ?? 'error', result.error ?? 'Decision failed'))
      return true
    }
    sendJson(res, 200, result.data)
    return true
  }

  // Personal Calendar (integrated with FP-03 working calendar & absences)
  if (sub === '/calendar' && method === 'GET') {
    const events = selectPersonalCalendarEvents(world, ctx)
    const projects = [...new Map(events.filter((e) => e.projectId).map((e) => [e.projectId!, { id: e.projectId!, name: e.projectName ?? e.projectId! }])).values()]
    sendJson(res, 200, {
      events,
      today: world.simulationNow.slice(0, 10),
      simulation_now: world.simulationNow,
      timezone: world.orgProfile.timezone,
      working_days: world.orgProfile.workingDays,
      week_starts_on: world.orgProfile.weekStartsOn,
      projects,
    })
    return true
  }

  // Notifications
  if (sub === '/notifications' && method === 'GET') {
    const items = selectVisibleNotifications(world, ctx)
    const prefs = world.notificationPreferencesByUser[ctx.user.id] ?? {
      taskAssigned: true,
      mentions: true,
      reviews: true,
      deadlines: true,
      operations: true,
      quality: true,
      deliveries: true,
    }
    sendJson(res, 200, {
      items,
      unread_count: items.filter((n) => !n.isRead).length,
      preferences: prefs,
    })
    return true
  }

  if (sub === '/notifications/read' && method === 'POST') {
    const body = await readBody(req)
    const ids = body.ids === 'all' ? 'all' : (Array.isArray(body.ids) ? body.ids.map(String) : [])
    const result = markNotificationsReadCommand(state, ids)
    if (!result.ok) {
      sendJson(res, result.status, errorEnvelope(result.error ?? 'error', result.error ?? 'Failed'))
      return true
    }
    sendJson(res, 200, result.data)
    return true
  }

  if (sub === '/notifications/preferences' && method === 'PATCH') {
    const body = await readBody(req)
    const result = updateNotificationPreferencesCommand(state, body as Partial<NotificationPreferences>)
    if (!result.ok) {
      sendJson(res, result.status, errorEnvelope(result.error ?? 'error', result.error ?? 'Failed'))
      return true
    }
    sendJson(res, 200, result.data)
    return true
  }

  // Contextual Collaboration Foundation
  if (sub === '/collaboration' && method === 'GET') {
    const entityKind = url.searchParams.get('entityKind') ?? ''
    const entityId = url.searchParams.get('entityId') ?? ''
    if (!entityKind || !entityId) {
      sendJson(res, 422, errorEnvelope('entity_required', 'entityKind and entityId are required'))
      return true
    }
    const items = selectAuthorizedCollaboration(world, ctx, entityKind, entityId)
    const mentionable = selectMentionableUsers(world, ctx)
    sendJson(res, 200, {
      items,
      mentionable,
      is_external: ctx.isExternal,
      can_post: !ctx.isReadOnly && !ctx.isInactive,
    })
    return true
  }

  if (sub === '/collaboration' && method === 'POST') {
    const body = await readBody(req)
    const result = addCollaborationEntryCommand(state, {
      entityKind: String(body.entityKind ?? ''),
      entityId: String(body.entityId ?? ''),
      parentId: typeof body.parentId === 'string' ? body.parentId : null,
      kind: (String(body.kind ?? 'comment')) as CollaborationEntryKind,
      audience: body.audience === 'external' ? 'external' : 'internal',
      body: String(body.body ?? ''),
      mentionedUserIds: Array.isArray(body.mentionedUserIds) ? body.mentionedUserIds.map(String) : [],
    })
    if (!result.ok) {
      sendJson(res, result.status, errorEnvelope(result.error ?? 'error', result.error ?? 'Failed'))
      return true
    }
    sendJson(res, 201, result.data)
    return true
  }

  const colResolveMatch = sub.match(/^\/collaboration\/([^/]+)\/resolve$/)
  if (colResolveMatch && method === 'POST') {
    const entryId = decodeURIComponent(colResolveMatch[1])
    const result = resolveCollaborationEntryCommand(state, entryId)
    if (!result.ok) {
      sendJson(res, result.status, errorEnvelope(result.error ?? 'error', result.error ?? 'Failed'))
      return true
    }
    sendJson(res, 200, result.data)
    return true
  }

  sendJson(res, 404, errorEnvelope('not_found', 'Personal preview endpoint not found'))
  return true
}
