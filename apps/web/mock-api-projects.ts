import type { IncomingMessage, ServerResponse } from 'node:http'
import type { PreviewSimulationEngine } from './src/preview/engine.ts'
import type { TaskStatus } from './src/preview/domain/types.ts'
import { handlePlanningTemplatesRequest, handleProjectPlanningRequest } from './mock-api-planning.ts'
import {
  selectPortfolioFilterOptions,
  selectProjectHistory,
  selectProjectMembersOverview,
  selectProjectPortfolio,
  selectProjectTasks,
  selectProjectWbs,
  selectProjectWorkspaceSnapshot,
} from './src/preview/selectors/projects.ts'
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
  removeTaskEntityRefCommand,
  reorderTasksCommand,
  resolveTaskBlockerCommand,
  transitionTaskStatusCommand,
  updatePhaseCommand,
  updateProjectTaskCommand,
  updateProjectV2Command,
} from './src/preview/commands/projects.ts'

interface HandlerHelpers {
  sendJson: (res: ServerResponse, status: number, payload: unknown) => void
  readBody: (req: IncomingMessage) => Promise<Record<string, unknown>>
  errorEnvelope: (code: string, message: string) => { error: { code: string; message: string } }
}

const ERROR_MESSAGES: Record<string, string> = {
  forbidden: 'شما مجوز انجام این عملیات را ندارید.',
  name_required: 'نام پروژه الزامی است.',
  title_required: 'عنوان الزامی است.',
  phase_not_empty: 'این فاز دارای بسته کاری یا فعالیت است. ابتدا آن‌ها را منتقل کنید.',
  work_package_not_empty: 'این بسته کاری دارای فعالیت است. ابتدا آن‌ها را منتقل کنید.',
  circular_hierarchy: 'ساختار سلسله‌مراتبی چرخه‌ای مجاز نیست.',
  max_nesting_depth: 'حداکثر عمق زیرفعالیت مجاز است.',
  blocker_note_required: 'توضیح دلیل مسدودیت الزامی است.',
  reopen_requires_manager: 'بازگشایی فعالیت تکمیل‌شده نیاز به مجوز مدیر پروژه دارد.',
  cancelled_task_locked: 'فعالیت لغو‌شده تنها توسط مدیر پروژه قابل بازیابی است.',
  execution_driven_task: 'این فعالیت وابسته به اجرای خودکار عملیات است و به‌صورت دستی تکمیل نمی‌شود.',
  review_required: 'این فعالیت باید پیش از تکمیل وارد مرحله بازبینی شود.',
  reviewer_only: 'تأیید نهایی این فعالیت در اختیار بازبین یا مدیر پروژه است.',
  mandatory_criteria_incomplete: 'معیارهای پذیرش الزامی هنوز تکمیل نشده‌اند.',
  evidence_required: 'ثبت شواهد انجام پیش از ادامه الزامی است.',
  open_quality_issue: 'تا زمان رفع اشکال کیفیت مرتبط، این فعالیت بسته نمی‌شود.',
  incomplete_subtasks: 'تا زمان تکمیل زیرفعالیت‌های باز، فعالیت اصلی تکمیل نمی‌شود.',
  cannot_remove_manager: 'مدیر پروژه قابل حذف نیست. ابتدا مدیر جدید تعیین کنید.',
  member_has_unresolved_work: 'این عضو فعالیت یا بازبینی باز دارد. ابتدا مسئولیت‌ها را واگذار کنید.',
}

function sendCmdError(
  res: ServerResponse,
  sendJson: HandlerHelpers['sendJson'],
  errorEnvelope: HandlerHelpers['errorEnvelope'],
  status: number,
  code?: string,
) {
  const errCode = code ?? 'request_failed'
  sendJson(res, status, errorEnvelope(errCode, ERROR_MESSAGES[errCode] ?? errCode))
}

export async function handleProjectPreviewRequest(
  pathname: string,
  method: string,
  url: URL,
  req: IncomingMessage,
  res: ServerResponse,
  sim: PreviewSimulationEngine,
  helpers: HandlerHelpers,
): Promise<boolean> {
  if (!pathname.startsWith('/api/v1/_preview/projects-v2')) return false

  const { sendJson, readBody, errorEnvelope } = helpers
  const state = sim.getState()
  const world = state.world
  const ctx = sim.getActiveContext()
  const sub = pathname.slice('/api/v1/_preview/projects-v2'.length) || '/'

  // Portfolio list & create
  if (sub === '/' || sub === '/portfolio') {
    if (method === 'GET') {
      const includeArchived = url.searchParams.get('includeArchived') === 'true'
      sendJson(res, 200, {
        items: selectProjectPortfolio(world, ctx, { includeArchived }),
        options: selectPortfolioFilterOptions(world, ctx),
      })
      return true
    }
    if (method === 'POST') {
      const body = await readBody(req)
      const result = createProjectV2Command(state, body as never)
      if (!result.ok) {
        sendCmdError(res, sendJson, errorEnvelope, result.status, result.error)
        return true
      }
      sendJson(res, result.status, result.data)
      return true
    }
  }

  // Tasks direct operations
  if (sub === '/tasks/bulk' && method === 'POST') {
    const body = await readBody(req)
    const taskIds = Array.isArray(body.taskIds) ? body.taskIds.map(String) : []
    const action = body.action as Record<string, unknown>
    const result = bulkUpdateTasksCommand(state, taskIds, action as never)
    sendJson(res, result.status, result.data)
    return true
  }

  const taskMatch = sub.match(/^\/tasks\/([^/]+)(\/.*)?$/)
  if (taskMatch) {
    const taskId = decodeURIComponent(taskMatch[1])
    const rest = taskMatch[2] ?? ''

    if (rest === '' && method === 'PATCH') {
      const body = await readBody(req)
      const result = updateProjectTaskCommand(state, taskId, body as never)
      if (!result.ok) {
        sendCmdError(res, sendJson, errorEnvelope, result.status, result.error)
        return true
      }
      sendJson(res, 200, result.data)
      return true
    }

    if (rest === '/transition' && method === 'POST') {
      const body = await readBody(req)
      const result = transitionTaskStatusCommand(state, taskId, String(body.status) as TaskStatus, {
        note: typeof body.note === 'string' ? body.note : undefined,
        evidenceNote: typeof body.evidenceNote === 'string' ? body.evidenceNote : undefined,
        targetSortOrder: typeof body.targetSortOrder === 'number' ? body.targetSortOrder : undefined,
      })
      if (!result.ok) {
        sendCmdError(res, sendJson, errorEnvelope, result.status, result.error)
        return true
      }
      sendJson(res, 200, result.data)
      return true
    }

    if (rest === '/resolve-blocker' && method === 'POST') {
      const body = await readBody(req)
      const result = resolveTaskBlockerCommand(
        state,
        taskId,
        typeof body.note === 'string' ? body.note : undefined,
      )
      if (!result.ok) {
        sendCmdError(res, sendJson, errorEnvelope, result.status, result.error)
        return true
      }
      sendJson(res, 200, result.data)
      return true
    }

    if (rest === '/refs' && method === 'POST') {
      const body = await readBody(req)
      const result = addTaskEntityRefCommand(state, taskId, body as never)
      if (!result.ok) {
        sendCmdError(res, sendJson, errorEnvelope, result.status, result.error)
        return true
      }
      sendJson(res, result.status, result.data)
      return true
    }

    const refMatch = rest.match(/^\/refs\/([^/]+)$/)
    if (refMatch && method === 'DELETE') {
      const refId = decodeURIComponent(refMatch[1])
      const result = removeTaskEntityRefCommand(state, taskId, refId)
      if (!result.ok) {
        sendCmdError(res, sendJson, errorEnvelope, result.status, result.error)
        return true
      }
      sendJson(res, 200, result.data)
      return true
    }
  }

  // Phases & Work Packages direct ops
  const phaseMatch = sub.match(/^\/phases\/([^/]+)$/)
  if (phaseMatch) {
    const phaseId = decodeURIComponent(phaseMatch[1])
    if (method === 'PATCH') {
      const body = await readBody(req)
      const result = updatePhaseCommand(state, phaseId, body as never)
      if (!result.ok) {
        sendCmdError(res, sendJson, errorEnvelope, result.status, result.error)
        return true
      }
      sendJson(res, 200, result.data)
      return true
    }
    if (method === 'DELETE') {
      const reassignTo = url.searchParams.get('reassignTo')
      const result = archivePhaseCommand(state, phaseId, reassignTo === null ? undefined : (reassignTo || null))
      if (!result.ok) {
        sendCmdError(res, sendJson, errorEnvelope, result.status, result.error)
        return true
      }
      sendJson(res, 200, result.data)
      return true
    }
  }

  const wpMatch = sub.match(/^\/work-packages\/([^/]+)$/)
  if (wpMatch && method === 'DELETE') {
    const wpId = decodeURIComponent(wpMatch[1])
    const reassignTo = url.searchParams.get('reassignTo')
    const result = archiveWorkPackageCommand(state, wpId, reassignTo === null ? undefined : (reassignTo || null))
    if (!result.ok) {
      sendCmdError(res, sendJson, errorEnvelope, result.status, result.error)
      return true
    }
    sendJson(res, 200, result.data)
    return true
  }

  // FP-05B templates list
  if (sub === '/templates') {
    if (await handlePlanningTemplatesRequest(method, res, sim, helpers)) return true
  }

  // Project-scoped endpoints
  const projMatch = sub.match(/^\/([^/]+)(\/.*)?$/)
  if (projMatch) {
    const projectId = decodeURIComponent(projMatch[1])
    const rest = projMatch[2] ?? ''

    if (rest.startsWith('/planning')) {
      if (await handleProjectPlanningRequest(projectId, rest, method, url, req, res, sim, helpers)) {
        return true
      }
    }

    if (rest === '') {
      if (method === 'GET') {
        const snap = selectProjectWorkspaceSnapshot(world, ctx, projectId)
        if (!snap) {
          sendJson(res, 404, errorEnvelope('not_found', 'پروژه یافت نشد یا دسترسی مجاز نیست.'))
          return true
        }
        sendJson(res, 200, snap)
        return true
      }
      if (method === 'PATCH') {
        const body = await readBody(req)
        const result = updateProjectV2Command(state, projectId, body as never)
        if (!result.ok) {
          sendCmdError(res, sendJson, errorEnvelope, result.status, result.error)
          return true
        }
        sendJson(res, 200, result.data)
        return true
      }
    }

    if (rest === '/tasks') {
      if (method === 'GET') {
        const tasks = selectProjectTasks(world, ctx, projectId)
        if (!tasks) {
          sendJson(res, 403, errorEnvelope('forbidden', 'دسترسی به فعالیت‌های این پروژه مجاز نیست.'))
          return true
        }
        sendJson(res, 200, { items: tasks })
        return true
      }
      if (method === 'POST') {
        const body = await readBody(req)
        const result = createProjectTaskCommand(state, projectId, body as never)
        if (!result.ok) {
          sendCmdError(res, sendJson, errorEnvelope, result.status, result.error)
          return true
        }
        sendJson(res, result.status, result.data)
        return true
      }
    }

    if (rest === '/tasks/reorder' && method === 'POST') {
      const body = await readBody(req)
      const orderedTaskIds = Array.isArray(body.orderedTaskIds) ? body.orderedTaskIds.map(String) : []
      const result = reorderTasksCommand(state, projectId, orderedTaskIds)
      if (!result.ok) {
        sendCmdError(res, sendJson, errorEnvelope, result.status, result.error)
        return true
      }
      sendJson(res, 200, result.data)
      return true
    }

    if (rest === '/wbs' && method === 'GET') {
      const wbs = selectProjectWbs(world, ctx, projectId)
      if (!wbs) {
        sendJson(res, 403, errorEnvelope('forbidden', 'دسترسی به ساختار کار مجاز نیست.'))
        return true
      }
      sendJson(res, 200, wbs)
      return true
    }

    if (rest === '/phases' && method === 'POST') {
      const body = await readBody(req)
      const result = createPhaseCommand(state, projectId, body as never)
      if (!result.ok) {
        sendCmdError(res, sendJson, errorEnvelope, result.status, result.error)
        return true
      }
      sendJson(res, result.status, result.data)
      return true
    }

    if (rest === '/work-packages' && method === 'POST') {
      const body = await readBody(req)
      const result = createWorkPackageCommand(state, projectId, body as never)
      if (!result.ok) {
        sendCmdError(res, sendJson, errorEnvelope, result.status, result.error)
        return true
      }
      sendJson(res, result.status, result.data)
      return true
    }

    if (rest === '/members') {
      if (method === 'GET') {
        const members = selectProjectMembersOverview(world, ctx, projectId)
        if (!members) {
          sendJson(res, 403, errorEnvelope('forbidden', 'دسترسی به اعضای پروژه مجاز نیست.'))
          return true
        }
        sendJson(res, 200, { items: members })
        return true
      }
      if (method === 'POST') {
        const body = await readBody(req)
        const result = manageProjectMemberCommand(state, projectId, body as never)
        if (!result.ok) {
          sendCmdError(res, sendJson, errorEnvelope, result.status, result.error)
          return true
        }
        sendJson(res, 200, result.data)
        return true
      }
    }

    if (rest === '/history' && method === 'GET') {
      const history = selectProjectHistory(world, ctx, projectId)
      if (!history) {
        sendJson(res, 403, errorEnvelope('forbidden', 'دسترسی به تاریخچه مجاز نیست.'))
        return true
      }
      sendJson(res, 200, { items: history })
      return true
    }
  }

  sendJson(res, 404, errorEnvelope('not_found', 'مسیر درخواستی یافت نشد.'))
  return true
}
