/**
 * @proposed FP-04 domain contracts for Personal Workspace, Role-Based Experiences,
 * Unified Inbox, Decisions & Approvals, Personal Calendar, Notifications, and
 * Contextual Collaboration.
 * Used exclusively inside Preview Mode (Vite mock-api middleware + Vitest tests).
 */

export type PersonalWorkType =
  | 'task'
  | 'review'
  | 'approval'
  | 'data_correction'
  | 'source_evaluation'
  | 'acquisition'
  | 'processing'
  | 'quality_investigation'
  | 'delivery_preparation'
  | 'responsibility_follow_up'
  | 'decision_request'

export type BlockerState = 'none' | 'open' | 'responded' | 'resolved'

export interface TaskWorkflowMeta {
  taskId: string
  workType: PersonalWorkType
  description: string
  reviewerUserId: string | null
  acceptanceCriteria: string[]
  isDateOnly: boolean
  blockerState: BlockerState
  blockerNote: string | null
  blockerReportedByUserId: string | null
  blockerResponseNote: string | null
  correctionNote: string | null
  requiresEvidence: boolean
  evidenceNote: string | null
  relatedSourceId: string | null
}

export type InboxItemKind =
  | 'task_assigned'
  | 'review_request'
  | 'approval_request'
  | 'question'
  | 'mention'
  | 'correction_request'
  | 'responsibility_transfer'
  | 'operational_exception'
  | 'delivery_action'

export interface InboxItem {
  id: string
  kind: InboxItemKind
  title: string
  summary: string
  entityKind: 'task' | 'decision' | 'asset' | 'source' | 'project' | 'delivery' | 'request' | 'responsibility' | 'operation' | 'quality_issue'
  entityId: string
  senderId: string
  recipientUserIds: string[]
  projectId: string | null
  workspaceId: string | null
  customerOrgId: string | null
  audience: 'internal' | 'external'
  actionRequired: boolean
  status: 'open' | 'completed'
  createdAt: string
  dueAt: string | null
  decisionId: string | null
  readByUserIds: string[]
  archivedByUserIds: string[]
  resolvedByUserIds: string[]
  snoozedUntilByUserId: Record<string, string>
}

export type DecisionKind =
  | 'approval'
  | 'review'
  | 'clarification'
  | 'change_reference'
  | 'responsibility_transfer'
  | 'delivery_decision'
  | 'quality_review'

export type DecisionStatus =
  | 'pending'
  | 'approved'
  | 'rejected'
  | 'correction_requested'
  | 'resolved'

export interface DecisionHistoryEntry {
  id: string
  actorId: string
  action: 'requested' | 'approved' | 'rejected' | 'correction_requested' | 'resubmitted' | 'resolved' | 'commented'
  note: string
  createdAt: string
}

export interface DecisionRequest {
  id: string
  kind: DecisionKind
  title: string
  contextSummary: string
  requestedByUserId: string
  assigneeUserIds: string[]
  entityKind: 'task' | 'asset' | 'source' | 'project' | 'delivery' | 'request' | 'responsibility' | 'quality_issue'
  entityId: string
  projectId: string | null
  workspaceId: string | null
  customerOrgId: string | null
  audience: 'internal' | 'external'
  evidenceSummary: string | null
  dueAt: string | null
  isDateOnly: boolean
  status: DecisionStatus
  requiresExplanation: boolean
  createdAt: string
  updatedAt: string
  history: DecisionHistoryEntry[]
}

export type NotificationKind =
  | 'task_assigned'
  | 'assignment_changed'
  | 'mention'
  | 'review_requested'
  | 'deadline_approaching'
  | 'task_overdue'
  | 'processing_failed'
  | 'quality_issue_assigned'
  | 'dataset_updated'
  | 'responsibility_transferred'
  | 'delivery_available'

export interface NotificationRecord {
  id: string
  kind: NotificationKind
  groupKey: string
  title: string
  summary: string
  entityKind: string
  entityId: string
  targetRoute: string
  recipientUserIds: string[]
  customerOrgId: string | null
  audience: 'internal' | 'external'
  severity: 'info' | 'warning' | 'critical'
  createdAt: string
  readByUserIds: string[]
}

export interface NotificationPreferences {
  taskAssigned: boolean
  mentions: boolean
  reviews: boolean
  deadlines: boolean
  operations: boolean
  quality: boolean
  deliveries: boolean
}

export type CollaborationEntryKind =
  | 'comment'
  | 'question'
  | 'reply'
  | 'internal_note'
  | 'correction_request'
  | 'decision_reference'
  | 'resolution'

export interface CollaborationEntry {
  id: string
  entityKind: string
  entityId: string
  parentId: string | null
  kind: CollaborationEntryKind
  audience: 'internal' | 'external'
  customerOrgId: string | null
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

export type CalendarEventKind =
  | 'task_deadline'
  | 'review_deadline'
  | 'milestone'
  | 'delivery'
  | 'operation'
  | 'absence'
  | 'holiday'

export interface PersonalCalendarEvent {
  id: string
  kind: CalendarEventKind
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
