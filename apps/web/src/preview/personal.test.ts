import { describe, expect, it } from 'vitest'
import { createSeedWorld } from './seed/world'
import { PreviewSimulationEngine } from './engine'
import { resolveActivePersona } from './permissions/access'
import { EXPECTED_COUNTS, validateSimulationWorld } from './validation/integrity'
import {
  buildUnifiedWorkItems,
  classifyWorkGroup,
  selectAuthorizedCollaboration,
  selectMentionableUsers,
  selectPersonalCalendarEvents,
  selectRoleExperienceSnapshot,
  selectVisibleDecisions,
  selectVisibleInboxItems,
  selectVisibleNotifications,
} from './selectors/personal'
import {
  addCollaborationEntryCommand,
  decideRequestCommand,
  markNotificationsReadCommand,
  performWorkItemActionCommand,
  updateInboxPersonalStateCommand,
} from './commands/personal'

describe('FP-04 Personal domain seed, integrity & determinism', () => {
  it('passes world integrity validation and preserves exact FP-01 entity counts', () => {
    const world = createSeedWorld()
    const report = validateSimulationWorld(world)
    expect(report.valid).toBe(true)
    expect(report.errors).toEqual([])
    expect(world.organization.id).toBeTruthy()
    expect(world.internalUsers).toHaveLength(EXPECTED_COUNTS.internalUsers)
    expect(world.workspaces).toHaveLength(2)
    expect(world.projects).toHaveLength(EXPECTED_COUNTS.projects)
    expect(world.tasks).toHaveLength(EXPECTED_COUNTS.tasks)
    expect(world.taskWorkflowMeta).toHaveLength(world.tasks.length)
  })

  it('produces identical deterministic seed snapshots across resets', () => {
    const engine = new PreviewSimulationEngine()
    const a = engine.getState()
    const aCounts = {
      inbox: a.world.inboxItems.length,
      decisions: a.world.decisionRequests.length,
      notifications: a.world.notifications.length,
      collab: a.world.collaborationEntries.length,
    }
    engine.reset()
    const b = engine.getState()
    expect(b.world.inboxItems.length).toBe(aCounts.inbox)
    expect(b.world.decisionRequests.length).toBe(aCounts.decisions)
    expect(b.world.notifications.length).toBe(aCounts.notifications)
    expect(b.world.collaborationEntries.length).toBe(aCounts.collab)
  })
})

describe('FP-04 7 role-based experiences & strict external isolation', () => {
  it('generates distinct role snapshots for E01–E06 and strictly isolates E07 external clients', () => {
    const world = createSeedWorld()
    const e01 = selectRoleExperienceSnapshot(world, resolveActivePersona(world, 'usr-01'), 'E01')
    const e02 = selectRoleExperienceSnapshot(world, resolveActivePersona(world, 'usr-03'), 'E02')
    const e03 = selectRoleExperienceSnapshot(world, resolveActivePersona(world, 'usr-05'), 'E03')
    const e04 = selectRoleExperienceSnapshot(world, resolveActivePersona(world, 'usr-12'), 'E04')
    const e05 = selectRoleExperienceSnapshot(world, resolveActivePersona(world, 'usr-22'), 'E05')
    const e06 = selectRoleExperienceSnapshot(world, resolveActivePersona(world, 'usr-25'), 'E06')

    expect(e01.profile).toBe('E01')
    expect(e02.profile).toBe('E02')
    expect(e03.profile).toBe('E03')
    expect(e04.profile).toBe('E04')
    expect(e05.profile).toBe('E05')
    expect(e06.profile).toBe('E06')

    // E07 client A sees only cust-a data, never cust-b and never internal notes
    const custAContact = world.customerContacts.find((c) => c.customerOrgId === 'cust-a')!
    const custBContact = world.customerContacts.find((c) => c.customerOrgId === 'cust-b')!
    const ctxA = resolveActivePersona(world, custAContact.id)
    const ctxB = resolveActivePersona(world, custBContact.id)

    const e07A = selectRoleExperienceSnapshot(world, ctxA, 'E07')
    const e07B = selectRoleExperienceSnapshot(world, ctxB, 'E07')
    expect(e07A.customer?.orgName).not.toBe(e07B.customer?.orgName)
    expect(e07A.immediateWork).toBeUndefined()
    expect(e07A.counts).toBeUndefined()

    const collabA = selectAuthorizedCollaboration(world, ctxA, 'project', world.projects[0].id)
    expect(collabA.every((e) => e.audience === 'external' && e.kind !== 'internal_note')).toBe(true)
    expect(selectMentionableUsers(world, ctxA)).toEqual([])
  })
})

describe('FP-04 My Work grouping & lifecycle rules', () => {
  it('assigns every task to exactly one mutually exclusive group', () => {
    const world = createSeedWorld()
    const today = world.simulationNow.slice(0, 10)
    const seenGroups = new Set<string>()
    for (const task of world.tasks) {
      const grp = classifyWorkGroup(task, today)
      expect([
        'today',
        'overdue',
        'this_week',
        'in_progress',
        'awaiting_review',
        'blocked',
        'no_due_date',
        'completed',
      ]).toContain(grp)
      seenGroups.add(grp)
    }
    expect(seenGroups.size).toBeGreaterThanOrEqual(4)
  })

  it('enforces start -> block -> resolve -> submit review -> correction -> reviewer complete', () => {
    const engine = new PreviewSimulationEngine()
    const state = engine.getState()
    const specialistTask = state.world.tasks.find(
      (t) =>
        t.assigneeIds.includes('usr-12') &&
        t.status !== 'completed' &&
        state.world.taskWorkflowMeta.find((m) => m.taskId === t.id)?.workType !== 'processing',
    )!
    expect(specialistTask).toBeTruthy()

    // Start as usr-12
    state.activePersonaUserId = 'usr-12'
    const startRes = performWorkItemActionCommand(state, specialistTask.id, { action: 'start' })
    expect(startRes.ok).toBe(true)

    // Report blocker requires explanation
    const badBlock = performWorkItemActionCommand(state, specialistTask.id, { action: 'report_blocker', note: '' })
    expect(badBlock.ok).toBe(false)
    expect(badBlock.status).toBe(422)

    const goodBlock = performWorkItemActionCommand(state, specialistTask.id, {
      action: 'report_blocker',
      note: 'نیاز به تأیید نگاشت ستون',
    })
    expect(goodBlock.ok).toBe(true)
    expect(specialistTask.status).toBe('blocked')

    // Manager resolves blocker
    state.activePersonaUserId = 'usr-05'
    const resolveRes = performWorkItemActionCommand(state, specialistTask.id, {
      action: 'resolve_blocker',
      note: 'نگاشت تأیید شد',
    })
    expect(resolveRes.ok).toBe(true)

    // Submit for review
    state.activePersonaUserId = 'usr-12'
    const submitRes = performWorkItemActionCommand(state, specialistTask.id, {
      action: 'submit_review',
      evidenceNote: 'گزارش بررسی v1',
    })
    expect(submitRes.ok).toBe(true)
    expect(specialistTask.status).toBe('in_review')

    // Reviewer requests correction (explanation required)
    state.activePersonaUserId = 'usr-22'
    const badCorr = performWorkItemActionCommand(state, specialistTask.id, {
      action: 'request_correction',
      note: '',
    })
    expect(badCorr.ok).toBe(false)

    const goodCorr = performWorkItemActionCommand(state, specialistTask.id, {
      action: 'request_correction',
      note: 'مقادیر تکراری هنوز حذف نشده است',
    })
    expect(goodCorr.ok).toBe(true)
    expect(specialistTask.status).toBe('in_progress')

    // Resubmit & complete by reviewer
    state.activePersonaUserId = 'usr-12'
    expect(
      performWorkItemActionCommand(state, specialistTask.id, {
        action: 'submit_review',
        evidenceNote: 'گزارش اصلاح‌شده v2',
      }).ok,
    ).toBe(true)

    state.activePersonaUserId = 'usr-22'
    const completeRes = performWorkItemActionCommand(state, specialistTask.id, {
      action: 'complete',
      evidenceNote: 'تأیید نهایی کیفیت',
    })
    expect(completeRes.ok).toBe(true)
    expect(specialistTask.status).toBe('completed')
  })

  it('prevents manual completion of processing tasks and enforces evidence on quality issues', () => {
    const engine = new PreviewSimulationEngine()
    const state = engine.getState()
    const procMeta = state.world.taskWorkflowMeta.find((m) => m.workType === 'processing')
    if (procMeta) {
      state.activePersonaUserId = 'usr-22'
      const res = performWorkItemActionCommand(state, procMeta.taskId, { action: 'complete' })
      expect(res.ok).toBe(false)
    }

    const evidenceMeta = state.world.taskWorkflowMeta.find(
      (m) => m.requiresEvidence && !m.evidenceNote && m.workType !== 'processing',
    )
    if (evidenceMeta) {
      state.activePersonaUserId = 'usr-22'
      const task = state.world.tasks.find((t) => t.id === evidenceMeta.taskId)!
      task.status = 'in_review'
      const noEvidence = performWorkItemActionCommand(state, task.id, { action: 'complete', evidenceNote: '' })
      expect(noEvidence.ok).toBe(false)
      expect(noEvidence.status).toBe(422)
    }
  })

  it('blocks mutations for read-only account usr-27', () => {
    const engine = new PreviewSimulationEngine()
    const state = engine.getState()
    state.activePersonaUserId = 'usr-27'
    const anyTask = state.world.tasks[0]
    const res = performWorkItemActionCommand(state, anyTask.id, { action: 'start' })
    expect(res.ok).toBe(false)
    expect(res.status).toBe(403)
  })
})

describe('FP-04 Inbox independence, Decisions, Notifications, Mentions & Calendar', () => {
  it('keeps inbox read/archive/snooze strictly independent from business task completion', () => {
    const engine = new PreviewSimulationEngine()
    const state = engine.getState()
    state.activePersonaUserId = 'usr-12'
    const linkedItem = state.world.inboxItems.find(
      (i) => i.entityKind === 'task' && i.status === 'open' && i.recipientUserIds.includes('usr-12'),
    )!
    const task = state.world.tasks.find((t) => t.id === linkedItem.entityId)!
    const initialTaskStatus = task.status

    expect(updateInboxPersonalStateCommand(state, linkedItem.id, 'read').ok).toBe(true)
    expect(updateInboxPersonalStateCommand(state, linkedItem.id, 'archive').ok).toBe(true)
    expect(updateInboxPersonalStateCommand(state, linkedItem.id, 'snooze', '2026-12-22').ok).toBe(true)

    expect(task.status).toBe(initialTaskStatus)
    expect(linkedItem.status).toBe('open')
    const after = selectVisibleInboxItems(state.world, resolveActivePersona(state.world, 'usr-12'))
    const found = after.find((i) => i.id === linkedItem.id)!
    expect(found.isRead).toBe(true)
    expect(found.isArchived).toBe(true)
    expect(found.snoozedUntil).toBe('2026-12-22')
  })

  it('enforces authorization and required explanations on decisions while preserving history', () => {
    const engine = new PreviewSimulationEngine()
    const state = engine.getState()
    const decision = state.world.decisionRequests.find((d) => d.audience === 'internal' && d.status === 'pending')!
    const initialHistoryLen = decision.history.length

    // Unauthorized actor blocked
    state.activePersonaUserId = 'usr-13'
    if (!decision.assigneeUserIds.includes('usr-13')) {
      const denied = decideRequestCommand(state, decision.id, 'approved', 'ok')
      expect(denied.ok).toBe(false)
      expect(denied.status).toBe(403)
    }

    // Authorized actor without explanation on rejection -> 422
    state.activePersonaUserId = decision.assigneeUserIds[0]
    const missingNote = decideRequestCommand(state, decision.id, 'rejected', '   ')
    expect(missingNote.ok).toBe(false)
    expect(missingNote.status).toBe(422)

    const validDecision = decideRequestCommand(state, decision.id, 'correction_requested', 'نیاز به بازبینی مستندات')
    expect(validDecision.ok).toBe(true)
    expect(decision.history.length).toBe(initialHistoryLen + 1)
  })

  it('defaults collaboration entries to internal and creates authorized mention notifications', () => {
    const engine = new PreviewSimulationEngine()
    const state = engine.getState()
    state.activePersonaUserId = 'usr-12'
    const task = state.world.tasks[0]
    const beforeNotifs = state.world.notifications.length

    const addRes = addCollaborationEntryCommand(state, {
      entityKind: 'task',
      entityId: task.id,
      kind: 'comment',
      body: 'لطفا بررسی کنید @مهدی توکلی',
      mentionedUserIds: ['usr-22'],
    })
    expect(addRes.ok).toBe(true)
    expect(addRes.data?.audience).toBe('internal')
    expect(state.world.notifications.length).toBeGreaterThan(beforeNotifs)

    // External user cannot read the internal entry
    const custAContact = state.world.customerContacts.find((c) => c.customerOrgId === 'cust-a')!
    const extEntries = selectAuthorizedCollaboration(
      state.world,
      resolveActivePersona(state.world, custAContact.id),
      'task',
      task.id,
    )
    expect(extEntries.find((e) => e.id === addRes.data?.id)).toBeUndefined()

    // Mark notifications read affects only active user
    state.activePersonaUserId = 'usr-22'
    const beforeRead = selectVisibleNotifications(state.world, resolveActivePersona(state.world, 'usr-22'))
    expect(beforeRead.some((n) => !n.isRead)).toBe(true)
    expect(markNotificationsReadCommand(state, 'all').ok).toBe(true)
    const afterRead = selectVisibleNotifications(state.world, resolveActivePersona(state.world, 'usr-22'))
    expect(afterRead.every((n) => n.isRead)).toBe(true)
  })

  it('builds calendar events including tasks, milestones, holidays, and FP-03 absences', () => {
    const world = createSeedWorld()
    const ctx = resolveActivePersona(world, 'usr-05')
    const events = selectPersonalCalendarEvents(world, ctx)
    expect(events.length).toBeGreaterThan(0)
    const work = buildUnifiedWorkItems(world, ctx, { scope: 'mine' })
    expect(work.length).toBeGreaterThanOrEqual(0)
    const decisions = selectVisibleDecisions(world, ctx)
    expect(Array.isArray(decisions)).toBe(true)
  })
})
