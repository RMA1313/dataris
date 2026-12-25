import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import i18n from '../../shared/i18n'

vi.hoisted(() => {
  ;(globalThis as unknown as { __DATARIS_PREVIEW_MODE__?: boolean }).__DATARIS_PREVIEW_MODE__ = true
})

import { SourceAtlasPage } from './SourceAtlasPage'
import { SourceProfilePage } from './SourceProfilePage'
import { PublishersDirectoryPage } from './PublishersDirectoryPage'
import * as sourceApi from './source-atlas-api'

const sampleList: sourceApi.SourceAtlasListResponse = {
  items: [
    {
      id: 'src-01',
      code: 'SRC-001',
      name: 'پایگاه جهانی نیروگاه‌ها',
      originalTitle: 'Global Power Plant Database',
      acronym: 'GPPD',
      description: 'فهرست باز نیروگاه‌های جهان با مختصات و ظرفیت نامی.',
      publisherId: 'pub-02',
      publisherName: 'مؤسسه منابع جهانی',
      publisherUnknown: false,
      platformIds: ['plat-01'],
      platformNames: ['درگاه داده باز جهانی'],
      sourceType: 'data_portal',
      subjects: ['انرژی', 'زیرساخت'],
      modalities: ['tabular', 'geospatial'],
      geoLevel: 'global',
      geoAreas: ['جهانی'],
      geoGranularity: 'مختصاتی',
      temporalSummary: '2018 تا 2023',
      temporalStatus: 'known',
      temporalMatch: 'full',
      hasKnownGaps: false,
      frequency: 'سالانه',
      accessMethodTypes: ['direct_file', 'rest_api'],
      formats: ['CSV', 'JSON'],
      authRequirements: ['none'],
      researchStatus: 'assessed',
      lifecycleStatus: 'active',
      technicalAccessibility: 'observed_accessible',
      acquisitionStatus: 'previously_acquired',
      responsibleUserId: 'usr-05',
      responsibleName: 'پویا جعفری',
      responsibleTeamId: 'team-acq',
      responsibleTeamName: 'تیم گردآوری',
      lastVerifiedAt: '2026-11-15T10:00:00Z',
      updatedAt: '2026-12-01T10:00:00Z',
      linkedAssetCount: 3,
      linkedProjectCount: 2,
      internalRestricted: false,
      qualityConcernNote: null,
      provisionalTitleFromHost: false,
    },
  ],
  total: 1,
  accessibleTotal: 45,
  canEdit: true,
  facets: {
    publishers: [{ id: 'pub-02', name: 'مؤسسه منابع جهانی', count: 5 }],
    platforms: [{ id: 'plat-01', name: 'درگاه داده باز جهانی', count: 4 }],
    subjects: [{ value: 'انرژی', count: 6 }],
    geos: [{ value: 'جهانی', count: 10 }],
    modalities: [{ value: 'tabular', count: 20 }],
    accessMethods: [{ value: 'rest_api', count: 12 }],
    frequencies: [{ value: 'سالانه', count: 15 }],
    researchStatuses: [{ value: 'verified', count: 18 }],
    teams: [{ id: 'team-acq', name: 'تیم گردآوری', count: 10 }],
    users: [{ id: 'usr-05', name: 'پویا جعفری' }],
  },
  collections: [{ id: 'col-1', name: 'منابع اولویت‌دار انرژی', scope: 'org', count: 4, isBookmarked: true }],
  savedViews: [],
}

const sampleProfile: sourceApi.SourceProfileDTO = {
  id: 'src-01',
  code: 'SRC-001',
  name: 'پایگاه جهانی نیروگاه‌ها',
  description: 'فهرست باز نیروگاه‌های جهان با مختصات و ظرفیت نامی.',
  type: 'data_portal',
  legacyStatus: 'active',
  endpointUrl: 'https://datasets.wri.org/dataset/globalpowerplantdatabase',
  acquisitionCostNote: 'رایگان',
  reliabilityScoreNote: 'معتبر',
  updateCadence: 'سالانه',
  createdAt: '2026-01-01T00:00:00Z',
  lastFetchedAt: null,
  schemaChangedAt: null,
  publisher: { id: 'pub-02', name: 'مؤسسه منابع جهانی', sector: 'انرژی' },
  publisherUnknown: false,
  publisherRoles: [{ publisherId: 'pub-02', publisherName: 'مؤسسه منابع جهانی', role: 'publisher', note: null }],
  platforms: [
    {
      id: 'plat-01',
      name: 'درگاه داده باز جهانی',
      originalName: 'Global Open Data Portal',
      platformType: 'open_data_portal',
      primaryUrl: 'https://data.example.org',
    },
  ],
  meta: {
    sourceId: 'src-01',
    code: 'SRC-001',
    originalTitle: 'Global Power Plant Database',
    alternateTitles: ['GPPD'],
    acronym: 'GPPD',
    externalIds: [],
    originalLanguage: 'en',
    availableLanguages: ['en'],
    platformIds: ['plat-01'],
    publisherRoles: [{ publisherId: 'pub-02', role: 'publisher' }],
    publisherUnknown: false,
    subjects: ['انرژی'],
    keywords: ['نیروگاه'],
    modalities: ['tabular'],
    entityTypes: [],
    indicators: ['capacity_mw'],
    variables: ['capacity_mw'],
    measures: [],
    dimensions: [],
    observationUnit: 'plant',
    classificationSystems: [],
    methodologySummary: 'تلفیق منابع رسمی ملی و ماهواره‌ای.',
    knownLimitations: 'تأخیر انتشار برای برخی کشورها.',
    referenceDocuments: [],
    geoScope: { level: 'global', areas: [{ label: 'جهانی', level: 'global' }], granularityLabel: 'مختصاتی', platformLocationNote: null, note: null },
    temporalCoverage: {
      intervals: [
        {
          id: 'iv-1',
          label: '2018 تا 2023',
          startRaw: '2018',
          endRaw: '2023',
          startNorm: '2018',
          endNorm: '2023',
          precision: 'year',
          isOpenEnded: false,
          calendar: 'gregorian',
          notes: null,
        },
      ],
      knownGaps: [{ label: '2020', startNorm: '2020', endNorm: '2020', reason: 'عدم انتشار نسخه میانی' }],
      frequency: 'سالانه',
      publicationDelayNote: null,
      observationDateNote: null,
      publicationDateNote: null,
      retrievalDateNote: null,
      calendar: 'gregorian',
      status: 'known',
    },
    offerings: [],
    declaredStructure: {
      modalityKind: 'tabular',
      fields: [
        {
          id: 'f-1',
          collectionName: null,
          originalName: 'capacity_mw',
          persianLabel: 'ظرفیت نامی (مگاوات)',
          description: '',
          dataType: 'number',
          unit: 'MW',
          classificationSystem: null,
          syntheticExample: '250',
          nullable: false,
          relatedVariable: 'capacity_mw',
          origin: 'source_declared',
        },
      ],
    },
    reusePolicy: {
      originCategory: 'public_open',
      agreementRef: null,
      reuseStatus: 'allowed_internal',
      canShareInternally: true,
      canRedistributePublicly: true,
      ownershipNote: null,
      licenseRef: 'CC-BY-4.0',
      exceptions: null,
      internalRestrictions: null,
    },
    researchStatus: 'assessed',
    lifecycleStatus: 'active',
    technicalAccessibility: 'observed_accessible',
    accessibilityEvidenceNote: '',
    internalRestricted: false,
    qualityConcernNote: null,
    provisionalTitleFromHost: false,
    researcherUserId: 'usr-05',
    maintainerUserId: 'usr-05',
    evaluatorUserId: null,
    acquisitionSpecialistUserId: null,
    responsibleTeamId: 'team-acq',
    evidenceRefs: [],
    createdByUserId: 'usr-05',
    updatedByUserId: 'usr-05',
    lastVerifiedByUserId: 'usr-05',
    lastVerifiedAt: '2026-11-15T10:00:00Z',
    updatedAt: '2026-12-01T10:00:00Z',
    archivedAt: null,
  },
  responsible: {
    researcherName: 'پویا جعفری',
    maintainerName: 'پویا جعفری',
    evaluatorName: null,
    acquisitionSpecialistUserId: undefined,
    acquisitionSpecialistName: null,
    teamName: 'تیم گردآوری',
    createdByName: 'پویا جعفری',
    updatedByName: 'پویا جعفری',
    lastVerifiedByName: 'پویا جعفری',
  } as sourceApi.SourceProfileDTO['responsible'],
  acquisitionStatus: 'acquired',
  acquisitionRuns: [],
  accessMethods: [
    {
      id: 'am-1',
      sourceId: 'src-01',
      displayName: 'دانلود مستقیم CSV',
      methodType: 'direct_file',
      publicLocator: 'https://datasets.wri.org/dataset/globalpowerplantdatabase',
      docsUrl: null,
      format: 'CSV',
      mediaType: 'text/csv',
      compression: null,
      sizeNote: null,
      filtersNote: null,
      paginationNote: null,
      rateLimitNote: null,
      availabilityPattern: null,
      authRequirement: 'none',
      notes: 'بدون نیاز به کلید دسترسی',
      isPreferred: true,
      isSensitiveInternalLocation: false,
      lastVerifiedAt: null,
      verificationEvidence: null,
    },
  ],
  linkedAssets: [],
  linkedProjects: [],
  relatedTasks: [],
  notes: [],
  events: [{ id: 'ev-1', actorName: 'پویا جعفری', action: 'source.verified', summary: 'بازبینی اولیه انجام شد.', createdAt: '2026-11-15T10:00:00Z' }],
  collections: [],
  canEdit: true,
  options: { publishers: [], platforms: [], projects: [], users: [], collections: [] },
}

const samplePublishers: sourceApi.PublishersDirectoryResponse = {
  items: [
    {
      id: 'pub-02',
      name: 'مؤسسه منابع جهانی',
      sector: 'انرژی و محیط‌زیست',
      website: 'https://wri.org',
      originalName: 'World Resources Institute',
      shortName: 'WRI',
      acronyms: ['WRI'],
      alternateNames: [],
      publisherType: 'research_institute',
      establishmentCountry: 'ایالات متحده',
      operatingScope: 'جهانی',
      description: 'سازمان پژوهشی بین‌المللی داده باز انرژی.',
      subjectAreas: ['انرژی'],
      publicContact: null,
      responsibleName: 'پویا جعفری',
      lifecycleStatus: 'active',
      archivedAt: null,
      sourceCount: 5,
      platformCount: 2,
      derivedAssetCount: 8,
      platforms: [],
      sources: [],
      researchNotes: '',
    },
  ],
  platforms: [
    {
      id: 'plat-01',
      name: 'درگاه داده باز جهانی',
      originalName: 'Global Open Data Portal',
      platformType: 'open_data_portal',
      primaryUrl: 'https://data.example.org',
      publisherIds: ['pub-02'],
      publisherNames: ['مؤسسه منابع جهانی'],
      maintainerLabel: 'تیم داده باز',
      description: 'پرتال چندناشره انتشار داده‌های مرجع.',
      languages: ['en'],
      subjectAreas: ['انرژی'],
      accessCharacteristics: 'باز',
      supportedAccessMethods: ['direct_file'],
      sourceCount: 4,
      archivedAt: null,
    },
  ],
  canEdit: true,
}

function renderWithQuery(initialEntry: string, element: React.ReactElement, path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialEntry]}>
        <Routes>
          <Route path={path} element={element} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('FP-06A UI workspaces', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('fa')
    vi.spyOn(sourceApi, 'fetchSourceAtlasList').mockResolvedValue(sampleList)
    vi.spyOn(sourceApi, 'fetchSourceProfile').mockResolvedValue(sampleProfile)
    vi.spyOn(sourceApi, 'fetchPublishersDirectory').mockResolvedValue(samplePublishers)
    vi.spyOn(sourceApi, 'fetchDuplicateHints').mockResolvedValue({
      hints: [{ sourceId: 'src-01', code: 'SRC-001', name: 'پایگاه جهانی نیروگاه‌ها', reason: 'similar_title', score: 90 }],
    })
  })

  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('renders /sources in editorial view, switches to table view, and opens Quick Capture with duplicate hint', async () => {
    renderWithQuery('/sources', <SourceAtlasPage />, '/sources')
    await waitFor(() => expect(screen.getByText('پایگاه جهانی نیروگاه‌ها')).toBeTruthy())

    fireEvent.click(screen.getByRole('button', { name: 'جدول' }))
    expect(screen.getByRole('table')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'ثبت منبع جدید' }))
    const titleInput = screen.getByLabelText(/عنوان منبع/)
    fireEvent.change(titleInput, { target: { value: 'پایگاه جهانی نیروگاه' } })
    await waitFor(() => expect(screen.getByText(/منابع مشابه احتمالی/)).toBeTruthy())
  })

  it('renders /sources/:sourceId profile tabs including historical gaps and access methods', async () => {
    renderWithQuery('/sources/src-01', <SourceProfilePage />, '/sources/:sourceId')
    await waitFor(() => expect(screen.getByRole('heading', { name: 'پایگاه جهانی نیروگاه‌ها' })).toBeTruthy())

    fireEvent.click(screen.getByRole('tab', { name: /محتوا و پوشش/ }))
    expect(screen.getByText(/وقفه‌های تاریخی ثبت‌شده/)).toBeTruthy()
    expect(screen.getByText('capacity_mw')).toBeTruthy()

    fireEvent.click(screen.getByRole('tab', { name: /روش‌های دسترسی/ }))
    expect(screen.getByText('دانلود مستقیم CSV')).toBeTruthy()
  })

  it('renders /publishers directory and switches to publishing platforms tab', async () => {
    renderWithQuery('/publishers', <PublishersDirectoryPage />, '/publishers')
    await waitFor(() => expect(screen.getByText('مؤسسه منابع جهانی')).toBeTruthy())

    fireEvent.click(screen.getByRole('tab', { name: /بسترهای انتشار/ }))
    expect(screen.getByText('درگاه داده باز جهانی')).toBeTruthy()
  })
})
