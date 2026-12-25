import { describe, expect, it } from 'vitest'
import { PreviewSimulationEngine } from './engine'
import { EXPECTED_COUNTS, validateSimulationWorld } from './validation/integrity'
import {
  addAccessMethodCommand,
  addSourceResearchNoteCommand,
  archivePublisherCommand,
  createCollectionCommand,
  createPlatformCommand,
  createPublisherCommand,
  createSourceInvestigationTaskCommand,
  getSourceDuplicateHintsForState,
  registerSourceCommand,
  toggleSourceInCollectionCommand,
} from './commands/sourceAtlas'
import {
  selectPublishersDirectory,
  selectSourceAtlasList,
  selectSourceProfile,
} from './selectors/sourceAtlas'
import {
  evaluateTemporalMatch,
  scoreSourceEntry,
  validatePublicSourceLocator,
} from './selectors/sourceAtlasEngine'
import { normalizeSearchText } from '../shared/search/normalize'

describe('FP-06A Source Atlas domain, engine, RBAC & integrity', () => {
  it('preserves canonical seed counts and passes integrity validation', () => {
    const sim = new PreviewSimulationEngine()
    const w = sim.getState().world
    expect(w.organization.id).toBeTruthy()
    expect(w.internalUsers.length).toBe(EXPECTED_COUNTS.internalUsers)
    expect(w.teams.length).toBe(EXPECTED_COUNTS.teams)
    expect(w.customerOrganizations.length).toBe(EXPECTED_COUNTS.customerOrganizations)
    expect(w.projects.length).toBe(EXPECTED_COUNTS.projects)
    expect(w.assets.length).toBe(EXPECTED_COUNTS.assets)
    expect(w.sources.length).toBe(EXPECTED_COUNTS.sources)
    expect(w.requests.length).toBe(EXPECTED_COUNTS.requests)
    expect(w.tasks.length).toBe(EXPECTED_COUNTS.tasks)
    expect(w.products.length).toBe(EXPECTED_COUNTS.products)
    expect(w.publishers.length).toBe(8)
    expect(w.publishingPlatforms.length).toBeGreaterThanOrEqual(6)
    const report = validateSimulationWorld(w)
    expect(report.valid, report.errors.join('\n')).toBe(true)
  })

  it('rejects unsafe URL schemes, embedded credentials, and secret query parameters', () => {
    expect(validatePublicSourceLocator('javascript:alert(1)').ok).toBe(false)
    expect(validatePublicSourceLocator('file:///etc/passwd').ok).toBe(false)
    expect(validatePublicSourceLocator('https://user:pass@example.org/data').ok).toBe(false)
    expect(validatePublicSourceLocator('https://api.example.org/v1?api_key=secret123').ok).toBe(false)
    expect(validatePublicSourceLocator('https://api.example.org/v1?token=abc').ok).toBe(false)
    const okRes = validatePublicSourceLocator('https://example.org/open-data')
    expect(okRes.ok).toBe(true)
    expect(okRes.sanitized).toBe('https://example.org/open-data')
  })

  it('supports title-only registration and URL-only registration with provisional host title', () => {
    const sim = new PreviewSimulationEngine()
    const state = sim.getState()
    const titleOnly = registerSourceCommand(state, { title: 'آرشیو موقت آمار صنعت' })
    expect(titleOnly.ok).toBe(true)
    expect(titleOnly.data?.source.name).toBe('آرشیو موقت آمار صنعت')
    const urlOnly = registerSourceCommand(state, { url: 'https://portal.example.org/datasets/energy' })
    expect(urlOnly.ok).toBe(true)
    const meta = state.world.sourceMeta.find((m) => m.sourceId === urlOnly.data!.source.id)
    expect(meta?.publisherUnknown).toBe(true)
    expect(meta?.provisionalTitleFromHost).toBe(true)
    expect(registerSourceCommand(state, {}).ok).toBe(false)
  })

  it('normalizes Persian/Arabic characters and digits and ranks exact acronyms above description matches', () => {
    const sim = new PreviewSimulationEngine()
    const ctx = sim.getActiveContext()
    const res = selectSourceAtlasList(sim.getState().world, ctx, { q: 'FAOSTAT' })
    expect(res.items.length).toBeGreaterThan(0)
    expect(res.items[0].acronym?.toUpperCase()).toBe('FAOSTAT')

    // Arabic yeh/kaf vs Persian yeh/kaf normalization check
    const arRes = selectSourceAtlasList(sim.getState().world, ctx, { q: 'كشاورزي' })
    const faRes = selectSourceAtlasList(sim.getState().world, ctx, { q: 'کشاورزی' })
    expect(arRes.items.length).toBe(faRes.items.length)
  })

  it('distinguishes full, overlap, unknown, and no_match in temporal coverage evaluation', () => {
    const cov = {
      intervals: [
        {
          id: 'iv-1',
          label: '2015 تا 2020',
          startRaw: '2015',
          endRaw: '2020',
          startNorm: '2015',
          endNorm: '2020',
          precision: 'year' as const,
          isOpenEnded: false,
          calendar: 'gregorian' as const,
          notes: null,
        },
      ],
      knownGaps: [],
      frequency: 'سالانه',
      publicationDelayNote: null,
      observationDateNote: null,
      publicationDateNote: null,
      retrievalDateNote: null,
      calendar: 'gregorian' as const,
      status: 'known' as const,
    }
    expect(evaluateTemporalMatch(cov, '2016', '2019')).toBe('full')
    expect(evaluateTemporalMatch(cov, '2018', '2022')).toBe('overlap')
    expect(evaluateTemporalMatch(cov, '2022', '2024')).toBe('no_match')
    expect(
      evaluateTemporalMatch(
        { ...cov, intervals: [], status: 'unknown' },
        '2018',
        '2022',
      ),
    ).toBe('unknown')
  })

  it('detects duplicate hints by locator or acronym without auto-merging', () => {
    const sim = new PreviewSimulationEngine()
    const state = sim.getState()
    const existing = state.world.sources.find((s) => s.endpointUrl)
    expect(existing).toBeTruthy()
    const hints = getSourceDuplicateHintsForState(state, { locator: existing!.endpointUrl })
    expect(hints.some((h) => h.sourceId === existing!.id)).toBe(true)
    const countBefore = state.world.sources.length
    const reg = registerSourceCommand(state, { title: 'Duplicate candidate check', url: existing!.endpointUrl })
    expect(reg.ok).toBe(true)
    expect(state.world.sources.length).toBe(countBefore + 1) // no auto-merge!
  })

  it('preserves sources on non-destructive publisher archive and collection removal', () => {
    const sim = new PreviewSimulationEngine()
    const state = sim.getState()
    const pub = createPublisherCommand(state, { name: 'ناشر آزمایشی موقت', isProvisional: true })
    expect(pub.ok).toBe(true)
    const plat = createPlatformCommand(state, {
      name: 'پرتال چندناشره',
      platformType: 'open_data_portal',
      publisherIds: [pub.data!.id, 'pub-01'],
    })
    expect(plat.ok).toBe(true)
    const src = registerSourceCommand(state, {
      title: 'منبع وابسته به ناشر آزمایشی',
      publisherId: pub.data!.id,
      platformIds: [plat.data!.id],
    })
    expect(src.ok).toBe(true)

    const arch = archivePublisherCommand(state, pub.data!.id, false)
    expect(arch.ok).toBe(true)
    expect(state.world.sources.some((s) => s.id === src.data!.source.id)).toBe(true)

    const col = createCollectionCommand(state, { name: 'فهرست تست', scope: 'personal' })
    expect(col.ok).toBe(true)
    toggleSourceInCollectionCommand(state, col.data!.id, src.data!.source.id, 'add')
    toggleSourceInCollectionCommand(state, col.data!.id, src.data!.source.id, 'remove')
    expect(state.world.sources.some((s) => s.id === src.data!.source.id)).toBe(true)
  })

  it('flows investigation tasks directly into canonical tasks and personal workspace references', () => {
    const sim = new PreviewSimulationEngine()
    const state = sim.getState()
    const proj = state.world.projects[0]
    const taskCountBefore = state.world.tasks.length
    const res = createSourceInvestigationTaskCommand(state, 'src-01', {
      projectId: proj.id,
      title: 'بررسی دسترسی API منبع',
      assigneeId: 'usr-05',
      dueAt: '2026-12-30',
    })
    expect(res.ok).toBe(true)
    expect(state.world.tasks.length).toBe(taskCountBefore + 1)
    expect(
      state.world.taskEntityReferences.some((r) => r.taskId === res.data!.id && r.entityKind === 'source' && r.entityId === 'src-01'),
    ).toBe(true)
    const noteRes = addSourceResearchNoteCommand(state, 'src-01', {
      body: 'بررسی اولیه انجام شد.',
      mentionedUserIds: ['usr-05'],
    })
    expect(noteRes.ok).toBe(true)
  })

  it('enforces RBAC read-only restriction and strict external client zero-leak isolation', () => {
    const sim = new PreviewSimulationEngine()
    // Read-only internal auditor usr-27
    sim.switchPersona('usr-27')
    const state = sim.getState()
    expect(registerSourceCommand(state, { title: 'Blocked write' }).status).toBe(403)
    expect(
      addAccessMethodCommand(state, 'src-01', { displayName: 'Test', methodType: 'web_page' }).status,
    ).toBe(403)

    // External customer contact cnt-01
    sim.switchPersona('cnt-01')
    const extCtx = sim.getActiveContext()
    const extList = selectSourceAtlasList(sim.getState().world, extCtx, {})
    expect(extList.items).toEqual([])
    expect(extList.total).toBe(0)
    expect(extList.accessibleTotal).toBe(0)
    expect(extList.facets.publishers).toEqual([])
    expect(extList.collections).toEqual([])
    expect(selectSourceProfile(sim.getState().world, extCtx, 'src-01')).toBeNull()
    expect(selectPublishersDirectory(sim.getState().world, extCtx).items).toEqual([])
  })

  it('resets cleanly back to baseline and ranks 500 synthetic sources deterministically', () => {
    const sim = new PreviewSimulationEngine()
    registerSourceCommand(sim.getState(), { title: 'Transient source' })
    expect(sim.getState().world.sources.length).toBe(46)
    sim.reset()
    expect(sim.getState().world.sources.length).toBe(45)

    // Synthetic 500-source search test outside runtime seed
    const synthetic = Array.from({ length: 500 }, (_, i) => ({
      sourceId: `syn-${i}`,
      codeNorm: normalizeSearchText(`SYN-${i}`),
      titleNorm: normalizeSearchText(i === 342 ? 'گزارش جامع انرژی خورشیدی' : `منبع آماری شماره ${i}`),
      originalTitleNorm: '',
      acronymNorm: i === 342 ? 'solar' : '',
      altTitlesNorm: [],
      publisherNorm: normalizeSearchText('مؤسسه نمونه'),
      platformNorm: '',
      subjectsNorm: normalizeSearchText(i % 2 === 0 ? 'انرژی' : 'اقتصاد'),
      keywordsNorm: '',
      fieldsAndVarsNorm: '',
      geoNorm: normalizeSearchText('ایران'),
      hostNorm: 'example.org',
      descNorm: '',
    }))
    const matches = synthetic
      .map((e) => ({ id: e.sourceId, score: scoreSourceEntry(e, 'انرژی خورشیدی') }))
      .filter((x) => x.score > 0)
      .sort((a, b) => b.score - a.score)
    expect(matches[0]?.id).toBe('syn-342')
  })
})
