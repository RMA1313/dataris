import type {
  DataSource,
  PrimaryModality,
  Publisher,
  SimulationWorld,
  SourceExtendedMeta,
} from '../domain/types'
import { canMutateProject, canViewAsset, canViewProject, type ActivePersonaContext } from '../permissions/access'
import { normalizeSearchText } from '../../shared/search/normalize'
import {
  deriveAcquisitionStatus,
  evaluateTemporalMatch,
  scoreSourceEntry,
  type SearchableSourceIndexEntry,
  type TemporalMatchKind,
} from './sourceAtlasEngine'

export function canSeeSource(ctx: ActivePersonaContext, meta: SourceExtendedMeta | undefined): boolean {
  if (ctx.isExternal) return false
  if (meta?.internalRestricted && !ctx.isOrgAdmin) {
    // Allow internal team members who own/research/maintain the source or belong to team-acq/team-gov
    if (
      meta.researcherUserId !== ctx.user.id &&
      meta.maintainerUserId !== ctx.user.id &&
      meta.evaluatorUserId !== ctx.user.id &&
      meta.acquisitionSpecialistUserId !== ctx.user.id &&
      !ctx.personas.includes('R01') &&
      !ctx.personas.includes('R02') &&
      !ctx.personas.includes('R03') &&
      !ctx.personas.includes('R07')
    ) {
      return false
    }
  }
  return true
}

export function canMutateSourceAtlas(ctx: ActivePersonaContext): boolean {
  if (ctx.isExternal || ctx.isReadOnly || ctx.isInactive) return false
  return (
    ctx.isOrgAdmin ||
    ctx.personas.some((p) =>
      ['R01', 'R02', 'R03', 'R04', 'R05', 'R06', 'R07', 'R08', 'R09', 'R10'].includes(p),
    )
  )
}

function buildSearchEntry(
  src: DataSource,
  meta: SourceExtendedMeta | undefined,
  pubName: string,
  platformNames: string[],
): SearchableSourceIndexEntry {
  const host = (() => {
    try {
      return src.endpointUrl ? new URL(src.endpointUrl).hostname : ''
    } catch {
      return ''
    }
  })()
  const fieldNames = (meta?.declaredStructure?.fields ?? [])
    .flatMap((f) => [f.originalName, f.persianLabel, f.relatedVariable ?? ''])
    .join(' ')
  return {
    sourceId: src.id,
    codeNorm: normalizeSearchText(meta?.code ?? src.id),
    titleNorm: normalizeSearchText(src.name),
    originalTitleNorm: normalizeSearchText(meta?.originalTitle ?? ''),
    acronymNorm: normalizeSearchText(meta?.acronym ?? ''),
    altTitlesNorm: (meta?.alternateTitles ?? []).map((a) => normalizeSearchText(a)),
    publisherNorm: normalizeSearchText(meta?.publisherUnknown ? 'نامشخص' : pubName),
    platformNorm: normalizeSearchText(platformNames.join(' ')),
    subjectsNorm: normalizeSearchText((meta?.subjects ?? []).join(' ')),
    keywordsNorm: normalizeSearchText((meta?.keywords ?? []).join(' ')),
    fieldsAndVarsNorm: normalizeSearchText(
      [fieldNames, ...(meta?.indicators ?? []), ...(meta?.variables ?? [])].join(' '),
    ),
    geoNorm: normalizeSearchText((meta?.geoScope.areas ?? []).map((a) => a.label).join(' ')),
    hostNorm: normalizeSearchText(host),
    descNorm: normalizeSearchText(src.description),
  }
}

export interface SourceAtlasFilterParams {
  q?: string
  publisherId?: string
  platformId?: string
  subject?: string
  geo?: string
  granularity?: string
  modality?: string
  frequency?: string
  access?: string
  auth?: string
  format?: string
  research?: string
  lifecycle?: string
  acquisition?: string
  responsibleUserId?: string
  responsibleTeamId?: string
  collectionId?: string
  yearFrom?: string
  yearTo?: string
  temporalMode?: 'any' | 'full' | 'overlap'
  verifiedWithinDays?: number
  groupBy?: string
  sort?: 'relevance' | 'title' | 'updated' | 'verified' | 'assets'
}

export interface SourceAtlasListItemDTO {
  id: string
  code: string
  name: string
  originalTitle: string | null
  acronym: string | null
  description: string
  publisherId: string | null
  publisherName: string | null
  publisherUnknown: boolean
  platformIds: string[]
  platformNames: string[]
  sourceType: string
  subjects: string[]
  modalities: PrimaryModality[]
  geoLevel: string
  geoAreas: string[]
  geoGranularity: string
  temporalSummary: string
  temporalStatus: 'known' | 'partial' | 'unknown' | 'not_applicable'
  temporalMatch: TemporalMatchKind
  hasKnownGaps: boolean
  frequency: string
  accessMethodTypes: string[]
  formats: string[]
  authRequirements: string[]
  researchStatus: string
  lifecycleStatus: string
  technicalAccessibility: string
  acquisitionStatus: string
  responsibleUserId: string | null
  responsibleName: string | null
  responsibleTeamId: string | null
  responsibleTeamName: string | null
  lastVerifiedAt: string | null
  updatedAt: string
  linkedAssetCount: number
  linkedProjectCount: number
  internalRestricted: boolean
  qualityConcernNote: string | null
  provisionalTitleFromHost: boolean
}

function summarizeTemporal(meta: SourceExtendedMeta | undefined): string {
  if (!meta || meta.temporalCoverage.intervals.length === 0) return 'نامشخص'
  const first = meta.temporalCoverage.intervals[0]
  const endPart = first.isOpenEnded ? 'اکنون' : (first.endRaw ?? 'نامشخص')
  const base = `${first.startRaw} تا ${endPart}`
  return meta.temporalCoverage.intervals.length > 1
    ? `${base} (+${meta.temporalCoverage.intervals.length - 1})`
    : base
}

export function selectSourceAtlasList(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
  params: SourceAtlasFilterParams = {},
) {
  if (ctx.isExternal) {
    return {
      items: [] as SourceAtlasListItemDTO[],
      total: 0,
      accessibleTotal: 0,
      canEdit: false,
      facets: {
        publishers: [] as Array<{ id: string; name: string; count: number }>,
        platforms: [] as Array<{ id: string; name: string; count: number }>,
        subjects: [] as Array<{ value: string; count: number }>,
        geos: [] as Array<{ value: string; count: number }>,
        modalities: [] as Array<{ value: string; count: number }>,
        accessMethods: [] as Array<{ value: string; count: number }>,
        frequencies: [] as Array<{ value: string; count: number }>,
        researchStatuses: [] as Array<{ value: string; count: number }>,
        teams: [] as Array<{ id: string; name: string; count: number }>,
        users: [] as Array<{ id: string; name: string }>,
      },
      collections: [] as Array<{ id: string; name: string; scope: string; count: number; isBookmarked: boolean }>,
      savedViews: [] as Array<{ id: string; name: string; scope: string; params: Record<string, string>; viewMode: string }>,
    }
  }

  const metaBySrc = new Map(world.sourceMeta.map((m) => [m.sourceId, m]))
  const pubMap = new Map(world.publishers.map((p) => [p.id, p]))
  const platMap = new Map(world.publishingPlatforms.map((pl) => [pl.id, pl]))
  const userMap = new Map(world.internalUsers.map((u) => [u.id, u]))
  const teamMap = new Map(world.teams.map((t) => [t.id, t]))
  const methodsBySrc = new Map<string, typeof world.sourceAccessMethods>()
  for (const am of world.sourceAccessMethods) {
    const arr = methodsBySrc.get(am.sourceId) ?? []
    arr.push(am)
    methodsBySrc.set(am.sourceId, arr)
  }

  const assetCountBySrc = new Map<string, number>()
  for (const a of world.assets) {
    if (!canViewAsset(ctx, a)) continue
    for (const sid of a.sourceIds) {
      assetCountBySrc.set(sid, (assetCountBySrc.get(sid) ?? 0) + 1)
    }
  }
  const projectCountBySrc = new Map<string, number>()
  for (const p of world.projects) {
    if (!canViewProject(ctx, p)) continue
    for (const sid of p.sourceIds) {
      projectCountBySrc.set(sid, (projectCountBySrc.get(sid) ?? 0) + 1)
    }
  }

  // Strictly filter accessible sources FIRST so counts/facets NEVER leak restricted records
  const accessible = world.sources.filter((s) => canSeeSource(ctx, metaBySrc.get(s.id)))
  const accessibleIdSet = new Set(accessible.map((s) => s.id))

  const allItems: Array<{ dto: SourceAtlasListItemDTO; score: number }> = []
  const pubCounts = new Map<string, number>()
  const platCounts = new Map<string, number>()
  const subjectCounts = new Map<string, number>()
  const geoCounts = new Map<string, number>()
  const modCounts = new Map<string, number>()
  const accessCounts = new Map<string, number>()
  const freqCounts = new Map<string, number>()
  const researchCounts = new Map<string, number>()
  const teamCounts = new Map<string, number>()

  const activeCollection = params.collectionId
    ? world.sourceCollections.find(
        (c) =>
          c.id === params.collectionId &&
          !c.archivedAt &&
          (c.scope === 'org' || c.ownerUserId === ctx.user.id || ctx.isOrgAdmin),
      ) ?? null
    : null
  const colSourceSet = activeCollection ? new Set(activeCollection.sourceIds) : null

  for (const src of accessible) {
    const meta = metaBySrc.get(src.id)
    const pub = meta?.publisherUnknown ? null : pubMap.get(src.publisherId) ?? null
    const plats = (meta?.platformIds ?? []).map((pid) => platMap.get(pid)).filter((x): x is NonNullable<typeof x> => Boolean(x))
    const methods = methodsBySrc.get(src.id) ?? []
    const acqStatus = deriveAcquisitionStatus(src.id, world.acquisitionRuns)
    const subjects = meta?.subjects ?? []
    const modalities = meta?.modalities ?? []
    const geoAreas = (meta?.geoScope.areas ?? []).map((a) => a.label)
    const accessMethodTypes = [...new Set(methods.map((m) => m.methodType))]
    const formats = [...new Set(methods.map((m) => m.format).filter((x): x is string => Boolean(x)))]
    const authReqs = [...new Set(methods.map((m) => m.authRequirement))]
    const frequency = meta?.temporalCoverage.frequency || src.updateCadence || 'نامشخص'
    const researchStatus = meta?.researchStatus ?? 'newly_identified'
    const lifecycleStatus = meta?.lifecycleStatus ?? 'active'

    // Build facets strictly from accessible population
    if (pub) pubCounts.set(pub.id, (pubCounts.get(pub.id) ?? 0) + 1)
    for (const pl of plats) platCounts.set(pl.id, (platCounts.get(pl.id) ?? 0) + 1)
    for (const sub of subjects) subjectCounts.set(sub, (subjectCounts.get(sub) ?? 0) + 1)
    for (const g of geoAreas) geoCounts.set(g, (geoCounts.get(g) ?? 0) + 1)
    for (const md of modalities) modCounts.set(md, (modCounts.get(md) ?? 0) + 1)
    for (const am of accessMethodTypes) accessCounts.set(am, (accessCounts.get(am) ?? 0) + 1)
    freqCounts.set(frequency, (freqCounts.get(frequency) ?? 0) + 1)
    researchCounts.set(researchStatus, (researchCounts.get(researchStatus) ?? 0) + 1)
    if (meta?.responsibleTeamId) teamCounts.set(meta.responsibleTeamId, (teamCounts.get(meta.responsibleTeamId) ?? 0) + 1)

    // Exclude archived by default unless explicitly requested
    if (!params.lifecycle && lifecycleStatus === 'archived') continue
    if (params.lifecycle && params.lifecycle !== 'all' && lifecycleStatus !== params.lifecycle) continue
    if (colSourceSet && !colSourceSet.has(src.id)) continue
    if (params.publisherId && (meta?.publisherUnknown || src.publisherId !== params.publisherId)) continue
    if (params.platformId && !(meta?.platformIds ?? []).includes(params.platformId)) continue
    if (params.subject && !subjects.includes(params.subject)) continue
    if (params.geo && !geoAreas.includes(params.geo)) continue
    if (params.granularity && meta?.geoScope.granularityLabel !== params.granularity) continue
    if (params.modality && !modalities.includes(params.modality as PrimaryModality)) continue
    if (params.frequency && frequency !== params.frequency) continue
    if (params.access && !accessMethodTypes.includes(params.access as typeof accessMethodTypes[number])) continue
    if (params.auth && !authReqs.includes(params.auth as typeof authReqs[number])) continue
    if (params.format && !formats.some((f) => f.toLowerCase().includes(params.format!.toLowerCase()))) continue
    if (params.research && researchStatus !== params.research) continue
    if (params.acquisition && acqStatus !== params.acquisition) continue
    if (params.responsibleUserId && meta?.researcherUserId !== params.responsibleUserId) continue
    if (params.responsibleTeamId && meta?.responsibleTeamId !== params.responsibleTeamId) continue

    if (params.verifiedWithinDays && params.verifiedWithinDays > 0) {
      if (!meta?.lastVerifiedAt) continue
      const ageMs = Date.parse(world.simulationNow) - Date.parse(meta.lastVerifiedAt)
      if (ageMs > params.verifiedWithinDays * 24 * 60 * 60 * 1000) continue
    }

    const temporalMatch = evaluateTemporalMatch(meta?.temporalCoverage, params.yearFrom, params.yearTo)
    if (params.yearFrom || params.yearTo) {
      if (params.temporalMode === 'full' && temporalMatch !== 'full') continue
      if (params.temporalMode === 'overlap' && temporalMatch !== 'full' && temporalMatch !== 'overlap') continue
      if ((!params.temporalMode || params.temporalMode === 'any') && temporalMatch === 'no_match') continue
    }

    const entry = buildSearchEntry(src, meta, pub?.name ?? '', plats.map((p) => p.name))
    const score = params.q ? scoreSourceEntry(entry, params.q) : 1
    if (score === 0) continue

    const respUser = meta?.researcherUserId ? userMap.get(meta.researcherUserId) : undefined
    const respTeam = meta?.responsibleTeamId ? teamMap.get(meta.responsibleTeamId) : undefined

    allItems.push({
      score,
      dto: {
        id: src.id,
        code: meta?.code ?? src.id,
        name: src.name,
        originalTitle: meta?.originalTitle ?? null,
        acronym: meta?.acronym ?? null,
        description: src.description,
        publisherId: pub?.id ?? null,
        publisherName: pub?.name ?? null,
        publisherUnknown: Boolean(meta?.publisherUnknown),
        platformIds: plats.map((p) => p.id),
        platformNames: plats.map((p) => p.name),
        sourceType: src.type,
        subjects,
        modalities,
        geoLevel: meta?.geoScope.level ?? 'unknown',
        geoAreas,
        geoGranularity: meta?.geoScope.granularityLabel ?? 'نامشخص',
        temporalSummary: summarizeTemporal(meta),
        temporalStatus: meta?.temporalCoverage.status ?? 'unknown',
        temporalMatch,
        hasKnownGaps: Boolean(meta?.temporalCoverage.knownGaps.length),
        frequency,
        accessMethodTypes,
        formats,
        authRequirements: authReqs,
        researchStatus,
        lifecycleStatus,
        technicalAccessibility: meta?.technicalAccessibility ?? 'unknown',
        acquisitionStatus: acqStatus,
        responsibleUserId: respUser?.id ?? null,
        responsibleName: respUser?.displayName ?? null,
        responsibleTeamId: respTeam?.id ?? null,
        responsibleTeamName: respTeam?.name ?? null,
        lastVerifiedAt: meta?.lastVerifiedAt ?? null,
        updatedAt: meta?.updatedAt ?? src.createdAt,
        linkedAssetCount: assetCountBySrc.get(src.id) ?? 0,
        linkedProjectCount: projectCountBySrc.get(src.id) ?? 0,
        internalRestricted: Boolean(meta?.internalRestricted),
        qualityConcernNote: meta?.qualityConcernNote ?? null,
        provisionalTitleFromHost: Boolean(meta?.provisionalTitleFromHost),
      },
    })
  }

  const sortMode = params.sort ?? (params.q ? 'relevance' : 'updated')
  allItems.sort((a, b) => {
    if (sortMode === 'relevance' && b.score !== a.score) return b.score - a.score
    if (sortMode === 'title') return a.dto.name.localeCompare(b.dto.name, 'fa')
    if (sortMode === 'assets') return b.dto.linkedAssetCount - a.dto.linkedAssetCount
    if (sortMode === 'verified') return (b.dto.lastVerifiedAt ?? '').localeCompare(a.dto.lastVerifiedAt ?? '')
    return b.dto.updatedAt.localeCompare(a.dto.updatedAt)
  })

  const collections = world.sourceCollections
    .filter((c) => !c.archivedAt && (c.scope === 'org' || c.ownerUserId === ctx.user.id || ctx.isOrgAdmin))
    .map((c) => ({
      id: c.id,
      name: c.name,
      scope: c.scope,
      count: c.sourceIds.filter((sid) => accessibleIdSet.has(sid)).length,
      isBookmarked: c.isBookmarked,
    }))

  const savedViews = world.sourceSavedViews
    .filter((sv) => sv.scope === 'org' || sv.ownerUserId === ctx.user.id || ctx.isOrgAdmin)
    .map((sv) => ({
      id: sv.id,
      name: sv.name,
      scope: sv.scope,
      params: sv.params,
      viewMode: sv.viewMode,
    }))

  return {
    items: allItems.map((x) => x.dto),
    total: allItems.length,
    accessibleTotal: accessible.length,
    canEdit: canMutateSourceAtlas(ctx),
    facets: {
      publishers: [...pubCounts.entries()].map(([id, count]) => ({ id, name: pubMap.get(id)?.name ?? id, count })),
      platforms: [...platCounts.entries()].map(([id, count]) => ({ id, name: platMap.get(id)?.name ?? id, count })),
      subjects: [...subjectCounts.entries()].map(([value, count]) => ({ value, count })).sort((a, b) => b.count - a.count),
      geos: [...geoCounts.entries()].map(([value, count]) => ({ value, count })).sort((a, b) => b.count - a.count),
      modalities: [...modCounts.entries()].map(([value, count]) => ({ value, count })),
      accessMethods: [...accessCounts.entries()].map(([value, count]) => ({ value, count })),
      frequencies: [...freqCounts.entries()].map(([value, count]) => ({ value, count })),
      researchStatuses: [...researchCounts.entries()].map(([value, count]) => ({ value, count })),
      teams: [...teamCounts.entries()].map(([id, count]) => ({ id, name: teamMap.get(id)?.name ?? id, count })),
      users: world.internalUsers.filter((u) => u.active).map((u) => ({ id: u.id, name: u.displayName })),
    },
    collections,
    savedViews,
  }
}

export function selectSourceProfile(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
  sourceId: string,
) {
  if (ctx.isExternal) return null
  const src = world.sources.find((s) => s.id === sourceId)
  if (!src) return null
  const meta = world.sourceMeta.find((m) => m.sourceId === sourceId)
  if (!canSeeSource(ctx, meta)) return null

  const pubMap = new Map(world.publishers.map((p) => [p.id, p]))
  const platMap = new Map(world.publishingPlatforms.map((pl) => [pl.id, pl]))
  const userMap = new Map(world.internalUsers.map((u) => [u.id, u]))
  const teamMap = new Map(world.teams.map((t) => [t.id, t]))

  const primaryPublisher = meta?.publisherUnknown ? null : pubMap.get(src.publisherId) ?? null
  const publisherRoles = (meta?.publisherRoles ?? []).map((r) => ({
    publisherId: r.publisherId,
    publisherName: pubMap.get(r.publisherId)?.name ?? r.publisherId,
    role: r.role,
    note: r.note ?? null,
  }))
  const platforms = (meta?.platformIds ?? [])
    .map((pid) => platMap.get(pid))
    .filter((x): x is NonNullable<typeof x> => Boolean(x))
    .map((pl) => ({
      id: pl.id,
      name: pl.name,
      originalName: pl.originalName,
      platformType: pl.platformType,
      primaryUrl: pl.primaryUrl,
    }))

  const accessMethods = world.sourceAccessMethods
    .filter((am) => am.sourceId === sourceId)
    .map((am) => ({
      ...am,
      // Mask sensitive internal location details for non-managers
      publicLocator:
        am.isSensitiveInternalLocation && !ctx.isOrgAdmin && meta?.maintainerUserId !== ctx.user.id
          ? null
          : am.publicLocator,
    }))

  const linkedAssets = world.assets
    .filter((a) => a.sourceIds.includes(sourceId) && canViewAsset(ctx, a))
    .map((a) => {
      const latestVer = world.assetVersions.find((v) => v.assetId === a.id && v.status === 'active') ?? world.assetVersions.find((v) => v.assetId === a.id)
      const proj = world.projects.find((p) => p.assetIds.includes(a.id) && canViewProject(ctx, p))
      return {
        id: a.id,
        name: a.name,
        modality: a.modality,
        lifecycleStage: a.lifecycleStage,
        versionLabel: latestVer?.versionLabel ?? null,
        workspaceId: a.workspaceId,
        projectId: proj?.id ?? null,
      }
    })

  const linkedProjects = world.projects
    .filter((p) => p.sourceIds.includes(sourceId) && canViewProject(ctx, p))
    .map((p) => ({
      id: p.id,
      name: p.name,
      workspaceId: p.workspaceId,
      type: p.type,
      executionStatus: p.executionStatus,
      canEdit: canMutateProject(ctx, p),
    }))

  const relatedTasks = world.taskEntityReferences
    .filter((r) => r.entityKind === 'source' && r.entityId === sourceId)
    .map((r) => world.tasks.find((t) => t.id === r.taskId))
    .filter((t): t is NonNullable<typeof t> => Boolean(t))
    .filter((t) => {
      const proj = world.projects.find((p) => p.id === t.projectId)
      return proj ? canViewProject(ctx, proj) : ctx.isOrgAdmin
    })
    .map((t) => ({
      id: t.id,
      title: t.title,
      status: t.status,
      projectId: t.projectId,
      dueAt: t.dueAt,
      assigneeNames: t.assigneeIds.map((uid) => userMap.get(uid)?.displayName ?? uid),
    }))

  const acquisitionRuns = world.acquisitionRuns
    .filter((r) => r.sourceId === sourceId)
    .slice(0, 12)
    .map((r) => ({
      id: r.id,
      status: r.status,
      startedAt: r.startedAt,
      completedAt: r.completedAt,
      errorMessage: r.errorMessage,
    }))

  const notes = world.collaborationEntries
    .filter((e) => e.entityKind === 'source' && e.entityId === sourceId && e.audience === 'internal')
    .sort((a, b) => (b.createdAt > a.createdAt ? 1 : -1))

  const events = world.sourceEvents
    .filter((e) => e.sourceId === sourceId)
    .sort((a, b) => (b.createdAt > a.createdAt ? 1 : -1))
    .map((e) => ({
      ...e,
      actorName: userMap.get(e.actorId)?.displayName ?? 'سیستم پیش‌نمایش',
    }))

  const collectionIds = world.sourceCollections
    .filter((c) => !c.archivedAt && c.sourceIds.includes(sourceId) && (c.scope === 'org' || c.ownerUserId === ctx.user.id || ctx.isOrgAdmin))
    .map((c) => ({ id: c.id, name: c.name }))

  const nameOf = (uid: string | null | undefined) => (uid ? userMap.get(uid)?.displayName ?? uid : null)

  return {
    id: src.id,
    code: meta?.code ?? src.id,
    name: src.name,
    description: src.description,
    type: src.type,
    legacyStatus: src.status,
    endpointUrl: meta?.internalRestricted && !ctx.isOrgAdmin ? '' : src.endpointUrl,
    acquisitionCostNote: src.acquisitionCostNote,
    reliabilityScoreNote: src.reliabilityScoreNote,
    updateCadence: src.updateCadence,
    createdAt: src.createdAt,
    lastFetchedAt: src.lastFetchedAt,
    schemaChangedAt: src.schemaChangedAt,
    publisher: primaryPublisher
      ? { id: primaryPublisher.id, name: primaryPublisher.name, sector: primaryPublisher.sector }
      : null,
    publisherUnknown: Boolean(meta?.publisherUnknown),
    publisherRoles,
    platforms,
    meta: meta ?? null,
    responsible: {
      researcherName: nameOf(meta?.researcherUserId),
      maintainerName: nameOf(meta?.maintainerUserId),
      evaluatorName: nameOf(meta?.evaluatorUserId),
      acquisitionSpecialistName: nameOf(meta?.acquisitionSpecialistUserId),
      teamName: meta?.responsibleTeamId ? teamMap.get(meta.responsibleTeamId)?.name ?? null : null,
      createdByName: nameOf(meta?.createdByUserId),
      updatedByName: nameOf(meta?.updatedByUserId),
      lastVerifiedByName: nameOf(meta?.lastVerifiedByUserId),
    },
    acquisitionStatus: deriveAcquisitionStatus(src.id, world.acquisitionRuns),
    acquisitionRuns,
    accessMethods,
    linkedAssets,
    linkedProjects,
    relatedTasks,
    notes,
    events,
    collections: collectionIds,
    canEdit: canMutateSourceAtlas(ctx),
    options: {
      publishers: world.publishers
        .filter((p) => world.publisherMeta.find((m) => m.publisherId === p.id)?.lifecycleStatus !== 'archived')
        .map((p) => ({ id: p.id, name: p.name })),
      platforms: world.publishingPlatforms.filter((pl) => !pl.archivedAt).map((pl) => ({ id: pl.id, name: pl.name })),
      projects: world.projects.filter((p) => canViewProject(ctx, p)).map((p) => ({ id: p.id, name: p.name, workspaceId: p.workspaceId })),
      users: world.internalUsers.filter((u) => u.active).map((u) => ({ id: u.id, name: u.displayName })),
      collections: world.sourceCollections
        .filter((c) => !c.archivedAt && (c.scope === 'org' || c.ownerUserId === ctx.user.id || ctx.isOrgAdmin))
        .map((c) => ({ id: c.id, name: c.name })),
    },
  }
}

export function selectPublishersDirectory(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
  query = '',
  includeArchived = false,
) {
  if (ctx.isExternal) return { items: [], platforms: [], canEdit: false }
  const metaByPub = new Map(world.publisherMeta.map((m) => [m.publisherId, m]))
  const srcMetaById = new Map(world.sourceMeta.map((m) => [m.sourceId, m]))
  const userMap = new Map(world.internalUsers.map((u) => [u.id, u]))
  const accessibleSources = world.sources.filter((s) => canSeeSource(ctx, srcMetaById.get(s.id)))
  const qNorm = normalizeSearchText(query)

  const items = world.publishers
    .map((p: Publisher) => {
      const m = metaByPub.get(p.id)
      const lifecycle = m?.lifecycleStatus ?? 'active'
      if (!includeArchived && lifecycle === 'archived') return null
      const relatedSources = accessibleSources.filter(
        (s) => !srcMetaById.get(s.id)?.publisherUnknown && s.publisherId === p.id,
      )
      const relatedPlatforms = world.publishingPlatforms.filter(
        (pl) => !pl.archivedAt && pl.publisherIds.includes(p.id),
      )
      const relatedAssetCount = world.assets.filter(
        (a) => canViewAsset(ctx, a) && a.sourceIds.some((sid) => relatedSources.some((rs) => rs.id === sid)),
      ).length
      const hay = normalizeSearchText(
        [
          p.name,
          m?.originalName ?? '',
          m?.shortName ?? '',
          ...(m?.acronyms ?? []),
          ...(m?.alternateNames ?? []),
          p.sector,
          m?.establishmentCountry ?? '',
        ].join(' '),
      )
      if (qNorm && !qNorm.split(' ').every((tok) => hay.includes(tok))) return null
      return {
        id: p.id,
        name: p.name,
        sector: p.sector,
        website: p.website,
        originalName: m?.originalName ?? p.name,
        shortName: m?.shortName ?? p.name,
        acronyms: m?.acronyms ?? [],
        alternateNames: m?.alternateNames ?? [],
        publisherType: m?.publisherType ?? 'national_stat',
        establishmentCountry: m?.establishmentCountry ?? 'نامشخص',
        operatingScope: m?.operatingScope ?? 'نامشخص',
        description: m?.description ?? '',
        subjectAreas: m?.subjectAreas ?? [p.sector],
        publicContact: m?.publicContact ?? null,
        responsibleName: m?.responsibleUserId ? userMap.get(m.responsibleUserId)?.displayName ?? null : null,
        lifecycleStatus: lifecycle,
        archivedAt: m?.archivedAt ?? null,
        sourceCount: relatedSources.length,
        platformCount: relatedPlatforms.length,
        derivedAssetCount: relatedAssetCount,
        platforms: relatedPlatforms.map((pl) => ({ id: pl.id, name: pl.name, platformType: pl.platformType })),
        sources: relatedSources.map((s) => ({ id: s.id, name: s.name, code: srcMetaById.get(s.id)?.code ?? s.id })),
        researchNotes: m?.researchNotes ?? '',
      }
    })
    .filter((x): x is NonNullable<typeof x> => Boolean(x))

  const platforms = world.publishingPlatforms
    .filter((pl) => !pl.archivedAt || includeArchived)
    .map((pl) => ({
      ...pl,
      publisherNames: pl.publisherIds.map((pid) => world.publishers.find((p) => p.id === pid)?.name ?? pid),
      sourceCount: accessibleSources.filter((s) => (srcMetaById.get(s.id)?.platformIds ?? []).includes(pl.id)).length,
    }))

  return { items, platforms, canEdit: canMutateSourceAtlas(ctx) }
}
