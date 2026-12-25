import { describe, expect, it } from 'vitest'
import { PreviewSimulationEngine } from './engine'
import { EXPECTED_COUNTS, validateSimulationWorld } from './validation/integrity'
import { createProjectV2Command } from './commands/projects'
import {
  achieveMilestoneCommand,
  addDependencyCommand,
  addProjectDataLinkCommand,
  addTaskBlockerCommand,
  convertRiskToIssueCommand,
  createBaselineCommand,
  createDeliverableCommand,
  createMilestoneCommand,
  createRiskCommand,
  decideScopeChangeCommand,
  previewTaskScheduleChange,
  proposeScopeChangeCommand,
  removeProjectDataLinkCommand,
  resolveTaskBlockerRecordCommand,
  saveProjectAsTemplateCommand,
  updateDeliverableConditionCommand,
  updateProjectLifecycleCommand,
  updateTaskScheduleCommand,
} from './commands/planning'
import {
  addWorkingDays,
  computeScheduleCpm,
  computeWeightedExecutionProgress,
  detectScheduleConflicts,
  evaluateDeliverableReadiness,
  isOrgWorkingDay,
  workingDaysInclusive,
  wouldCreateCycle,
  type SchedulableTaskNode,
} from './selectors/schedulingEngine'
import {
  selectProjectArchivePreflight,
  selectProjectPlanningBundle,
  selectProjectTemplates,
} from './selectors/planning'
import type { TaskDependency } from './domain/types'
import { gregorianToJalali, jalaliToGregorian } from '../shared/calendar/jalali'

const makeDep = (
  id: string,
  projectId: string,
  predecessorTaskId: string,
  successorTaskId: string,
  type: TaskDependency['type'],
  lagWorkingDays = 0,
): TaskDependency => ({
  id,
  projectId,
  predecessorTaskId,
  successorTaskId,
  type,
  lagWorkingDays,
  createdByUserId: 'usr-05',
  createdAt: '2026-12-01T00:00:00Z',
})

const makeNode = (
  taskId: string,
  plannedStart: string | null,
  plannedEnd: string | null,
  durationWorkingDays: number | null,
): SchedulableTaskNode => ({
  taskId,
  title: taskId,
  parentTaskId: null,
  plannedStart,
  plannedEnd,
  durationWorkingDays,
  status: 'in_progress',
})

describe('FP-05B advanced project planning, scheduling & control', () => {
  it('validates enriched FP-05B world with exact FP-01 counts and 0 integrity errors', () => {
    const engine = new PreviewSimulationEngine()
    const state = engine.getState()
    const report = validateSimulationWorld(state.world)
    expect(report.valid).toBe(true)
    expect(report.errors).toEqual([])
    expect(report.counts.internalUsers).toBe(EXPECTED_COUNTS.internalUsers)
    expect(report.counts.projects).toBe(EXPECTED_COUNTS.projects)
    expect(report.counts.tasks).toBe(EXPECTED_COUNTS.tasks)
    expect(report.counts.assets).toBe(EXPECTED_COUNTS.assets)
    expect(report.counts.sources).toBe(EXPECTED_COUNTS.sources)
    expect(report.counts.products).toBe(EXPECTED_COUNTS.products)
    expect(state.world.projectTemplates.length).toBeGreaterThanOrEqual(9)
    expect(state.world.taskDependencies.length).toBeGreaterThan(0)
    expect(state.world.projectBaselines.length).toBeGreaterThan(0)
    expect(state.world.projectDeliverables.length).toBeGreaterThan(0)
  })

  it('defaults new project creation to truly empty (no phases/WPs/tasks) and supports explicit templates cleanly', () => {
    const engine = new PreviewSimulationEngine()
    const s = engine.getState()

    const emptyRes = createProjectV2Command(s, {
      name: 'پروژه خالی واقعی',
      workspaceId: 'ws-core',
      type: 'internal_asset',
    })
    expect(emptyRes.ok).toBe(true)
    const emptyId = emptyRes.data!.id
    expect(s.world.projectPhases.filter((p) => p.projectId === emptyId)).toHaveLength(0)
    expect(s.world.workPackages.filter((w) => w.projectId === emptyId)).toHaveLength(0)
    expect(s.world.tasks.filter((t) => t.projectId === emptyId)).toHaveLength(0)

    const templates = selectProjectTemplates(s.world, engine.getActiveContext())
    const tplWithPhases = templates.find((t) => t.id !== 'tpl-empty' && t.phases.length > 0)!
    expect(tplWithPhases).toBeDefined()

    const templatedRes = createProjectV2Command(s, {
      name: 'پروژه با الگوی مشخص',
      workspaceId: 'ws-core',
      type: 'customer',
      templateId: tplWithPhases.id,
      startDate: '2026-04-04',
    })
    expect(templatedRes.ok).toBe(true)
    const tid = templatedRes.data!.id
    expect(s.world.projectPhases.filter((p) => p.projectId === tid).length).toBe(tplWithPhases.phases.length)
    expect(s.world.workPackages.filter((w) => w.projectId === tid).length).toBe(tplWithPhases.workPackages.length)

    // Saving a project as template never copies history, approvals, or assignees
    const saveTpl = saveProjectAsTemplateCommand(s, tid, {
      name: 'الگوی ذخیره‌شده آزمایشی',
      description: 'بدون سابقه اجرایی',
      scope: 'org',
    })
    expect(saveTpl.ok).toBe(true)
    const saved = s.world.projectTemplates.find((t) => t.id === saveTpl.data!.id)!
    expect(saved.isCustom).toBe(true)
    expect(saved.taskDefs.every((d) => !('assigneeIds' in d) && !('approvedAt' in d))).toBe(true)
  })

  it('exhibits realistic hierarchy and lifecycle variation across seeded projects', () => {
    const engine = new PreviewSimulationEngine()
    const w = engine.getState().world
    const phasesOf = (id: string) => w.projectPhases.filter((p) => p.projectId === id).length
    const wpsOf = (id: string) => w.workPackages.filter((wp) => wp.projectId === id).length
    const metaOf = (id: string) => w.projectMeta.find((m) => m.projectId === id)!

    for (const id of ['proj-04', 'proj-06', 'proj-11', 'proj-12']) {
      expect(phasesOf(id)).toBe(0)
      expect(wpsOf(id)).toBe(0)
    }
    expect(phasesOf('proj-02')).toBe(2)
    expect(wpsOf('proj-02')).toBe(0)
    expect(phasesOf('proj-01')).toBe(3)
    expect(wpsOf('proj-01')).toBe(4)
    expect(w.projects.find((p) => p.id === 'proj-04')?.targetEndAt).toBeNull()
    expect(w.projects.find((p) => p.id === 'proj-05')?.targetEndAt).toBeNull()
    expect(metaOf('proj-04').isContinuous).toBe(true)
    expect(metaOf('proj-05').isContinuous).toBe(true)
  })

  it('handles Jalali/Gregorian boundaries (Nowruz & leap year) and working-day arithmetic accurately', () => {
    expect(gregorianToJalali(2025, 3, 20)).toEqual({ year: 1403, month: 12, day: 30 })
    expect(jalaliToGregorian(1403, 12, 30)).toEqual({ year: 2025, month: 3, day: 20 })
    expect(gregorianToJalali(2025, 3, 21)).toEqual({ year: 1404, month: 1, day: 1 })
    expect(gregorianToJalali(2026, 3, 20)).toEqual({ year: 1404, month: 12, day: 29 })
    expect(gregorianToJalali(2026, 3, 21)).toEqual({ year: 1405, month: 1, day: 1 })

    const engine = new PreviewSimulationEngine()
    const org = engine.getState().world.orgProfile
    const friday = '2026-12-25'
    expect(isOrgWorkingDay(friday, org)).toBe(false)
    const afterSkip = addWorkingDays('2026-12-23', 3, org)
    expect(isOrgWorkingDay(afterSkip, org)).toBe(true)
    expect(workingDaysInclusive('2026-12-23', afterSkip, org)).toBe(4)
  })

  it('enforces acyclic FS/SS/FF dependencies and detects schedule conflicts', () => {
    const engine = new PreviewSimulationEngine()
    const s = engine.getState()
    const [a, b, c] = s.world.tasks.filter((t) => t.projectId === 'proj-01')

    expect(
      addDependencyCommand(s, 'proj-01', { predecessorTaskId: a.id, successorTaskId: a.id, type: 'FS', lagWorkingDays: 0 }).error,
    ).toBe('self_dependency')

    const pid = 'p-iso'
    const edges: TaskDependency[] = [
      makeDep('d1', pid, a.id, b.id, 'FS', 0),
      makeDep('d2', pid, b.id, c.id, 'SS', 1),
    ]
    expect(wouldCreateCycle(edges, c.id, a.id)).toBe(true)
    expect(wouldCreateCycle(edges, a.id, c.id)).toBe(false)

    const nodes = [
      makeNode('A', '2026-12-05', '2026-12-10', 5),
      makeNode('B', '2026-12-07', '2026-12-09', 3),
    ]
    const conflicts = detectScheduleConflicts(
      nodes,
      [
        makeDep('fs', pid, 'A', 'B', 'FS', 0),
        makeDep('ss', pid, 'A', 'B', 'SS', 4),
        makeDep('ff', pid, 'A', 'B', 'FF', 0),
      ],
      s.world.orgProfile,
    )
    expect(conflicts.map((x) => x.type)).toEqual(['FS', 'SS', 'FF'])
  })

  it('computes deterministic CPM with unlimited-resource disclaimer and refuses on cycle or missing durations', () => {
    const engine = new PreviewSimulationEngine()
    const org = engine.getState().world.orgProfile

    const nodes = [
      makeNode('A', '2026-12-05', '2026-12-06', 2),
      makeNode('B', '2026-12-07', '2026-12-10', 4),
      makeNode('C', '2026-12-07', '2026-12-07', 1),
      makeNode('D', '2026-12-12', '2026-12-12', 1),
    ]
    const deps = [
      makeDep('1', 'p', 'A', 'B', 'FS', 0),
      makeDep('2', 'p', 'A', 'C', 'FS', 0),
      makeDep('3', 'p', 'B', 'D', 'FS', 0),
      makeDep('4', 'p', 'C', 'D', 'FS', 0),
    ]
    const cpm = computeScheduleCpm(nodes, deps, org)
    expect(cpm.available).toBe(true)
    expect(cpm.assumesUnlimitedResources).toBe(true)
    expect(cpm.projectDurationWorkingDays).toBe(7)
    expect([...cpm.criticalPathTaskIds].sort()).toEqual(['A', 'B', 'D'])
    expect(cpm.items.C.totalFloat).toBe(3)

    const incomplete = computeScheduleCpm([makeNode('X', null, null, null)], [], org)
    expect(incomplete.available).toBe(false)

    const cyclic = computeScheduleCpm(
      nodes.slice(0, 2),
      [makeDep('c1', 'p', 'A', 'B', 'FS', 0), makeDep('c2', 'p', 'B', 'A', 'FS', 0)],
      org,
    )
    expect(cyclic.available).toBe(false)
  })

  it('supports non-mutating schedule impact preview before commit and guards premature milestone completion', () => {
    const engine = new PreviewSimulationEngine()
    const s = engine.getState()
    const bundle = selectProjectPlanningBundle(s.world, engine.getActiveContext(), 'proj-01', { windowDays: 7 })!
    const firstDep = bundle.dependencies[0]
    const predRow = bundle.timelineRows.find((r) => r.taskId === firstDep.predecessorTaskId)!
    const origStart = predRow.plannedStart!
    const origEnd = predRow.plannedEnd!
    const shiftedStart = addWorkingDays(origStart, 5, s.world.orgProfile)
    const shiftedEnd = addWorkingDays(origEnd, 5, s.world.orgProfile)

    const preview = previewTaskScheduleChange(s, 'proj-01', predRow.taskId, shiftedStart, shiftedEnd)
    expect(Array.isArray(preview.shifts)).toBe(true)
    // Preview must NOT mutate task dates
    const afterPreview = s.world.taskProjectMeta.find((m) => m.taskId === predRow.taskId)!
    expect(afterPreview.plannedStartAt?.slice(0, 10)).toBe(origStart)

    const commit = updateTaskScheduleCommand(s, 'proj-01', predRow.taskId, {
      plannedStart: shiftedStart,
      plannedEnd: shiftedEnd,
      applyDownstreamShifts: true,
    })
    expect(commit.ok).toBe(true)
    expect(s.world.taskProjectMeta.find((m) => m.taskId === predRow.taskId)!.plannedStartAt?.slice(0, 10)).toBe(shiftedStart)

    const openTask = s.world.tasks.find((t) => t.projectId === 'proj-01' && t.status !== 'completed' && t.status !== 'cancelled')!
    const msRes = createMilestoneCommand(s, 'proj-01', {
      title: 'نقطه عطف آزمون',
      dueAt: '2027-01-10',
      requiredTaskIds: [openTask.id],
    })
    expect(msRes.ok).toBe(true)
    const achieveEarly = achieveMilestoneCommand(s, 'proj-01', msRes.data!.id)
    expect(achieveEarly.ok).toBe(false)
    expect(achieveEarly.error).toBe('milestone_prerequisites_incomplete')
  })

  it('tracks multiple concurrent blockers independently and converts risk to issue preserving lineage', () => {
    const engine = new PreviewSimulationEngine()
    const s = engine.getState()
    const riskRes = createRiskCommand(s, 'proj-01', {
      title: 'تأخیر در دسترسی مرجع',
      probability: 'high',
      impact: 'high',
      mitigation: 'استفاده از نسخه جایگزین موقت',
    })
    expect(riskRes.ok).toBe(true)
    const conv = convertRiskToIssueCommand(s, 'proj-01', riskRes.data!.id)
    expect(conv.ok).toBe(true)
    const origRisk = s.world.projectRisks.find((r) => r.id === riskRes.data!.id)!
    const newIssue = s.world.projectIssues.find((i) => i.id === conv.data!.issue.id)!
    expect(origRisk.status).toBe('converted_to_issue')
    expect(newIssue.originRiskId).toBe(origRisk.id)

    const task = s.world.tasks.find((t) => t.projectId === 'proj-01' && t.status !== 'completed')!
    const b1 = addTaskBlockerCommand(s, 'proj-01', task.id, { cause: 'delayed_source', title: 'مانع اول', note: 'توضیح اول' })
    const b2 = addTaskBlockerCommand(s, 'proj-01', task.id, { cause: 'quality_issue', title: 'مانع دوم', note: 'توضیح دوم' })
    expect(b1.ok && b2.ok).toBe(true)

    resolveTaskBlockerRecordCommand(s, 'proj-01', b1.data!.id, 'حل مانع اول')
    const openForTask = s.world.taskBlockers.filter((b) => b.taskId === task.id && !b.resolvedAt)
    expect(openForTask.some((b) => b.id === b2.data!.id)).toBe(true)
    expect(s.world.taskWorkflowMeta.find((m) => m.taskId === task.id)!.blockerState).toBe('open')
  })

  it('keeps baseline immutable, computes honest weighted progress, separates scope changes, and guards deliverable readiness', () => {
    const engine = new PreviewSimulationEngine()
    const s = engine.getState()

    const b1 = createBaselineCommand(s, 'proj-01', {
      label: 'خط مبنای آزمون',
      weightMethod: 'approved_effort',
    })
    expect(b1.ok).toBe(true)
    const baseline = s.world.projectBaselines.find((b) => b.id === b1.data!.id)!
    const snapCount = Object.keys(baseline.taskSnapshots).length

    const prog = computeWeightedExecutionProgress({
      baseline: {
        id: 'b-unit',
        projectId: 'p-unit',
        version: 1,
        label: 'Test baseline',
        status: 'approved',
        weightMethod: 'approved_effort',
        createdByUserId: 'usr-05',
        approvedByUserId: 'usr-05',
        approvedAt: '2026-12-01T00:00:00Z',
        createdAt: '2026-12-01T00:00:00Z',
        replacementReason: null,
        baselineStartDate: '2026-12-01',
        baselineEndDate: '2026-12-20',
        taskSnapshots: {
          p: { taskId: 'p', title: 'Parent', plannedStartAt: null, plannedEndAt: null, dueAt: null, durationWorkingDays: 10, weight: 10, estimatedHours: 10, mandatory: true, statusAtBaseline: 'in_progress' },
          c1: { taskId: 'c1', title: 'Child 1', plannedStartAt: null, plannedEndAt: null, dueAt: null, durationWorkingDays: 4, weight: 4, estimatedHours: 4, mandatory: true, statusAtBaseline: 'in_progress' },
          c2: { taskId: 'c2', title: 'Child 2', plannedStartAt: null, plannedEndAt: null, dueAt: null, durationWorkingDays: 6, weight: 6, estimatedHours: 6, mandatory: true, statusAtBaseline: 'ready' },
        },
        milestoneSnapshots: [],
        deliverableIds: [],
        requirementCoverageAtBaseline: null,
      },
      currentTasks: [
        { id: 'p', parentTaskId: null, status: 'in_progress', weight: 10, estimatedHours: 10, mandatoryCriteriaUnmet: false, reviewPending: false },
        { id: 'c1', parentTaskId: 'p', status: 'completed', weight: 4, estimatedHours: 4, mandatoryCriteriaUnmet: false, reviewPending: false },
        { id: 'c2', parentTaskId: 'p', status: 'in_review', weight: 6, estimatedHours: 6, mandatoryCriteriaUnmet: false, reviewPending: true },
      ],
    })
    expect(prog.earnedWeight).toBe(4)
    expect(prog.totalEligibleWeight).toBe(10)
    expect(prog.measurableRatio).toBeCloseTo(0.4, 5)

    const prop = proposeScopeChangeCommand(s, 'proj-01', {
      title: 'افزودن ناحیه جدید',
      proposedChange: 'پوشش استان‌های جدید',
      reason: 'درخواست جدید کارفرما',
      scheduleImpactDays: 10,
      effortImpactHours: 24,
    })
    expect(prop.ok).toBe(true)
    expect(decideScopeChangeCommand(s, 'proj-01', prop.data!.id, 'approved', 'تأیید رسمی').ok).toBe(true)
    expect(Object.keys(baseline.taskSnapshots).length).toBe(snapCount)

    const deliv = createDeliverableCommand(s, 'proj-01', {
      title: 'بسته داده آزمون',
      recipientKind: 'customer',
      recipientLabel: 'کارفرمای ب',
      plannedDate: '2027-01-15',
    })
    expect(deliv.ok).toBe(true)
    const createdDeliv = s.world.projectDeliverables.find((d) => d.id === deliv.data!.id)!
    expect(evaluateDeliverableReadiness(createdDeliv)).not.toBe('ready')
    for (const c of createdDeliv.conditions) {
      updateDeliverableConditionCommand(s, 'proj-01', createdDeliv.id, c.id, 'met', 'تأیید شد')
    }
    expect(evaluateDeliverableReadiness(createdDeliv)).toBe('ready')
    expect(createdDeliv.linkedDeliveryId).toBeNull()
  })

  it('unlinks data safely without deleting assets, enforces RBAC & client isolation', () => {
    const engine = new PreviewSimulationEngine()
    const s = engine.getState()
    const assetCountBefore = s.world.assets.length
    const link = addProjectDataLinkCommand(s, 'proj-01', {
      entityKind: 'asset',
      entityId: s.world.assets[0].id,
      relationKind: 'reused_asset',
    })
    expect(link.ok).toBe(true)
    expect(removeProjectDataLinkCommand(s, 'proj-01', link.data!.id).ok).toBe(true)
    expect(s.world.assets.length).toBe(assetCountBefore)

    const preflight = selectProjectArchivePreflight(s.world, 'proj-01')
    expect(preflight.linkedAssetsCount).toBeGreaterThanOrEqual(0)

    engine.switchPersona('usr-27')
    expect(updateProjectLifecycleCommand(engine.getState(), 'proj-01', 'paused').status).toBe(403)
    expect(
      createRiskCommand(engine.getState(), 'proj-01', { title: 'غیرمجاز', probability: 'low', impact: 'low' }).status,
    ).toBe(403)

    engine.switchPersona('cnt-01')
    expect(selectProjectPlanningBundle(engine.getState().world, engine.getActiveContext(), 'proj-01', { windowDays: 7 })).toBeNull()
  })

  it('resets planning mutations cleanly on preview reset', () => {
    const engine = new PreviewSimulationEngine()
    const before = engine.getState().world.projectRisks.length
    createRiskCommand(engine.getState(), 'proj-01', { title: 'موقتی', probability: 'medium', impact: 'medium' })
    expect(engine.getState().world.projectRisks.length).toBe(before + 1)
    engine.reset()
    expect(engine.getState().world.projectRisks.length).toBe(before)
  })
})
