import type {
  AcceptanceStatus,
  CustomerRequest,
  DataAsset,
  FreshnessStatus,
  MeasurementResult,
  Project,
  QualityStatus,
  ScheduleStatus,
  SimulationWorld,
} from '../domain/types'
import type { ActivePersonaContext } from '../permissions/access'
import { canViewAsset, canViewProject, canViewRequest, canViewWorkspace } from '../permissions/access'

/* ── 7 Independent Measurements (never conflated, explicit 'unavailable') ── */

export function computeExecutionProgress(
  world: SimulationWorld,
  projectId: string,
): MeasurementResult<number> {
  const tasks = world.tasks.filter((t) => t.projectId === projectId && t.status !== 'cancelled')
  if (tasks.length === 0) {
    return { status: 'unavailable', reason: 'no_active_tasks' }
  }
  const totalWeight = tasks.reduce((acc, t) => acc + Math.max(t.weight, 1), 0)
  if (totalWeight <= 0) {
    return { status: 'unavailable', reason: 'zero_total_weight' }
  }
  const completedWeight = tasks
    .filter((t) => t.status === 'completed')
    .reduce((acc, t) => acc + Math.max(t.weight, 1), 0)
  return { status: 'available', value: Math.round((completedWeight / totalWeight) * 100) }
}

export function computeRequirementsCoverage(
  world: SimulationWorld,
  requirementIds: string[],
): MeasurementResult<number> {
  if (requirementIds.length === 0) {
    return { status: 'unavailable', reason: 'no_requirements_defined' }
  }
  const reqSet = new Set(requirementIds)
  const elements = world.informationElements.filter((el) => reqSet.has(el.requirementId))
  if (elements.length === 0) {
    return { status: 'unavailable', reason: 'no_information_elements' }
  }
  const reviewed = elements.filter((el) => el.coverageState !== 'unreviewed')
  if (reviewed.length === 0) {
    return { status: 'unavailable', reason: 'requirements_unreviewed' }
  }
  const score = elements.reduce((acc, el) => {
    if (el.coverageState === 'full') return acc + 1
    if (el.coverageState === 'partial') return acc + 0.5
    return acc
  }, 0)
  return { status: 'available', value: Math.round((score / elements.length) * 100) }
}

export function computeDeliveryReadiness(
  world: SimulationWorld,
  projectId: string,
): MeasurementResult<'ready' | 'not_ready'> {
  const project = world.projects.find((p) => p.id === projectId)
  if (!project) return { status: 'unavailable', reason: 'project_not_found' }
  if (project.assetIds.length === 0) return { status: 'unavailable', reason: 'no_project_assets' }

  const assets = world.assets.filter((a) => project.assetIds.includes(a.id))
  const hasQualityEval = assets.some((a) =>
    world.qualityEvaluations.some((ev) => ev.assetId === a.id && ev.assetVersionId === a.latestVersionId),
  )
  if (!hasQualityEval) {
    return { status: 'unavailable', reason: 'missing_quality_evidence' }
  }
  const allApproved = assets.every(
    (a) => a.qualityStatus === 'passed' && a.freshnessStatus !== 'stale' && a.metadataComplete,
  )
  return { status: 'available', value: allApproved ? 'ready' : 'not_ready' }
}

export function computeCustomerAcceptance(
  world: SimulationWorld,
  projectId: string,
): MeasurementResult<AcceptanceStatus> {
  const project = world.projects.find((p) => p.id === projectId)
  if (!project) return { status: 'unavailable', reason: 'project_not_found' }
  if (project.customerOrgId === null) {
    return { status: 'unavailable', reason: 'internal_project_no_customer' }
  }
  const deliveries = world.deliveries.filter((d) => d.projectId === projectId)
  if (deliveries.length === 0) {
    return { status: 'available', value: 'awaiting' }
  }
  const latestDel = [...deliveries].sort((a, b) => (a.deliveredAt < b.deliveredAt ? 1 : -1))[0]
  const latestAcc = world.acceptances
    .filter((a) => a.deliveryId === latestDel.id)
    .sort((a, b) => (a.decidedAt < b.decidedAt ? 1 : -1))[0]
  if (!latestAcc) return { status: 'available', value: 'awaiting' }
  return { status: 'available', value: latestAcc.decision }
}

export function computeScheduleStatus(
  world: SimulationWorld,
  projectId: string,
): MeasurementResult<ScheduleStatus> {
  const project = world.projects.find((p) => p.id === projectId)
  if (!project) return { status: 'unavailable', reason: 'project_not_found' }
  if (!project.targetEndAt) return { status: 'unavailable', reason: 'no_target_end_date' }
  if (project.executionStatus === 'completed') return { status: 'available', value: 'completed' }
  const overdueTasks = world.tasks.filter(
    (t) =>
      t.projectId === projectId &&
      t.status !== 'completed' &&
      t.status !== 'cancelled' &&
      t.dueAt !== null &&
      t.dueAt < world.simulationNow,
  )
  if (project.targetEndAt < world.simulationNow || overdueTasks.length >= 2) {
    return { status: 'available', value: 'delayed' }
  }
  if (overdueTasks.length === 1) {
    return { status: 'available', value: 'at_risk' }
  }
  return { status: 'available', value: 'on_track' }
}

export function computeDataFreshness(
  world: SimulationWorld,
  assetId: string,
): MeasurementResult<FreshnessStatus> {
  const asset = world.assets.find((a) => a.id === assetId)
  if (!asset) return { status: 'unavailable', reason: 'asset_not_found' }
  if (asset.expectedCadenceDays === null) {
    return { status: 'unavailable', reason: 'no_expected_cadence' }
  }
  const latestVer = world.assetVersions.find((v) => v.id === asset.latestVersionId)
  if (!latestVer) return { status: 'unavailable', reason: 'missing_latest_version' }
  const ageDays = Math.floor(
    (new Date(world.simulationNow).getTime() - new Date(latestVer.producedAt).getTime()) /
      (1000 * 60 * 60 * 24),
  )
  if (ageDays <= asset.expectedCadenceDays) return { status: 'available', value: 'fresh' }
  if (ageDays <= asset.expectedCadenceDays * 2) return { status: 'available', value: 'aging' }
  return { status: 'available', value: 'stale' }
}

export function computeDataQuality(
  world: SimulationWorld,
  assetId: string,
): MeasurementResult<QualityStatus> {
  const asset = world.assets.find((a) => a.id === assetId)
  if (!asset) return { status: 'unavailable', reason: 'asset_not_found' }
  const latestEval = world.qualityEvaluations
    .filter((ev) => ev.assetId === assetId && ev.assetVersionId === asset.latestVersionId)
    .sort((a, b) => (a.evaluatedAt < b.evaluatedAt ? 1 : -1))[0]
  if (!latestEval) {
    return { status: 'unavailable', reason: 'no_evaluation_for_latest_version' }
  }
  return { status: 'available', value: latestEval.status }
}

/* ── Scoped Selectors ── */

export function selectVisibleWorkspaces(world: SimulationWorld, ctx: ActivePersonaContext) {
  return world.workspaces.filter((ws) => canViewWorkspace(ctx, ws))
}

export function selectVisibleProjects(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
  workspaceId?: string,
): Project[] {
  return world.projects.filter(
    (p) => (!workspaceId || p.workspaceId === workspaceId) && canViewProject(ctx, p),
  )
}

export function selectVisibleAssets(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
  opts?: { projectId?: string; q?: string },
): DataAsset[] {
  const q = (opts?.q ?? '').trim().toLowerCase()
  return world.assets.filter((a) => {
    if (!canViewAsset(ctx, a)) return false
    if (opts?.projectId && !a.projectIds.includes(opts.projectId)) return false
    if (q) {
      return (
        a.name.toLowerCase().includes(q) ||
        a.description.toLowerCase().includes(q) ||
        a.modality.toLowerCase().includes(q)
      )
    }
    return true
  })
}

export function selectVisibleRequests(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
): CustomerRequest[] {
  return world.requests.filter((r) => canViewRequest(ctx, r))
}

export function selectProjectMeasurements(world: SimulationWorld, projectId: string) {
  const project = world.projects.find((p) => p.id === projectId)
  return {
    executionProgress: computeExecutionProgress(world, projectId),
    requirementsCoverage: computeRequirementsCoverage(world, project?.requirementIds ?? []),
    deliveryReadiness: computeDeliveryReadiness(world, projectId),
    customerAcceptance: computeCustomerAcceptance(world, projectId),
    scheduleStatus: computeScheduleStatus(world, projectId),
  }
}
