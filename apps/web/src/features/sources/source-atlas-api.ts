import type { QueryClient } from '@tanstack/react-query'
import type { PrimaryModality, SourceType } from '../../preview/domain/types'
import type {
  GeoCoverageLevel,
  PlatformType,
  PublisherType,
  SourceAccessMethod,
  SourceAccessMethodType,
  SourceAuthRequirement,
  SourceDeclaredField,
  SourceExtendedMeta,
  SourceResearchStatus,
  TemporalInterval,
} from '../../preview/domain/sourceAtlasTypes'

/**
 * Compile-time preview guard. In Connected Mode production builds Vite replaces
 * `__DATARIS_PREVIEW_MODE__` with `false`, stripping every preview URL and key literal.
 */
export const IS_SOURCE_PREVIEW_BUILD =
  typeof __DATARIS_PREVIEW_MODE__ !== 'undefined' && __DATARIS_PREVIEW_MODE__ === true

const SBASE = IS_SOURCE_PREVIEW_BUILD ? '/api/v1/_preview/sources-v2' : ''
const SOURCE_KEY_ROOT = IS_SOURCE_PREVIEW_BUILD ? 'sources-v2' : 'sources'

function sv(suffix: string): string {
  if (!IS_SOURCE_PREVIEW_BUILD) {
    throw new Error('Source atlas preview API called outside preview build')
  }
  return `${SBASE}${suffix}`
}

export function sourceAtlasQueryKey(scope: string, ...parts: unknown[]) {
  return [SOURCE_KEY_ROOT, scope, ...parts] as const
}

export function invalidateSourceAtlasQueries(queryClient: QueryClient) {
  void queryClient.invalidateQueries({ queryKey: [SOURCE_KEY_ROOT] })
  if (IS_SOURCE_PREVIEW_BUILD) {
    void queryClient.invalidateQueries({ queryKey: ['personal'] })
    void queryClient.invalidateQueries({ queryKey: ['project-v2'] })
  }
}

async function reqJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    ...init,
  })
  const data = (await res.json().catch(() => ({}))) as T & { error?: { message?: string; code?: string } }
  if (!res.ok) {
    throw new Error(data?.error?.message || `HTTP ${res.status}`)
  }
  return data
}

export interface SourceAtlasQueryParams {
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
  temporalMatch: 'full' | 'overlap' | 'unknown' | 'no_match'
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

export interface SourceAtlasListResponse {
  items: SourceAtlasListItemDTO[]
  total: number
  accessibleTotal: number
  canEdit: boolean
  facets: {
    publishers: Array<{ id: string; name: string; count: number }>
    platforms: Array<{ id: string; name: string; count: number }>
    subjects: Array<{ value: string; count: number }>
    geos: Array<{ value: string; count: number }>
    modalities: Array<{ value: string; count: number }>
    accessMethods: Array<{ value: string; count: number }>
    frequencies: Array<{ value: string; count: number }>
    researchStatuses: Array<{ value: string; count: number }>
    teams: Array<{ id: string; name: string; count: number }>
    users: Array<{ id: string; name: string }>
  }
  collections: Array<{ id: string; name: string; scope: string; count: number; isBookmarked: boolean }>
  savedViews: Array<{ id: string; name: string; scope: string; params: Record<string, string>; viewMode: string }>
}

export interface SourceDuplicateHintDTO {
  sourceId: string
  code: string
  name: string
  reason: 'same_locator' | 'same_external_id' | 'similar_title' | 'same_acronym_publisher'
  score: number
}

export interface SourceProfileDTO {
  id: string
  code: string
  name: string
  description: string
  type: SourceType
  legacyStatus: string
  endpointUrl: string
  acquisitionCostNote: string
  reliabilityScoreNote: string
  updateCadence: string
  createdAt: string
  lastFetchedAt: string | null
  schemaChangedAt: string | null
  publisher: { id: string; name: string; sector: string } | null
  publisherUnknown: boolean
  publisherRoles: Array<{ publisherId: string; publisherName: string; role: string; note: string | null }>
  platforms: Array<{ id: string; name: string; originalName: string; platformType: PlatformType; primaryUrl: string | null }>
  meta: SourceExtendedMeta | null
  responsible: {
    researcherName: string | null
    maintainerName: string | null
    evaluatorName: string | null
    acquisitionSpecialistName: string | null
    teamName: string | null
    createdByName: string | null
    updatedByName: string | null
    lastVerifiedByName: string | null
  }
  acquisitionStatus: string
  acquisitionRuns: Array<{ id: string; status: string; startedAt: string; completedAt: string | null; errorMessage: string | null }>
  accessMethods: SourceAccessMethod[]
  linkedAssets: Array<{ id: string; name: string; modality: string; lifecycleStage: string; versionLabel: string | null; workspaceId: string; projectId: string | null }>
  linkedProjects: Array<{ id: string; name: string; workspaceId: string; type: string; executionStatus: string; canEdit: boolean }>
  relatedTasks: Array<{ id: string; title: string; status: string; projectId: string; dueAt: string | null; assigneeNames: string[] }>
  notes: Array<{ id: string; authorName: string; body: string; createdAt: string; kind: string }>
  events: Array<{ id: string; actorName: string; action: string; summary: string; createdAt: string }>
  collections: Array<{ id: string; name: string }>
  canEdit: boolean
  options: {
    publishers: Array<{ id: string; name: string }>
    platforms: Array<{ id: string; name: string }>
    projects: Array<{ id: string; name: string; workspaceId: string }>
    users: Array<{ id: string; name: string }>
    collections: Array<{ id: string; name: string }>
  }
}

export interface PublisherDirectoryItemDTO {
  id: string
  name: string
  sector: string
  website: string
  originalName: string
  shortName: string
  acronyms: string[]
  alternateNames: string[]
  publisherType: PublisherType
  establishmentCountry: string
  operatingScope: string
  description: string
  subjectAreas: string[]
  publicContact: string | null
  responsibleName: string | null
  lifecycleStatus: string
  archivedAt: string | null
  sourceCount: number
  platformCount: number
  derivedAssetCount: number
  platforms: Array<{ id: string; name: string; platformType: PlatformType }>
  sources: Array<{ id: string; name: string; code: string }>
  researchNotes: string
}

export interface PublishingPlatformDTO {
  id: string
  name: string
  originalName: string
  platformType: PlatformType
  primaryUrl: string | null
  publisherIds: string[]
  publisherNames: string[]
  maintainerLabel: string
  description: string
  languages: string[]
  subjectAreas: string[]
  accessCharacteristics: string
  supportedAccessMethods: string[]
  sourceCount: number
  archivedAt: string | null
}

export interface PublishersDirectoryResponse {
  items: PublisherDirectoryItemDTO[]
  platforms: PublishingPlatformDTO[]
  canEdit: boolean
}

export function fetchSourceAtlasList(params: SourceAtlasQueryParams): Promise<SourceAtlasListResponse> {
  const sp = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && String(v).trim() !== '') {
      sp.set(k, String(v))
    }
  }
  const qs = sp.toString()
  return reqJson<SourceAtlasListResponse>(sv(qs ? `?${qs}` : ''))
}

export function fetchSourceProfile(sourceId: string): Promise<SourceProfileDTO> {
  return reqJson<SourceProfileDTO>(sv(`/${encodeURIComponent(sourceId)}`))
}

export function fetchDuplicateHints(candidate: {
  title?: string
  originalTitle?: string
  acronym?: string
  publisherId?: string | null
  locator?: string
  excludeSourceId?: string
}): Promise<{ hints: SourceDuplicateHintDTO[] }> {
  return reqJson<{ hints: SourceDuplicateHintDTO[] }>(sv('/duplicate-hints'), {
    method: 'POST',
    body: JSON.stringify(candidate),
  })
}

export interface RegisterSourcePayload {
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

export function registerSource(payload: RegisterSourcePayload) {
  return reqJson<{ source: { id: string; name: string }; duplicateHints: SourceDuplicateHintDTO[] }>(sv(''), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function updateSource(sourceId: string, patch: Record<string, unknown>) {
  return reqJson<{ id: string; name: string }>(sv(`/${encodeURIComponent(sourceId)}`), {
    method: 'PATCH',
    body: JSON.stringify(patch),
  })
}

export function addAccessMethod(
  sourceId: string,
  payload: {
    displayName: string
    methodType: SourceAccessMethodType
    publicLocator?: string
    docsUrl?: string
    format?: string
    authRequirement?: SourceAuthRequirement
    notes?: string
    isPreferred?: boolean
  },
) {
  return reqJson<SourceAccessMethod>(sv(`/${encodeURIComponent(sourceId)}/access-methods`), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function setPreferredAccessMethod(sourceId: string, methodId: string) {
  return reqJson<SourceAccessMethod>(
    sv(`/${encodeURIComponent(sourceId)}/access-methods/${encodeURIComponent(methodId)}/prefer`),
    { method: 'POST' },
  )
}

export function deleteAccessMethod(sourceId: string, methodId: string) {
  return reqJson<{ deleted: string }>(
    sv(`/${encodeURIComponent(sourceId)}/access-methods/${encodeURIComponent(methodId)}`),
    { method: 'DELETE' },
  )
}

export function linkSourceToProject(sourceId: string, projectId: string) {
  return reqJson<{ linked: boolean }>(sv(`/${encodeURIComponent(sourceId)}/projects`), {
    method: 'POST',
    body: JSON.stringify({ projectId }),
  })
}

export function createSourceInvestigationTask(
  sourceId: string,
  payload: { projectId: string; title: string; assigneeId?: string; dueAt?: string; description?: string },
) {
  return reqJson<{ id: string; title: string }>(sv(`/${encodeURIComponent(sourceId)}/tasks`), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function fetchPublishersDirectory(q = '', includeArchived = false): Promise<PublishersDirectoryResponse> {
  const sp = new URLSearchParams()
  if (q.trim()) sp.set('q', q.trim())
  if (includeArchived) sp.set('includeArchived', 'true')
  const qs = sp.toString()
  return reqJson<PublishersDirectoryResponse>(sv(`/publishers${qs ? `?${qs}` : ''}`))
}

export function createPublisher(payload: {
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
}) {
  return reqJson<{ id: string; name: string }>(sv('/publishers'), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function archiveOrRestorePublisher(publisherId: string, restore = false) {
  return reqJson<{ id: string; name: string }>(sv(`/publishers/${encodeURIComponent(publisherId)}/archive`), {
    method: 'POST',
    body: JSON.stringify({ restore }),
  })
}

export function createPlatform(payload: {
  name: string
  originalName?: string
  platformType: PlatformType
  primaryUrl?: string
  publisherIds?: string[]
  description?: string
  languages?: string[]
}) {
  return reqJson<{ id: string; name: string }>(sv('/platforms'), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function createCollection(payload: { name: string; description?: string; scope: 'personal' | 'org' }) {
  return reqJson<{ id: string; name: string }>(sv('/collections'), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function updateCollectionItems(
  collectionId: string,
  sourceIds: string[],
  action: 'add' | 'remove',
) {
  return reqJson<{ id: string }>(sv(`/collections/${encodeURIComponent(collectionId)}/items`), {
    method: 'POST',
    body: JSON.stringify({ sourceIds, action }),
  })
}

export function saveSourceView(payload: {
  name: string
  scope: 'personal' | 'org'
  params: Record<string, string>
  viewMode: 'editorial' | 'table'
}) {
  return reqJson<{ id: string; name: string }>(sv('/saved-views'), {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}
