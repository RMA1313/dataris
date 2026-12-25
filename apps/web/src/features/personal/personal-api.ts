import type { QueryClient } from '@tanstack/react-query'
import { apiRequest } from '../../shared/api/http'

/**
 * Compile-time preview guard. In Connected Mode production builds Vite replaces
 * `__DATARIS_PREVIEW_MODE__` with `false`, causing dead-code elimination to
 * strip every `_preview/` URL literal from `apps/web/dist`.
 */
export const IS_PREVIEW_BUILD =
  typeof __DATARIS_PREVIEW_MODE__ !== 'undefined' && __DATARIS_PREVIEW_MODE__ === true

function previewPersonalUrl(sub: string): string {
  return IS_PREVIEW_BUILD ? `/_preview/personal${sub}` : ''
}

export function personalQueryKey(scope: string, ...parts: unknown[]) {
  return ['personal', scope, ...parts] as const
}

export function invalidatePersonalQueries(queryClient: QueryClient) {
  void queryClient.invalidateQueries({ queryKey: ['personal'] })
}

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
  workType: string
  title: string
  description: string
  status: string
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
  blockerState: 'none' | 'open' | 'responded' | 'resolved'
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
  dependencies: Array<{ id: string; title: string; status: string }>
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

export interface DecisionHistoryDTO {
  id: string
  actorId: string
  action: string
  note: string
  createdAt: string
}

export interface DecisionDTO {
  id: string
  kind: string
  title: string
  contextSummary: string
  requestedByUserId: string
  assigneeUserIds: string[]
  entityKind: string
  entityId: string
  projectId: string | null
  workspaceId: string | null
  evidenceSummary: string | null
  dueAt: string | null
  isDateOnly: boolean
  status: 'pending' | 'approved' | 'rejected' | 'correction_requested' | 'resolved'
  requiresExplanation: boolean
  createdAt: string
  updatedAt: string
  history: DecisionHistoryDTO[]
}

export interface InboxItemDTO {
  id: string
  kind: string
  title: string
  summary: string
  entityKind: string
  entityId: string
  senderId: string
  senderName: string
  recipientUserIds: string[]
  projectId: string | null
  projectName: string | null
  workspaceId: string | null
  actionRequired: boolean
  status: 'open' | 'completed'
  createdAt: string
  dueAt: string | null
  decisionId: string | null
  isRead: boolean
  isArchived: boolean
  isResolved: boolean
  isSentByMe: boolean
  snoozedUntil: string | null
  decision: DecisionDTO | null
  targetRoute: string
}

export interface DailyFocusItem {
  id: string
  title: string
  subtitle: string
  meta: string
  tone: 'neutral' | 'warning' | 'danger'
  to: string
}

export interface DailySnapshotDTO {
  profile: string
  todayYmd: string
  timezone: string
  counts?: {
    today: number
    overdue: number
    blocked: number
    awaitingReview: number
    inProgress: number
    pendingDecisions: number
    unreadInbox: number
    actionInbox: number
  }
  focusItems?: DailyFocusItem[]
  immediateWork?: UnifiedWorkItemDTO[]
  pendingDecisions?: DecisionDTO[]
  upcomingCommitments?: Array<{
    id: string
    kind: 'milestone' | 'delivery'
    title: string
    dueAt: string
    subtitle: string
    to: string
  }>
  recentActivity?: Array<{
    id: string
    actorName: string
    action: string
    summary: string
    entityKind: string
    entityId: string
    createdAt: string
  }>
  requestsOpenCount?: number
  isReadOnly?: boolean
  customer?: {
    orgName: string
    requests: Array<{ id: string; title: string; status: string; updatedAt: string }>
    projects: Array<{ id: string; name: string; phase: string; scheduleStatus: string; acceptanceStatus: string; targetEndAt: string | null }>
    deliveries: Array<{ id: string; title: string; status: string; deliveredAt: string }>
    pendingDecisions: Array<{ id: string; kind: string; title: string; status: string; dueAt: string | null; contextSummary: string }>
    messages: Array<{ id: string; entityKind: string; entityId: string; authorName: string; body: string; createdAt: string }>
  }
}

export interface NotificationItemDTO {
  id: string
  kind: string
  groupKey: string
  title: string
  summary: string
  entityKind: string
  entityId: string
  targetRoute: string
  severity: 'info' | 'warning' | 'critical'
  createdAt: string
  isRead: boolean
  groupCount: number
}

export interface NotificationPrefsDTO {
  taskAssigned: boolean
  mentions: boolean
  reviews: boolean
  deadlines: boolean
  operations: boolean
  quality: boolean
  deliveries: boolean
}

export interface CollaborationEntryDTO {
  id: string
  entityKind: string
  entityId: string
  parentId: string | null
  kind: 'comment' | 'question' | 'reply' | 'internal_note' | 'correction_request' | 'decision_reference' | 'resolution'
  audience: 'internal' | 'external'
  authorId: string
  authorName: string
  body: string
  mentionedUserIds: string[]
  decisionId: string | null
  editedAt: string | null
  resolvedAt: string | null
  resolvedByUserId: string | null
  createdAt: string
}

export interface CalendarEventDTO {
  id: string
  kind: 'task_deadline' | 'review_deadline' | 'milestone' | 'delivery' | 'operation' | 'absence' | 'holiday'
  title: string
  date: string
  endDate: string
  timestamp: string | null
  isDateOnly: boolean
  isNonWorking: boolean
  entityKind: string
  entityId: string
  projectId: string | null
  projectName: string | null
  workspaceId: string | null
  status: string
  priority: 'low' | 'medium' | 'high' | null
  canReschedule: boolean
  targetRoute: string
}

export async function fetchDailySnapshot(profile?: string): Promise<DailySnapshotDTO> {
  const qs = profile ? `?profile=${encodeURIComponent(profile)}` : ''
  return apiRequest<DailySnapshotDTO>(previewPersonalUrl(`/daily${qs}`))
}

export async function fetchMyWork(scope: 'mine' | 'team' | 'all' = 'mine') {
  return apiRequest<{
    items: UnifiedWorkItemDTO[]
    total: number
    today: string
    timezone: string
    projects: Array<{ id: string; name: string }>
    workspaces: Array<{ id: string; name: string }>
    assignees: Array<{ id: string; displayName: string; title: string }>
    can_manage_team: boolean
  }>(previewPersonalUrl(`/work?scope=${scope}`))
}

export async function postWorkItemAction(
  taskId: string,
  payload: {
    action: string
    note?: string
    evidenceNote?: string
    assigneeId?: string
    dueAt?: string | null
  },
) {
  return apiRequest<{ ok: boolean; id: string; status: string }>(
    previewPersonalUrl(`/work/${encodeURIComponent(taskId)}/action`),
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export async function fetchInbox() {
  return apiRequest<{
    items: InboxItemDTO[]
    decisions: DecisionDTO[]
    unread_count: number
    action_count: number
    pending_decisions_count: number
    is_external: boolean
    today: string
  }>(previewPersonalUrl('/inbox'))
}

export async function postInboxState(
  inboxId: string,
  action: 'read' | 'unread' | 'archive' | 'restore' | 'resolve' | 'snooze',
  snoozeUntil?: string,
) {
  return apiRequest<{ ok: boolean; id: string }>(
    previewPersonalUrl(`/inbox/${encodeURIComponent(inboxId)}/state`),
    {
      method: 'POST',
      body: JSON.stringify({ action, snoozeUntil }),
    },
  )
}

export async function fetchDecisions() {
  return apiRequest<{ items: DecisionDTO[]; total: number }>(previewPersonalUrl('/decisions'))
}

export async function postDecisionAction(
  decisionId: string,
  action: 'approved' | 'rejected' | 'correction_requested' | 'resolved',
  note: string,
) {
  return apiRequest<DecisionDTO>(
    previewPersonalUrl(`/decisions/${encodeURIComponent(decisionId)}/decide`),
    {
      method: 'POST',
      body: JSON.stringify({ action, note }),
    },
  )
}

export async function fetchPersonalCalendar() {
  return apiRequest<{
    events: CalendarEventDTO[]
    today: string
    simulation_now: string
    timezone: string
    working_days: string[]
    week_starts_on: 'sat' | 'sun' | 'mon' | 'tue' | 'wed' | 'thu' | 'fri'
    projects: Array<{ id: string; name: string }>
  }>(previewPersonalUrl('/calendar'))
}

export async function fetchNotifications() {
  return apiRequest<{
    items: NotificationItemDTO[]
    unread_count: number
    preferences: NotificationPrefsDTO
  }>(previewPersonalUrl('/notifications'))
}

export async function markNotificationsRead(ids: string[] | 'all') {
  return apiRequest<{ updated: number }>(previewPersonalUrl('/notifications/read'), {
    method: 'POST',
    body: JSON.stringify({ ids }),
  })
}

export async function updateNotificationPreferences(patch: Partial<NotificationPrefsDTO>) {
  return apiRequest<NotificationPrefsDTO>(previewPersonalUrl('/notifications/preferences'), {
    method: 'PATCH',
    body: JSON.stringify(patch),
  })
}

export async function fetchCollaboration(entityKind: string, entityId: string) {
  return apiRequest<{
    items: CollaborationEntryDTO[]
    mentionable: Array<{ id: string; displayName: string; title: string }>
    is_external: boolean
    can_post: boolean
  }>(previewPersonalUrl(`/collaboration?entityKind=${encodeURIComponent(entityKind)}&entityId=${encodeURIComponent(entityId)}`))
}

export async function postCollaborationEntry(payload: {
  entityKind: string
  entityId: string
  parentId?: string | null
  kind: CollaborationEntryDTO['kind']
  audience?: 'internal' | 'external'
  body: string
  mentionedUserIds?: string[]
}) {
  return apiRequest<CollaborationEntryDTO>(previewPersonalUrl('/collaboration'), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function toggleResolveCollaborationEntry(entryId: string) {
  return apiRequest<CollaborationEntryDTO>(
    previewPersonalUrl(`/collaboration/${encodeURIComponent(entryId)}/resolve`),
    { method: 'POST', body: JSON.stringify({}) },
  )
}
