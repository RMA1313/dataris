/**
 * @proposed Product Baseline v1.0 domain extensions for FP-06A:
 * Enterprise Data Source Atlas, Publishers, Publishing Platforms,
 * Distributions / Access Methods, Structured Coverage, Declared Structure,
 * Source Collections, Saved Views, and Readable Source History.
 *
 * Used ONLY in Preview Mode (Vite mock-api middleware + isolated Vitest tests).
 * Extends canonical `publishers` (8) and `sources` (45) via typed sidecar records
 * without creating a second source registry or duplicating assets.
 */

import type { PrimaryModality } from './types'

export type PublisherType =
  | 'national_stat'
  | 'international_org'
  | 'ministry'
  | 'research_institute'
  | 'commercial_vendor'
  | 'internal_unit'
  | 'community'

export type PublisherRole =
  | 'producer'
  | 'publisher'
  | 'distributor'
  | 'maintainer'
  | 'republisher'

export type PublisherLifecycleStatus = 'active' | 'provisional' | 'archived'

export interface PublisherExtendedMeta {
  publisherId: string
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
  relatedOrganizationRef: string | null
  responsibleUserId: string | null
  researchNotes: string
  evidenceRefs: string[]
  lifecycleStatus: PublisherLifecycleStatus
  archivedAt: string | null
  createdAt: string
  updatedAt: string
}

export type PlatformType =
  | 'statistical_portal'
  | 'open_data_portal'
  | 'research_repository'
  | 'data_marketplace'
  | 'api_platform'
  | 'gis_portal'
  | 'document_repository'
  | 'digital_archive'
  | 'institutional_website'
  | 'internal_system'

export interface PublishingPlatform {
  id: string
  name: string
  originalName: string
  platformType: PlatformType
  primaryUrl: string | null
  publisherIds: string[]
  maintainerLabel: string
  description: string
  languages: string[]
  subjectAreas: string[]
  accessCharacteristics: string
  supportedAccessMethods: SourceAccessMethodType[]
  notes: string
  lastVerifiedAt: string | null
  archivedAt: string | null
  createdAt: string
  updatedAt: string
}

export type SourceResearchStatus =
  | 'newly_identified'
  | 'under_investigation'
  | 'documented'
  | 'assessed'
  | 'rejected_for_purpose'

export type SourceLifecycleStatus = 'active' | 'suspended' | 'retired' | 'archived'

export type TechnicalAccessibilityStatus =
  | 'unknown'
  | 'observed_accessible'
  | 'observed_degraded'
  | 'observed_unavailable'

export type DerivedAcquisitionStatus =
  | 'never_acquired'
  | 'acquisition_planned'
  | 'acquisition_in_progress'
  | 'previously_acquired'
  | 'last_acquisition_failed'

export type SourceAccessMethodType =
  | 'direct_file'
  | 'bulk_archive'
  | 'rest_api'
  | 'other_api'
  | 'web_page'
  | 'search_portal'
  | 'spatial_service'
  | 'database'
  | 'public_repository'
  | 'manual_request'
  | 'subscription'
  | 'internal_system'
  | 'network_location'
  | 'physical_transfer'
  | 'other'

export type SourceAuthRequirement =
  | 'none'
  | 'registration'
  | 'api_key_org'
  | 'institutional_agreement'
  | 'internal_access'
  | 'unknown'

export interface SourceAccessMethod {
  id: string
  sourceId: string
  displayName: string
  methodType: SourceAccessMethodType
  /** Public sanitized locator (never secrets, credentials, or signed tokens). */
  publicLocator: string | null
  docsUrl: string | null
  format: string | null
  mediaType: string | null
  compression: string | null
  sizeNote: string | null
  filtersNote: string | null
  paginationNote: string | null
  rateLimitNote: string | null
  availabilityPattern: string | null
  authRequirement: SourceAuthRequirement
  notes: string
  isPreferred: boolean
  isSensitiveInternalLocation: boolean
  lastVerifiedAt: string | null
  verificationEvidence: string | null
}

export type GeoCoverageLevel =
  | 'global'
  | 'multinational'
  | 'region'
  | 'country'
  | 'admin_1'
  | 'admin_2'
  | 'city'
  | 'local'
  | 'custom'
  | 'unknown'
  | 'not_applicable'

export interface GeoCoverageArea {
  label: string
  code?: string
  level: GeoCoverageLevel
}

export interface SourceGeoScope {
  level: GeoCoverageLevel
  areas: GeoCoverageArea[]
  granularityLabel: string
  platformLocationNote: string | null
  note: string | null
}

export type TemporalPrecision = 'year' | 'quarter' | 'month' | 'day' | 'timestamp' | 'irregular'

export interface TemporalInterval {
  id: string
  label: string
  /** Original raw label preserving source precision (e.g. "1395" or "2020-Q2"). */
  startRaw: string
  endRaw: string | null
  /** Normalized comparable bounds (YYYY-MM-DD) for filtering ONLY — never shown as fake Jan-1 precision. */
  startNorm: string | null
  endNorm: string | null
  precision: TemporalPrecision
  isOpenEnded: boolean
  calendar: 'jalali' | 'gregorian'
  notes: string | null
}

export interface TemporalGap {
  label: string
  startNorm: string | null
  endNorm: string | null
  reason: string
}

export interface SourceTemporalCoverage {
  intervals: TemporalInterval[]
  knownGaps: TemporalGap[]
  frequency: string
  publicationDelayNote: string | null
  observationDateNote: string | null
  publicationDateNote: string | null
  retrievalDateNote: string | null
  calendar: 'jalali' | 'gregorian'
  status: 'known' | 'partial' | 'unknown' | 'not_applicable'
}

export interface SourceDeclaredField {
  id: string
  collectionName: string | null
  originalName: string
  persianLabel: string
  description: string
  dataType: string
  unit: string | null
  classificationSystem: string | null
  syntheticExample: string | null
  nullable: boolean | null
  relatedVariable: string | null
  /** Always source_declared here — distinct from internally observed FP-07 schema. */
  origin: 'source_declared'
}

export interface SourceDeclaredStructure {
  modalityKind: 'tabular' | 'document' | 'geospatial' | 'audio_video' | 'time_series' | 'graph' | 'general'
  fields: SourceDeclaredField[]
  documentCategories?: string[]
  documentTypes?: string[]
  fileFormats?: string[]
  extractionNotes?: string
  spatialRepresentation?: string
  crs?: string
  geometryType?: string
  spatialResolution?: string
  mediaLanguages?: string[]
  mediaDurationNote?: string
  samplingNote?: string
  timeSeriesMeasure?: string
  timeSeriesUnit?: string
  timeSeriesDimensions?: string[]
  graphEntityTypes?: string[]
  graphRelationTypes?: string[]
  graphIdentifierNote?: string
}

export interface SourceOffering {
  id: string
  title: string
  code: string | null
  description: string
  modality: PrimaryModality | null
  temporalNote: string | null
}

export interface SourceReusePolicy {
  originCategory: 'public_open' | 'institutional_portal' | 'commercial_subscription' | 'customer_provided' | 'internal_record' | 'unknown'
  agreementRef: string | null
  reuseStatus: 'allowed_internal' | 'restricted_project' | 'requires_approval' | 'unknown' | 'unassessed'
  canShareInternally: boolean | null
  canRedistributePublicly: boolean | null
  ownershipNote: string | null
  licenseRef: string | null
  exceptions: string | null
  internalRestrictions: string | null
}

export interface SourcePublisherRoleRef {
  publisherId: string
  role: PublisherRole
  note?: string
}

export interface SourceExtendedMeta {
  sourceId: string
  code: string
  originalTitle: string | null
  alternateTitles: string[]
  acronym: string | null
  externalIds: string[]
  originalLanguage: string
  availableLanguages: string[]
  platformIds: string[]
  publisherRoles: SourcePublisherRoleRef[]
  /** Nullable when publisher is genuinely unknown (overrides legacy fallback display without mutating canonical ID). */
  publisherUnknown: boolean
  subjects: string[]
  keywords: string[]
  modalities: PrimaryModality[]
  entityTypes: string[]
  indicators: string[]
  variables: string[]
  measures: string[]
  dimensions: string[]
  observationUnit: string | null
  classificationSystems: string[]
  methodologySummary: string | null
  knownLimitations: string | null
  referenceDocuments: Array<{ title: string; url: string | null; note: string | null }>
  geoScope: SourceGeoScope
  temporalCoverage: SourceTemporalCoverage
  offerings: SourceOffering[]
  declaredStructure: SourceDeclaredStructure | null
  reusePolicy: SourceReusePolicy
  researchStatus: SourceResearchStatus
  lifecycleStatus: SourceLifecycleStatus
  technicalAccessibility: TechnicalAccessibilityStatus
  accessibilityEvidenceNote: string | null
  /** Restricted sources are hidden from external actors and scoped-out users in all lists/counts. */
  internalRestricted: boolean
  qualityConcernNote: string | null
  provisionalTitleFromHost: boolean
  researcherUserId: string | null
  maintainerUserId: string | null
  evaluatorUserId: string | null
  acquisitionSpecialistUserId: string | null
  responsibleTeamId: string | null
  evidenceRefs: string[]
  createdByUserId: string | null
  updatedByUserId: string | null
  lastVerifiedByUserId: string | null
  lastVerifiedAt: string | null
  updatedAt: string
  archivedAt: string | null
}

export interface SourceCollection {
  id: string
  name: string
  description: string
  scope: 'personal' | 'org'
  ownerUserId: string
  /** References only — removing a source from a collection NEVER deletes the source. */
  sourceIds: string[]
  isBookmarked: boolean
  archivedAt: string | null
  createdAt: string
  updatedAt: string
}

export interface SourceSavedView {
  id: string
  name: string
  ownerUserId: string
  scope: 'personal' | 'org'
  params: Record<string, string>
  viewMode: 'editorial' | 'table'
  createdAt: string
}

export interface SourceEventRecord {
  id: string
  sourceId: string | null
  publisherId: string | null
  actorId: string
  action: string
  summary: string
  previousValue?: string | null
  newValue?: string | null
  createdAt: string
}
