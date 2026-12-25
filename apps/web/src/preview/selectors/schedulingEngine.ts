/**
 * Pure, deterministic scheduling & project-control engine for FP-05B.
 *
 * Conventions (documented explicitly):
 * - All scheduling dates are date-only YYYY-MM-DD strings interpreted in the
 *   organization's working calendar (`OrgProfile.workingDays` & `holidays`).
 * - Interval [start, end] is INCLUSIVE of both endpoints: a 1-working-day task
 *   starting on Saturday has start = Saturday and end = Saturday.
 * - `addWorkingDays(ymd, 0)` snaps forward only if callers request snapping;
 *   `addWorkingDays(ymd, +n)` moves n working days forward (skipping non-working days).
 * - Dependency constraints supported mathematically:
 *     FS (Finish-to-Start): succ.start >= pred.end + 1 + lag (in working days)
 *     SS (Start-to-Start):  succ.start >= pred.start + lag
 *     FF (Finish-to-Finish): succ.end  >= pred.end + lag
 *   (SF is intentionally excluded rather than exposed as partially functional.)
 * - Critical Path Method (CPM) explicitly assumes UNLIMITED resources.
 *   When cycles exist or required durations/dates are incomplete, CPM honestly
 *   returns `available: false` with a reason instead of inventing numbers.
 */

import { addDaysYmd, diffDaysYmd, weekdayKeyForYmd } from '../../shared/calendar/jalali'
import type {
  BaselineWeightMethod,
  OrgProfile,
  ProjectBaseline,
  ProjectDeliverable,
  TaskDependency,
} from '../domain/types'

export function isOrgWorkingDay(ymd: string, orgProfile: OrgProfile): boolean {
  const wk = weekdayKeyForYmd(ymd)
  if (!orgProfile.workingDays.includes(wk)) return false
  if (orgProfile.holidays.some((h) => h.date === ymd)) return false
  return true
}

export function snapToWorkingDay(
  ymd: string,
  direction: 'forward' | 'backward',
  orgProfile: OrgProfile,
): string {
  let cur = ymd.slice(0, 10)
  const step = direction === 'forward' ? 1 : -1
  for (let i = 0; i < 60; i++) {
    if (isOrgWorkingDay(cur, orgProfile)) return cur
    cur = addDaysYmd(cur, step)
  }
  return cur
}

export function addWorkingDays(ymd: string, delta: number, orgProfile: OrgProfile): string {
  let cur = snapToWorkingDay(ymd.slice(0, 10), delta >= 0 ? 'forward' : 'backward', orgProfile)
  if (delta === 0) return cur
  const step = delta > 0 ? 1 : -1
  let remaining = Math.abs(delta)
  for (let i = 0; i < 2000 && remaining > 0; i++) {
    cur = addDaysYmd(cur, step)
    if (isOrgWorkingDay(cur, orgProfile)) {
      remaining -= 1
    }
  }
  return cur
}

/** Inclusive working-day duration for [startYmd, endYmd]. Returns 0 if start > end. */
export function workingDaysInclusive(
  startYmd: string,
  endYmd: string,
  orgProfile: OrgProfile,
): number {
  const start = startYmd.slice(0, 10)
  const end = endYmd.slice(0, 10)
  if (start > end) return 0
  let count = 0
  let cur = start
  const maxSpan = Math.min(diffDaysYmd(start, end) + 1, 2000)
  for (let i = 0; i < maxSpan; i++) {
    if (isOrgWorkingDay(cur, orgProfile)) count += 1
    cur = addDaysYmd(cur, 1)
  }
  return count
}

/** Signed working-day difference: positive when toYmd > fromYmd, negative when earlier. */
export function signedWorkingDayDiff(
  fromYmd: string,
  toYmd: string,
  orgProfile: OrgProfile,
): number {
  const a = fromYmd.slice(0, 10)
  const b = toYmd.slice(0, 10)
  if (a === b) return 0
  if (b > a) {
    let count = 0
    let cur = addDaysYmd(a, 1)
    let guard = 0
    while (cur <= b && guard < 2000) {
      if (isOrgWorkingDay(cur, orgProfile)) count += 1
      cur = addDaysYmd(cur, 1)
      guard += 1
    }
    return count
  }
  return -signedWorkingDayDiff(b, a, orgProfile)
}

export function endDateForWorkingDuration(
  startYmd: string,
  durationWorkingDays: number,
  orgProfile: OrgProfile,
): string {
  const safeDur = Math.max(1, Math.round(durationWorkingDays))
  return addWorkingDays(startYmd, safeDur - 1, orgProfile)
}

export interface SchedulableTaskNode {
  taskId: string
  title: string
  parentTaskId: string | null
  plannedStart: string | null // YYYY-MM-DD
  plannedEnd: string | null // YYYY-MM-DD
  durationWorkingDays: number | null
  status: string
}

export function wouldCreateCycle(
  existingDeps: TaskDependency[],
  predecessorTaskId: string,
  successorTaskId: string,
): boolean {
  if (predecessorTaskId === successorTaskId) return true
  const adj = new Map<string, string[]>()
  for (const d of existingDeps) {
    const arr = adj.get(d.predecessorTaskId) ?? []
    arr.push(d.successorTaskId)
    adj.set(d.predecessorTaskId, arr)
  }
  // If predecessor is reachable from successor, adding predecessor -> successor closes a cycle
  const stack = [successorTaskId]
  const visited = new Set<string>()
  while (stack.length > 0) {
    const cur = stack.pop()!
    if (cur === predecessorTaskId) return true
    if (visited.has(cur)) continue
    visited.add(cur)
    for (const next of adj.get(cur) ?? []) {
      stack.push(next)
    }
  }
  return false
}

export function topologicalSortTasks(
  taskIds: string[],
  deps: TaskDependency[],
): { ok: true; order: string[] } | { ok: false; cycleNodeIds: string[] } {
  const idSet = new Set(taskIds)
  const inDegree = new Map<string, number>()
  const adj = new Map<string, string[]>()
  for (const id of taskIds) {
    inDegree.set(id, 0)
    adj.set(id, [])
  }
  for (const d of deps) {
    if (!idSet.has(d.predecessorTaskId) || !idSet.has(d.successorTaskId)) continue
    adj.get(d.predecessorTaskId)!.push(d.successorTaskId)
    inDegree.set(d.successorTaskId, (inDegree.get(d.successorTaskId) ?? 0) + 1)
  }
  const queue = taskIds.filter((id) => (inDegree.get(id) ?? 0) === 0)
  const order: string[] = []
  while (queue.length > 0) {
    const cur = queue.shift()!
    order.push(cur)
    for (const next of adj.get(cur) ?? []) {
      const nextDeg = (inDegree.get(next) ?? 0) - 1
      inDegree.set(next, nextDeg)
      if (nextDeg === 0) queue.push(next)
    }
  }
  if (order.length !== taskIds.length) {
    const inOrder = new Set(order)
    return { ok: false, cycleNodeIds: taskIds.filter((id) => !inOrder.has(id)) }
  }
  return { ok: true, order }
}

export interface ScheduleConflict {
  dependencyId: string
  predecessorTaskId: string
  successorTaskId: string
  type: TaskDependency['type']
  lagWorkingDays: number
  expectedMinStart?: string
  expectedMinEnd?: string
  actualStart?: string | null
  actualEnd?: string | null
  violationWorkingDays: number
  message: string
}

export interface CpmItem {
  taskId: string
  es: number // earliest start index in working days from project anchor (0-based)
  ef: number // earliest finish index (inclusive)
  ls: number
  lf: number
  totalFloat: number
  isCritical: boolean
  durationWorkingDays: number
  earliestStartYmd: string
  earliestFinishYmd: string
}

export interface CpmResult {
  available: boolean
  reason: string | null
  assumesUnlimitedResources: true
  anchorYmd: string | null
  projectDurationWorkingDays: number | null
  items: Record<string, CpmItem>
  criticalPathTaskIds: string[]
  conflicts: ScheduleConflict[]
  missingDurationCount: number
}

export function detectScheduleConflicts(
  tasks: SchedulableTaskNode[],
  deps: TaskDependency[],
  orgProfile: OrgProfile,
): ScheduleConflict[] {
  const byId = new Map(tasks.map((t) => [t.taskId, t]))
  const conflicts: ScheduleConflict[] = []
  for (const dep of deps) {
    const pred = byId.get(dep.predecessorTaskId)
    const succ = byId.get(dep.successorTaskId)
    if (!pred || !succ || !pred.plannedStart || !pred.plannedEnd || !succ.plannedStart || !succ.plannedEnd) {
      continue
    }
    if (dep.type === 'FS') {
      const expectedMinStart = addWorkingDays(pred.plannedEnd, 1 + dep.lagWorkingDays, orgProfile)
      if (succ.plannedStart < expectedMinStart) {
        conflicts.push({
          dependencyId: dep.id,
          predecessorTaskId: pred.taskId,
          successorTaskId: succ.taskId,
          type: 'FS',
          lagWorkingDays: dep.lagWorkingDays,
          expectedMinStart,
          actualStart: succ.plannedStart,
          actualEnd: succ.plannedEnd,
          violationWorkingDays: Math.max(1, signedWorkingDayDiff(succ.plannedStart, expectedMinStart, orgProfile)),
          message: `«${succ.title}» پیش از پایان «${pred.title}» برنامه‌ریزی شده است.`,
        })
      }
    } else if (dep.type === 'SS') {
      const expectedMinStart = addWorkingDays(pred.plannedStart, dep.lagWorkingDays, orgProfile)
      if (succ.plannedStart < expectedMinStart) {
        conflicts.push({
          dependencyId: dep.id,
          predecessorTaskId: pred.taskId,
          successorTaskId: succ.taskId,
          type: 'SS',
          lagWorkingDays: dep.lagWorkingDays,
          expectedMinStart,
          actualStart: succ.plannedStart,
          actualEnd: succ.plannedEnd,
          violationWorkingDays: Math.max(1, signedWorkingDayDiff(succ.plannedStart, expectedMinStart, orgProfile)),
          message: `شروع «${succ.title}» زودتر از قید SS فعالیت «${pred.title}» است.`,
        })
      }
    } else if (dep.type === 'FF') {
      const expectedMinEnd = addWorkingDays(pred.plannedEnd, dep.lagWorkingDays, orgProfile)
      if (succ.plannedEnd < expectedMinEnd) {
        conflicts.push({
          dependencyId: dep.id,
          predecessorTaskId: pred.taskId,
          successorTaskId: succ.taskId,
          type: 'FF',
          lagWorkingDays: dep.lagWorkingDays,
          expectedMinEnd,
          actualStart: succ.plannedStart,
          actualEnd: succ.plannedEnd,
          violationWorkingDays: Math.max(1, signedWorkingDayDiff(succ.plannedEnd, expectedMinEnd, orgProfile)),
          message: `پایان «${succ.title}» زودتر از قید FF فعالیت «${pred.title}» است.`,
        })
      }
    }
  }
  return conflicts
}

export function computeScheduleCpm(
  tasks: SchedulableTaskNode[],
  deps: TaskDependency[],
  orgProfile: OrgProfile,
): CpmResult {
  const conflicts = detectScheduleConflicts(tasks, deps, orgProfile)

  // Exclude summary parent rows from CPM nodes to prevent double-counted constraints
  const parentIds = new Set(tasks.map((t) => t.parentTaskId).filter((x): x is string => Boolean(x)))
  const leafActiveTasks = tasks.filter((t) => t.status !== 'cancelled' && !parentIds.has(t.taskId))
  const leafIds = new Set(leafActiveTasks.map((t) => t.taskId))
  const relevantDeps = deps.filter((d) => leafIds.has(d.predecessorTaskId) && leafIds.has(d.successorTaskId))

  if (relevantDeps.length === 0) {
    return {
      available: false,
      reason: 'برای محاسبه مسیر بحرانی، حداقل یک وابستگی زمان‌بندی بین فعالیت‌های غیر‌جمع‌بندی لازم است.',
      assumesUnlimitedResources: true,
      anchorYmd: null,
      projectDurationWorkingDays: null,
      items: {},
      criticalPathTaskIds: [],
      conflicts,
      missingDurationCount: leafActiveTasks.filter((t) => !t.durationWorkingDays).length,
    }
  }

  // Only include connected dependency network nodes (or all scheduled nodes) for accurate validation
  const networkIds = new Set<string>()
  for (const d of relevantDeps) {
    networkIds.add(d.predecessorTaskId)
    networkIds.add(d.successorTaskId)
  }
  const networkTasks = leafActiveTasks.filter((t) => networkIds.has(t.taskId))
  const missingDur = networkTasks.filter((t) => !t.durationWorkingDays || t.durationWorkingDays <= 0)
  if (missingDur.length > 0) {
    return {
      available: false,
      reason: `مدت کاری ${missingDur.length} فعالیت در شبکه وابستگی نامشخص است؛ محاسبه مسیر بحرانی تا تکمیل مدت‌ها انجام نمی‌شود.`,
      assumesUnlimitedResources: true,
      anchorYmd: null,
      projectDurationWorkingDays: null,
      items: {},
      criticalPathTaskIds: [],
      conflicts,
      missingDurationCount: missingDur.length,
    }
  }

  const starts = networkTasks.map((t) => t.plannedStart).filter((x): x is string => Boolean(x)).sort()
  if (starts.length === 0) {
    return {
      available: false,
      reason: 'تاریخ شروع فعالیت‌های شبکه وابستگی ثبت نشده است.',
      assumesUnlimitedResources: true,
      anchorYmd: null,
      projectDurationWorkingDays: null,
      items: {},
      criticalPathTaskIds: [],
      conflicts,
      missingDurationCount: 0,
    }
  }

  const topo = topologicalSortTasks(
    networkTasks.map((t) => t.taskId),
    relevantDeps,
  )
  if (!topo.ok) {
    return {
      available: false,
      reason: 'چرخه وابستگی در برنامه شناسایی شد؛ ابتدا چرخه را برطرف کنید.',
      assumesUnlimitedResources: true,
      anchorYmd: null,
      projectDurationWorkingDays: null,
      items: {},
      criticalPathTaskIds: [],
      conflicts,
      missingDurationCount: 0,
    }
  }

  const anchorYmd = snapToWorkingDay(starts[0], 'forward', orgProfile)
  const taskById = new Map(networkTasks.map((t) => [t.taskId, t]))
  const predsByTask = new Map<string, TaskDependency[]>()
  const succsByTask = new Map<string, TaskDependency[]>()
  for (const id of topo.order) {
    predsByTask.set(id, [])
    succsByTask.set(id, [])
  }
  for (const d of relevantDeps) {
    predsByTask.get(d.successorTaskId)?.push(d)
    succsByTask.get(d.predecessorTaskId)?.push(d)
  }

  // Forward pass (0-based working day indices; inclusive finish ef = es + dur - 1)
  const es = new Map<string, number>()
  const ef = new Map<string, number>()
  for (const id of topo.order) {
    const t = taskById.get(id)!
    const dur = Math.max(1, Math.round(t.durationWorkingDays!))
    let earliestStart = 0
    for (const d of predsByTask.get(id) ?? []) {
      const pEs = es.get(d.predecessorTaskId) ?? 0
      const pEf = ef.get(d.predecessorTaskId) ?? 0
      if (d.type === 'FS') {
        earliestStart = Math.max(earliestStart, pEf + 1 + d.lagWorkingDays)
      } else if (d.type === 'SS') {
        earliestStart = Math.max(earliestStart, pEs + d.lagWorkingDays)
      } else if (d.type === 'FF') {
        earliestStart = Math.max(earliestStart, pEf + d.lagWorkingDays - (dur - 1))
      }
    }
    es.set(id, earliestStart)
    ef.set(id, earliestStart + dur - 1)
  }

  const projectEndIdx = Math.max(...topo.order.map((id) => ef.get(id) ?? 0))

  // Backward pass
  const ls = new Map<string, number>()
  const lf = new Map<string, number>()
  for (const id of [...topo.order].reverse()) {
    const t = taskById.get(id)!
    const dur = Math.max(1, Math.round(t.durationWorkingDays!))
    let latestFinish = projectEndIdx
    for (const d of succsByTask.get(id) ?? []) {
      const sLs = ls.get(d.successorTaskId) ?? projectEndIdx
      const sLf = lf.get(d.successorTaskId) ?? projectEndIdx
      if (d.type === 'FS') {
        latestFinish = Math.min(latestFinish, sLs - 1 - d.lagWorkingDays)
      } else if (d.type === 'SS') {
        latestFinish = Math.min(latestFinish, sLs - d.lagWorkingDays + (dur - 1))
      } else if (d.type === 'FF') {
        latestFinish = Math.min(latestFinish, sLf - d.lagWorkingDays)
      }
    }
    lf.set(id, latestFinish)
    ls.set(id, latestFinish - (dur - 1))
  }

  const items: Record<string, CpmItem> = {}
  const criticalPathTaskIds: string[] = []
  for (const id of topo.order) {
    const t = taskById.get(id)!
    const dur = Math.max(1, Math.round(t.durationWorkingDays!))
    const eStart = es.get(id) ?? 0
    const eFinish = ef.get(id) ?? 0
    const lStart = ls.get(id) ?? 0
    const lFinish = lf.get(id) ?? 0
    const totalFloat = lStart - eStart
    const isCritical = totalFloat === 0
    if (isCritical) criticalPathTaskIds.push(id)
    items[id] = {
      taskId: id,
      es: eStart,
      ef: eFinish,
      ls: lStart,
      lf: lFinish,
      totalFloat,
      isCritical,
      durationWorkingDays: dur,
      earliestStartYmd: addWorkingDays(anchorYmd, eStart, orgProfile),
      earliestFinishYmd: addWorkingDays(anchorYmd, eFinish, orgProfile),
    }
  }

  return {
    available: true,
    reason: null,
    assumesUnlimitedResources: true,
    anchorYmd,
    projectDurationWorkingDays: projectEndIdx + 1,
    items,
    criticalPathTaskIds,
    conflicts,
    missingDurationCount: 0,
  }
}

export interface ProposedTaskShift {
  taskId: string
  title: string
  oldStart: string | null
  oldEnd: string | null
  newStart: string
  newEnd: string
  shiftWorkingDays: number
  isPrimary: boolean
}

export function computeScheduleChangeImpact(
  primaryTaskId: string,
  newStartYmd: string,
  newEndYmd: string,
  tasks: SchedulableTaskNode[],
  deps: TaskDependency[],
  orgProfile: OrgProfile,
): { shifts: ProposedTaskShift[]; conflicts: ScheduleConflict[] } {
  const byId = new Map(tasks.map((t) => [t.taskId, t]))
  const primary = byId.get(primaryTaskId)
  if (!primary) return { shifts: [], conflicts: [] }

  const planned = new Map<string, { start: string; end: string }>()
  planned.set(primaryTaskId, { start: newStartYmd, end: newEndYmd })

  const succsByTask = new Map<string, TaskDependency[]>()
  for (const d of deps) {
    const arr = succsByTask.get(d.predecessorTaskId) ?? []
    arr.push(d)
    succsByTask.set(d.predecessorTaskId, arr)
  }

  // BFS propagation strictly forward only when a constraint would be violated
  const queue = [primaryTaskId]
  let guard = 0
  while (queue.length > 0 && guard < 500) {
    guard += 1
    const predId = queue.shift()!
    const predDates = planned.get(predId)
    if (!predDates) continue
    for (const d of succsByTask.get(predId) ?? []) {
      const succ = byId.get(d.successorTaskId)
      if (!succ || succ.status === 'completed' || succ.status === 'cancelled') continue
      const curSucc = planned.get(succ.taskId) ?? (succ.plannedStart && succ.plannedEnd ? { start: succ.plannedStart, end: succ.plannedEnd } : null)
      if (!curSucc) continue
      const dur = succ.durationWorkingDays ?? Math.max(1, workingDaysInclusive(curSucc.start, curSucc.end, orgProfile))

      let reqStart: string | null = null
      if (d.type === 'FS') {
        const minS = addWorkingDays(predDates.end, 1 + d.lagWorkingDays, orgProfile)
        if (curSucc.start < minS) reqStart = minS
      } else if (d.type === 'SS') {
        const minS = addWorkingDays(predDates.start, d.lagWorkingDays, orgProfile)
        if (curSucc.start < minS) reqStart = minS
      } else if (d.type === 'FF') {
        const minE = addWorkingDays(predDates.end, d.lagWorkingDays, orgProfile)
        if (curSucc.end < minE) reqStart = addWorkingDays(minE, -(dur - 1), orgProfile)
      }

      if (reqStart) {
        const reqEnd = endDateForWorkingDuration(reqStart, dur, orgProfile)
        planned.set(succ.taskId, { start: reqStart, end: reqEnd })
        queue.push(succ.taskId)
      }
    }
  }

  const shifts: ProposedTaskShift[] = []
  for (const [tid, dates] of planned.entries()) {
    const t = byId.get(tid)!
    shifts.push({
      taskId: tid,
      title: t.title,
      oldStart: t.plannedStart,
      oldEnd: t.plannedEnd,
      newStart: dates.start,
      newEnd: dates.end,
      shiftWorkingDays: t.plannedStart ? signedWorkingDayDiff(t.plannedStart, dates.start, orgProfile) : 0,
      isPrimary: tid === primaryTaskId,
    })
  }

  const previewTasks = tasks.map((t) => {
    const upd = planned.get(t.taskId)
    return upd ? { ...t, plannedStart: upd.start, plannedEnd: upd.end } : t
  })
  const conflicts = detectScheduleConflicts(previewTasks, deps, orgProfile)

  return { shifts, conflicts }
}

export interface ExecutionProgressResult {
  available: boolean
  weightMethod: BaselineWeightMethod
  earnedWeight: number
  totalEligibleWeight: number
  /** Null when no eligible weight exists. */
  measurableRatio: number | null
  measurableTaskCount: number
  missingWeightTaskCount: number
  postBaselineAdditionCount: number
  cancelledExcludedCount: number
  isPartialMeasurement: boolean
  summary: string
}

export function computeWeightedExecutionProgress(params: {
  baseline: ProjectBaseline | null
  currentTasks: Array<{
    id: string
    status: string
    weight: number
    estimatedHours: number | null
    parentTaskId: string | null
    mandatoryCriteriaUnmet: boolean
    reviewPending: boolean
  }>
}): ExecutionProgressResult {
  const { baseline, currentTasks } = params
  if (!baseline) {
    return {
      available: false,
      weightMethod: 'approved_task_weight',
      earnedWeight: 0,
      totalEligibleWeight: 0,
      measurableRatio: null,
      measurableTaskCount: 0,
      missingWeightTaskCount: currentTasks.length,
      postBaselineAdditionCount: 0,
      cancelledExcludedCount: 0,
      isPartialMeasurement: true,
      summary: 'خط مبنای مصوبی برای محاسبه پیشرفت وزنی ثبت نشده است.',
    }
  }

  const parentIds = new Set(currentTasks.map((t) => t.parentTaskId).filter((x): x is string => Boolean(x)))
  const currentById = new Map(currentTasks.map((t) => [t.id, t]))
  const baselineIds = Object.keys(baseline.taskSnapshots)

  let earnedWeight = 0
  let totalEligibleWeight = 0
  let measurableTaskCount = 0
  let missingWeightTaskCount = 0
  let cancelledExcludedCount = 0

  for (const tid of baselineIds) {
    const snap = baseline.taskSnapshots[tid]
    const cur = currentById.get(tid)
    // Skip summary parent tasks to prevent double-counting
    if (cur && parentIds.has(cur.id)) continue
    if (cur?.status === 'cancelled') {
      cancelledExcludedCount += 1
      // Keep visible in history count; do not silently inflate denominator if cancelled
      continue
    }

    let w: number | null
    if (baseline.weightMethod === 'approved_task_weight') {
      w = snap.weight !== null && snap.weight > 0 ? snap.weight : null
    } else if (baseline.weightMethod === 'approved_effort') {
      w = snap.estimatedHours !== null && snap.estimatedHours > 0 ? snap.estimatedHours : null
    } else {
      w = 1
    }

    if (w === null) {
      missingWeightTaskCount += 1
      continue
    }

    measurableTaskCount += 1
    totalEligibleWeight += w

    // Strict earned rule: ONLY earn weight when genuinely completed with no unmet mandatory criteria or pending review
    const earned =
      cur &&
      cur.status === 'completed' &&
      !cur.mandatoryCriteriaUnmet &&
      !cur.reviewPending
    if (earned) {
      earnedWeight += w
    }
  }

  const postBaselineAdditionCount = currentTasks.filter(
    (t) => !parentIds.has(t.id) && !baseline.taskSnapshots[t.id] && t.status !== 'cancelled',
  ).length

  const isPartialMeasurement = missingWeightTaskCount > 0 || postBaselineAdditionCount > 0
  const measurableRatio = totalEligibleWeight > 0 ? Number((earnedWeight / totalEligibleWeight).toFixed(4)) : null
  const pct = measurableRatio !== null ? Math.round(measurableRatio * 100) : null

  let summary: string
  if (pct === null) {
    summary = 'وزن فعالیت‌های خط مبنا تعیین نشده است؛ درصد پیشرفت قابل محاسبه نیست.'
  } else if (missingWeightTaskCount > 0) {
    summary = `پیشرفت بخش قابل محاسبه: ${pct}٪ — وزن ${missingWeightTaskCount} فعالیت هنوز تعیین نشده است.`
  } else if (postBaselineAdditionCount > 0) {
    summary = `پیشرفت خط مبنا: ${pct}٪ — ${postBaselineAdditionCount} فعالیت جدید خارج از خط مبناست.`
  } else {
    summary = `پیشرفت خط مبنا: ${pct}٪`
  }

  return {
    available: measurableRatio !== null,
    weightMethod: baseline.weightMethod,
    earnedWeight: Number(earnedWeight.toFixed(1)),
    totalEligibleWeight: Number(totalEligibleWeight.toFixed(1)),
    measurableRatio,
    measurableTaskCount,
    missingWeightTaskCount,
    postBaselineAdditionCount,
    cancelledExcludedCount,
    isPartialMeasurement,
    summary,
  }
}

export function evaluateDeliverableReadiness(
  deliverable: ProjectDeliverable,
): 'ready' | 'not_ready' | 'partial_unknown' {
  const mandatory = deliverable.conditions.filter((c) => c.mandatory)
  if (mandatory.length === 0) return 'partial_unknown'
  if (mandatory.some((c) => c.status === 'unmet')) return 'not_ready'
  if (mandatory.some((c) => c.status === 'unknown')) return 'partial_unknown'
  return 'ready'
}
