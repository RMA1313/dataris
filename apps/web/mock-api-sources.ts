import type { IncomingMessage, ServerResponse } from 'node:http'
import type { PreviewSimulationEngine } from './src/preview/engine.ts'
import {
  selectPublishersDirectory,
  selectSourceAtlasList,
  selectSourceProfile,
  type SourceAtlasFilterParams,
} from './src/preview/selectors/sourceAtlas.ts'
import {
  addAccessMethodCommand,
  addSourceResearchNoteCommand,
  archivePublisherCommand,
  createCollectionCommand,
  createPlatformCommand,
  createPublisherCommand,
  createSourceInvestigationTaskCommand,
  deleteAccessMethodCommand,
  getSourceDuplicateHintsForState,
  linkSourceToProjectCommand,
  registerSourceCommand,
  saveSourceViewCommand,
  setPreferredAccessMethodCommand,
  toggleSourceInCollectionCommand,
  updateSourceCommand,
} from './src/preview/commands/sourceAtlas.ts'
import {
  selectSourceAcquisitionPlans,
  selectSourceAssessments,
  selectSourceComparison,
  selectSourceMonitoring,
  selectSourcePublicationsAndImpact,
  selectSourceRelationshipsAndDuplicates,
  selectSourceReviewQueue,
  type SourceQueueView,
} from './src/preview/selectors/sourceIntel.ts'
import {
  bulkQueueActionCommand,
  createAcquisitionPlanCommand,
  createAssessmentDraftCommand,
  createSourceRelationshipCommand,
  createTaskFromAcquisitionPlanCommand,
  deleteSourceRelationshipCommand,
  finalizeAssessmentCommand,
  recordDuplicateReviewCommand,
  recordMonitoringObservationCommand,
  recordSourcePublicationCommand,
  saveSourceComparisonCommand,
  transitionAcquisitionPlanCommand,
  updateAssessmentDraftCommand,
  updateMonitoringFindingCommand,
  updateSourceQueueStateCommand,
  upsertPublicationExpectationCommand,
} from './src/preview/commands/sourceIntel.ts'

interface HandlerHelpers {
  sendJson: (res: ServerResponse, status: number, payload: unknown) => void
  readBody: (req: IncomingMessage) => Promise<Record<string, unknown>>
  errorEnvelope: (code: string, message: string) => { error: { code: string; message: string } }
}

const ERROR_MESSAGES: Record<string, string> = {
  forbidden: 'شما مجوز انجام این عملیات در اطلس منابع را ندارید.',
  title_or_locator_required: 'ثبت حداقل عنوان منبع یا نشانی اینترنتی عمومی الزامی است.',
  title_required: 'عنوان الزامی است.',
  name_required: 'نام الزامی است.',
  body_required: 'متن یادداشت نمی‌تواند خالی باشد.',
  purpose_required: 'ذکر هدف و شرح نیاز الزامی است.',
  source_not_found: 'منبع مورد نظر در دسترس نیست یا وجود ندارد.',
  publisher_not_found: 'ناشر مورد نظر یافت نشد.',
  collection_not_found: 'مجموعه مورد نظر یافت نشد.',
  access_method_not_found: 'روش دسترسی مورد نظر یافت نشد.',
  assessment_not_found: 'ارزیابی مورد نظر یافت نشد.',
  assessment_immutable: 'ارزیابی نهایی‌شده قابل ویرایش نیست؛ برای بازبینی نسخه جدید بسازید.',
  conclusion_required: 'انتخاب نتیجه‌گیری ارزیابی الزامی است.',
  criteria_required: 'حداقل یک معیار ارزیابی الزامی است.',
  mandatory_criterion_failed: 'یک یا چند معیار الزامی رد شده‌اند؛ نتیجه نمی‌تواند مناسب باشد.',
  mandatory_evidence_insufficient: 'برای یک معیار الزامی شواهد کافی ثبت نشده است.',
  mandatory_evidence_ref_missing: 'برای معیار الزامی تأییدشده، ثبت شاهد یا توضیح الزامی است.',
  comparison_source_count_invalid: 'برای مقایسه باید بین ۲ تا ۵ منبع مجاز انتخاب شود.',
  self_reference_forbidden: 'یک منبع نمی‌تواند به خودش ارجاع داده شود.',
  duplicate_relationship: 'این ارتباط قبلاً ثبت شده است.',
  relationship_cycle_detected: 'این ارتباط باعث ایجاد چرخه در زنجیره نسب/تکراری/نسخه می‌شود.',
  canonical_chain_forbidden: 'منبع انتخاب‌شده به‌عنوان مرجع خود قبلاً تکراریِ منبع دیگری علامت خورده است.',
  invalid_canonical_source: 'منبع مرجع باید یکی از دو منبع همین بررسی باشد.',
  relationship_not_found: 'ارتباط مورد نظر یافت نشد.',
  finding_not_found: 'یافته پایش یافت نشد.',
  resolution_reason_required: 'ثبت دلیل برای بستن/حل‌شدن یافته الزامی است.',
  version_and_period_required: 'شناسه نسخه و دوره مشاهده الزامی است.',
  plan_not_found: 'برنامه گردآوری یافت نشد.',
  readiness_incomplete: 'شرایط الزامی آمادگی گردآوری هنوز تکمیل نشده‌اند.',
  project_required_for_task: 'برای ایجاد فعالیت کاری، یک پروژه مجاز لازم است.',
  invalid_url: 'نشانی واردشده معتبر نیست.',
  unsafe_scheme: 'فقط نشانی‌های عمومی http و https مجاز هستند.',
  embedded_credentials_forbidden: 'ذخیره نام کاربری یا گذرواژه درون نشانی مجاز نیست.',
  secret_query_param_forbidden: 'ثبت کلید دسترسی، توکن یا رمز در نشانی مجاز نیست.',
}

function sendError(
  res: ServerResponse,
  helpers: HandlerHelpers,
  status: number,
  code?: string,
) {
  const errCode = code ?? 'request_failed'
  helpers.sendJson(res, status, helpers.errorEnvelope(errCode, ERROR_MESSAGES[errCode] ?? errCode))
}

function readFilters(url: URL): SourceAtlasFilterParams {
  const sp = url.searchParams
  const num = (k: string) => {
    const raw = sp.get(k)
    if (!raw) return undefined
    const parsed = Number(raw)
    return Number.isFinite(parsed) && parsed > 0 ? parsed : undefined
  }
  const str = (k: string) => sp.get(k) || undefined
  const tMode = str('temporalMode')
  const sort = str('sort')
  return {
    q: str('q'),
    publisherId: str('publisherId'),
    platformId: str('platformId'),
    subject: str('subject'),
    geo: str('geo'),
    granularity: str('granularity'),
    modality: str('modality'),
    frequency: str('frequency'),
    access: str('access'),
    auth: str('auth'),
    format: str('format'),
    research: str('research'),
    lifecycle: str('lifecycle'),
    acquisition: str('acquisition'),
    responsibleUserId: str('responsibleUserId'),
    responsibleTeamId: str('responsibleTeamId'),
    collectionId: str('collectionId'),
    yearFrom: str('yearFrom'),
    yearTo: str('yearTo'),
    temporalMode: tMode === 'full' || tMode === 'overlap' || tMode === 'any' ? tMode : undefined,
    verifiedWithinDays: num('verifiedWithinDays'),
    groupBy: str('groupBy'),
    sort:
      sort === 'relevance' || sort === 'title' || sort === 'updated' || sort === 'verified' || sort === 'assets'
        ? sort
        : undefined,
  }
}

export async function handleSourceAtlasPreviewRequest(
  pathname: string,
  method: string,
  url: URL,
  req: IncomingMessage,
  res: ServerResponse,
  sim: PreviewSimulationEngine,
  helpers: HandlerHelpers,
): Promise<boolean> {
  const PREFIX = '/api/v1/_preview/sources-v2'
  if (!pathname.startsWith(PREFIX)) return false

  const { sendJson, readBody } = helpers
  const state = sim.getState()
  const world = state.world
  const ctx = sim.getActiveContext()
  const sub = pathname.slice(PREFIX.length) || '/'

  // Root atlas list & register
  if (sub === '/' || sub === '') {
    if (method === 'GET') {
      sendJson(res, 200, selectSourceAtlasList(world, ctx, readFilters(url)))
      return true
    }
    if (method === 'POST') {
      const body = await readBody(req)
      const result = registerSourceCommand(state, body as never)
      if (!result.ok) {
        sendError(res, helpers, result.status, result.error)
        return true
      }
      sendJson(res, result.status, result.data)
      return true
    }
  }

  // Duplicate hints check
  if (sub === '/duplicate-hints' && method === 'POST') {
    if (ctx.isExternal) {
      sendJson(res, 200, { hints: [] })
      return true
    }
    const body = await readBody(req)
    const hints = getSourceDuplicateHintsForState(state, body as never)
    sendJson(res, 200, { hints })
    return true
  }

  // Publishers directory & create
  if (sub === '/publishers') {
    if (method === 'GET') {
      const q = url.searchParams.get('q') ?? ''
      const includeArchived = url.searchParams.get('includeArchived') === 'true'
      sendJson(res, 200, selectPublishersDirectory(world, ctx, q, includeArchived))
      return true
    }
    if (method === 'POST') {
      const body = await readBody(req)
      const result = createPublisherCommand(state, body as never)
      if (!result.ok) {
        sendError(res, helpers, result.status, result.error)
        return true
      }
      sendJson(res, result.status, result.data)
      return true
    }
  }

  const pubArchiveMatch = sub.match(/^\/publishers\/([^/]+)\/archive$/)
  if (pubArchiveMatch && method === 'POST') {
    const body = await readBody(req)
    const result = archivePublisherCommand(state, decodeURIComponent(pubArchiveMatch[1]), Boolean(body.restore))
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  // Platforms create
  if (sub === '/platforms' && method === 'POST') {
    const body = await readBody(req)
    const result = createPlatformCommand(state, body as never)
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  // Collections create & toggle item
  if (sub === '/collections' && method === 'POST') {
    const body = await readBody(req)
    const result = createCollectionCommand(state, body as never)
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  const colItemMatch = sub.match(/^\/collections\/([^/]+)\/items$/)
  if (colItemMatch && method === 'POST') {
    const body = await readBody(req)
    const collectionId = decodeURIComponent(colItemMatch[1])
    const sourceIds = Array.isArray(body.sourceIds)
      ? body.sourceIds.map(String)
      : body.sourceId
        ? [String(body.sourceId)]
        : []
    const action = body.action === 'remove' ? 'remove' : 'add'
    let last: ReturnType<typeof toggleSourceInCollectionCommand> | null = null
    for (const sid of sourceIds) {
      last = toggleSourceInCollectionCommand(state, collectionId, sid, action)
      if (!last.ok) {
        sendError(res, helpers, last.status, last.error)
        return true
      }
    }
    sendJson(res, 200, last?.data ?? { ok: true })
    return true
  }

  // Saved views
  if (sub === '/saved-views' && method === 'POST') {
    const body = await readBody(req)
    const result = saveSourceViewCommand(state, body as never)
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  // Source profile nested routes
  const amPreferMatch = sub.match(/^\/([^/]+)\/access-methods\/([^/]+)\/prefer$/)
  if (amPreferMatch && method === 'POST') {
    const result = setPreferredAccessMethodCommand(
      state,
      decodeURIComponent(amPreferMatch[1]),
      decodeURIComponent(amPreferMatch[2]),
    )
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  const amItemMatch = sub.match(/^\/([^/]+)\/access-methods\/([^/]+)$/)
  if (amItemMatch && method === 'DELETE') {
    const result = deleteAccessMethodCommand(
      state,
      decodeURIComponent(amItemMatch[1]),
      decodeURIComponent(amItemMatch[2]),
    )
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  const amListMatch = sub.match(/^\/([^/]+)\/access-methods$/)
  if (amListMatch && method === 'POST') {
    const body = await readBody(req)
    const result = addAccessMethodCommand(state, decodeURIComponent(amListMatch[1]), body as never)
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  const notesMatch = sub.match(/^\/([^/]+)\/notes$/)
  if (notesMatch && method === 'POST') {
    const body = await readBody(req)
    const result = addSourceResearchNoteCommand(state, decodeURIComponent(notesMatch[1]), body as never)
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  const projMatch = sub.match(/^\/([^/]+)\/projects$/)
  if (projMatch && method === 'POST') {
    const body = await readBody(req)
    const result = linkSourceToProjectCommand(
      state,
      decodeURIComponent(projMatch[1]),
      String(body.projectId ?? ''),
    )
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  const taskMatch = sub.match(/^\/([^/]+)\/tasks$/)
  if (taskMatch && method === 'POST') {
    const body = await readBody(req)
    const result = createSourceInvestigationTaskCommand(
      state,
      decodeURIComponent(taskMatch[1]),
      body as never,
    )
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  /* ── FP-06B static & nested routes (MUST stay before /:sourceId catch-all!) ── */

  if (sub === '/compare') {
    if (method === 'GET') {
      const idsParam = url.searchParams.get('ids') ?? ''
      const ids = idsParam.split(',').map((x) => x.trim()).filter(Boolean)
      sendJson(res, 200, selectSourceComparison(world, ctx, ids))
      return true
    }
    if (method === 'POST') {
      const body = await readBody(req)
      const result = saveSourceComparisonCommand(state, body as never)
      if (!result.ok) {
        sendError(res, helpers, result.status, result.error)
        return true
      }
      sendJson(res, result.status, result.data)
      return true
    }
  }

  if (sub === '/queue' && method === 'GET') {
    const viewRaw = (url.searchParams.get('view') ?? 'all') as SourceQueueView
    const sortRaw = url.searchParams.get('sort')
    sendJson(
      res,
      200,
      selectSourceReviewQueue(world, ctx, {
        view: viewRaw,
        q: url.searchParams.get('q') ?? undefined,
        priority: url.searchParams.get('priority') ?? undefined,
        sort: sortRaw === 'priority' || sortRaw === 'updated' || sortRaw === 'title' ? sortRaw : undefined,
      }),
    )
    return true
  }

  if (sub === '/queue/bulk' && method === 'POST') {
    const body = await readBody(req)
    const result = bulkQueueActionCommand(state, body as never)
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  const queueItemMatch = sub.match(/^\/queue\/([^/]+)$/)
  if (queueItemMatch && method === 'PATCH') {
    const body = await readBody(req)
    const result = updateSourceQueueStateCommand(state, decodeURIComponent(queueItemMatch[1]), body as never)
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  if (sub === '/monitoring' && method === 'GET') {
    sendJson(
      res,
      200,
      selectSourceMonitoring(world, ctx, {
        status: url.searchParams.get('status') ?? undefined,
        kind: url.searchParams.get('kind') ?? undefined,
        severity: url.searchParams.get('severity') ?? undefined,
        q: url.searchParams.get('q') ?? undefined,
      }),
    )
    return true
  }

  if (sub === '/monitoring/observations' && method === 'POST') {
    const body = await readBody(req)
    const result = recordMonitoringObservationCommand(state, body as never)
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  const findingMatch = sub.match(/^\/monitoring\/findings\/([^/]+)$/)
  if (findingMatch && method === 'POST') {
    const body = await readBody(req)
    const result = updateMonitoringFindingCommand(state, decodeURIComponent(findingMatch[1]), body as never)
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  if (sub === '/planning') {
    if (method === 'GET') {
      sendJson(res, 200, selectSourceAcquisitionPlans(world, ctx))
      return true
    }
    if (method === 'POST') {
      const body = await readBody(req)
      const result = createAcquisitionPlanCommand(state, body as never)
      if (!result.ok) {
        sendError(res, helpers, result.status, result.error)
        return true
      }
      sendJson(res, result.status, result.data)
      return true
    }
  }

  const planStateMatch = sub.match(/^\/planning\/([^/]+)\/state$/)
  if (planStateMatch && method === 'POST') {
    const body = await readBody(req)
    const result = transitionAcquisitionPlanCommand(state, decodeURIComponent(planStateMatch[1]), body as never)
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  const planTaskMatch = sub.match(/^\/planning\/([^/]+)\/task$/)
  if (planTaskMatch && method === 'POST') {
    const body = await readBody(req)
    const result = createTaskFromAcquisitionPlanCommand(
      state,
      decodeURIComponent(planTaskMatch[1]),
      typeof body.fallbackProjectId === 'string' ? body.fallbackProjectId : undefined,
    )
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  if (sub === '/relationships' && method === 'POST') {
    const body = await readBody(req)
    const result = createSourceRelationshipCommand(state, body as never)
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  const relDeleteMatch = sub.match(/^\/relationships\/([^/]+)$/)
  if (relDeleteMatch && method === 'DELETE') {
    const result = deleteSourceRelationshipCommand(state, decodeURIComponent(relDeleteMatch[1]))
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  if (sub === '/duplicates/review' && method === 'POST') {
    const body = await readBody(req)
    const result = recordDuplicateReviewCommand(state, body as never)
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  const asmtFinalizeMatch = sub.match(/^\/assessments\/([^/]+)\/finalize$/)
  if (asmtFinalizeMatch && method === 'POST') {
    const body = await readBody(req)
    const result = finalizeAssessmentCommand(
      state,
      decodeURIComponent(asmtFinalizeMatch[1]),
      typeof body.conclusion === 'string' ? (body.conclusion as never) : undefined,
    )
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  const asmtPatchMatch = sub.match(/^\/assessments\/([^/]+)$/)
  if (asmtPatchMatch && method === 'PATCH') {
    const body = await readBody(req)
    const result = updateAssessmentDraftCommand(state, decodeURIComponent(asmtPatchMatch[1]), body as never)
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  const srcAssessmentsMatch = sub.match(/^\/([^/]+)\/assessments$/)
  if (srcAssessmentsMatch) {
    const sid = decodeURIComponent(srcAssessmentsMatch[1])
    if (method === 'GET') {
      const data = selectSourceAssessments(world, ctx, sid)
      if (!data) {
        sendError(res, helpers, ctx.isExternal ? 403 : 404, ctx.isExternal ? 'forbidden' : 'source_not_found')
        return true
      }
      sendJson(res, 200, data)
      return true
    }
    if (method === 'POST') {
      const body = await readBody(req)
      const result = createAssessmentDraftCommand(state, sid, body as never)
      if (!result.ok) {
        sendError(res, helpers, result.status, result.error)
        return true
      }
      sendJson(res, result.status, result.data)
      return true
    }
  }

  const srcRelsMatch = sub.match(/^\/([^/]+)\/relationships$/)
  if (srcRelsMatch && method === 'GET') {
    const data = selectSourceRelationshipsAndDuplicates(world, ctx, decodeURIComponent(srcRelsMatch[1]))
    if (!data) {
      sendError(res, helpers, ctx.isExternal ? 403 : 404, ctx.isExternal ? 'forbidden' : 'source_not_found')
      return true
    }
    sendJson(res, 200, data)
    return true
  }

  const srcPubsMatch = sub.match(/^\/([^/]+)\/publications$/)
  if (srcPubsMatch) {
    const sid = decodeURIComponent(srcPubsMatch[1])
    if (method === 'GET') {
      const data = selectSourcePublicationsAndImpact(
        world,
        ctx,
        sid,
        url.searchParams.get('baseId') ?? undefined,
        url.searchParams.get('targetId') ?? undefined,
      )
      if (!data) {
        sendError(res, helpers, ctx.isExternal ? 403 : 404, ctx.isExternal ? 'forbidden' : 'source_not_found')
        return true
      }
      sendJson(res, 200, data)
      return true
    }
    if (method === 'POST') {
      const body = await readBody(req)
      const result = recordSourcePublicationCommand(state, sid, body as never)
      if (!result.ok) {
        sendError(res, helpers, result.status, result.error)
        return true
      }
      sendJson(res, result.status, result.data)
      return true
    }
  }

  const srcExpMatch = sub.match(/^\/([^/]+)\/expectation$/)
  if (srcExpMatch && method === 'PUT') {
    const body = await readBody(req)
    const result = upsertPublicationExpectationCommand(state, decodeURIComponent(srcExpMatch[1]), body as never)
    if (!result.ok) {
      sendError(res, helpers, result.status, result.error)
      return true
    }
    sendJson(res, result.status, result.data)
    return true
  }

  // Single source profile GET / PATCH
  const singleMatch = sub.match(/^\/([^/]+)$/)
  if (singleMatch) {
    const sourceId = decodeURIComponent(singleMatch[1])
    if (method === 'GET') {
      const profile = selectSourceProfile(world, ctx, sourceId)
      if (!profile) {
        sendError(res, helpers, ctx.isExternal ? 403 : 404, ctx.isExternal ? 'forbidden' : 'source_not_found')
        return true
      }
      sendJson(res, 200, profile)
      return true
    }
    if (method === 'PATCH') {
      const body = await readBody(req)
      const result = updateSourceCommand(state, sourceId, body as never)
      if (!result.ok) {
        sendError(res, helpers, result.status, result.error)
        return true
      }
      sendJson(res, result.status, result.data)
      return true
    }
  }

  return false
}
