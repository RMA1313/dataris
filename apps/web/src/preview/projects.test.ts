import { describe, expect, it } from 'vitest'
import { PreviewSimulationEngine } from './engine'
import { EXPECTED_COUNTS, validateSimulationWorld } from './validation/integrity'
import {
  selectProjectMembersOverview,
  selectProjectPortfolio,
  selectProjectTasks,
  selectProjectWbs,
  selectProjectWorkspaceSnapshot,
} from './selectors/projects'
import {
  addTaskEntityRefCommand,
  archivePhaseCommand,
  archiveWorkPackageCommand,
  bulkUpdateTasksCommand,
  createPhaseCommand,
  createProjectTaskCommand,
  createProjectV2Command,
  createWorkPackageCommand,
  manageProjectMemberCommand,
  resolveTaskBlockerCommand,
  transitionTaskStatusCommand,
  updateProjectTaskCommand,
} from './commands/projects'
import { buildUnifiedWorkItems } from './selectors/personal'
import { resolveActivePersona } from './permissions/access'

describe('FP-05A project management domain & invariants', () => {
  it('validates enriched seed world with exact FP-01 counts and 0 integrity errors', () => {
    const engine = new PreviewSimulationEngine()
    const report = validateSimulationWorld(engine.getState().world)
    expect(report.valid).toBe(true)
    expect(report.errors).toEqual([])
    expect(report.counts.internalUsers).toBe(EXPECTED_COUNTS.internalUsers)
    expect(report.counts.projects).toBe(EXPECTED_COUNTS.projects)
    expect(report.counts.tasks).toBe(EXPECTED_COUNTS.tasks)
    expect(report.counts.assets).toBe(EXPECTED_COUNTS.assets)
    expect(report.counts.sources).toBe(EXPECTED_COUNTS.sources)
    expect(report.counts.products).toBe(EXPECTED_COUNTS.products)
    expect(engine.getState().world.projectMeta.length).toBe(12)
    expect(engine.getState().world.taskProjectMeta.length).toBe(240)
    expect(engine.getState().world.taskEntityReferences.length).toBeGreaterThan(20)
  })

  it('keeps external clients strictly isolated from internal project tasks and members', () => {
    const engine = new PreviewSimulationEngine()
    engine.switchPersona('cnt-01')
    const ctx = engine.getActiveContext()
    expect(selectProjectTasks(engine.getState().world, ctx, 'proj-01')).toBeNull()
    expect(selectProjectMembersOverview(engine.getState().world, ctx, 'proj-01')).toBeNull()
    const portfolio = selectProjectPortfolio(engine.getState().world, ctx)
    expect(portfolio.every((p) => p.customerOrgId === 'cust-a')).toBe(true)
  })

  it('blocks read-only users from creating projects or mutating tasks', () => {
    const engine = new PreviewSimulationEngine()
    engine.switchPersona('usr-27')
    const createRes = createProjectV2Command(engine.getState(), {
      name: 'تست غیرمجاز',
      workspaceId: 'ws-core',
      type: 'internal_asset',
    })
    expect(createRes.ok).toBe(false)
    expect(createRes.status).toBe(403)

    const taskRes = transitionTaskStatusCommand(engine.getState(), 'tsk-001', 'in_progress')
    expect(taskRes.ok).toBe(false)
    expect(taskRes.status).toBe(403)
  })

  it('enforces project creation minimal fields, code, and WBS structure', () => {
    const engine = new PreviewSimulationEngine()
    const s = engine.getState()
    const created = createProjectV2Command(s, {
      name: 'پایش زنجیره فولاد',
      workspaceId: 'ws-core',
      type: 'internal_asset',
      code: 'STL',
      dataDomains: ['صنعت', 'فولاد'],
    })
    expect(created.ok).toBe(true)
    const projId = created.data!.id

    const phase = createPhaseCommand(s, projId, { title: 'فاز گردآوری' })
    expect(phase.ok).toBe(true)
    const wp = createWorkPackageCommand(s, projId, { title: 'بسته اول', phaseId: phase.data!.id })
    expect(wp.ok).toBe(true)
    const task = createProjectTaskCommand(s, projId, {
      title: 'استخراج داده تولیدکنندگان',
      phaseId: phase.data!.id,
      workPackageId: wp.data!.id,
      estimatedHours: null,
    })
    expect(task.ok).toBe(true)

    // Populated phase and work package cannot be archived without reassign
    expect(archivePhaseCommand(s, phase.data!.id).status).toBe(409)
    expect(archiveWorkPackageCommand(s, wp.data!.id).status).toBe(409)

    // With explicit reassign to null, archiving succeeds cleanly without losing task
    expect(archiveWorkPackageCommand(s, wp.data!.id, null).ok).toBe(true)
    const wbs = selectProjectWbs(s.world, engine.getActiveContext(), projId)
    expect(wbs?.phases[0].unassignedTasks.some((t) => t.id === task.data!.id)).toBe(true)
  })

  it('prevents circular subtask hierarchy and excessive nesting depth', () => {
    const engine = new PreviewSimulationEngine()
    const s = engine.getState()
    expect(updateProjectTaskCommand(s, 'tsk-003', { parentTaskId: 'tsk-004' }).error).toBe('circular_hierarchy')
    expect(updateProjectTaskCommand(s, 'tsk-003', { parentTaskId: 'tsk-003' }).error).toBe('circular_hierarchy')
    expect(
      createProjectTaskCommand(s, 'proj-01', { title: 'زیرفعالیت تودرتو', parentTaskId: 'tsk-004' }).error,
    ).toBe('max_nesting_depth')
  })

  it('enforces execution-driven, criteria, subtask, and blocker state invariants', () => {
    const engine = new PreviewSimulationEngine()
    const s = engine.getState()

    // Execution-driven task (proj-01 idx 8 -> tsk-009) cannot be manually completed
    expect(transitionTaskStatusCommand(s, 'tsk-009', 'completed').error).toBe('execution_driven_task')

    // Parent task cannot complete while mandatory subtasks are still open
    const activeParent = createProjectTaskCommand(s, 'proj-01', {
      title: 'فعالیت والد آزمایشی',
      status: 'in_progress',
    })
    expect(activeParent.ok).toBe(true)
    const openChild = createProjectTaskCommand(s, 'proj-01', {
      title: 'زیرفعالیت باز',
      parentTaskId: activeParent.data!.id,
      status: 'in_progress',
    })
    expect(openChild.ok).toBe(true)
    const completeParent = transitionTaskStatusCommand(s, activeParent.data!.id, 'completed')
    expect(completeParent.ok).toBe(false)
    expect(completeParent.error).toBe('incomplete_subtasks')

    // Blocking requires note and preserves previousStatusBeforeBlock
    expect(transitionTaskStatusCommand(s, 'tsk-010', 'blocked').error).toBe('blocker_note_required')

    transitionTaskStatusCommand(s, 'tsk-010', 'ready')
    const blockedOk = transitionTaskStatusCommand(s, 'tsk-010', 'blocked', { note: 'نیازمند دسترسی به منبع' })
    expect(blockedOk.ok).toBe(true)
    expect(s.world.taskProjectMeta.find((m) => m.taskId === 'tsk-010')?.previousStatusBeforeBlock).toBe('ready')

    // Resolving blocker restores underlying 'ready' status!
    const resolved = resolveTaskBlockerCommand(s, 'tsk-010', 'دسترسی برقرار شد')
    expect(resolved.ok).toBe(true)
    expect(resolved.data?.status).toBe('ready')
  })

  it('guards removing a project member with unresolved active work until reassigned', () => {
    const engine = new PreviewSimulationEngine()
    const s = engine.getState()
    const failRemove = manageProjectMemberCommand(s, 'proj-01', { action: 'remove', userId: 'usr-12' })
    expect(failRemove.ok).toBe(false)
    expect(failRemove.status).toBe(409)
    expect(failRemove.error).toBe('member_has_unresolved_work')

    const okRemove = manageProjectMemberCommand(s, 'proj-01', {
      action: 'remove',
      userId: 'usr-12',
      reassignToUserId: 'usr-13',
    })
    expect(okRemove.ok).toBe(true)
    expect(s.world.projects.find((p) => p.id === 'proj-01')?.memberUserIds.includes('usr-12')).toBe(false)
  })

  it('returns transparent succeeded/rejected breakdown on bulk updates', () => {
    const engine = new PreviewSimulationEngine()
    const res = bulkUpdateTasksCommand(engine.getState(), ['tsk-009', 'tsk-010', 'tsk-011'], {
      kind: 'status',
      status: 'completed',
    })
    expect(res.ok).toBe(true)
    expect(res.data?.rejected.some((r) => r.taskId === 'tsk-009')).toBe(true)
  })

  it('keeps FP-04 personal projections live-synced with FP-05A task creation & assignment', () => {
    const engine = new PreviewSimulationEngine()
    const s = engine.getState()
    const created = createProjectTaskCommand(s, 'proj-01', {
      title: 'همگام‌سازی فوری کارتابل شخصی',
      assigneeIds: ['usr-12'],
      status: 'in_progress',
    })
    expect(created.ok).toBe(true)

    const ctx12 = resolveActivePersona(s.world, 'usr-12')
    const mine = buildUnifiedWorkItems(s.world, ctx12)
    expect(mine.some((item) => item.originId === created.data!.id && item.title === 'همگام‌سازی فوری کارتابل شخصی')).toBe(true)

    const notifCount = s.world.notifications.filter(
      (n) => n.entityId === created.data!.id && n.recipientUserIds.includes('usr-12'),
    ).length
    expect(notifCount).toBeGreaterThanOrEqual(1)
  })

  it('preserves pinned asset version references on tasks and provides 5 independent project states', () => {
    const engine = new PreviewSimulationEngine()
    const s = engine.getState()
    const refRes = addTaskEntityRefCommand(s, 'tsk-010', {
      entityKind: 'asset_version',
      entityId: 'ver-001',
      relationKind: 'input',
      label: 'بانک نیروگاه‌ها',
      pinnedVersionLabel: 'v2.1',
    })
    expect(refRes.ok).toBe(true)
    expect(refRes.data?.pinnedVersionLabel).toBe('v2.1')

    const snap = selectProjectWorkspaceSnapshot(s.world, engine.getActiveContext(), 'proj-01')
    expect(snap?.fiveStates.execution).toBeTruthy()
    expect(snap?.fiveStates.schedule).toBeTruthy()
    expect(snap?.fiveStates.blocking).toBeTruthy()
    expect(snap?.fiveStates.review).toBeTruthy()
    expect(snap?.fiveStates.availableOutput).toBeTruthy()
  })

  it('resets cleanly back to baseline seed state', () => {
    const engine = new PreviewSimulationEngine()
    createProjectV2Command(engine.getState(), { name: 'پروژه موقت', workspaceId: 'ws-core', type: 'rnd' })
    expect(engine.getState().world.projects.length).toBe(13)
    engine.reset()
    expect(engine.getState().world.projects.length).toBe(12)
    expect(engine.getState().world.tasks.length).toBe(240)
  })
})
