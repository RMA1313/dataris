import type {
  DataSource,
  GeoCoverageLevel,
  PlatformType,
  PrimaryModality,
  Publisher,
  PublisherType,
  PublishingPlatform,
  SimulationState,
  SourceAccessMethod,
  SourceAccessMethodType,
  SourceAuthRequirement,
  SourceCollection,
  SourceDeclaredField,
  SourceEventRecord,
  SourceResearchStatus,
  SourceSavedView,
  SourceType,
  TemporalInterval,
} from '../domain/types'
import { canMutateProject, canViewProject, resolveActivePersona } from '../permissions/access'
import { canMutateSourceAtlas } from '../selectors/sourceAtlas'
import {
  deriveProvisionalTitleFromLocator,
  findSourceDuplicateHints,
  validatePublicSourceLocator,
} from '../selectors/sourceAtlasEngine'
import { createProjectTaskCommand } from './projects'
import type { CommandResult } from './index'

let saSeq = 7000
function nextId(prefix: string): string {
  saSeq += 1
  return `${prefix}-sa-${saSeq}`
}

function logSourceEvent(
  state: SimulationState,
  params: Omit<SourceEventRecord, 'id' | 'createdAt'>,
) {
  state.world.sourceEvents.unshift({
    id: nextId('sev'),
    createdAt: state.world.simulationNow,
    ...params,
  })
  state.world.activityEvents.unshift({
    id: nextId('act'),
    actorId: params.actorId,
    action: params.action,
    entityKind: params.sourceId ? 'source' : 'publisher',
    entityId: params.sourceId ?? params.publisherId ?? 'atlas',
    audience: 'internal',
    customerOrgId: null,
    summary: params.summary,
    createdAt: state.world.simulationNow,
  })
}

export function getSourceDuplicateHintsForState(
  state: SimulationState,
  candidate: {
    title?: string | null
    originalTitle?: string | null
    acronym?: string | null
    publisherId?: string | null
    locator?: string | null
    externalId?: string | null
    excludeSourceId?: string | null
  },
) {
  const metaMap = new Map(state.world.sourceMeta.map((m) => [m.sourceId, m]))
  const methodsBySrc = new Map<string, string[]>()
  for (const am of state.world.sourceAccessMethods) {
    if (!am.publicLocator) continue
    const arr = methodsBySrc.get(am.sourceId) ?? []
    arr.push(am.publicLocator)
    methodsBySrc.set(am.sourceId, arr)
  }
  const existing = state.world.sources.map((s) => {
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
      externalIds: m?.externalIds ?? [],
      locators: locs,
    }
  })
  return findSourceDuplicateHints(existing, candidate)
}

export interface RegisterSourceInput {
  title?: string
  url?: string
  originalTitle?: string
  acronym?: string
  alternateTitles?: string[]
  description?: string
  publisherId?: string | null
  platformIds?: string[]
  sourceType?: SourceType
  subjects?: string[]
  keywords?: string[]
  modalities?: PrimaryModality[]
  geoLevel?: GeoCoverageLevel
  geoAreas?: string[]
  geoGranularity?: string
  frequency?: string
  intervals?: TemporalInterval[]
  knownGapLabel?: string
  declaredFields?: Array<Omit<SourceDeclaredField, 'id' | 'origin'>>
  accessMethodType?: SourceAccessMethodType
  authRequirement?: SourceAuthRequirement
  format?: string
  responsibleUserId?: string | null
  responsibleTeamId?: string | null
  projectId?: string | null
  note?: string
  researchStatus?: SourceResearchStatus
  internalRestricted?: boolean
}

export function registerSourceCommand(
  state: SimulationState,
  input: RegisterSourceInput,
): CommandResult<{ source: DataSource; duplicateHints: ReturnType<typeof getSourceDuplicateHintsForState> }> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false, status: 403, error: 'forbidden', state }

  const rawUrl = input.url?.trim() ?? ''
  if (rawUrl) {
    const check = validatePublicSourceLocator(rawUrl)
    if (!check.ok) {
      return { ok: false, status: 400, error: check.errorCode ?? 'invalid_url', state }
    }
  }

  let title = input.title?.trim() ?? ''
  let provisionalFromHost = false
  if (!title && rawUrl) {
    title = deriveProvisionalTitleFromLocator(rawUrl) ?? ''
    provisionalFromHost = Boolean(title)
  }
  if (!title) {
    return { ok: false, status: 400, error: 'title_or_locator_required', state }
  }

  const sanitizedUrl = rawUrl ? validatePublicSourceLocator(rawUrl).sanitized ?? '' : ''
  const duplicateHints = getSourceDuplicateHintsForState(state, {
    title,
    originalTitle: input.originalTitle,
    acronym: input.acronym,
    publisherId: input.publisherId,
    locator: sanitizedUrl,
  })

  const publisherUnknown = !input.publisherId
  const fallbackPubId = state.world.publishers[0]?.id ?? 'pub-01'
  const pubId = publisherUnknown ? fallbackPubId : input.publisherId!
  const id = nextId('src')
  const code = `SRC-${String(state.world.sources.length + 1).padStart(3, '0')}`

  const src: DataSource = {
    id,
    publisherId: pubId,
    name: title,
    description: input.description?.trim() ?? input.note?.trim() ?? '',
    type: input.sourceType ?? 'data_portal',
    status: 'identified',
    accessMethod: input.accessMethodType === 'rest_api' ? 'api' : input.accessMethodType === 'database' ? 'database' : 'manual',
    endpointUrl: sanitizedUrl,
    reliabilityScoreNote: 'ارزیابی‌نشده',
    updateCadence: input.frequency?.trim() || 'نامشخص',
    acquisitionCostNote: 'نامشخص',
    outputAssetIds: [],
    createdAt: state.world.simulationNow,
    lastFetchedAt: null,
    schemaChangedAt: null,
  }

  state.world.sources.unshift(src)
  state.world.sourceMeta.unshift({
    sourceId: id,
    code,
    originalTitle: input.originalTitle?.trim() || null,
    alternateTitles: (input.alternateTitles ?? []).map((x) => x.trim()).filter(Boolean),
    acronym: input.acronym?.trim() || null,
    externalIds: [],
    originalLanguage: 'fa',
    availableLanguages: ['fa'],
    platformIds: (input.platformIds ?? []).filter((pid) => state.world.publishingPlatforms.some((p) => p.id === pid)),
    publisherRoles: publisherUnknown ? [] : [{ publisherId: pubId, role: 'publisher' }],
    publisherUnknown,
    subjects: (input.subjects ?? []).filter(Boolean),
    keywords: (input.keywords ?? []).filter(Boolean),
    modalities: input.modalities && input.modalities.length > 0 ? input.modalities : ['tabular'],
    entityTypes: [],
    indicators: [],
    variables: (input.declaredFields ?? []).map((f) => f.originalName).filter(Boolean),
    measures: [],
    dimensions: [],
    observationUnit: null,
    classificationSystems: [],
    methodologySummary: null,
    knownLimitations: null,
    referenceDocuments: [],
    geoScope: {
      level: input.geoLevel ?? ((input.geoAreas?.length ?? 0) > 0 ? 'country' : 'unknown'),
      areas: (input.geoAreas ?? []).filter(Boolean).map((label) => ({ label, level: input.geoLevel ?? 'country' })),
      granularityLabel: input.geoGranularity?.trim() || 'نامشخص',
      platformLocationNote: null,
      note: null,
    },
    temporalCoverage: {
      intervals: input.intervals ?? [],
      knownGaps: input.knownGapLabel?.trim()
        ? [{ label: input.knownGapLabel.trim(), startNorm: null, endNorm: null, reason: 'ثبت‌شده در زمان معرفی منبع' }]
        : [],
      frequency: input.frequency?.trim() || 'نامشخص',
      publicationDelayNote: null,
      observationDateNote: null,
      publicationDateNote: null,
      retrievalDateNote: 'هنوز بازیابی نشده است.',
      calendar: 'jalali',
      status: (input.intervals?.length ?? 0) > 0 ? 'known' : 'unknown',
    },
    offerings: [],
    declaredStructure:
      (input.declaredFields?.length ?? 0) > 0
        ? {
            modalityKind: 'tabular',
            fields: input.declaredFields!.map((f) => ({
              ...f,
              id: nextId('fld'),
              origin: 'source_declared',
            })),
          }
        : null,
    reusePolicy: {
      originCategory: 'unknown',
      agreementRef: null,
      reuseStatus: 'unassessed',
      canShareInternally: null,
      canRedistributePublicly: null,
      ownershipNote: null,
      licenseRef: null,
      exceptions: null,
      internalRestrictions: null,
    },
    researchStatus: input.researchStatus ?? 'newly_identified',
    lifecycleStatus: 'active',
    technicalAccessibility: 'unknown',
    accessibilityEvidenceNote: 'ثبت‌شده توسط پژوهشگر؛ بدون بررسی خودکار شبکه.',
    internalRestricted: Boolean(input.internalRestricted),
    qualityConcernNote: null,
    provisionalTitleFromHost: provisionalFromHost,
    researcherUserId: input.responsibleUserId ?? ctx.user.id,
    maintainerUserId: input.responsibleUserId ?? ctx.user.id,
    evaluatorUserId: null,
    acquisitionSpecialistUserId: null,
    responsibleTeamId: input.responsibleTeamId ?? 'team-acq',
    evidenceRefs: [],
    createdByUserId: ctx.user.id,
    updatedByUserId: ctx.user.id,
    lastVerifiedByUserId: null,
    lastVerifiedAt: null,
    updatedAt: state.world.simulationNow,
    archivedAt: null,
  })

  if (sanitizedUrl || input.accessMethodType) {
    state.world.sourceAccessMethods.unshift({
      id: nextId('am'),
      sourceId: id,
      displayName: sanitizedUrl ? 'روش دسترسی اولیه' : 'روش دسترسی دستی/غیرمستقیم',
      methodType: input.accessMethodType ?? (sanitizedUrl ? 'web_page' : 'manual_request'),
      publicLocator: sanitizedUrl || null,
      docsUrl: null,
      format: input.format?.trim() || null,
      mediaType: null,
      compression: null,
      sizeNote: null,
      filtersNote: null,
      paginationNote: null,
      rateLimitNote: null,
      availabilityPattern: null,
      authRequirement: input.authRequirement ?? 'unknown',
      notes: input.note?.trim() ?? '',
      isPreferred: true,
      isSensitiveInternalLocation: false,
      lastVerifiedAt: null,
      verificationEvidence: null,
    })
  }

  if (input.projectId) {
    const proj = state.world.projects.find((p) => p.id === input.projectId)
    if (proj && canMutateProject(ctx, proj) && !proj.sourceIds.includes(id)) {
      proj.sourceIds.push(id)
    }
  }

  if (input.note?.trim()) {
    state.world.collaborationEntries.unshift({
      id: nextId('col'),
      entityKind: 'source',
      entityId: id,
      parentId: null,
      kind: 'comment',
      audience: 'internal',
      customerOrgId: null,
      authorId: ctx.user.id,
      authorName: ctx.user.displayName,
      body: input.note.trim(),
      mentionedUserIds: [],
      decisionId: null,
      editedAt: null,
      resolvedAt: null,
      resolvedByUserId: null,
      createdAt: state.world.simulationNow,
    })
  }

  state.dirty = true
  logSourceEvent(state, {
    sourceId: id,
    publisherId: publisherUnknown ? null : pubId,
    actorId: ctx.user.id,
    action: 'source.registered',
    summary: `منبع «${title}» به اطلس منابع اضافه شد.`,
  })

  return { ok: true, status: 201, data: { source: src, duplicateHints }, state }
}

export function updateSourceCommand(
  state: SimulationState,
  sourceId: string,
  patch: Partial<{
    name: string
    originalTitle: string | null
    acronym: string | null
    description: string
    publisherId: string | null
    platformIds: string[]
    subjects: string[]
    keywords: string[]
    researchStatus: SourceResearchStatus
    lifecycleStatus: 'active' | 'suspended' | 'retired' | 'archived'
    methodologySummary: string | null
    knownLimitations: string | null
    responsibleUserId: string | null
    geoGranularity: string
    geoAreas: string[]
    frequency: string
    markVerified: boolean
    addInterval: TemporalInterval
    addDeclaredField: Omit<SourceDeclaredField, 'id' | 'origin'>
  }>,
): CommandResult<DataSource> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false, status: 403, error: 'forbidden', state }
  const src = state.world.sources.find((s) => s.id === sourceId)
  const meta = state.world.sourceMeta.find((m) => m.sourceId === sourceId)
  if (!src || !meta) return { ok: false, status: 404, error: 'source_not_found', state }

  if (patch.name !== undefined && patch.name.trim()) {
    src.name = patch.name.trim()
    meta.provisionalTitleFromHost = false
  }
  if (patch.originalTitle !== undefined) meta.originalTitle = patch.originalTitle?.trim() || null
  if (patch.acronym !== undefined) meta.acronym = patch.acronym?.trim() || null
  if (patch.description !== undefined) src.description = patch.description.trim()
  if (patch.publisherId !== undefined) {
    if (!patch.publisherId) {
      meta.publisherUnknown = true
      meta.publisherRoles = []
    } else {
      src.publisherId = patch.publisherId
      meta.publisherUnknown = false
      meta.publisherRoles = [{ publisherId: patch.publisherId, role: 'publisher' }]
    }
  }
  if (patch.platformIds !== undefined) {
    meta.platformIds = patch.platformIds.filter((pid) => state.world.publishingPlatforms.some((p) => p.id === pid))
  }
  if (patch.subjects !== undefined) meta.subjects = patch.subjects
  if (patch.keywords !== undefined) meta.keywords = patch.keywords
  if (patch.researchStatus !== undefined) meta.researchStatus = patch.researchStatus
  if (patch.lifecycleStatus !== undefined) {
    meta.lifecycleStatus = patch.lifecycleStatus
    meta.archivedAt = patch.lifecycleStatus === 'archived' ? state.world.simulationNow : null
  }
  if (patch.methodologySummary !== undefined) meta.methodologySummary = patch.methodologySummary
  if (patch.knownLimitations !== undefined) meta.knownLimitations = patch.knownLimitations
  if (patch.responsibleUserId !== undefined) meta.researcherUserId = patch.responsibleUserId
  if (patch.geoGranularity !== undefined) meta.geoScope.granularityLabel = patch.geoGranularity
  if (patch.geoAreas !== undefined) {
    meta.geoScope.areas = patch.geoAreas.map((label) => ({ label, level: meta.geoScope.level }))
  }
  if (patch.frequency !== undefined) {
    meta.temporalCoverage.frequency = patch.frequency
    src.updateCadence = patch.frequency
  }
  if (patch.addInterval) {
    meta.temporalCoverage.intervals.push(patch.addInterval)
    if (meta.temporalCoverage.status === 'unknown') meta.temporalCoverage.status = 'known'
  }
  if (patch.addDeclaredField) {
    if (!meta.declaredStructure) {
      meta.declaredStructure = { modalityKind: 'tabular', fields: [] }
    }
    meta.declaredStructure.fields.push({
      ...patch.addDeclaredField,
      id: nextId('fld'),
      origin: 'source_declared',
    })
    if (patch.addDeclaredField.originalName && !meta.variables.includes(patch.addDeclaredField.originalName)) {
      meta.variables.push(patch.addDeclaredField.originalName)
    }
  }
  if (patch.markVerified) {
    meta.lastVerifiedAt = state.world.simulationNow
    meta.lastVerifiedByUserId = ctx.user.id
  }
  meta.updatedAt = state.world.simulationNow
  meta.updatedByUserId = ctx.user.id
  state.dirty = true
  logSourceEvent(state, {
    sourceId,
    publisherId: meta.publisherUnknown ? null : src.publisherId,
    actorId: ctx.user.id,
    action: patch.lifecycleStatus === 'archived' ? 'source.archived' : 'source.updated',
    summary: patch.lifecycleStatus === 'archived'
      ? `منبع «${src.name}» بایگانی شد (سابقه و دارایی‌های مرتبط حفظ شدند).`
      : `فراداده منبع «${src.name}» به‌روزرسانی شد.`,
  })
  return { ok: true, status: 200, data: src, state }
}

export function addAccessMethodCommand(
  state: SimulationState,
  sourceId: string,
  input: {
    displayName: string
    methodType: SourceAccessMethodType
    publicLocator?: string
    docsUrl?: string
    format?: string
    authRequirement?: SourceAuthRequirement
    notes?: string
    isPreferred?: boolean
  },
): CommandResult<SourceAccessMethod> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false, status: 403, error: 'forbidden', state }
  if (!state.world.sources.some((s) => s.id === sourceId)) {
    return { ok: false, status: 404, error: 'source_not_found', state }
  }
  const title = input.displayName.trim()
  if (!title) return { ok: false, status: 400, error: 'title_required', state }

  const locCheck = validatePublicSourceLocator(input.publicLocator)
  if (!locCheck.ok) return { ok: false, status: 400, error: locCheck.errorCode ?? 'invalid_url', state }
  const docsCheck = validatePublicSourceLocator(input.docsUrl)
  if (!docsCheck.ok) return { ok: false, status: 400, error: docsCheck.errorCode ?? 'invalid_url', state }

  if (input.isPreferred) {
    for (const am of state.world.sourceAccessMethods) {
      if (am.sourceId === sourceId) am.isPreferred = false
    }
  }
  const rec: SourceAccessMethod = {
    id: nextId('am'),
    sourceId,
    displayName: title,
    methodType: input.methodType,
    publicLocator: locCheck.sanitized,
    docsUrl: docsCheck.sanitized,
    format: input.format?.trim() || null,
    mediaType: null,
    compression: null,
    sizeNote: null,
    filtersNote: null,
    paginationNote: null,
    rateLimitNote: null,
    availabilityPattern: null,
    authRequirement: input.authRequirement ?? 'unknown',
    notes: input.notes?.trim() ?? '',
    isPreferred: Boolean(input.isPreferred),
    isSensitiveInternalLocation: input.methodType === 'network_location' || input.methodType === 'internal_system',
    lastVerifiedAt: null,
    verificationEvidence: null,
  }
  state.world.sourceAccessMethods.push(rec)
  state.dirty = true
  logSourceEvent(state, {
    sourceId,
    publisherId: null,
    actorId: ctx.user.id,
    action: 'source.access_method_added',
    summary: `روش دسترسی «${title}» اضافه شد.`,
  })
  return { ok: true, status: 201, data: rec, state }
}

export function setPreferredAccessMethodCommand(
  state: SimulationState,
  sourceId: string,
  methodId: string,
): CommandResult<SourceAccessMethod> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false, status: 403, error: 'forbidden', state }
  const target = state.world.sourceAccessMethods.find((m) => m.id === methodId && m.sourceId === sourceId)
  if (!target) return { ok: false, status: 404, error: 'access_method_not_found', state }
  for (const am of state.world.sourceAccessMethods) {
    if (am.sourceId === sourceId) am.isPreferred = am.id === methodId
  }
  state.dirty = true
  return { ok: true, status: 200, data: target, state }
}

export function deleteAccessMethodCommand(
  state: SimulationState,
  sourceId: string,
  methodId: string,
): CommandResult<{ deleted: string }> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false, status: 403, error: 'forbidden', state }
  const idx = state.world.sourceAccessMethods.findIndex((m) => m.id === methodId && m.sourceId === sourceId)
  if (idx === -1) return { ok: false, status: 404, error: 'access_method_not_found', state }
  state.world.sourceAccessMethods.splice(idx, 1)
  state.dirty = true
  return { ok: true, status: 200, data: { deleted: methodId }, state }
}

export function createPublisherCommand(
  state: SimulationState,
  input: {
    name: string
    originalName?: string
    shortName?: string
    acronyms?: string[]
    publisherType?: PublisherType
    sector?: string
    establishmentCountry?: string
    website?: string
    description?: string
    isProvisional?: boolean
  },
): CommandResult<Publisher> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false, status: 403, error: 'forbidden', state }
  const name = input.name.trim()
  if (!name) return { ok: false, status: 400, error: 'name_required', state }
  const webCheck = validatePublicSourceLocator(input.website)
  if (!webCheck.ok) return { ok: false, status: 400, error: webCheck.errorCode ?? 'invalid_url', state }

  const id = nextId('pub')
  const pub: Publisher = {
    id,
    name,
    sector: input.sector?.trim() || 'نامشخص',
    website: webCheck.sanitized ?? '',
  }
  state.world.publishers.unshift(pub)
  state.world.publisherMeta.unshift({
    publisherId: id,
    originalName: input.originalName?.trim() || name,
    shortName: input.shortName?.trim() || name,
    acronyms: (input.acronyms ?? []).filter(Boolean),
    alternateNames: [],
    publisherType: input.publisherType ?? 'research_institute',
    establishmentCountry: input.establishmentCountry?.trim() || 'نامشخص',
    operatingScope: 'نامشخص',
    description: input.description?.trim() ?? '',
    subjectAreas: input.sector?.trim() ? [input.sector.trim()] : [],
    publicContact: null,
    relatedOrganizationRef: null,
    responsibleUserId: ctx.user.id,
    researchNotes: '',
    evidenceRefs: [],
    lifecycleStatus: input.isProvisional ? 'provisional' : 'active',
    archivedAt: null,
    createdAt: state.world.simulationNow,
    updatedAt: state.world.simulationNow,
  })
  state.dirty = true
  logSourceEvent(state, {
    sourceId: null,
    publisherId: id,
    actorId: ctx.user.id,
    action: 'publisher.created',
    summary: `ناشر «${name}» ثبت شد.`,
  })
  return { ok: true, status: 201, data: pub, state }
}

export function archivePublisherCommand(
  state: SimulationState,
  publisherId: string,
  restore = false,
): CommandResult<Publisher> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false, status: 403, error: 'forbidden', state }
  const pub = state.world.publishers.find((p) => p.id === publisherId)
  const meta = state.world.publisherMeta.find((m) => m.publisherId === publisherId)
  if (!pub || !meta) return { ok: false, status: 404, error: 'publisher_not_found', state }

  // Non-destructive: NEVER cascade-delete linked sources!
  meta.lifecycleStatus = restore ? 'active' : 'archived'
  meta.archivedAt = restore ? null : state.world.simulationNow
  meta.updatedAt = state.world.simulationNow
  state.dirty = true
  logSourceEvent(state, {
    sourceId: null,
    publisherId,
    actorId: ctx.user.id,
    action: restore ? 'publisher.restored' : 'publisher.archived',
    summary: restore
      ? `ناشر «${pub.name}» بازیابی شد.`
      : `ناشر «${pub.name}» بایگانی شد (منابع مرتبط حفظ شدند).`,
  })
  return { ok: true, status: 200, data: pub, state }
}

export function createPlatformCommand(
  state: SimulationState,
  input: {
    name: string
    originalName?: string
    platformType: PlatformType
    primaryUrl?: string
    publisherIds?: string[]
    description?: string
    languages?: string[]
  },
): CommandResult<PublishingPlatform> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false, status: 403, error: 'forbidden', state }
  const name = input.name.trim()
  if (!name) return { ok: false, status: 400, error: 'name_required', state }
  const urlCheck = validatePublicSourceLocator(input.primaryUrl)
  if (!urlCheck.ok) return { ok: false, status: 400, error: urlCheck.errorCode ?? 'invalid_url', state }

  const pl: PublishingPlatform = {
    id: nextId('plat'),
    name,
    originalName: input.originalName?.trim() || name,
    platformType: input.platformType,
    primaryUrl: urlCheck.sanitized,
    publisherIds: (input.publisherIds ?? []).filter((pid) => state.world.publishers.some((p) => p.id === pid)),
    maintainerLabel: 'ثبت‌شده توسط پژوهشگر',
    description: input.description?.trim() ?? '',
    languages: input.languages && input.languages.length > 0 ? input.languages : ['fa'],
    subjectAreas: [],
    accessCharacteristics: 'نامشخص',
    supportedAccessMethods: [],
    notes: '',
    lastVerifiedAt: null,
    archivedAt: null,
    createdAt: state.world.simulationNow,
    updatedAt: state.world.simulationNow,
  }
  state.world.publishingPlatforms.unshift(pl)
  state.dirty = true
  return { ok: true, status: 201, data: pl, state }
}

export function createCollectionCommand(
  state: SimulationState,
  input: { name: string; description?: string; scope: 'personal' | 'org' },
): CommandResult<SourceCollection> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false, status: 403, error: 'forbidden', state }
  const name = input.name.trim()
  if (!name) return { ok: false, status: 400, error: 'name_required', state }
  const col: SourceCollection = {
    id: nextId('col'),
    name,
    description: input.description?.trim() ?? '',
    scope: input.scope,
    ownerUserId: ctx.user.id,
    sourceIds: [],
    isBookmarked: false,
    archivedAt: null,
    createdAt: state.world.simulationNow,
    updatedAt: state.world.simulationNow,
  }
  state.world.sourceCollections.unshift(col)
  state.dirty = true
  return { ok: true, status: 201, data: col, state }
}

export function toggleSourceInCollectionCommand(
  state: SimulationState,
  collectionId: string,
  sourceId: string,
  action: 'add' | 'remove',
): CommandResult<SourceCollection> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false, status: 403, error: 'forbidden', state }
  const col = state.world.sourceCollections.find((c) => c.id === collectionId)
  if (!col) return { ok: false, status: 404, error: 'collection_not_found', state }
  if (action === 'add') {
    if (!col.sourceIds.includes(sourceId)) col.sourceIds.push(sourceId)
  } else {
    // Non-destructive: removing from collection NEVER deletes the source!
    col.sourceIds = col.sourceIds.filter((id) => id !== sourceId)
  }
  col.updatedAt = state.world.simulationNow
  state.dirty = true
  return { ok: true, status: 200, data: col, state }
}

export function saveSourceViewCommand(
  state: SimulationState,
  input: { name: string; scope: 'personal' | 'org'; params: Record<string, string>; viewMode: 'editorial' | 'table' },
): CommandResult<SourceSavedView> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (ctx.isExternal || ctx.isReadOnly) return { ok: false, status: 403, error: 'forbidden', state }
  const name = input.name.trim()
  if (!name) return { ok: false, status: 400, error: 'name_required', state }
  const sv: SourceSavedView = {
    id: nextId('sv'),
    name,
    ownerUserId: ctx.user.id,
    scope: input.scope,
    params: input.params,
    viewMode: input.viewMode,
    createdAt: state.world.simulationNow,
  }
  state.world.sourceSavedViews.unshift(sv)
  state.dirty = true
  return { ok: true, status: 201, data: sv, state }
}

export function addSourceResearchNoteCommand(
  state: SimulationState,
  sourceId: string,
  input: { body: string; kind?: 'comment' | 'question'; mentionedUserIds?: string[] },
): CommandResult<{ id: string }> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (ctx.isExternal || ctx.isReadOnly) return { ok: false, status: 403, error: 'forbidden', state }
  const body = input.body.trim()
  if (!body) return { ok: false, status: 400, error: 'body_required', state }
  if (!state.world.sources.some((s) => s.id === sourceId)) {
    return { ok: false, status: 404, error: 'source_not_found', state }
  }
  const id = nextId('note')
  state.world.collaborationEntries.unshift({
    id,
    entityKind: 'source',
    entityId: sourceId,
    parentId: null,
    kind: input.kind ?? 'comment',
    audience: 'internal',
    customerOrgId: null,
    authorId: ctx.user.id,
    authorName: ctx.user.displayName,
    body,
    mentionedUserIds: input.mentionedUserIds ?? [],
    decisionId: null,
    editedAt: null,
    resolvedAt: null,
    resolvedByUserId: null,
    createdAt: state.world.simulationNow,
  })
  // Emit notification for mentioned authorized specialists
  for (const uid of input.mentionedUserIds ?? []) {
    if (uid === ctx.user.id) continue
    state.world.notifications.unshift({
      id: nextId('ntf'),
      kind: 'mention',
      groupKey: `source-mention:${sourceId}`,
      title: `اشاره در یادداشت منبع توسط ${ctx.user.displayName}`,
      summary: body.slice(0, 120),
      entityKind: 'source',
      entityId: sourceId,
      targetRoute: `/sources/${encodeURIComponent(sourceId)}`,
      recipientUserIds: [uid],
      customerOrgId: null,
      audience: 'internal',
      severity: 'info',
      createdAt: state.world.simulationNow,
      readByUserIds: [],
    })
  }
  state.dirty = true
  return { ok: true, status: 201, data: { id }, state }
}

export function linkSourceToProjectCommand(
  state: SimulationState,
  sourceId: string,
  projectId: string,
): CommandResult<{ linked: boolean }> {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false, status: 403, error: 'forbidden', state }
  const proj = state.world.projects.find((p) => p.id === projectId)
  if (!proj || !canViewProject(ctx, proj) || !canMutateProject(ctx, proj)) {
    return { ok: false, status: 403, error: 'forbidden', state }
  }
  if (!proj.sourceIds.includes(sourceId)) proj.sourceIds.push(sourceId)
  state.dirty = true
  logSourceEvent(state, {
    sourceId,
    publisherId: null,
    actorId: ctx.user.id,
    action: 'source.linked_project',
    summary: `منبع به پروژه «${proj.name}» مرتبط شد.`,
  })
  return { ok: true, status: 200, data: { linked: true }, state }
}

export function createSourceInvestigationTaskCommand(
  state: SimulationState,
  sourceId: string,
  input: {
    projectId: string
    title: string
    assigneeId?: string
    dueAt?: string
    description?: string
  },
) {
  const ctx = resolveActivePersona(state.world, state.activePersonaUserId)
  if (!canMutateSourceAtlas(ctx)) return { ok: false as const, status: 403, error: 'forbidden', state }
  const src = state.world.sources.find((s) => s.id === sourceId)
  if (!src) return { ok: false as const, status: 404, error: 'source_not_found', state }

  // Reuse FP-05A canonical task command so it flows directly into Personal Workspace, Inbox & Calendar!
  const res = createProjectTaskCommand(state, input.projectId, {
    title: input.title.trim() || `بررسی منبع: ${src.name}`,
    description: input.description?.trim() || `ارزیابی فراداده، پوشش و روش دسترسی منبع «${src.name}».`,
    taskType: 'source_evaluation',
    assigneeIds: input.assigneeId ? [input.assigneeId] : [ctx.user.id],
    dueAt: input.dueAt || null,
  })
  if (res.ok && res.data) {
    state.world.taskEntityReferences.push({
      id: nextId('ter'),
      taskId: res.data.id,
      entityKind: 'source',
      entityId: sourceId,
      relationKind: 'reference',
      label: src.name,
      note: 'فعالیت بررسی منبع در اطلس',
      createdByUserId: ctx.user.id,
      createdAt: state.world.simulationNow,
    })
    const proj = state.world.projects.find((p) => p.id === input.projectId)
    if (proj && !proj.sourceIds.includes(sourceId)) proj.sourceIds.push(sourceId)
    logSourceEvent(state, {
      sourceId,
      publisherId: null,
      actorId: ctx.user.id,
      action: 'source.task_created',
      summary: `فعالیت بررسی «${res.data.title}» در پروژه مرتبط ایجاد شد.`,
    })
  }
  return res
}
