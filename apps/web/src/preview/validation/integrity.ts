import type { ExperienceProfileId, PersonaId, PrimaryModality, SimulationWorld, SupplyResolution } from '../domain/types'

export const EXPECTED_COUNTS = {
  internalUsers: 30,
  teams: 6,
  customerOrganizations: 5,
  projects: 12,
  assets: 80,
  sources: 45,
  requests: 25,
  tasks: 240,
  products: 18,
} as const

export const EXPECTED_MODALITY_COUNTS: Record<string, number> = {
  tabular: 27,
  document: 15,
  geospatial: 12,
  audio: 8,
  images_and_video: 6,
  time_series: 5,
  graph: 4,
  other: 3,
}

export const EXPECTED_RESOLUTION_COUNTS: Record<SupplyResolution, number> = {
  complete_reuse: 5,
  partial_reuse: 6,
  new_acquisition: 5,
  transform_existing: 3,
  refresh_stale: 2,
  needs_clarification: 2,
  currently_infeasible: 2,
}

const ALL_PERSONAS: PersonaId[] = [
  'R01', 'R02', 'R03', 'R04', 'R05', 'R06', 'R07', 'R08', 'R09',
  'R10', 'R11', 'R12', 'R13', 'R14', 'R15', 'R16', 'R17',
]

const ALL_PROFILES: ExperienceProfileId[] = ['E01', 'E02', 'E03', 'E04', 'E05', 'E06', 'E07']

export interface IntegrityReport {
  valid: boolean
  errors: string[]
  counts: {
    organizations: number
    internalUsers: number
    teams: number
    customerOrganizations: number
    customerContacts: number
    projects: number
    assets: number
    sources: number
    publishers: number
    requests: number
    requirements: number
    tasks: number
    products: number
    deliveries: number
    acceptances: number
    assetVersions: number
    dataFiles: number
    qualityEvaluations: number
    qualityIssues: number
    lineageEdges: number
    messages: number
    internalNotes: number
  }
  modalityBreakdown: Record<PrimaryModality, number>
  resolutionBreakdown: Record<SupplyResolution, number>
}

function assertUniqueIds(label: string, items: { id: string }[], errors: string[]) {
  const seen = new Set<string>()
  for (const item of items) {
    if (!item.id || seen.has(item.id)) {
      errors.push(`Duplicate or empty ID in ${label}: ${item.id}`)
    }
    seen.add(item.id)
  }
}

function hasTaskCycle(tasks: SimulationWorld['tasks']): boolean {
  const byId = new Map(tasks.map((t) => [t.id, t]))
  const visiting = new Set<string>()
  const visited = new Set<string>()

  const visit = (id: string): boolean => {
    if (visiting.has(id)) return true
    if (visited.has(id)) return false
    visiting.add(id)
    const node = byId.get(id)
    if (node) {
      for (const dep of node.dependsOnTaskIds) {
        if (visit(dep)) return true
      }
    }
    visiting.delete(id)
    visited.add(id)
    return false
  }

  for (const task of tasks) {
    if (visit(task.id)) return true
  }
  return false
}

export function validateSimulationWorld(world: SimulationWorld): IntegrityReport {
  const errors: string[] = []

  // Exact counts
  if (world.internalUsers.length !== EXPECTED_COUNTS.internalUsers) {
    errors.push(`Expected ${EXPECTED_COUNTS.internalUsers} internal users, got ${world.internalUsers.length}`)
  }
  if (world.teams.length !== EXPECTED_COUNTS.teams) {
    errors.push(`Expected ${EXPECTED_COUNTS.teams} teams, got ${world.teams.length}`)
  }
  if (world.customerOrganizations.length !== EXPECTED_COUNTS.customerOrganizations) {
    errors.push(`Expected ${EXPECTED_COUNTS.customerOrganizations} customers, got ${world.customerOrganizations.length}`)
  }
  if (world.projects.length !== EXPECTED_COUNTS.projects) {
    errors.push(`Expected ${EXPECTED_COUNTS.projects} projects, got ${world.projects.length}`)
  }
  if (world.assets.length !== EXPECTED_COUNTS.assets) {
    errors.push(`Expected ${EXPECTED_COUNTS.assets} assets, got ${world.assets.length}`)
  }
  if (world.sources.length !== EXPECTED_COUNTS.sources) {
    errors.push(`Expected ${EXPECTED_COUNTS.sources} sources, got ${world.sources.length}`)
  }
  if (world.requests.length !== EXPECTED_COUNTS.requests) {
    errors.push(`Expected ${EXPECTED_COUNTS.requests} requests, got ${world.requests.length}`)
  }
  if (world.tasks.length !== EXPECTED_COUNTS.tasks) {
    errors.push(`Expected ${EXPECTED_COUNTS.tasks} tasks, got ${world.tasks.length}`)
  }
  if (world.products.length !== EXPECTED_COUNTS.products) {
    errors.push(`Expected ${EXPECTED_COUNTS.products} products, got ${world.products.length}`)
  }

  // Minimum 2 external contacts per customer org
  for (const cust of world.customerOrganizations) {
    const contacts = world.customerContacts.filter((c) => c.customerOrgId === cust.id)
    if (contacts.length < 2) {
      errors.push(`Customer ${cust.id} has fewer than 2 contacts`)
    }
  }

  // Unique IDs across collections
  assertUniqueIds('workspaces', world.workspaces, errors)
  assertUniqueIds('teams', world.teams, errors)
  assertUniqueIds('internalUsers', world.internalUsers, errors)
  assertUniqueIds('customerOrganizations', world.customerOrganizations, errors)
  assertUniqueIds('customerContacts', world.customerContacts, errors)
  assertUniqueIds('projects', world.projects, errors)
  assertUniqueIds('tasks', world.tasks, errors)
  assertUniqueIds('publishers', world.publishers, errors)
  assertUniqueIds('sources', world.sources, errors)
  assertUniqueIds('assets', world.assets, errors)
  assertUniqueIds('assetVersions', world.assetVersions, errors)
  assertUniqueIds('dataFiles', world.dataFiles, errors)
  assertUniqueIds('requests', world.requests, errors)
  assertUniqueIds('products', world.products, errors)
  assertUniqueIds('deliveries', world.deliveries, errors)
  assertUniqueIds('acceptances', world.acceptances, errors)

  // Modality breakdown
  const modalityBreakdown: Record<PrimaryModality, number> = {
    tabular: 0,
    document: 0,
    geospatial: 0,
    audio: 0,
    image: 0,
    video: 0,
    time_series: 0,
    graph: 0,
    streaming: 0,
    semi_structured: 0,
    web: 0,
  }
  for (const asset of world.assets) {
    modalityBreakdown[asset.modality] += 1
  }
  const imagesAndVideo = modalityBreakdown.image + modalityBreakdown.video
  const other = modalityBreakdown.streaming + modalityBreakdown.semi_structured + modalityBreakdown.web
  if (modalityBreakdown.tabular !== EXPECTED_MODALITY_COUNTS.tabular) errors.push(`tabular mismatch: ${modalityBreakdown.tabular}`)
  if (modalityBreakdown.document !== EXPECTED_MODALITY_COUNTS.document) errors.push(`document mismatch: ${modalityBreakdown.document}`)
  if (modalityBreakdown.geospatial !== EXPECTED_MODALITY_COUNTS.geospatial) errors.push(`geospatial mismatch: ${modalityBreakdown.geospatial}`)
  if (modalityBreakdown.audio !== EXPECTED_MODALITY_COUNTS.audio) errors.push(`audio mismatch: ${modalityBreakdown.audio}`)
  if (imagesAndVideo !== EXPECTED_MODALITY_COUNTS.images_and_video) errors.push(`images_and_video mismatch: ${imagesAndVideo}`)
  if (modalityBreakdown.time_series !== EXPECTED_MODALITY_COUNTS.time_series) errors.push(`time_series mismatch: ${modalityBreakdown.time_series}`)
  if (modalityBreakdown.graph !== EXPECTED_MODALITY_COUNTS.graph) errors.push(`graph mismatch: ${modalityBreakdown.graph}`)
  if (other !== EXPECTED_MODALITY_COUNTS.other) errors.push(`other mismatch: ${other}`)

  // Request supply resolution breakdown
  const resolutionBreakdown: Record<SupplyResolution, number> = {
    complete_reuse: 0,
    partial_reuse: 0,
    new_acquisition: 0,
    transform_existing: 0,
    refresh_stale: 0,
    needs_clarification: 0,
    currently_infeasible: 0,
  }
  for (const req of world.requests) {
    resolutionBreakdown[req.supplyResolution] += 1
  }
  for (const [key, expected] of Object.entries(EXPECTED_RESOLUTION_COUNTS)) {
    const actual = resolutionBreakdown[key as SupplyResolution]
    if (actual !== expected) {
      errors.push(`request resolution ${key} mismatch: expected ${expected}, got ${actual}`)
    }
  }

  // Personas & Experience Profiles coverage
  const seenPersonas = new Set<PersonaId>()
  const seenProfiles = new Set<ExperienceProfileId>()
  for (const u of world.internalUsers) {
    u.personas.forEach((p) => seenPersonas.add(p))
    seenProfiles.add(u.experienceProfile)
  }
  for (const c of world.customerContacts) {
    seenPersonas.add(c.persona)
    seenProfiles.add('E07')
  }
  for (const p of ALL_PERSONAS) {
    if (!seenPersonas.has(p)) errors.push(`Missing persona coverage: ${p}`)
  }
  for (const ep of ALL_PROFILES) {
    if (!seenProfiles.has(ep)) errors.push(`Missing experience profile coverage: ${ep}`)
  }

  // Referential integrity sets
  const sourceIds = new Set(world.sources.map((s) => s.id))
  const projectIds = new Set(world.projects.map((p) => p.id))
  const assetIds = new Set(world.assets.map((a) => a.id))
  const versionMap = new Map(world.assetVersions.map((v) => [v.id, v]))
  const taskIds = new Set(world.tasks.map((t) => t.id))
  const deliveryMap = new Map(world.deliveries.map((d) => [d.id, d]))
  const userIds = new Set(world.internalUsers.map((u) => u.id))
  const contactIds = new Set(world.customerContacts.map((c) => c.id))
  const sourceMap = new Map(world.sources.map((s) => [s.id, s]))

  for (const asset of world.assets) {
    if (!versionMap.has(asset.latestVersionId)) errors.push(`Broken latestVersionId on ${asset.id}`)
    for (const sId of asset.sourceIds) {
      if (!sourceIds.has(sId)) errors.push(`Broken source ref ${sId} on asset ${asset.id}`)
    }
    for (const pId of asset.projectIds) {
      if (!projectIds.has(pId)) errors.push(`Broken project ref ${pId} on asset ${asset.id}`)
    }
  }

  for (const task of world.tasks) {
    if (!projectIds.has(task.projectId)) errors.push(`Broken projectId ${task.projectId} on task ${task.id}`)
    for (const dep of task.dependsOnTaskIds) {
      if (!taskIds.has(dep)) errors.push(`Broken task dependency ${dep} on task ${task.id}`)
    }
    for (const uid of task.assigneeIds) {
      if (!userIds.has(uid)) errors.push(`Broken assignee ${uid} on task ${task.id}`)
    }
  }

  if (hasTaskCycle(world.tasks)) {
    errors.push('Cycle detected in task dependencies DAG')
  }

  // Chronological sanity checks
  for (const run of world.acquisitionRuns) {
    const src = sourceMap.get(run.sourceId)
    if (!src) {
      errors.push(`Broken sourceId ${run.sourceId} on acquisitionRun ${run.id}`)
      continue
    }
    if (run.startedAt < src.createdAt) {
      errors.push(`Acquisition run ${run.id} started before source ${src.id} was created`)
    }
  }

  for (const ev of world.qualityEvaluations) {
    const ver = versionMap.get(ev.assetVersionId)
    if (!ver || ver.assetId !== ev.assetId) {
      errors.push(`Invalid quality evaluation version ref on ${ev.id}`)
    } else if (ev.evaluatedAt < ver.producedAt) {
      errors.push(`Quality evaluation ${ev.id} occurred before version ${ver.id} was produced`)
    }
  }

  for (const acc of world.acceptances) {
    const del = deliveryMap.get(acc.deliveryId)
    if (!del) {
      errors.push(`Broken deliveryId ${acc.deliveryId} on acceptance ${acc.id}`)
      continue
    }
    if (acc.decidedAt < del.deliveredAt) {
      errors.push(`Acceptance ${acc.id} decided before delivery ${del.id} occurred`)
    }
    if (!contactIds.has(acc.decidedByContactId)) {
      errors.push(`Broken contactId ${acc.decidedByContactId} on acceptance ${acc.id}`)
    }
  }

  for (const product of world.products) {
    for (const aId of product.assetIds) {
      if (!assetIds.has(aId)) errors.push(`Broken assetId ${aId} on product ${product.id}`)
    }
  }

  // FP-03 organization integrity checks
  assertUniqueIds('orgUnits', world.orgUnits, errors)
  assertUniqueIds('skills', world.skills, errors)
  assertUniqueIds('personSkills', world.personSkills, errors)
  assertUniqueIds('dataResponsibilities', world.dataResponsibilities, errors)
  assertUniqueIds('roleDefinitions', world.roleDefinitions, errors)
  assertUniqueIds('roleAssignments', world.roleAssignments, errors)
  assertUniqueIds('invitations', world.invitations, errors)
  assertUniqueIds('unavailableBlocks', world.unavailableBlocks, errors)
  assertUniqueIds('capacityAllocations', world.capacityAllocations, errors)

  const teamIds = new Set(world.teams.map((t) => t.id))
  const skillIds = new Set(world.skills.map((s) => s.id))
  const roleIds = new Set(world.roleDefinitions.map((r) => r.id))
  const productIds = new Set(world.products.map((p) => p.id))
  const pipelineIds = new Set(world.pipelines.map((p) => p.id))
  const unitIds = new Set(world.orgUnits.map((u) => u.id))

  // Org unit hierarchy cycle check
  const unitById = new Map(world.orgUnits.map((u) => [u.id, u]))
  for (const unit of world.orgUnits) {
    if (unit.parentUnitId && !unitIds.has(unit.parentUnitId)) {
      errors.push(`Broken parentUnitId ${unit.parentUnitId} on orgUnit ${unit.id}`)
    }
    const seen = new Set<string>()
    let cur: string | null = unit.id
    while (cur) {
      if (seen.has(cur)) {
        errors.push(`Cycle detected in orgUnits hierarchy involving ${unit.id}`)
        break
      }
      seen.add(cur)
      cur = unitById.get(cur)?.parentUnitId ?? null
    }
  }

  // Person reporting cycle check
  const profileByUserId = new Map(world.personProfiles.map((p) => [p.userId, p]))
  for (const prof of world.personProfiles) {
    if (!userIds.has(prof.userId)) {
      errors.push(`Broken userId ${prof.userId} on personProfile`)
    }
    if (prof.reportsToUserId && !userIds.has(prof.reportsToUserId)) {
      errors.push(`Broken reportsToUserId ${prof.reportsToUserId} on personProfile ${prof.userId}`)
    }
    const seen = new Set<string>()
    let cur: string | null = prof.userId
    while (cur) {
      if (seen.has(cur)) {
        errors.push(`Reporting line cycle detected involving ${prof.userId}`)
        break
      }
      seen.add(cur)
      cur = profileByUserId.get(cur)?.reportsToUserId ?? null
    }
  }

  // PersonSkill refs
  for (const ps of world.personSkills) {
    if (!userIds.has(ps.userId)) errors.push(`Broken userId ${ps.userId} on personSkill ${ps.id}`)
    if (!skillIds.has(ps.skillId)) errors.push(`Broken skillId ${ps.skillId} on personSkill ${ps.id}`)
  }

  // DataResponsibility refs
  for (const resp of world.dataResponsibilities) {
    if (resp.assigneeKind === 'user' && !userIds.has(resp.assigneeId)) {
      errors.push(`Broken assignee userId ${resp.assigneeId} on responsibility ${resp.id}`)
    }
    if (resp.assigneeKind === 'team' && !teamIds.has(resp.assigneeId)) {
      errors.push(`Broken assignee teamId ${resp.assigneeId} on responsibility ${resp.id}`)
    }
    if (resp.entityKind === 'asset' && !assetIds.has(resp.entityId)) {
      errors.push(`Broken asset entityId ${resp.entityId} on responsibility ${resp.id}`)
    } else if (resp.entityKind === 'source' && !sourceIds.has(resp.entityId)) {
      errors.push(`Broken source entityId ${resp.entityId} on responsibility ${resp.id}`)
    } else if (resp.entityKind === 'product' && !productIds.has(resp.entityId)) {
      errors.push(`Broken product entityId ${resp.entityId} on responsibility ${resp.id}`)
    } else if (resp.entityKind === 'pipeline' && !pipelineIds.has(resp.entityId)) {
      errors.push(`Broken pipeline entityId ${resp.entityId} on responsibility ${resp.id}`)
    }
  }

  // ScopedRoleAssignment refs
  for (const ra of world.roleAssignments) {
    if (!userIds.has(ra.userId)) errors.push(`Broken userId ${ra.userId} on roleAssignment ${ra.id}`)
    if (!roleIds.has(ra.roleId)) errors.push(`Broken roleId ${ra.roleId} on roleAssignment ${ra.id}`)
  }

  // FP-04 personal workspace integrity checks
  assertUniqueIds('inboxItems', world.inboxItems, errors)
  assertUniqueIds('decisionRequests', world.decisionRequests, errors)
  assertUniqueIds('notifications', world.notifications, errors)
  assertUniqueIds('collaborationEntries', world.collaborationEntries, errors)
  if (world.taskWorkflowMeta.length !== world.tasks.length) {
    errors.push(`taskWorkflowMeta count mismatch: expected ${world.tasks.length}, got ${world.taskWorkflowMeta.length}`)
  }
  const decisionIds = new Set(world.decisionRequests.map((d) => d.id))
  for (const inb of world.inboxItems) {
    if (inb.decisionId && !decisionIds.has(inb.decisionId)) {
      errors.push(`Broken decisionId ${inb.decisionId} on inboxItem ${inb.id}`)
    }
  }
  for (const col of world.collaborationEntries) {
    if (col.audience === 'external' && col.kind === 'internal_note') {
      errors.push(`Security invariant violated: internal_note ${col.id} marked external`)
    }
  }

  // FP-05A project management & WBS integrity checks
  assertUniqueIds('projectPhases', world.projectPhases, errors)
  assertUniqueIds('workPackages', world.workPackages, errors)
  assertUniqueIds('taskEntityReferences', world.taskEntityReferences, errors)
  if (world.projectMeta.length !== world.projects.length) {
    errors.push(`projectMeta count mismatch: expected ${world.projects.length}, got ${world.projectMeta.length}`)
  }
  if (world.taskProjectMeta.length !== world.tasks.length) {
    errors.push(`taskProjectMeta count mismatch: expected ${world.tasks.length}, got ${world.taskProjectMeta.length}`)
  }
  const phaseMap = new Map(world.projectPhases.map((p) => [p.id, p]))
  const wpMap = new Map(world.workPackages.map((w) => [w.id, w]))
  const tpmByTask = new Map(world.taskProjectMeta.map((m) => [m.taskId, m]))
  const taskById = new Map(world.tasks.map((t) => [t.id, t]))

  for (const wp of world.workPackages) {
    if (!projectIds.has(wp.projectId)) errors.push(`Broken projectId ${wp.projectId} on workPackage ${wp.id}`)
    if (wp.phaseId && !phaseMap.has(wp.phaseId)) {
      errors.push(`Broken phaseId ${wp.phaseId} on workPackage ${wp.id}`)
    }
  }
  for (const meta of world.taskProjectMeta) {
    const task = taskById.get(meta.taskId)
    if (!task) {
      errors.push(`Orphan taskProjectMeta for missing task ${meta.taskId}`)
      continue
    }
    if (meta.phaseId) {
      const ph = phaseMap.get(meta.phaseId)
      if (!ph || ph.projectId !== task.projectId) {
        errors.push(`Invalid phaseId ${meta.phaseId} on task ${meta.taskId}`)
      }
    }
    if (meta.workPackageId) {
      const wp = wpMap.get(meta.workPackageId)
      if (!wp || wp.projectId !== task.projectId) {
        errors.push(`Invalid workPackageId ${meta.workPackageId} on task ${meta.taskId}`)
      }
    }
    if (meta.parentTaskId) {
      if (meta.parentTaskId === meta.taskId) {
        errors.push(`Self-parenting detected on task ${meta.taskId}`)
      }
      const parentTask = taskById.get(meta.parentTaskId)
      if (!parentTask || parentTask.projectId !== task.projectId) {
        errors.push(`Invalid parentTaskId ${meta.parentTaskId} on task ${meta.taskId}`)
      }
      // Subtask cycle check
      const seen = new Set<string>([meta.taskId])
      let cur: string | null = meta.parentTaskId
      while (cur) {
        if (seen.has(cur)) {
          errors.push(`Subtask hierarchy cycle detected involving ${meta.taskId}`)
          break
        }
        seen.add(cur)
        cur = tpmByTask.get(cur)?.parentTaskId ?? null
      }
    }
  }
  for (const ref of world.taskEntityReferences) {
    if (!taskIds.has(ref.taskId)) errors.push(`Broken taskId ${ref.taskId} on taskEntityReference ${ref.id}`)
  }

  // FP-05B planning integrity checks
  const depEdgeKeys = new Set<string>()
  const depAdj = new Map<string, string[]>()
  for (const dep of world.taskDependencies) {
    if (dep.predecessorTaskId === dep.successorTaskId) {
      errors.push(`Self-dependency ${dep.id} on ${dep.predecessorTaskId}`)
    }
    const pred = taskById.get(dep.predecessorTaskId)
    const succ = taskById.get(dep.successorTaskId)
    if (!pred || !succ) {
      errors.push(`Broken task reference on dependency ${dep.id}`)
      continue
    }
    if (pred.projectId !== dep.projectId || succ.projectId !== dep.projectId) {
      errors.push(`Cross-project dependency ${dep.id}`)
    }
    const edgeKey = `${dep.predecessorTaskId}|${dep.successorTaskId}|${dep.type}`
    if (depEdgeKeys.has(edgeKey)) {
      errors.push(`Duplicate dependency edge ${edgeKey}`)
    }
    depEdgeKeys.add(edgeKey)
    const list = depAdj.get(dep.predecessorTaskId) ?? []
    list.push(dep.successorTaskId)
    depAdj.set(dep.predecessorTaskId, list)
  }
  const color = new Map<string, number>()
  const hasCycle = (node: string): boolean => {
    color.set(node, 1)
    for (const next of depAdj.get(node) ?? []) {
      const c = color.get(next) ?? 0
      if (c === 1) return true
      if (c === 0 && hasCycle(next)) return true
    }
    color.set(node, 2)
    return false
  }
  for (const node of depAdj.keys()) {
    if ((color.get(node) ?? 0) === 0 && hasCycle(node)) {
      errors.push(`Dependency cycle detected involving ${node}`)
      break
    }
  }
  assertUniqueIds('projectTemplates', world.projectTemplates, errors)
  assertUniqueIds('projectRisks', world.projectRisks, errors)
  assertUniqueIds('projectIssues', world.projectIssues, errors)
  assertUniqueIds('taskBlockers', world.taskBlockers, errors)
  assertUniqueIds('projectBaselines', world.projectBaselines, errors)
  assertUniqueIds('projectDeliverables', world.projectDeliverables, errors)
  assertUniqueIds('scopeChangeProposals', world.scopeChangeProposals, errors)

  // FP-06A Source Atlas integrity checks
  assertUniqueIds('publishingPlatforms', world.publishingPlatforms, errors)
  assertUniqueIds('sourceAccessMethods', world.sourceAccessMethods, errors)
  assertUniqueIds('sourceCollections', world.sourceCollections, errors)
  assertUniqueIds('sourceSavedViews', world.sourceSavedViews, errors)
  const pubIdSet = new Set(world.publishers.map((p) => p.id))
  const platIdSet = new Set(world.publishingPlatforms.map((pl) => pl.id))
  for (const pl of world.publishingPlatforms) {
    for (const pid of pl.publisherIds) {
      if (!pubIdSet.has(pid)) errors.push(`Platform ${pl.id} references missing publisher ${pid}`)
    }
  }
  for (const sm of world.sourceMeta) {
    if (!sourceIds.has(sm.sourceId)) errors.push(`sourceMeta references missing source ${sm.sourceId}`)
    for (const plId of sm.platformIds) {
      if (!platIdSet.has(plId)) errors.push(`sourceMeta ${sm.sourceId} references missing platform ${plId}`)
    }
  }
  for (const am of world.sourceAccessMethods) {
    if (!sourceIds.has(am.sourceId)) errors.push(`sourceAccessMethod ${am.id} references missing source ${am.sourceId}`)
  }
  for (const col of world.sourceCollections) {
    for (const sid of col.sourceIds) {
      if (!sourceIds.has(sid)) errors.push(`sourceCollection ${col.id} references missing source ${sid}`)
    }
  }

  // FP-06B Source Intelligence integrity checks
  assertUniqueIds('sourceAssessments', world.sourceAssessments, errors)
  assertUniqueIds('sourceComparisons', world.sourceComparisons, errors)
  assertUniqueIds('sourceDuplicateReviews', world.sourceDuplicateReviews, errors)
  assertUniqueIds('sourceRelationships', world.sourceRelationships, errors)
  assertUniqueIds('sourceMonitoringObservations', world.sourceMonitoringObservations, errors)
  assertUniqueIds('sourceMonitoringFindings', world.sourceMonitoringFindings, errors)
  assertUniqueIds('sourcePublications', world.sourcePublications, errors)
  assertUniqueIds('sourceAcquisitionPlans', world.sourceAcquisitionPlans, errors)
  for (const a of world.sourceAssessments) {
    if (!sourceIds.has(a.sourceId)) errors.push(`sourceAssessment ${a.id} references missing source ${a.sourceId}`)
  }
  for (const r of world.sourceRelationships) {
    if (!sourceIds.has(r.sourceId) || !sourceIds.has(r.targetSourceId)) {
      errors.push(`sourceRelationship ${r.id} references missing source`)
    }
    if (r.sourceId === r.targetSourceId) {
      errors.push(`sourceRelationship ${r.id} has self-reference ${r.sourceId}`)
    }
  }
  for (const p of world.sourcePublications) {
    if (!sourceIds.has(p.sourceId)) errors.push(`sourcePublication ${p.id} references missing source ${p.sourceId}`)
  }
  for (const ap of world.sourceAcquisitionPlans) {
    if (!sourceIds.has(ap.sourceId)) errors.push(`sourceAcquisitionPlan ${ap.id} references missing source ${ap.sourceId}`)
  }

  return {
    valid: errors.length === 0,
    errors,
    counts: {
      organizations: 1,
      internalUsers: world.internalUsers.length,
      teams: world.teams.length,
      customerOrganizations: world.customerOrganizations.length,
      customerContacts: world.customerContacts.length,
      projects: world.projects.length,
      assets: world.assets.length,
      sources: world.sources.length,
      publishers: world.publishers.length,
      requests: world.requests.length,
      requirements: world.requirements.length,
      tasks: world.tasks.length,
      products: world.products.length,
      deliveries: world.deliveries.length,
      acceptances: world.acceptances.length,
      assetVersions: world.assetVersions.length,
      dataFiles: world.dataFiles.length,
      qualityEvaluations: world.qualityEvaluations.length,
      qualityIssues: world.qualityIssues.length,
      lineageEdges: world.lineageEdges.length,
      messages: world.messages.length,
      internalNotes: world.internalNotes.length,
    },
    modalityBreakdown,
    resolutionBreakdown,
  }
}
