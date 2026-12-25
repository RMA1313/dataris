import type { IncomingMessage, ServerResponse } from 'node:http'
import type { PreviewSimulationEngine } from './src/preview/engine'
import {
  achieveMilestoneCommand,
  addDependencyCommand,
  addProjectDataLinkCommand,
  addTaskBlockerCommand,
  convertRiskToIssueCommand,
  createBaselineCommand,
  createDeliverableCommand,
  createIssueCommand,
  createMilestoneCommand,
  createRiskCommand,
  decideScopeChangeCommand,
  deleteDependencyCommand,
  previewTaskScheduleChange,
  proposeScopeChangeCommand,
  reassignTaskResourceCommand,
  removeProjectDataLinkCommand,
  resolveTaskBlockerRecordCommand,
  saveProjectAsTemplateCommand,
  updateDeliverableConditionCommand,
  updateIssueStatusCommand,
  updateProjectLifecycleCommand,
  updateTaskScheduleCommand,
} from './src/preview/commands/planning'
import { selectProjectPlanningBundle, selectProjectTemplates } from './src/preview/selectors/planning'

interface HandlerHelpers {
  sendJson: (res: ServerResponse, status: number, body: unknown) => void
  readBody: (req: IncomingMessage) => Promise<Record<string, unknown>>
  errorEnvelope: (code: string, message: string) => { error: { code: string; message: string } }
}

const PLANNING_ERRORS: Record<string, string> = {
  forbidden: 'شما مجوز انجام این عملیات را ندارید.',
  project_not_found: 'پروژه یافت نشد.',
  task_not_found: 'فعالیت یافت نشد.',
  invalid_date_range: 'تاریخ پایان نمی‌تواند قبل از تاریخ شروع باشد.',
  self_dependency: 'فعالیت نمی‌تواند به خودش وابسته باشد.',
  duplicate_dependency: 'این وابستگی از قبل ثبت شده است.',
  dependency_cycle: 'ثبت این وابستگی باعث ایجاد چرخه در برنامه می‌شود.',
  milestone_prerequisites_incomplete: 'پیش‌نیازهای الزامی نقطه عطف هنوز تکمیل نشده‌اند.',
  incomplete_mandatory_work: 'پروژه دارای فعالیت باز است؛ برای تکمیل استثنایی دلیل ثبت کنید.',
  already_converted: 'این ریسک قبلاً به مسئله تبدیل شده است.',
  name_required: 'وارد کردن نام الزامی است.',
  title_required: 'وارد کردن عنوان الزامی است.',
  invalid_milestone: 'عنوان و تاریخ نقطه عطف الزامی است.',
  invalid_proposal: 'عنوان و شرح تغییر پیشنهادی الزامی است.',
  version_not_found: 'نسخه داده انتخاب‌شده یافت نشد.',
}

function fail(
  res: ServerResponse,
  sendJson: HandlerHelpers['sendJson'],
  errorEnvelope: HandlerHelpers['errorEnvelope'],
  status: number,
  code?: string,
) {
  const errCode = code ?? 'request_failed'
  sendJson(res, status, errorEnvelope(errCode, PLANNING_ERRORS[errCode] ?? errCode))
}

export async function handlePlanningTemplatesRequest(
  method: string,
  res: ServerResponse,
  sim: PreviewSimulationEngine,
  helpers: HandlerHelpers,
): Promise<boolean> {
  if (method !== 'GET') return false
  const state = sim.getState()
  const ctx = sim.getActiveContext()
  helpers.sendJson(res, 200, { items: selectProjectTemplates(state.world, ctx) })
  return true
}

export async function handleProjectPlanningRequest(
  projectId: string,
  rest: string,
  method: string,
  url: URL,
  req: IncomingMessage,
  res: ServerResponse,
  sim: PreviewSimulationEngine,
  helpers: HandlerHelpers,
): Promise<boolean> {
  const { sendJson, readBody, errorEnvelope } = helpers
  const state = sim.getState()
  const ctx = sim.getActiveContext()

  // Full planning snapshot
  if (rest === '/planning' && method === 'GET') {
    const windowDaysParam = Number(url.searchParams.get('windowDays') ?? '7')
    const windowDays = Number.isFinite(windowDaysParam) && windowDaysParam > 0 ? Math.min(windowDaysParam, 31) : 7
    const windowStart = url.searchParams.get('windowStart') ?? undefined
    const bundle = selectProjectPlanningBundle(state.world, ctx, projectId, { windowDays, windowStart })
    if (!bundle) {
      fail(res, sendJson, errorEnvelope, 403, 'forbidden')
      return true
    }
    sendJson(res, 200, bundle)
    return true
  }

  // Schedule preview & commit
  if (rest === '/planning/schedule/preview' && method === 'POST') {
    const body = await readBody(req)
    const result = previewTaskScheduleChange(
      state,
      projectId,
      String(body.taskId ?? ''),
      String(body.plannedStart ?? ''),
      String(body.plannedEnd ?? ''),
    )
    sendJson(res, 200, result)
    return true
  }

  const schedMatch = rest.match(/^\/planning\/schedule\/([^/]+)$/)
  if (schedMatch && method === 'PATCH') {
    const body = await readBody(req)
    const result = updateTaskScheduleCommand(state, projectId, decodeURIComponent(schedMatch[1]), {
      plannedStart: body.plannedStart ? String(body.plannedStart) : null,
      plannedEnd: body.plannedEnd ? String(body.plannedEnd) : null,
      applyDownstreamShifts: Boolean(body.applyDownstreamShifts),
    })
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, 200, result.data)
    return true
  }

  // Dependencies
  if (rest === '/planning/dependencies' && method === 'POST') {
    const body = await readBody(req)
    const result = addDependencyCommand(state, projectId, body as never)
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }
  const depMatch = rest.match(/^\/planning\/dependencies\/([^/]+)$/)
  if (depMatch && method === 'DELETE') {
    const result = deleteDependencyCommand(state, projectId, decodeURIComponent(depMatch[1]))
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, 200, result.data)
    return true
  }

  // Milestones
  if (rest === '/planning/milestones' && method === 'POST') {
    const body = await readBody(req)
    const result = createMilestoneCommand(state, projectId, body as never)
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }
  const msAchMatch = rest.match(/^\/planning\/milestones\/([^/]+)\/achieve$/)
  if (msAchMatch && method === 'POST') {
    const body = await readBody(req)
    const result = achieveMilestoneCommand(
      state,
      projectId,
      decodeURIComponent(msAchMatch[1]),
      body.evidenceNote ? String(body.evidenceNote) : undefined,
    )
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, 200, result.data)
    return true
  }

  // Reassign resource
  if (rest === '/planning/resources/reassign' && method === 'POST') {
    const body = await readBody(req)
    const result = reassignTaskResourceCommand(
      state,
      projectId,
      String(body.taskId ?? ''),
      String(body.newAssigneeUserId ?? ''),
    )
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, 200, result.data)
    return true
  }

  // Risks & Issues & Multiple Blockers
  if (rest === '/planning/risks' && method === 'POST') {
    const body = await readBody(req)
    const result = createRiskCommand(state, projectId, body as never)
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }
  const riskConvMatch = rest.match(/^\/planning\/risks\/([^/]+)\/convert$/)
  if (riskConvMatch && method === 'POST') {
    const result = convertRiskToIssueCommand(state, projectId, decodeURIComponent(riskConvMatch[1]))
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  if (rest === '/planning/issues' && method === 'POST') {
    const body = await readBody(req)
    const result = createIssueCommand(state, projectId, body as never)
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }
  const issueMatch = rest.match(/^\/planning\/issues\/([^/]+)\/status$/)
  if (issueMatch && method === 'POST') {
    const body = await readBody(req)
    const result = updateIssueStatusCommand(
      state,
      projectId,
      decodeURIComponent(issueMatch[1]),
      String(body.status ?? 'open') as never,
      body.note ? String(body.note) : undefined,
    )
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, 200, result.data)
    return true
  }

  if (rest === '/planning/blockers' && method === 'POST') {
    const body = await readBody(req)
    const result = addTaskBlockerCommand(state, projectId, String(body.taskId ?? ''), body as never)
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }
  const blkResolveMatch = rest.match(/^\/planning\/blockers\/([^/]+)\/resolve$/)
  if (blkResolveMatch && method === 'POST') {
    const body = await readBody(req)
    const result = resolveTaskBlockerRecordCommand(
      state,
      projectId,
      decodeURIComponent(blkResolveMatch[1]),
      body.resolutionNote ? String(body.resolutionNote) : undefined,
    )
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, 200, result.data)
    return true
  }

  // Data links
  if (rest === '/planning/data-links' && method === 'POST') {
    const body = await readBody(req)
    const result = addProjectDataLinkCommand(state, projectId, body as never)
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }
  const linkMatch = rest.match(/^\/planning\/data-links\/([^/]+)$/)
  if (linkMatch && method === 'DELETE') {
    const result = removeProjectDataLinkCommand(state, projectId, decodeURIComponent(linkMatch[1]))
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, 200, result.data)
    return true
  }

  // Baselines
  if (rest === '/planning/baselines' && method === 'POST') {
    const body = await readBody(req)
    const result = createBaselineCommand(state, projectId, body as never)
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  // Deliverables
  if (rest === '/planning/deliverables' && method === 'POST') {
    const body = await readBody(req)
    const result = createDeliverableCommand(state, projectId, body as never)
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }
  const delivCondMatch = rest.match(/^\/planning\/deliverables\/([^/]+)\/conditions\/([^/]+)$/)
  if (delivCondMatch && method === 'PATCH') {
    const body = await readBody(req)
    const result = updateDeliverableConditionCommand(
      state,
      projectId,
      decodeURIComponent(delivCondMatch[1]),
      decodeURIComponent(delivCondMatch[2]),
      String(body.status ?? 'unknown') as never,
      body.evidenceNote !== undefined ? String(body.evidenceNote) : undefined,
    )
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, 200, result.data)
    return true
  }

  // Scope changes
  if (rest === '/planning/scope-changes' && method === 'POST') {
    const body = await readBody(req)
    const result = proposeScopeChangeCommand(state, projectId, body as never)
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }
  const scpMatch = rest.match(/^\/planning\/scope-changes\/([^/]+)\/decide$/)
  if (scpMatch && method === 'POST') {
    const body = await readBody(req)
    const result = decideScopeChangeCommand(
      state,
      projectId,
      decodeURIComponent(scpMatch[1]),
      String(body.decision ?? 'rejected') as never,
      body.decisionNote ? String(body.decisionNote) : undefined,
    )
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, 200, result.data)
    return true
  }

  // Lifecycle & Save as template
  if (rest === '/planning/lifecycle' && method === 'POST') {
    const body = await readBody(req)
    const result = updateProjectLifecycleCommand(
      state,
      projectId,
      String(body.status ?? 'active') as never,
      body.reason ? String(body.reason) : undefined,
    )
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, 200, result.data)
    return true
  }
  if (rest === '/planning/save-template' && method === 'POST') {
    const body = await readBody(req)
    const result = saveProjectAsTemplateCommand(state, projectId, {
      name: String(body.name ?? ''),
      description: body.description ? String(body.description) : undefined,
      scope: body.scope === 'org' ? 'org' : 'personal',
    })
    if (!result.ok) {
      fail(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  return false
}
