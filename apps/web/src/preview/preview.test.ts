import { describe, expect, it } from 'vitest'
import { isPreviewMode } from '../shared/runtime'
import {
  createProjectCommand,
  recordAcceptanceCommand,
  resetWorldCommand,
  updateTaskStatusCommand,
} from './commands'
import { PreviewSimulationEngine } from './engine'
import {
  EXPECTED_COUNTS,
  EXPECTED_MODALITY_COUNTS,
  EXPECTED_RESOLUTION_COUNTS,
  validateSimulationWorld,
} from './validation/integrity'
import {
  clearPreviewSnapshot,
  loadPreviewSnapshot,
  PREVIEW_STORAGE_KEY,
  savePreviewSnapshot,
} from './persistence'
import {
  canMutateProject,
  canViewProject,
  projectCustomerPortal,
  resolveActivePersona,
} from './permissions/access'
import {
  computeCustomerAcceptance,
  computeDataFreshness,
  computeDataQuality,
  computeDeliveryReadiness,
  computeExecutionProgress,
  computeRequirementsCoverage,
  computeScheduleStatus,
  selectVisibleAssets,
  selectVisibleProjects,
  selectVisibleRequests,
} from './selectors'
import { SCENARIO_CATALOG } from './scenarios'
import { createSeedWorld } from './seed/world'

function createMemoryStorage() {
  const map = new Map<string, string>()
  return {
    getItem: (key: string) => map.get(key) ?? null,
    setItem: (key: string, value: string) => {
      map.set(key, value)
    },
    removeItem: (key: string) => {
      map.delete(key)
    },
  }
}

describe('Preview seed world integrity & exact counts', () => {
  it('passes full structural, referential, temporal, and DAG integrity validation', () => {
    const world = createSeedWorld()
    const report = validateSimulationWorld(world)
    expect(report.errors).toEqual([])
    expect(report.valid).toBe(true)
    expect(report.counts.internalUsers).toBe(EXPECTED_COUNTS.internalUsers)
    expect(report.counts.teams).toBe(EXPECTED_COUNTS.teams)
    expect(report.counts.customerOrganizations).toBe(EXPECTED_COUNTS.customerOrganizations)
    expect(report.counts.customerContacts).toBeGreaterThanOrEqual(10)
    expect(report.counts.projects).toBe(EXPECTED_COUNTS.projects)
    expect(report.counts.assets).toBe(EXPECTED_COUNTS.assets)
    expect(report.counts.sources).toBe(EXPECTED_COUNTS.sources)
    expect(report.counts.requests).toBe(EXPECTED_COUNTS.requests)
    expect(report.counts.tasks).toBe(EXPECTED_COUNTS.tasks)
    expect(report.counts.products).toBe(EXPECTED_COUNTS.products)
  })

  it('matches exact modality distribution (12 modalities incl. aiUsage facet) and request resolutions', () => {
    const world = createSeedWorld()
    const report = validateSimulationWorld(world)
    expect(report.modalityBreakdown.tabular).toBe(EXPECTED_MODALITY_COUNTS.tabular)
    expect(report.modalityBreakdown.document).toBe(EXPECTED_MODALITY_COUNTS.document)
    expect(report.modalityBreakdown.geospatial).toBe(EXPECTED_MODALITY_COUNTS.geospatial)
    expect(report.modalityBreakdown.audio).toBe(EXPECTED_MODALITY_COUNTS.audio)
    expect(report.modalityBreakdown.image + report.modalityBreakdown.video).toBe(
      EXPECTED_MODALITY_COUNTS.images_and_video,
    )
    expect(report.modalityBreakdown.time_series).toBe(EXPECTED_MODALITY_COUNTS.time_series)
    expect(report.modalityBreakdown.graph).toBe(EXPECTED_MODALITY_COUNTS.graph)
    expect(
      report.modalityBreakdown.streaming +
        report.modalityBreakdown.semi_structured +
        report.modalityBreakdown.web,
    ).toBe(EXPECTED_MODALITY_COUNTS.other)
    expect(report.resolutionBreakdown).toEqual(EXPECTED_RESOLUTION_COUNTS)
    expect(world.assets.some((a) => a.aiUsage !== null)).toBe(true)
  })

  it('is strictly deterministic across repeated calls and contains no placeholder names', () => {
    const a = createSeedWorld()
    const b = createSeedWorld()
    expect(JSON.stringify(a)).toBe(JSON.stringify(b))

    const serialized = JSON.stringify(a)
    expect(serialized).not.toMatch(/Test User|Demo User|Lorem ipsum|فعالیت شماره/i)
    expect(serialized).not.toContain('داتاریس')
  })
})

describe('All 8 connected business scenarios (A–H)', () => {
  it('connects Scenarios A, B, C, D, E, F, G, and H with real shared IDs', () => {
    const world = createSeedWorld()

    // Scenario A: Complete reuse without new acquisition project
    const reqA = world.requests.find((r) => r.id === 'req-01')!
    expect(reqA.supplyResolution).toBe('complete_reuse')
    expect(reqA.linkedProjectId).toBeNull()
    expect(reqA.linkedAssetIds).toContain('asset-01')
    expect(world.deliveries.find((d) => d.id === 'del-a-01')?.projectId).toBeNull()

    // Scenario B: Partial reuse with DataGap & gap tasks
    const reqB = world.requests.find((r) => r.id === 'req-06')!
    expect(reqB.supplyResolution).toBe('partial_reuse')
    expect(reqB.linkedAssetIds).toContain('asset-02')
    const gapB = world.dataGaps.find((g) => g.linkedTaskIds.includes('tsk-003'))
    expect(gapB).toBeDefined()

    // Scenario C: Internal audio project with no customer
    const projC = world.projects.find((p) => p.id === 'proj-07')!
    expect(projC.customerOrgId).toBeNull()
    expect(world.assets.filter((a) => a.modality === 'audio' && a.projectIds.includes('proj-07')).length).toBe(8)

    // Scenario D: Stale commodity price asset
    const reqD = world.requests.find((r) => r.id === 'req-20')!
    expect(reqD.supplyResolution).toBe('refresh_stale')
    expect(world.assets.find((a) => a.id === 'asset-05')?.freshnessStatus).toBe('stale')

    // Scenario E: Quality rejection -> issue -> remediation -> passing version
    expect(world.assetVersions.find((v) => v.id === 'ver-q-rej')?.status).toBe('rejected')
    expect(world.qualityEvaluations.find((e) => e.id === 'qev-rej-01')?.status).toBe('failed')
    expect(world.qualityEvaluations.find((e) => e.id === 'qev-pass-01')?.status).toBe('passed')
    expect(world.qualityIssues.find((q) => q.id === 'qi-01')?.resolvedByVersionId).toBe('ver-q-fixed')

    // Scenario F: Partial delivery -> rework -> revised delivery
    const del1 = world.deliveries.find((d) => d.id === 'del-rev-1')!
    const del2 = world.deliveries.find((d) => d.id === 'del-rev-2')!
    expect(del1.status).toBe('partial_accepted')
    expect(del2.supersedesDeliveryId).toBe('del-rev-1')

    // Scenario G: Source schema drift linked to run, pipeline, 2 assets, and 1 product
    const driftSrc = world.sources.find((s) => s.id === 'src-drift-01')!
    expect(driftSrc.status).toBe('schema_changed')
    expect(world.lineageEdges.some((e) => e.fromId === 'src-drift-01' && e.toId === 'acq-drift-01')).toBe(true)
    expect(world.pipelines.find((p) => p.id === 'pipe-drift-01')?.outputAssetIds.length).toBe(2)
    expect(world.products.find((p) => p.id === 'prd-04')?.status).toBe('needs_remediation')

    // Scenario H: Shared asset feeding isolated Customer A & Customer B products
    const shared = world.assets.find((a) => a.id === 'asset-shared-01')!
    expect(shared.projectIds).toContain('proj-03')
    expect(shared.projectIds).toContain('proj-01')
    expect(world.products.find((p) => p.id === 'prd-02')?.authorizedCustomerOrgIds).toEqual(['cust-a'])
    expect(world.products.find((p) => p.id === 'prd-03')?.authorizedCustomerOrgIds).toEqual(['cust-b'])
  })
})

describe('Persona isolation & explicit external allowlist projections', () => {
  it('isolates Customer A from Customer B and strips all internal fields', () => {
    const world = createSeedWorld()
    const ctxA = resolveActivePersona(world, 'cnt-01')
    const ctxB = resolveActivePersona(world, 'cnt-03')

    const portalA = projectCustomerPortal(world, ctxA)!
    const portalB = projectCustomerPortal(world, ctxB)!
    expect(portalA.customerOrgId).toBe('cust-a')
    expect(portalB.customerOrgId).toBe('cust-b')

    const jsonA = JSON.stringify(portalA)
    const jsonB = JSON.stringify(portalB)

    // Customer A must NEVER see Customer B's name, internal notes, storage paths, or internal cost estimates
    expect(jsonA).not.toContain('پژوهشکده توسعه صنعتی آریا')
    expect(jsonA).not.toContain('یادداشت داخلی')
    expect(jsonA).not.toContain('/preserved/')
    expect(jsonA).not.toContain('internalCostEstimate')
    expect(jsonB).not.toContain('شرکت پایش انرژی سپهر')
    expect(jsonB).not.toContain('یادداشت داخلی')
  })

  it('enforces limited project access, read-only viewer, and inactive member restrictions', () => {
    const world = createSeedWorld()
    const limited = resolveActivePersona(world, 'usr-19')
    expect(selectVisibleProjects(world, limited).map((p) => p.id)).toEqual(['proj-02'])
    expect(canViewProject(limited, world.projects.find((p) => p.id === 'proj-07')!)).toBe(false)

    const viewer = resolveActivePersona(world, 'usr-27')
    expect(canMutateProject(viewer, world.projects[0])).toBe(false)

    const inactive = resolveActivePersona(world, 'usr-30')
    expect(selectVisibleProjects(world, inactive)).toEqual([])
    expect(selectVisibleAssets(world, inactive)).toEqual([])
    expect(selectVisibleRequests(world, inactive)).toEqual([])
  })
})

describe('7 independent measurement calculators', () => {
  it('separates progress, schedule, coverage, readiness, acceptance, freshness, and quality', () => {
    const world = createSeedWorld()

    // Delayed project has high execution progress but delayed schedule!
    const progress = computeExecutionProgress(world, 'proj-08')
    const schedule = computeScheduleStatus(world, 'proj-08')
    expect(progress.status).toBe('available')
    if (progress.status === 'available') expect(progress.value).toBeGreaterThan(75)
    expect(schedule).toEqual({ status: 'available', value: 'delayed' })

    // Internal project has no customer acceptance -> unavailable (not fake accepted!)
    expect(computeCustomerAcceptance(world, 'proj-07').status).toBe('unavailable')

    // Stale asset freshness
    expect(computeDataFreshness(world, 'asset-05')).toEqual({ status: 'available', value: 'stale' })

    // Unassessed asset quality -> unavailable
    const unassessed = world.assets.find((a) => !world.qualityEvaluations.some((e) => e.assetId === a.id))!
    expect(computeDataQuality(world, unassessed.id).status).toBe('unavailable')

    // Missing coverage returns unavailable when unreviewed
    expect(computeRequirementsCoverage(world, []).status).toBe('unavailable')
    expect(computeDeliveryReadiness(world, 'proj-12').status).toBe('unavailable')
  })
})

describe('Simulation engine, commands, scenarios, and persistence', () => {
  it('supports all 22 scenarios, persona switching, reset, and rejects invalid mutations', () => {
    expect(SCENARIO_CATALOG.length).toBe(22)
    const engine = new PreviewSimulationEngine()

    engine.switchScenario('new_organization')
    expect(engine.getScopedProjects()).toEqual([])
    expect(engine.getScopedAssets()).toEqual([])

    engine.switchScenario('empty_inventory')
    expect(engine.getScopedProjects().length).toBe(12)
    expect(engine.getScopedAssets()).toEqual([])

    engine.switchScenario('customer_a')
    expect(engine.getActiveContext().isExternal).toBe(true)
    expect(engine.getCustomerPortalView()?.customerOrgId).toBe('cust-a')

    engine.reset()
    expect(engine.getState().activeScenario).toBe('default')
    expect(engine.getScopedProjects().length).toBe(12)

    // Command guardrails
    const st = resetWorldCommand()
    st.activePersonaUserId = 'usr-27' // Read-only viewer
    const denied = createProjectCommand(st, 'ws-core', { name: 'پروژه تستی' })
    expect(denied.ok).toBe(false)
    expect(denied.status).toBe(403)

    // Valid & invalid task transition
    st.activePersonaUserId = 'usr-01'
    const invalidTask = updateTaskStatusCommand(st, 'tsk-001', 'in_review')
    expect(invalidTask.ok).toBe(false)
    expect(invalidTask.status).toBe(422)

    const validTask = updateTaskStatusCommand(st, 'tsk-014', 'ready')
    expect(validTask.ok).toBe(true)
    expect(validTask.state.dirty).toBe(true)

    // Customer acceptance allowed only for own org approver
    st.activePersonaUserId = 'cnt-04' // Consumer without approve permission
    const noApprove = recordAcceptanceCommand(st, 'del-b-01', 'accepted', 'ok')
    expect(noApprove.ok).toBe(false)
    expect(noApprove.status).toBe(403)
  })

  it('safely persists, restores, and recovers from corrupt or outdated snapshots', () => {
    const storage = createMemoryStorage()
    const st = resetWorldCommand()
    expect(savePreviewSnapshot(st, storage)).toBe(true)
    const restored = loadPreviewSnapshot(storage)
    expect(restored?.world.projects.length).toBe(12)

    // Corrupt JSON
    storage.setItem(PREVIEW_STORAGE_KEY, '{broken json')
    expect(loadPreviewSnapshot(storage)).toBeNull()
    expect(storage.getItem(PREVIEW_STORAGE_KEY)).toBeNull()

    // Schema mismatch
    storage.setItem(PREVIEW_STORAGE_KEY, JSON.stringify({ schemaVersion: 99 }))
    expect(loadPreviewSnapshot(storage)).toBeNull()
    clearPreviewSnapshot(storage)
  })

  it('keeps preview mode disabled by default in connected runtime', () => {
    expect(isPreviewMode()).toBe(false)
  })
})
