import type {
  DataResponsibility,
  OrgExceptionItem,
  PersonCapacitySummary,
  SimulationWorld,
} from '../domain/types'
import type { ActivePersonaContext } from '../permissions/access'
import { computePersonCapacity, getDefaultWeekWindow } from './capacity'

export interface OffboardingImpactReport {
  userId: string
  displayName: string
  openTasks: Array<{ id: string; title: string; projectId: string; projectName: string; status: string }>
  managedProjects: Array<{ id: string; name: string }>
  activeResponsibilities: Array<DataResponsibility & { entityName: string }>
  ledTeams: Array<{ id: string; name: string }>
  futureAllocations: Array<{ id: string; title: string; startDate: string; endDate: string; hoursPerWeek: number }>
  activeRoleAssignments: Array<{ id: string; roleId: string; roleName: string; scope: string }>
}

export function resolveResponsibilityEntityName(
  world: SimulationWorld,
  kind: DataResponsibility['entityKind'],
  entityId: string,
): string {
  switch (kind) {
    case 'asset':
      return world.assets.find((a) => a.id === entityId)?.name ?? 'دارایی داده'
    case 'source':
      return world.sources.find((s) => s.id === entityId)?.name ?? 'منبع داده'
    case 'product':
      return world.products.find((p) => p.id === entityId)?.name ?? 'محصول داده‌ای'
    case 'pipeline':
      return world.pipelines.find((p) => p.id === entityId)?.name ?? 'خط پردازش'
    default:
      return '—'
  }
}

export function computeOrgExceptions(world: SimulationWorld): OrgExceptionItem[] {
  const { windowStart, windowEnd } = getDefaultWeekWindow(world)
  const items: OrgExceptionItem[] = []

  const unassignedTasks = world.tasks.filter(
    (t) => t.status !== 'completed' && t.status !== 'cancelled' && t.assigneeIds.length === 0,
  )
  if (unassignedTasks.length > 0) {
    items.push({
      id: 'exc-unassigned-tasks',
      kind: 'unassigned_tasks',
      count: unassignedTasks.length,
      severity: 'warning',
      titleKey: 'org.exc.unassignedTasks',
      to: '/organization/capacity',
      entityIds: unassignedTasks.map((t) => t.id),
    })
  }

  const stewardedAssetIds = new Set(
    world.dataResponsibilities
      .filter((r) => r.entityKind === 'asset' && r.status !== 'ended' && (r.type === 'data_steward' || r.type === 'data_owner'))
      .map((r) => r.entityId),
  )
  const unownedAssets = world.assets.filter((a) => !stewardedAssetIds.has(a.id))
  if (unownedAssets.length > 0) {
    items.push({
      id: 'exc-unowned-assets',
      kind: 'unowned_assets',
      count: unownedAssets.length,
      severity: 'warning',
      titleKey: 'org.exc.unownedAssets',
      to: '/organization/responsibilities?filter=unowned',
      entityIds: unownedAssets.map((a) => a.id),
    })
  }

  const maintainedSourceIds = new Set(
    world.dataResponsibilities
      .filter((r) => r.entityKind === 'source' && r.status !== 'ended' && r.type === 'source_maintainer')
      .map((r) => r.entityId),
  )
  const unmaintainedSources = world.sources.filter((s) => !maintainedSourceIds.has(s.id))
  if (unmaintainedSources.length > 0) {
    items.push({
      id: 'exc-unmaintained-sources',
      kind: 'unmaintained_sources',
      count: unmaintainedSources.length,
      severity: 'warning',
      titleKey: 'org.exc.unmaintainedSources',
      to: '/organization/responsibilities?filter=unowned',
      entityIds: unmaintainedSources.map((s) => s.id),
    })
  }

  const ownedProductIds = new Set(
    world.dataResponsibilities
      .filter((r) => r.entityKind === 'product' && r.status !== 'ended' && r.type === 'data_product_owner')
      .map((r) => r.entityId),
  )
  const unownedProducts = world.products.filter((p) => !ownedProductIds.has(p.id))
  if (unownedProducts.length > 0) {
    items.push({
      id: 'exc-unowned-products',
      kind: 'unowned_products',
      count: unownedProducts.length,
      severity: 'info',
      titleKey: 'org.exc.unownedProducts',
      to: '/organization/responsibilities?filter=unowned',
      entityIds: unownedProducts.map((p) => p.id),
    })
  }

  const overAllocated = world.internalUsers
    .filter((u) => u.active)
    .map((u) => computePersonCapacity(world, u.id, windowStart, windowEnd))
    .filter((cap) => cap.overAllocationHours > 0)
  if (overAllocated.length > 0) {
    items.push({
      id: 'exc-over-allocated',
      kind: 'over_allocated_members',
      count: overAllocated.length,
      severity: 'warning',
      titleKey: 'org.exc.overAllocated',
      to: '/organization/capacity?filter=over_allocated',
      entityIds: overAllocated.map((c) => c.userId),
    })
  }

  const inactiveUserIds = new Set(world.internalUsers.filter((u) => !u.active).map((u) => u.id))
  const inactiveResps = world.dataResponsibilities.filter(
    (r) => r.assigneeKind === 'user' && r.status !== 'ended' && inactiveUserIds.has(r.assigneeId),
  )
  if (inactiveResps.length > 0) {
    items.push({
      id: 'exc-inactive-resp',
      kind: 'inactive_responsibilities',
      count: inactiveResps.length,
      severity: 'warning',
      titleKey: 'org.exc.inactiveResponsibilities',
      to: '/organization/responsibilities?filter=inactive',
      entityIds: inactiveResps.map((r) => r.id),
    })
  }

  const expiringResps = world.dataResponsibilities.filter((r) => r.status === 'expiring')
  if (expiringResps.length > 0) {
    items.push({
      id: 'exc-expiring-resp',
      kind: 'expiring_responsibilities',
      count: expiringResps.length,
      severity: 'info',
      titleKey: 'org.exc.expiringResponsibilities',
      to: '/organization/responsibilities?filter=expiring',
      entityIds: expiringResps.map((r) => r.id),
    })
  }

  const expiredInvs = world.invitations.filter((i) => i.status === 'expired')
  if (expiredInvs.length > 0) {
    items.push({
      id: 'exc-expired-inv',
      kind: 'expired_invitations',
      count: expiredInvs.length,
      severity: 'info',
      titleKey: 'org.exc.expiredInvitations',
      to: '/organization/access?tab=invitations',
      entityIds: expiredInvs.map((i) => i.id),
    })
  }

  const pendingInvs = world.invitations.filter((i) => i.status === 'pending')
  if (pendingInvs.length > 0) {
    items.push({
      id: 'exc-pending-inv',
      kind: 'pending_invitations',
      count: pendingInvs.length,
      severity: 'info',
      titleKey: 'org.exc.pendingInvitations',
      to: '/organization/access?tab=invitations',
      entityIds: pendingInvs.map((i) => i.id),
    })
  }

  const transitioning = world.personProfiles.filter((p) => p.handoverStatus === 'transitioning')
  if (transitioning.length > 0) {
    items.push({
      id: 'exc-transitioning',
      kind: 'transitioning_members',
      count: transitioning.length,
      severity: 'info',
      titleKey: 'org.exc.transitioning',
      to: '/organization/people',
      entityIds: transitioning.map((p) => p.userId),
    })
  }

  return items
}

export function buildOrgOverviewPayload(world: SimulationWorld, ctx: ActivePersonaContext) {
  const { windowStart, windowEnd } = getDefaultWeekWindow(world)
  const activeUsers = world.internalUsers.filter((u) => u.active)
  const capacities: PersonCapacitySummary[] = activeUsers.map((u) =>
    computePersonCapacity(world, u.id, windowStart, windowEnd),
  )
  const totalAvailable = Number(capacities.reduce((s, c) => s + c.availableCapacityHours, 0).toFixed(1))
  const totalPlanned = Number(capacities.reduce((s, c) => s + c.plannedAllocationHours, 0).toFixed(1))
  const totalRemaining = Number(Math.max(0, totalAvailable - totalPlanned).toFixed(1))
  const owner = world.internalUsers.find((u) => u.id === world.orgProfile.ownerUserId)
  const exceptions = computeOrgExceptions(world)

  return {
    organization: {
      id: world.organization.id,
      name: world.organization.name,
      english_name: world.organization.englishName,
      created_at: world.organization.createdAt,
      ...world.orgProfile,
      owner_name: owner?.displayName ?? '',
    },
    summary: {
      active_members: activeUsers.length,
      total_members: world.internalUsers.length,
      active_teams: world.teamMeta.filter((m) => m.status === 'active').length,
      total_units: world.orgUnits.length,
      active_workspaces: world.workspaces.filter((w) => w.status === 'active').length,
      active_projects: world.projects.filter((p) => p.executionStatus !== 'completed').length,
      pending_invitations: world.invitations.filter((i) => i.status === 'pending').length,
      unowned_count: exceptions
        .filter((e) => e.kind === 'unowned_assets' || e.kind === 'unmaintained_sources' || e.kind === 'unowned_products')
        .reduce((s, e) => s + e.count, 0),
      capacity: {
        window_start: windowStart,
        window_end: windowEnd,
        available_hours: totalAvailable,
        planned_hours: totalPlanned,
        remaining_hours: totalRemaining,
        over_allocated_count: capacities.filter((c) => c.overAllocationHours > 0).length,
        utilization_ratio: totalAvailable > 0 ? Number((totalPlanned / totalAvailable).toFixed(3)) : null,
      },
    },
    exceptions,
    recent_events: world.activityEvents
      .filter((ev) => ev.audience === 'internal' && (ctx.isOrgAdmin || !ev.action.includes('access')))
      .slice(0, 8)
      .map((ev) => {
        const actor = world.internalUsers.find((u) => u.id === ev.actorId)
        return {
          id: ev.id,
          action: ev.action,
          entity_kind: ev.entityKind,
          entity_id: ev.entityId,
          actor_name: actor?.displayName ?? 'سیستم',
          summary: ev.summary,
          created_at: ev.createdAt,
        }
      }),
    can_edit: !ctx.isReadOnly && ctx.isOrgAdmin,
  }
}

export function buildOffboardingImpact(world: SimulationWorld, userId: string): OffboardingImpactReport | null {
  const user = world.internalUsers.find((u) => u.id === userId)
  if (!user) return null
  const projMap = new Map(world.projects.map((p) => [p.id, p.name]))
  const roleMap = new Map(world.roleDefinitions.map((r) => [r.id, r.name]))
  const todayYmd = world.simulationNow.slice(0, 10)

  return {
    userId: user.id,
    displayName: user.displayName,
    openTasks: world.tasks
      .filter((t) => t.assigneeIds.includes(userId) && t.status !== 'completed' && t.status !== 'cancelled')
      .map((t) => ({
        id: t.id,
        title: t.title,
        projectId: t.projectId,
        projectName: projMap.get(t.projectId) ?? '',
        status: t.status,
      })),
    managedProjects: world.projects
      .filter((p) => p.managerUserId === userId && p.executionStatus !== 'completed')
      .map((p) => ({ id: p.id, name: p.name })),
    activeResponsibilities: world.dataResponsibilities
      .filter((r) => r.assigneeKind === 'user' && r.assigneeId === userId && r.status !== 'ended')
      .map((r) => ({ ...r, entityName: resolveResponsibilityEntityName(world, r.entityKind, r.entityId) })),
    ledTeams: world.teams
      .filter((t) => t.leadUserId === userId)
      .map((t) => ({ id: t.id, name: t.name })),
    futureAllocations: world.capacityAllocations
      .filter((a) => a.userId === userId && a.status !== 'cancelled' && a.endDate >= todayYmd)
      .map((a) => ({
        id: a.id,
        title: a.title,
        startDate: a.startDate,
        endDate: a.endDate,
        hoursPerWeek: a.hoursPerWeek,
      })),
    activeRoleAssignments: world.roleAssignments
      .filter((ra) => ra.userId === userId)
      .map((ra) => ({
        id: ra.id,
        roleId: ra.roleId,
        roleName: roleMap.get(ra.roleId) ?? ra.roleId,
        scope: ra.scope,
      })),
  }
}

export function buildWorkspaceDependencies(world: SimulationWorld, workspaceId: string) {
  const wsProjects = world.projects.filter((p) => p.workspaceId === workspaceId)
  const activeProjects = wsProjects.filter((p) => p.executionStatus !== 'completed')
  const members = world.internalUsers.filter((u) => u.active && u.workspaceIds.includes(workspaceId))
  const meta = world.workspaceMeta.find((m) => m.workspaceId === workspaceId)
  const assets = world.assets.filter((a) => a.workspaceId === workspaceId)
  return {
    workspaceId,
    activeProjectsCount: activeProjects.length,
    totalProjectsCount: wsProjects.length,
    membersCount: members.length,
    teamsCount: meta?.teamIds.length ?? 0,
    assetsCount: assets.length,
    activeProjects: activeProjects.map((p) => ({ id: p.id, name: p.name })),
  }
}
