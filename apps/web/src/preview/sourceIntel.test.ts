import { describe, expect, it } from 'vitest'
import { PreviewSimulationEngine } from './engine'
import { validateSimulationWorld } from './validation/integrity'
import {
  evaluateTemporalCoverageDetailed,
  evaluateTemporalMatch,
  generateDuplicateCandidatesIndexed,
  scoreSourceEntry,
  type DuplicateCandidateSource,
  type SearchableSourceIndexEntry,
} from './selectors/sourceAtlasEngine'
import {
  buildComparisonMatrix,
  comparePublicationReleases,
  computeBoundedNeighborhood,
  evaluateAcquisitionReadiness,
  evaluateAssessmentOutcome,
  evaluatePublicationExpectation,
  validateSourceRelationship,
} from './selectors/sourceIntelEngine'
import {
  selectSourceAcquisitionPlans,
  selectSourceAssessments,
  selectSourceComparison,
  selectSourceMonitoring,
  selectSourcePublicationsAndImpact,
  selectSourceRelationshipsAndDuplicates,
  selectSourceReviewQueue,
} from './selectors/sourceIntel'
import {
  bulkQueueActionCommand,
  createAcquisitionPlanCommand,
  createAssessmentDraftCommand,
  createSourceRelationshipCommand,
  createTaskFromAcquisitionPlanCommand,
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
} from './commands/sourceIntel'
import type { SourceTemporalCoverage } from './domain/types'

function makeCoverage(
  intervals: Array<{ startRaw: string; endRaw: string | null; precision?: 'year' | 'quarter' | 'month' | 'day' | 'timestamp'; isOpenEnded?: boolean }>,
  gaps: Array<{ startNorm: string | null; endNorm: string | null; label?: string }> = [],
  status: SourceTemporalCoverage['status'] = 'known',
): SourceTemporalCoverage {
  return {
    intervals: intervals.map((iv, idx) => ({
      id: `iv-${idx}`,
      label: `${iv.startRaw}-${iv.endRaw ?? 'open'}`,
      startRaw: iv.startRaw,
      endRaw: iv.endRaw,
      startNorm: iv.startRaw,
      endNorm: iv.endRaw,
      precision: iv.precision ?? 'year',
      isOpenEnded: Boolean(iv.isOpenEnded),
      calendar: 'gregorian',
      notes: '',
    })),
    knownGaps: gaps.map((g, i) => ({
      label: g.label ?? `gap-${i}`,
      startNorm: g.startNorm,
      endNorm: g.endNorm,
      reason: 'synthetic test gap',
    })),
    frequency: 'annual',
    publicationDelayNote: null,
    observationDateNote: null,
    publicationDateNote: null,
    retrievalDateNote: null,
    calendar: 'gregorian',
    status,
  }
}

describe('FP-06B Section 3.1 Temporal Coverage Correctness', () => {
  it('handles disjoint intervals (1990-2000 + 2005-2025) accurately vs 1995-2010', () => {
    const cov = makeCoverage([
      { startRaw: '1990', endRaw: '2000' },
      { startRaw: '2005', endRaw: '2025' },
    ])
    expect(evaluateTemporalMatch(cov, '1995', '2010')).toBe('overlap')
    expect(evaluateTemporalMatch(cov, '1992', '1999')).toBe('full')
    expect(evaluateTemporalMatch(cov, '2001', '2004')).toBe('no_match')
  })

  it('merges directly adjacent intervals (1990-2000 + 2001-2025) as full coverage', () => {
    const cov = makeCoverage([
      { startRaw: '1990', endRaw: '2000' },
      { startRaw: '2001', endRaw: '2025' },
    ])
    expect(evaluateTemporalMatch(cov, '1995', '2010')).toBe('full')
  })

  it('subtracts explicit known gaps inside a spanning interval so it never reports full', () => {
    const cov = makeCoverage(
      [{ startRaw: '1990', endRaw: '2025' }],
      [{ startNorm: '2001-01-01', endNorm: '2004-12-31', label: 'gap 2001-2004' }],
    )
    const det = evaluateTemporalCoverageDetailed(cov, '1995', '2010')
    expect(det.match).toBe('overlap')
    expect(det.gapSpans.length).toBe(1)
    expect(det.coveredRatio).toBeLessThan(1)
  })

  it('handles quarter, month, day, open-ended, and unknown bounds accurately', () => {
    const qCov = makeCoverage([{ startRaw: '2024-Q1', endRaw: '2024-Q2', precision: 'quarter' }])
    expect(evaluateTemporalMatch(qCov, '2024-02', '2024-05')).toBe('full')
    expect(evaluateTemporalMatch(qCov, '2024-06', '2024-08')).toBe('overlap')

    const openCov = makeCoverage([{ startRaw: '2020-01-15', endRaw: null, precision: 'day', isOpenEnded: true }])
    expect(evaluateTemporalMatch(openCov, '2021-01-01', '2026-12-31')).toBe('full')

    const unknownCov = makeCoverage([], [], 'unknown')
    expect(evaluateTemporalMatch(unknownCov, '2020', '2025')).toBe('unknown')
  })
})

describe('FP-06B Seed Integrity & Domain Semantics', () => {
  it('keeps baseline counts and world integrity valid with FP-06B collections', () => {
    const sim = new PreviewSimulationEngine()
    const w = sim.getState().world
    const report = validateSimulationWorld(w)
    expect(report.valid).toBe(true)
    expect(w.sources.length).toBe(45)
    expect(w.publishers.length).toBe(8)
    expect(w.sourceAssessments.length).toBeGreaterThanOrEqual(4)
    expect(w.sourceComparisons.length).toBeGreaterThanOrEqual(1)
    expect(w.sourceRelationships.length).toBeGreaterThanOrEqual(6)
    expect(w.sourcePublications.length).toBeGreaterThanOrEqual(3)
    expect(w.sourceAcquisitionPlans.length).toBeGreaterThanOrEqual(3)
  })

  it('enforces purpose-specific assessment mandatory gates & immutability (no universal score)', () => {
    const sim = new PreviewSimulationEngine()
    sim.switchPersona('usr-08')
    const state = sim.getState()

    // Same source src-01 has contrasting finalized assessments for daily vs historical
    const asmts = selectSourceAssessments(state.world, sim.getActiveContext(), 'src-01')!
    const daily = asmts.items.find((a) => a.id === 'asmt-01')
    const hist = asmts.items.find((a) => a.id === 'asmt-02')
    expect(daily?.conclusion).toBe('unsuitable')
    expect(hist?.conclusion).toBe('suitable_with_limits')

    // Finalized assessment is immutable
    const editFinal = updateAssessmentDraftCommand(state, 'asmt-01', { findings: 'mutated' })
    expect(editFinal.ok).toBe(false)
    expect(editFinal.status).toBe(409)

    // Draft with mandatory insufficient_evidence cannot finalize as suitable
    const failFin = finalizeAssessmentCommand(state, 'asmt-04', 'suitable')
    expect(failFin.ok).toBe(false)
    expect(failFin.error).toBe('mandatory_evidence_insufficient')

    // Can finalize as needs_investigation
    const okFin = finalizeAssessmentCommand(state, 'asmt-04', 'needs_investigation')
    expect(okFin.ok).toBe(true)

    // New draft creation works
    const draft = createAssessmentDraftCommand(state, 'src-05', { purpose: 'بررسی آزمایشی پوشش تاریخی' })
    expect(draft.ok).toBe(true)
    const evalSummary = evaluateAssessmentOutcome(draft.data!.criteria)
    expect(evalSummary.canFinalizeAs.suitable).toBe(false)
  })

  it('validates comparison matrix, gaps, and saved decision snapshots', () => {
    const sim = new PreviewSimulationEngine()
    sim.switchPersona('usr-03')
    const state = sim.getState()
    const cmp = selectSourceComparison(state.world, sim.getActiveContext(), ['src-01', 'src-05', 'src-04'])
    expect(cmp.sources.length).toBe(3)
    expect(cmp.matrix).not.toBeNull()
    expect(cmp.matrix!.temporalBars['src-05'].hasKnownGaps).toBe(true)

    const saved = saveSourceComparisonCommand(state, {
      title: 'تصمیم تست مقایسه',
      purpose: 'انتخاب منبع سری زمانی',
      sourceIds: ['src-01', 'src-04'],
      conclusion: 'preferred_with_fallback',
      fallbackSourceId: 'src-04',
      reasoning: 'src-01 کامل‌تر است.',
    })
    expect(saved.ok).toBe(true)
    expect(saved.data!.evidenceSnapshot.length).toBe(2)

    // External user gets zero data and 403 on write
    sim.switchPersona('cnt-04')
    const extState = sim.getState()
    const extCmp = selectSourceComparison(extState.world, sim.getActiveContext(), ['src-01', 'src-04'])
    expect(extCmp.sources.length).toBe(0)
    expect(extCmp.savedComparisons.length).toBe(0)
    expect(saveSourceComparisonCommand(extState, {
      title: 'denied',
      purpose: 'denied',
      sourceIds: ['src-01', 'src-04'],
      conclusion: 'deferred',
      reasoning: '',
    }).status).toBe(403)
  })

  it('enforces selective DAG cycles, self-ref rejection, shared origin warning & non-destructive canonical guards', () => {
    const sim = new PreviewSimulationEngine()
    sim.switchPersona('usr-03')
    const state = sim.getState()

    // Self-reference forbidden
    expect(createSourceRelationshipCommand(state, {
      type: 'complementary_to',
      sourceId: 'src-01',
      targetSourceId: 'src-01',
    }).error).toBe('self_reference_forbidden')

    // Cycle in acyclic type (republishes: src-02 -> src-01 seeded, so src-01 -> src-02 closes cycle!)
    expect(createSourceRelationshipCommand(state, {
      type: 'republishes',
      sourceId: 'src-01',
      targetSourceId: 'src-02',
    }).error).toBe('relationship_cycle_detected')

    // Symmetric alternative_to allows reverse/cycles without failing DAG check (unless duplicate)
    const symCheck = validateSourceRelationship(
      [{ id: 'r1', type: 'alternative_to', sourceId: 'a', targetSourceId: 'b', purposeScope: null, evidenceRef: null, authorId: 'u', recordedAt: '', verificationStatus: 'unverified', validFrom: null, validTo: null, note: null, fallbackMeta: null }],
      { type: 'alternative_to', sourceId: 'b', targetSourceId: 'c' },
    )
    expect(symCheck.ok).toBe(true)

    // Origin independence warning on src-01 (both src-02 and src-09 republish src-01)
    const relView = selectSourceRelationshipsAndDuplicates(state.world, sim.getActiveContext(), 'src-01')!
    expect(relView.graph.sharedOriginalWarnings.length).toBeGreaterThanOrEqual(1)

    // Bounded neighborhood obeys maxNodes
    const bigSet = new Set(state.world.sources.map((s) => s.id))
    const nb = computeBoundedNeighborhood('src-01', state.world.sourceRelationships, bigSet, 2, 16)
    expect(nb.nodes.length).toBeLessThanOrEqual(16)

    // Canonical chaining forbidden (src-11 is already duplicate_of src-07)
    const chainErr = recordDuplicateReviewCommand(state, {
      sourceAId: 'src-11',
      sourceBId: 'src-12',
      outcome: 'confirmed_duplicate',
      canonicalSourceId: 'src-11',
    })
    expect(chainErr.ok).toBe(false)
    expect(chainErr.error).toBe('canonical_chain_forbidden')
  })

  it('prevents false overdue alerts on irregular/unknown/discontinued sources and dedupes monitoring findings', () => {
    const now = '2026-12-20T12:00:00Z'
    expect(evaluatePublicationExpectation({
      sourceId: 's', pattern: 'irregular', expectedCadenceLabel: 'نامنظم', delayDays: 0, graceDays: 0,
      lastExpectedPeriod: null, expectedNextReleaseAt: '2020-01-01T00:00:00Z', notes: null, updatedAt: now,
    }, now).status).toBe('not_expected')

    expect(evaluatePublicationExpectation({
      sourceId: 's', pattern: 'discontinued', expectedCadenceLabel: 'متوقف', delayDays: 0, graceDays: 0,
      lastExpectedPeriod: null, expectedNextReleaseAt: '2020-01-01T00:00:00Z', notes: null, updatedAt: now,
    }, now).status).toBe('not_expected')

    expect(evaluatePublicationExpectation({
      sourceId: 's', pattern: 'monthly', expectedCadenceLabel: 'ماهانه', delayDays: 5, graceDays: 5,
      lastExpectedPeriod: '2026-11', expectedNextReleaseAt: '2026-12-01T00:00:00Z', notes: null, updatedAt: now,
    }, now).status).toBe('overdue')

    const sim = new PreviewSimulationEngine()
    sim.switchPersona('usr-08')
    const state = sim.getState()

    // Duplicate simulated observation does not multiply findings
    recordMonitoringObservationCommand(state, {
      sourceId: 'src-20', observationType: 'accessibility', result: 'observed_inaccessible', evidenceNote: 'probe 1',
    })
    const countAfter1 = state.world.sourceMonitoringFindings.filter((f) => f.sourceId === 'src-20' && f.kind === 'inaccessible_method').length
    recordMonitoringObservationCommand(state, {
      sourceId: 'src-20', observationType: 'accessibility', result: 'observed_inaccessible', evidenceNote: 'probe 2',
    })
    const countAfter2 = state.world.sourceMonitoringFindings.filter((f) => f.sourceId === 'src-20' && f.kind === 'inaccessible_method').length
    expect(countAfter1).toBe(1)
    expect(countAfter2).toBe(1)

    // Resolving a finding requires a reason
    const fndId = state.world.sourceMonitoringFindings.find((f) => f.sourceId === 'src-20')!.id
    expect(updateMonitoringFindingCommand(state, fndId, { action: 'resolve', reason: '' }).ok).toBe(false)
    expect(updateMonitoringFindingCommand(state, fndId, { action: 'resolve', reason: 'رفع اختلال' }).ok).toBe(true)

    // Expectation update works
    expect(upsertPublicationExpectationCommand(state, 'src-20', {
      pattern: 'irregular', expectedCadenceLabel: 'نامنظم',
    }).ok).toBe(true)
  })

  it('detects removed fields, unit changes, and potential renames between external publications', () => {
    const sim = new PreviewSimulationEngine()
    sim.switchPersona('usr-08')
    const state = sim.getState()
    const pubSrcId = state.world.sourcePublications.find((p) => p.id === 'pubrec-01')!.sourceId
    const res = selectSourcePublicationsAndImpact(state.world, sim.getActiveContext(), pubSrcId, 'pubrec-01', 'pubrec-02')!
    expect(res.diff).not.toBeNull()
    expect(res.diff!.isSamePeriodCorrection).toBe(true)
    expect(res.diff!.removed.some((f) => f.originalName === 'legacy_region_code')).toBe(true)
    expect(res.diff!.changed.some((c) => c.changeKind === 'unit_changed' && c.fromValue === 'MW' && c.toValue === 'kW')).toBe(true)
    expect(res.diff!.potentialRenames.some((r) => r.fromField === 'fuel_label' && r.toField === 'energy_source_name')).toBe(true)

    // Compare pure function directly
    const bp = state.world.sourcePublications.find((p) => p.id === 'pubrec-01')!
    const tp = state.world.sourcePublications.find((p) => p.id === 'pubrec-02')!
    expect(comparePublicationReleases(bp, tp).added.length).toBeGreaterThanOrEqual(1)

    expect(recordSourcePublicationCommand(state, 'src-01', {
      externalReleaseId: 'EXT-99', versionLabel: 'v2027.0', observationPeriod: '2026', publicationDate: '2026-12-19',
    }).ok).toBe(true)
  })

  it('handles acquisition planning readiness (manual vs API), approval gate, and idempotent task creation', () => {
    const sim = new PreviewSimulationEngine()
    sim.switchPersona('usr-03')
    const state = sim.getState()

    const src01MethodId = state.world.sourceAccessMethods.find((m) => m.sourceId === 'src-01')?.id ?? null
    expect(src01MethodId).not.toBeNull()

    const planRes = createAcquisitionPlanCommand(state, {
      sourceId: 'src-01',
      requestedInfo: 'داده تستی',
      geoScope: 'ملی',
      temporalScope: '2020-2025',
      purpose: 'آزمون یکتایی وظیفه',
      projectId: state.world.projects[0].id,
      accessMethodId: null,
    })
    expect(planRes.ok).toBe(true)
    const planId = planRes.data!.id

    // Manual/unset method skips API-only auth mandatory gate, but missing method blocks approval
    const readinessManual = evaluateAcquisitionReadiness(planRes.data!, undefined, undefined)
    expect(readinessManual.items.find((i) => i.key === 'api_auth')?.status).toBe('not_applicable')
    expect(transitionAcquisitionPlanCommand(state, planId, { state: 'approved' }).ok).toBe(false)

    // Assign valid access method so readiness passes approval gate
    planRes.data!.accessMethodId = src01MethodId
    expect(transitionAcquisitionPlanCommand(state, planId, { state: 'approved' }).ok).toBe(true)

    // Calling task handoff twice MUST reuse the exact same task (idempotent!)
    const t1 = createTaskFromAcquisitionPlanCommand(state, planId)
    const t2 = createTaskFromAcquisitionPlanCommand(state, planId)
    expect(t1.ok).toBe(true)
    expect(t2.ok).toBe(true)
    const d1 = t1.data as { task: { id: string }; reused: boolean }
    const d2 = t2.data as { task: { id: string }; reused: boolean }
    expect(d1.reused).toBe(false)
    expect(d2.reused).toBe(true)
    expect(d1.task.id).toBe(d2.task.id)

    expect(selectSourceAcquisitionPlans(state.world, sim.getActiveContext()).plans.length).toBeGreaterThanOrEqual(4)
  })

  it('executes queue actions & bulk feedback with strict external isolation', () => {
    const sim = new PreviewSimulationEngine()
    sim.switchPersona('usr-03')
    const state = sim.getState()
    const q = selectSourceReviewQueue(state.world, sim.getActiveContext(), { view: 'all' })
    expect(q.items.length).toBe(45)

    expect(updateSourceQueueStateCommand(state, 'src-01', { priority: 'critical', priorityReason: 'اولویت بالا' }).ok).toBe(true)
    const bulk = bulkQueueActionCommand(state, {
      sourceIds: ['src-01', 'non-existent-id'],
      action: 'defer',
      deferredUntil: '2027-02-01',
      deferralReason: 'تست گروهی',
    })
    expect(bulk.ok).toBe(true)
    expect(bulk.data!.results[0].ok).toBe(true)
    expect(bulk.data!.results[1].ok).toBe(false)

    // External persona sees nothing
    sim.switchPersona('cnt-04')
    expect(selectSourceReviewQueue(state.world, sim.getActiveContext()).items.length).toBe(0)
    expect(selectSourceMonitoring(state.world, sim.getActiveContext()).findings.length).toBe(0)
  })
})

describe('FP-06B Deterministic Large-List Scalability Benchmarks (test-only synthetic fixtures)', () => {
  function generateSyntheticCorpus(count: number) {
    const searchEntries: SearchableSourceIndexEntry[] = []
    const dupEntries: DuplicateCandidateSource[] = []
    for (let i = 0; i < count; i += 1) {
      const code = `SYN-${String(i).padStart(5, '0')}`
      const title = `منبع آماری انرژی و اقتصاد شماره ${i}`
      const acronym = i % 50 === 0 ? `ACR${Math.floor(i / 50)}` : ''
      const corpusNorm = `${code.toLowerCase()} ${title} ${acronym.toLowerCase()} بانک مرکزی ایران`
      searchEntries.push({
        sourceId: `syn-${i}`,
        codeNorm: code.toLowerCase(),
        titleNorm: title,
        originalTitleNorm: '',
        acronymNorm: acronym.toLowerCase(),
        altTitlesNorm: [],
        publisherNorm: 'بانک مرکزی ایران',
        platformNorm: '',
        subjectsNorm: 'انرژی اقتصاد',
        keywordsNorm: '',
        fieldsAndVarsNorm: 'capacity value year',
        geoNorm: 'ایران',
        hostNorm: 'example.test',
        descNorm: '',
        corpusNorm,
      })
      dupEntries.push({
        id: `syn-${i}`,
        code,
        name: i < 20 && i % 2 === 1 ? `همپوشان انرژی ${Math.floor(i / 2)}` : i < 20 ? `همپوشان انرژی ${Math.floor(i / 2)}` : title,
        originalTitle: null,
        alternateTitles: [],
        acronym: i < 40 ? `DUP${Math.floor(i / 2)}` : null,
        publisherId: `pub-${i % 8}`,
        externalIds: i < 30 ? [`EXT-${Math.floor(i / 2)}`] : [],
        locators: [`https://example.test/dataset/${i}`],
      })
    }
    return { searchEntries, dupEntries }
  }

  for (const size of [1000, 10000, 50000]) {
    it(`scans search + blocked duplicate candidates efficiently for ${size.toLocaleString()} sources`, () => {
      const { searchEntries, dupEntries } = generateSyntheticCorpus(size)
      const t0 = performance.now()
      let hits = 0
      for (const e of searchEntries) {
        if (scoreSourceEntry(e, 'انرژی 42') > 0) hits += 1
      }
      const searchMs = performance.now() - t0

      const t1 = performance.now()
      const cands = generateDuplicateCandidatesIndexed(dupEntries, 60, 25)
      const dupMs = performance.now() - t1

      expect(hits).toBeGreaterThan(0)
      expect(cands.length).toBeGreaterThan(0)
      expect(searchMs).toBeLessThan(1500)
      expect(dupMs).toBeLessThan(2000)
      // Emit structured benchmark line for final engineering report
      console.info(`[FP-06B BENCHMARK] N=${size} | search=${searchMs.toFixed(1)}ms (hits=${hits}) | blockedDup=${dupMs.toFixed(1)}ms (cands=${cands.length})`)
    })
  }

  it('builds comparison matrix cleanly via pure engine', () => {
    const sim = new PreviewSimulationEngine()
    const w = sim.getState().world
    const s1 = w.sources.find((s) => s.id === 'src-01')!
    const s5 = w.sources.find((s) => s.id === 'src-05')!
    const res = buildComparisonMatrix([
      {
        source: s1, meta: w.sourceMeta.find((m) => m.sourceId === 'src-01'),
        publisherName: 'P1', platformNames: [], methods: [], acquisitionStatus: 'never_acquired', latestAssessment: null, linkedAssetCount: 0,
      },
      {
        source: s5, meta: w.sourceMeta.find((m) => m.sourceId === 'src-05'),
        publisherName: 'P2', platformNames: [], methods: [], acquisitionStatus: 'never_acquired', latestAssessment: null, linkedAssetCount: 0,
      },
    ])
    expect(res.rows.length).toBeGreaterThan(10)
    expect(res.temporalBars['src-05'].hasKnownGaps).toBe(true)
  })
})
