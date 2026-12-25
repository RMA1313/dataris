/**
 * Authorization-safe selectors for FP-06B.
 * CRITICAL: Every visibility filter executes BEFORE any count, facet, snapshot,
 * duplicate candidate blocking, graph edge, monitoring queue, or impact aggregation.
 */

import type {
  SimulationWorld,
  SourceMonitoringFinding,
  SourceMonitoringObservation,
  SourcePublicationRecord,
} from '../domain/types'
import { canViewAsset, canViewProject, type ActivePersonaContext } from '../permissions/access'
import { canMutateSourceAtlas, canSeeSource } from './sourceAtlas'
import {
  deriveAcquisitionStatus,
  generateDuplicateCandidatesIndexed,
  type DuplicateCandidateSource,
} from './sourceAtlasEngine'
import {
  buildComparisonMatrix,
  comparePublicationReleases,
  computeBoundedNeighborhood,
  evaluateAcquisitionReadiness,
  evaluateAssessmentOutcome,
  evaluatePublicationExpectation,
} from './sourceIntelEngine'

function getAuthorizedSourceSet(world: SimulationWorld, ctx: ActivePersonaContext) {
  const metaMap = new Map(world.sourceMeta.map((m) => [m.sourceId, m]))
  const allowed = ctx.isExternal ? [] : world.sources.filter((s) => canSeeSource(ctx, metaMap.get(s.id)))
  const allowedIds = new Set(allowed.map((s) => s.id))
  return { allowed, allowedIds, metaMap }
}

/* ── FP-06.09: Source Assessments ── */

export function selectSourceAssessments(world: SimulationWorld, ctx: ActivePersonaContext, sourceId: string) {
  const { allowedIds } = getAuthorizedSourceSet(world, ctx)
  if (!allowedIds.has(sourceId)) return null
  const userMap = new Map(world.internalUsers.map((u) => [u.id, u]))
  const projMap = new Map(world.projects.map((p) => [p.id, p]))

  const items = world.sourceAssessments
    .filter((a) => a.sourceId === sourceId)
    .sort((a, b) => (b.updatedAt > a.updatedAt ? 1 : -1))
    .map((a) => {
      const proj = a.projectId ? projMap.get(a.projectId) : null
      const visibleProject = proj && canViewProject(ctx, proj) ? proj : null
      const isOverdue = Boolean(a.nextReviewDate && a.nextReviewDate < world.simulationNow.slice(0, 10))
      return {
        ...a,
        evaluatorName: userMap.get(a.evaluatorUserId)?.displayName ?? a.evaluatorUserId,
        projectName: visibleProject?.name ?? null,
        projectId: visibleProject?.id ?? null,
        isOverdue,
        evaluationSummary: evaluateAssessmentOutcome(a.criteria),
      }
    })

  return { items, canEdit: canMutateSourceAtlas(ctx) }
}

/* ── FP-06.10: Source Comparison Workspace ── */

export function selectSourceComparison(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
  sourceIds: string[],
) {
  if (ctx.isExternal) return { sources: [], matrix: null, savedComparisons: [], canEdit: false, availableSources: [] }
  const { allowed, allowedIds, metaMap } = getAuthorizedSourceSet(world, ctx)
  const pubMap = new Map(world.publishers.map((p) => [p.id, p]))
  const platMap = new Map(world.publishingPlatforms.map((pl) => [pl.id, pl]))
  const userMap = new Map(world.internalUsers.map((u) => [u.id, u]))

  const dedupedIds = [...new Set(sourceIds)].filter((sid) => allowedIds.has(sid)).slice(0, 5)
  const selectedInputs = dedupedIds.map((sid) => {
    const source = allowed.find((s) => s.id === sid)!
    const meta = metaMap.get(sid)
    const methods = world.sourceAccessMethods.filter((m) => m.sourceId === sid)
    const latestAssessment =
      world.sourceAssessments
        .filter((a) => a.sourceId === sid && a.state === 'finalized')
        .sort((a, b) => (b.finalizedAt ?? '').localeCompare(a.finalizedAt ?? ''))[0] ?? null
    const linkedAssetCount = world.assets.filter((a) => canViewAsset(ctx, a) && a.sourceIds.includes(sid)).length
    return {
      source,
      meta,
      publisherName: meta?.publisherUnknown ? null : pubMap.get(source.publisherId)?.name ?? null,
      platformNames: (meta?.platformIds ?? []).map((pid) => platMap.get(pid)?.name ?? pid),
      methods,
      acquisitionStatus: deriveAcquisitionStatus(sid, world.acquisitionRuns),
      latestAssessment,
      linkedAssetCount,
    }
  })

  // Re-authorize saved comparison snapshots on READ so revoked sources NEVER leak!
  const savedComparisons = world.sourceComparisons
    .map((cmp) => {
      const visibleSources = cmp.sourceIds.filter((sid) => allowedIds.has(sid))
      if (visibleSources.length === 0) return null
      const redactedCount = cmp.evidenceSnapshot.length - cmp.evidenceSnapshot.filter((sn) => allowedIds.has(sn.sourceId)).length
      return {
        ...cmp,
        authorName: userMap.get(cmp.authorId)?.displayName ?? cmp.authorId,
        sourceIds: visibleSources,
        selectedSourceIds: cmp.selectedSourceIds.filter((sid) => allowedIds.has(sid)),
        fallbackSourceId: cmp.fallbackSourceId && allowedIds.has(cmp.fallbackSourceId) ? cmp.fallbackSourceId : null,
        evidenceSnapshot: cmp.evidenceSnapshot.filter((sn) => allowedIds.has(sn.sourceId)),
        redactedSnapshotCount: Math.max(0, redactedCount),
      }
    })
    .filter((x): x is NonNullable<typeof x> => Boolean(x))
    .sort((a, b) => (b.createdAt > a.createdAt ? 1 : -1))

  return {
    sources: selectedInputs.map((i) => ({
      id: i.source.id,
      code: i.meta?.code ?? i.source.id,
      name: i.source.name,
      publisherName: i.publisherName,
      researchStatus: i.meta?.researchStatus ?? 'newly_identified',
      temporalSummary:
        i.meta?.temporalCoverage.intervals
          .map((iv) => `${iv.startRaw}–${iv.isOpenEnded ? 'اکنون' : iv.endRaw ?? 'نامشخص'}`)
          .join(' ، ') || 'نامشخص',
    })),
    matrix: selectedInputs.length >= 2 ? buildComparisonMatrix(selectedInputs) : null,
    savedComparisons,
    availableSources: allowed.map((s) => ({
      id: s.id,
      code: metaMap.get(s.id)?.code ?? s.id,
      name: s.name,
    })),
    canEdit: canMutateSourceAtlas(ctx),
  }
}

/* ── FP-06.11 & FP-06.12: Relationships, Duplicate Investigation & Bounded Graph ── */

export function selectSourceRelationshipsAndDuplicates(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
  sourceId: string,
) {
  const { allowed, allowedIds, metaMap } = getAuthorizedSourceSet(world, ctx)
  if (!allowedIds.has(sourceId)) return null
  const srcMap = new Map(allowed.map((s) => [s.id, s]))
  const userMap = new Map(world.internalUsers.map((u) => [u.id, u]))
  const methodsBySrc = new Map<string, string[]>()
  for (const am of world.sourceAccessMethods) {
    if (!am.publicLocator || !allowedIds.has(am.sourceId)) continue
    const arr = methodsBySrc.get(am.sourceId) ?? []
    arr.push(am.publicLocator)
    methodsBySrc.set(am.sourceId, arr)
  }

  // Strictly authorized edges only
  const directRelationships = world.sourceRelationships
    .filter(
      (r) =>
        (r.sourceId === sourceId || r.targetSourceId === sourceId) &&
        allowedIds.has(r.sourceId) &&
        allowedIds.has(r.targetSourceId),
    )
    .map((r) => ({
      ...r,
      sourceName: srcMap.get(r.sourceId)?.name ?? r.sourceId,
      sourceCode: metaMap.get(r.sourceId)?.code ?? r.sourceId,
      targetName: srcMap.get(r.targetSourceId)?.name ?? r.targetSourceId,
      targetCode: metaMap.get(r.targetSourceId)?.code ?? r.targetSourceId,
      authorName: userMap.get(r.authorId)?.displayName ?? r.authorId,
    }))

  const neighborhood = computeBoundedNeighborhood(sourceId, world.sourceRelationships, allowedIds, 2, 16)
  const graph = {
    truncated: neighborhood.truncated,
    nodes: neighborhood.nodes.map((n) => ({
      ...n,
      code: metaMap.get(n.sourceId)?.code ?? n.sourceId,
      name: srcMap.get(n.sourceId)?.name ?? n.sourceId,
    })),
    edges: neighborhood.edges.map((e) => ({
      id: e.id,
      type: e.type,
      sourceId: e.sourceId,
      targetSourceId: e.targetSourceId,
      verificationStatus: e.verificationStatus,
    })),
    sharedOriginalWarnings: neighborhood.sharedOriginalWarnings.map((w) => ({
      originSourceId: w.originSourceId,
      originName: srcMap.get(w.originSourceId)?.name ?? w.originSourceId,
      republisherIds: w.republisherSourceIds,
      republisherNames: w.republisherSourceIds.map((id) => srcMap.get(id)?.name ?? id),
    })),
  }

  // Blocked duplicate candidates computed ONLY over authorized sources
  const dupPool: DuplicateCandidateSource[] = allowed.map((s) => {
    const m = metaMap.get(s.id)
    const locs = [...(methodsBySrc.get(s.id) ?? [])]
    if (s.endpointUrl) locs.push(s.endpointUrl)
    return {
      id: s.id,
      code: m?.code ?? s.id,
      name: s.name,
      originalTitle: m?.originalTitle ?? null,
      alternateTitles: m?.alternateTitles ?? [],
      acronym: m?.acronym ?? null,
      publisherId: s.publisherId,
      publisherUnknown: m?.publisherUnknown,
      externalIds: m?.externalIds ?? [],
      locators: locs,
    }
  })

  const existingReviews = world.sourceDuplicateReviews
    .filter((d) => (d.sourceAId === sourceId || d.sourceBId === sourceId) && allowedIds.has(d.sourceAId) && allowedIds.has(d.sourceBId))
    .map((d) => {
      const otherId = d.sourceAId === sourceId ? d.sourceBId : d.sourceAId
      return {
        ...d,
        otherSourceId: otherId,
        otherSourceName: srcMap.get(otherId)?.name ?? otherId,
        otherSourceCode: metaMap.get(otherId)?.code ?? otherId,
        canonicalSourceName: d.canonicalSourceId ? srcMap.get(d.canonicalSourceId)?.name ?? d.canonicalSourceId : null,
        reviewerName: userMap.get(d.reviewerId)?.displayName ?? d.reviewerId,
      }
    })

  const reviewedPairs = new Set(existingReviews.map((d) => `${d.sourceAId}::${d.sourceBId}`))
  const blockedCandidates = generateDuplicateCandidatesIndexed(dupPool, 120)
    .filter((c) => c.sourceAId === sourceId || c.sourceBId === sourceId)
    .filter((c) => !reviewedPairs.has(`${c.sourceAId}::${c.sourceBId}`))
    .slice(0, 12)
    .map((c) => {
      const otherId = c.sourceAId === sourceId ? c.sourceBId : c.sourceAId
      return {
        ...c,
        otherSourceId: otherId,
        otherSourceName: srcMap.get(otherId)?.name ?? otherId,
        otherSourceCode: metaMap.get(otherId)?.code ?? otherId,
      }
    })

  // Also check if another source points to this source as canonical or vice versa
  const canonicalRef =
    directRelationships.find((r) => r.type === 'duplicate_of' && r.sourceId === sourceId) ?? null

  return {
    relationships: directRelationships,
    graph,
    duplicateReviews: existingReviews,
    duplicateCandidates: blockedCandidates,
    canonicalSourceRef: canonicalRef
      ? { id: canonicalRef.targetSourceId, name: canonicalRef.targetName, code: canonicalRef.targetCode }
      : null,
    candidateTargets: allowed
      .filter((s) => s.id !== sourceId)
      .map((s) => ({ id: s.id, code: metaMap.get(s.id)?.code ?? s.id, name: s.name })),
    canEdit: canMutateSourceAtlas(ctx),
  }
}

/* ── FP-06.13: Monitoring Console & Independent Dimensions ── */

export function selectSourceMonitoring(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
  filters: { status?: string; kind?: string; severity?: string; q?: string } = {},
) {
  if (ctx.isExternal) {
    return { findings: [], observations: [], expectations: [], summary: { open: 0, acknowledged: 0, resolved: 0, overdueExpectations: 0 }, canEdit: false, sources: [] }
  }
  const { allowed, allowedIds, metaMap } = getAuthorizedSourceSet(world, ctx)
  const srcMap = new Map(allowed.map((s) => [s.id, s]))
  const userMap = new Map(world.internalUsers.map((u) => [u.id, u]))

  const authorizedFindings: SourceMonitoringFinding[] = world.sourceMonitoringFindings.filter((f) => allowedIds.has(f.sourceId))
  const authorizedObs: SourceMonitoringObservation[] = world.sourceMonitoringObservations.filter((o) => allowedIds.has(o.sourceId))

  const qNorm = (filters.q ?? '').trim().toLowerCase()
  const filteredFindings = authorizedFindings
    .filter((f) => (!filters.status || filters.status === 'all' ? true : f.status === filters.status))
    .filter((f) => (!filters.kind || filters.kind === 'all' ? true : f.kind === filters.kind))
    .filter((f) => (!filters.severity || filters.severity === 'all' ? true : f.severity === filters.severity))
    .filter((f) => {
      if (!qNorm) return true
      const name = srcMap.get(f.sourceId)?.name.toLowerCase() ?? ''
      return f.summary.toLowerCase().includes(qNorm) || name.includes(qNorm)
    })
    .sort((a, b) => (b.detectedAt > a.detectedAt ? 1 : -1))
    .map((f) => ({
      ...f,
      sourceName: srcMap.get(f.sourceId)?.name ?? f.sourceId,
      sourceCode: metaMap.get(f.sourceId)?.code ?? f.sourceId,
      assignedName: f.assignedUserId ? userMap.get(f.assignedUserId)?.displayName ?? f.assignedUserId : null,
      acknowledgedByName: f.acknowledgedByUserId ? userMap.get(f.acknowledgedByUserId)?.displayName ?? f.acknowledgedByUserId : null,
      resolvedByName: f.resolvedByUserId ? userMap.get(f.resolvedByUserId)?.displayName ?? f.resolvedByUserId : null,
    }))

  const expectations = allowed
    .filter((s) => world.sourceMonitoringExpectations.some((e) => e.sourceId === s.id))
    .map((s) => {
      const exp = world.sourceMonitoringExpectations.find((e) => e.sourceId === s.id)!
      const evalRes = evaluatePublicationExpectation(exp, world.simulationNow)
      const latestObs = authorizedObs
        .filter((o) => o.sourceId === s.id)
        .sort((a, b) => (b.observedAt > a.observedAt ? 1 : -1))[0]
      return {
        ...exp,
        sourceName: s.name,
        sourceCode: metaMap.get(s.id)?.code ?? s.id,
        scheduleStatus: evalRes.status,
        overdueDays: evalRes.overdueDays,
        latestAccessibility: latestObs?.observationType === 'accessibility' ? latestObs.result : metaMap.get(s.id)?.technicalAccessibility ?? 'unknown',
      }
    })

  const observations = authorizedObs
    .sort((a, b) => (b.observedAt > a.observedAt ? 1 : -1))
    .slice(0, 40)
    .map((o) => ({
      ...o,
      sourceName: srcMap.get(o.sourceId)?.name ?? o.sourceId,
      sourceCode: metaMap.get(o.sourceId)?.code ?? o.sourceId,
      observerName: o.observerUserId ? userMap.get(o.observerUserId)?.displayName ?? o.observerLabel : o.observerLabel,
      methodName: o.accessMethodId
        ? world.sourceAccessMethods.find((m) => m.id === o.accessMethodId)?.displayName ?? null
        : null,
    }))

  return {
    findings: filteredFindings,
    observations,
    expectations,
    summary: {
      open: authorizedFindings.filter((f) => f.status === 'open').length,
      acknowledged: authorizedFindings.filter((f) => f.status === 'acknowledged').length,
      resolved: authorizedFindings.filter((f) => f.status === 'resolved').length,
      overdueExpectations: expectations.filter((e) => e.scheduleStatus === 'overdue').length,
    },
    sources: allowed.map((s) => ({
      id: s.id,
      code: metaMap.get(s.id)?.code ?? s.id,
      name: s.name,
      methods: world.sourceAccessMethods
        .filter((m) => m.sourceId === s.id)
        .map((m) => ({ id: m.id, displayName: m.displayName })),
    })),
    canEdit: canMutateSourceAtlas(ctx),
  }
}

/* ── FP-06.14: External Publication History & Downstream Impact ── */

export function selectSourcePublicationsAndImpact(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
  sourceId: string,
  basePubId?: string,
  targetPubId?: string,
) {
  const { allowedIds } = getAuthorizedSourceSet(world, ctx)
  if (!allowedIds.has(sourceId)) return null
  const userMap = new Map(world.internalUsers.map((u) => [u.id, u]))

  const publications: SourcePublicationRecord[] = world.sourcePublications
    .filter((p) => p.sourceId === sourceId)
    .sort((a, b) => (b.publicationDate > a.publicationDate ? 1 : -1))

  const mappedPubs = publications.map((p) => ({
    ...p,
    recordedByName: userMap.get(p.recordedByUserId)?.displayName ?? p.recordedByUserId,
    methodName: p.accessMethodId
      ? world.sourceAccessMethods.find((m) => m.id === p.accessMethodId)?.displayName ?? null
      : null,
  }))

  let diff = null
  if (basePubId && targetPubId) {
    const bp = publications.find((p) => p.id === basePubId)
    const tp = publications.find((p) => p.id === targetPubId)
    if (bp && tp) {
      diff = {
        baseId: bp.id,
        baseLabel: bp.versionLabel,
        targetId: tp.id,
        targetLabel: tp.versionLabel,
        ...comparePublicationReleases(bp, tp),
      }
    }
  } else if (publications.length >= 2) {
    diff = {
      baseId: publications[1].id,
      baseLabel: publications[1].versionLabel,
      targetId: publications[0].id,
      targetLabel: publications[0].versionLabel,
      ...comparePublicationReleases(publications[1], publications[0]),
    }
  }

  // Authorized downstream impact strictly separating confirmed / potential / unknown
  const confirmedAssets = world.assets
    .filter((a) => canViewAsset(ctx, a) && a.sourceIds.includes(sourceId))
    .map((a) => ({ id: a.id, name: a.name, category: 'confirmed_dependency' as const }))

  const potentialProjects = world.projects
    .filter((p) => canViewProject(ctx, p) && p.sourceIds.includes(sourceId))
    .map((p) => ({ id: p.id, name: p.name, category: 'potential_impact' as const }))

  const hasHiddenAssets = world.assets.some((a) => !canViewAsset(ctx, a) && a.sourceIds.includes(sourceId))

  return {
    publications: mappedPubs,
    diff,
    downstreamImpact: {
      confirmedAssets,
      potentialProjects,
      unknownImpactNotice: hasHiddenAssets
        ? 'بخشی از وابستگی‌های پایین‌دستی در محدوده دسترسی شما نیست و به‌عنوان اثر نامشخص گزارش نمی‌شود.'
        : confirmedAssets.length === 0 && potentialProjects.length === 0
          ? 'هنوز هیچ دارایی یا پروژه مجاز مرتبطی ثبت نشده است.'
          : null,
    },
    expectation: world.sourceMonitoringExpectations.find((e) => e.sourceId === sourceId) ?? null,
    expectationEval: evaluatePublicationExpectation(
      world.sourceMonitoringExpectations.find((e) => e.sourceId === sourceId),
      world.simulationNow,
    ),
    canEdit: canMutateSourceAtlas(ctx),
  }
}

/* ── FP-06.15: Acquisition Planning & Intent ── */

export function selectSourceAcquisitionPlans(world: SimulationWorld, ctx: ActivePersonaContext) {
  if (ctx.isExternal) return { plans: [], canEdit: false, options: { sources: [], projects: [], users: [], teams: [] } }
  const { allowed, allowedIds, metaMap } = getAuthorizedSourceSet(world, ctx)
  const srcMap = new Map(allowed.map((s) => [s.id, s]))
  const userMap = new Map(world.internalUsers.map((u) => [u.id, u]))
  const teamMap = new Map(world.teams.map((t) => [t.id, t]))
  const projMap = new Map(world.projects.map((p) => [p.id, p]))

  const plans = world.sourceAcquisitionPlans
    .filter((pl) => allowedIds.has(pl.sourceId))
    .sort((a, b) => (b.updatedAt > a.updatedAt ? 1 : -1))
    .map((pl) => {
      const method = pl.accessMethodId
        ? world.sourceAccessMethods.find((m) => m.id === pl.accessMethodId)
        : undefined
      const assessment = pl.assessmentId
        ? world.sourceAssessments.find((a) => a.id === pl.assessmentId)
        : undefined
      const proj = pl.projectId ? projMap.get(pl.projectId) : null
      const visibleProj = proj && canViewProject(ctx, proj) ? proj : null
      return {
        ...pl,
        sourceName: srcMap.get(pl.sourceId)?.name ?? pl.sourceId,
        sourceCode: metaMap.get(pl.sourceId)?.code ?? pl.sourceId,
        methodName: method?.displayName ?? null,
        methodType: method?.methodType ?? null,
        projectName: visibleProj?.name ?? null,
        projectId: visibleProj?.id ?? null,
        responsibleName: pl.responsibleUserId ? userMap.get(pl.responsibleUserId)?.displayName ?? pl.responsibleUserId : null,
        teamName: pl.teamId ? teamMap.get(pl.teamId)?.name ?? pl.teamId : null,
        approvedByName: pl.approvedByUserId ? userMap.get(pl.approvedByUserId)?.displayName ?? pl.approvedByUserId : null,
        readiness: evaluateAcquisitionReadiness(pl, method, assessment),
      }
    })

  return {
    plans,
    canEdit: canMutateSourceAtlas(ctx),
    options: {
      sources: allowed.map((s) => ({
        id: s.id,
        code: metaMap.get(s.id)?.code ?? s.id,
        name: s.name,
        methods: world.sourceAccessMethods
          .filter((m) => m.sourceId === s.id)
          .map((m) => ({ id: m.id, displayName: m.displayName })),
        assessments: world.sourceAssessments
          .filter((a) => a.sourceId === s.id)
          .map((a) => ({ id: a.id, purpose: a.purpose, state: a.state })),
      })),
      projects: world.projects.filter((p) => canViewProject(ctx, p)).map((p) => ({ id: p.id, name: p.name })),
      users: world.internalUsers.filter((u) => u.active).map((u) => ({ id: u.id, name: u.displayName })),
      teams: world.teams.map((t) => ({ id: t.id, name: t.name })),
    },
  }
}

/* ── FP-06.16: Source Review & Prioritization Queue ── */

export type SourceQueueView =
  | 'all'
  | 'newly_identified'
  | 'awaiting_assessment'
  | 'overdue_review'
  | 'open_findings'
  | 'potential_duplicates'
  | 'planning_ready'
  | 'deferred'
  | 'no_owner'

export function selectSourceReviewQueue(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
  params: { view?: SourceQueueView; q?: string; priority?: string; sort?: 'priority' | 'updated' | 'title' } = {},
) {
  if (ctx.isExternal) {
    return {
      items: [],
      counts: {
        all: 0,
        newly_identified: 0,
        awaiting_assessment: 0,
        overdue_review: 0,
        open_findings: 0,
        potential_duplicates: 0,
        planning_ready: 0,
        deferred: 0,
        no_owner: 0,
      },
      users: [],
      canEdit: false,
    }
  }
  const { allowed, allowedIds, metaMap } = getAuthorizedSourceSet(world, ctx)
  const queueMap = new Map(world.sourceQueueStates.map((q) => [q.sourceId, q]))
  const userMap = new Map(world.internalUsers.map((u) => [u.id, u]))
  const today = world.simulationNow.slice(0, 10)

  // Compute authorized blocked duplicate membership strictly on allowed subset
  const dupPool: DuplicateCandidateSource[] = allowed.map((s) => {
    const m = metaMap.get(s.id)
    return {
      id: s.id,
      code: m?.code ?? s.id,
      name: s.name,
      originalTitle: m?.originalTitle ?? null,
      alternateTitles: m?.alternateTitles ?? [],
      acronym: m?.acronym ?? null,
      publisherId: s.publisherId,
      externalIds: m?.externalIds ?? [],
      locators: s.endpointUrl ? [s.endpointUrl] : [],
    }
  })
  const dupCandidateIds = new Set<string>()
  for (const c of generateDuplicateCandidatesIndexed(dupPool, 100)) {
    dupCandidateIds.add(c.sourceAId)
    dupCandidateIds.add(c.sourceBId)
  }

  const allRows = allowed.map((src) => {
    const meta = metaMap.get(src.id)
    const qs = queueMap.get(src.id)
    const assessments = world.sourceAssessments.filter((a) => a.sourceId === src.id)
    const hasDraftAssessment = assessments.some((a) => a.state === 'draft')
    const hasOverdueAssessment = assessments.some((a) => Boolean(a.nextReviewDate && a.nextReviewDate < today))
    const openFindings = world.sourceMonitoringFindings.filter((f) => f.sourceId === src.id && f.status !== 'resolved')
    const activePlans = world.sourceAcquisitionPlans.filter((p) => p.sourceId === src.id && (p.state === 'ready_for_review' || p.state === 'approved'))
    // Count demand ONLY from projects the active persona is authorized to view!
    const authorizedDemandCount = world.projects.filter((p) => canViewProject(ctx, p) && p.sourceIds.includes(src.id)).length
    const isDeferred = Boolean(qs?.deferredUntil && qs.deferredUntil >= today)
    const ownerId = qs?.assignedUserId ?? meta?.researcherUserId ?? null
    const reasons: string[] = []
    if (meta?.researchStatus === 'newly_identified') reasons.push('تازه شناسایی‌شده')
    if (hasDraftAssessment || assessments.length === 0) reasons.push('در انتظار ارزیابی')
    if (hasOverdueAssessment) reasons.push('بازبینی عقب‌افتاده')
    if (openFindings.length > 0) reasons.push(`${openFindings.length} یافته پایش باز`)
    if (dupCandidateIds.has(src.id)) reasons.push('کاندیدای هم‌پوشانی/تکراری')
    if (activePlans.length > 0) reasons.push('برنامه گردآوری آماده بررسی')
    if (!ownerId) reasons.push('بدون مسئول مشخص')
    if (isDeferred) reasons.push(`تعویق تا ${qs?.deferredUntil}`)

    return {
      sourceId: src.id,
      code: meta?.code ?? src.id,
      name: src.name,
      researchStatus: meta?.researchStatus ?? 'newly_identified',
      priority: qs?.priority ?? null,
      priorityReason: qs?.priorityReason ?? null,
      deferredUntil: qs?.deferredUntil ?? null,
      deferralReason: qs?.deferralReason ?? null,
      nextReviewDate: qs?.nextReviewDate ?? null,
      assignedUserId: ownerId,
      assignedName: ownerId ? userMap.get(ownerId)?.displayName ?? ownerId : null,
      openFindingCount: openFindings.length,
      authorizedDemandCount,
      hasDraftAssessment,
      hasOverdueAssessment,
      hasDuplicateCandidate: dupCandidateIds.has(src.id),
      hasPlanningReady: activePlans.length > 0,
      isDeferred,
      reasons,
      updatedAt: qs?.updatedAt ?? meta?.updatedAt ?? src.createdAt,
    }
  })

  const counts = {
    all: allRows.length,
    newly_identified: allRows.filter((r) => r.researchStatus === 'newly_identified').length,
    awaiting_assessment: allRows.filter((r) => r.hasDraftAssessment || world.sourceAssessments.every((a) => a.sourceId !== r.sourceId)).length,
    overdue_review: allRows.filter((r) => r.hasOverdueAssessment).length,
    open_findings: allRows.filter((r) => r.openFindingCount > 0).length,
    potential_duplicates: allRows.filter((r) => r.hasDuplicateCandidate).length,
    planning_ready: allRows.filter((r) => r.hasPlanningReady).length,
    deferred: allRows.filter((r) => r.isDeferred).length,
    no_owner: allRows.filter((r) => !r.assignedUserId).length,
  }

  const view = params.view ?? 'all'
  const qNorm = (params.q ?? '').trim().toLowerCase()
  const prioRank: Record<string, number> = { critical: 4, high: 3, medium: 2, low: 1 }

  const filtered = allRows
    .filter((r) => {
      if (view === 'newly_identified') return r.researchStatus === 'newly_identified'
      if (view === 'awaiting_assessment') return r.hasDraftAssessment || world.sourceAssessments.every((a) => a.sourceId !== r.sourceId)
      if (view === 'overdue_review') return r.hasOverdueAssessment
      if (view === 'open_findings') return r.openFindingCount > 0
      if (view === 'potential_duplicates') return r.hasDuplicateCandidate
      if (view === 'planning_ready') return r.hasPlanningReady
      if (view === 'deferred') return r.isDeferred
      if (view === 'no_owner') return !r.assignedUserId
      return true
    })
    .filter((r) => (!params.priority || params.priority === 'all' ? true : (r.priority ?? 'none') === params.priority))
    .filter((r) => (!qNorm ? true : r.name.toLowerCase().includes(qNorm) || r.code.toLowerCase().includes(qNorm)))
    .filter((r) => allowedIds.has(r.sourceId))

  const sort = params.sort ?? 'priority'
  filtered.sort((a, b) => {
    if (sort === 'title') return a.name.localeCompare(b.name, 'fa')
    if (sort === 'updated') return b.updatedAt.localeCompare(a.updatedAt)
    const pa = a.priority ? prioRank[a.priority] ?? 0 : 0
    const pb = b.priority ? prioRank[b.priority] ?? 0 : 0
    if (pb !== pa) return pb - pa
    if (b.openFindingCount !== a.openFindingCount) return b.openFindingCount - a.openFindingCount
    return b.updatedAt.localeCompare(a.updatedAt)
  })

  return {
    items: filtered,
    counts,
    users: world.internalUsers.filter((u) => u.active).map((u) => ({ id: u.id, name: u.displayName })),
    canEdit: canMutateSourceAtlas(ctx),
  }
}
