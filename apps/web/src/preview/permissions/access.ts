import type {
  CustomerContact,
  CustomerOrganization,
  CustomerRequest,
  DataAsset,
  DataProduct,
  Delivery,
  ExperienceProfileId,
  ExternalCustomerPortalView,
  ExternalDeliveryView,
  ExternalProductView,
  ExternalProjectView,
  ExternalRequestView,
  PersonaId,
  PreviewUser,
  Project,
  SimulationWorld,
  Workspace,
} from '../domain/types'

export interface ActivePersonaContext {
  user: PreviewUser
  isExternal: boolean
  isOrgAdmin: boolean
  isReadOnly: boolean
  isInactive: boolean
  customerOrg: CustomerOrganization | null
  customerContact: CustomerContact | null
  personas: PersonaId[]
  experienceProfile: ExperienceProfileId
}

export function resolveActivePersona(world: SimulationWorld, userId: string): ActivePersonaContext {
  const internalMatch = world.internalUsers.find((u) => u.id === userId)
  if (internalMatch) {
    return {
      user: internalMatch,
      isExternal: false,
      isOrgAdmin:
        internalMatch.personas.includes('R01') ||
        internalMatch.personas.includes('R02') ||
        internalMatch.personas.includes('R14'),
      isReadOnly: internalMatch.readOnly || !internalMatch.active,
      isInactive: !internalMatch.active,
      customerOrg: null,
      customerContact: null,
      personas: internalMatch.personas,
      experienceProfile: internalMatch.experienceProfile,
    }
  }

  const contact = world.customerContacts.find((c) => c.id === userId)
  if (contact) {
    const customerOrg = world.customerOrganizations.find((o) => o.id === contact.customerOrgId) ?? null
    const synthUser: PreviewUser = {
      id: contact.id,
      displayName: contact.displayName,
      email: contact.email,
      title: contact.title,
      audience: 'external',
      organizationId: world.organization.id,
      customerOrgId: contact.customerOrgId,
      teamIds: [],
      personas: [contact.persona],
      experienceProfile: 'E07',
      roles: [contact.canManageOrg ? 'customer_admin' : contact.canApproveDelivery ? 'customer_approver' : 'customer_viewer'],
      workspaceIds: [],
      projectIds: world.projects
        .filter((p) => p.customerOrgId === contact.customerOrgId)
        .map((p) => p.id),
      permissions: contact.canApproveDelivery ? ['delivery:accept'] : [],
      readOnly: !contact.canApproveDelivery && !contact.canManageOrg,
      active: true,
    }
    return {
      user: synthUser,
      isExternal: true,
      isOrgAdmin: false,
      isReadOnly: synthUser.readOnly,
      isInactive: false,
      customerOrg,
      customerContact: contact,
      personas: [contact.persona],
      experienceProfile: 'E07',
    }
  }

  // Deterministic fallback to first active internal org manager
  const fallback = world.internalUsers.find((u) => u.active && u.personas.includes('R01')) ?? world.internalUsers[0]
  return {
    user: fallback,
    isExternal: false,
    isOrgAdmin: true,
    isReadOnly: false,
    isInactive: false,
    customerOrg: null,
    customerContact: null,
    personas: fallback.personas,
    experienceProfile: fallback.experienceProfile,
  }
}

export function canViewWorkspace(ctx: ActivePersonaContext, workspace: Workspace): boolean {
  if (ctx.isInactive || ctx.isExternal) return false
  if (ctx.isOrgAdmin || ctx.user.personas.includes('R13') || ctx.user.personas.includes('R14')) return true
  return ctx.user.workspaceIds.includes(workspace.id)
}

export function canViewProject(ctx: ActivePersonaContext, project: Project): boolean {
  if (ctx.isInactive) return false
  if (ctx.isExternal) {
    return ctx.user.customerOrgId !== null && project.customerOrgId === ctx.user.customerOrgId
  }
  if (ctx.isOrgAdmin || ctx.user.personas.includes('R13') || ctx.user.personas.includes('R14')) return true
  return (
    ctx.user.projectIds.includes(project.id) ||
    project.managerUserId === ctx.user.id ||
    project.memberUserIds.includes(ctx.user.id)
  )
}

export function canViewAsset(ctx: ActivePersonaContext, asset: DataAsset): boolean {
  if (ctx.isInactive || ctx.isExternal) return false
  if (ctx.isOrgAdmin || ctx.user.personas.includes('R13') || ctx.user.personas.includes('R14')) return true
  if (asset.classification === 'restricted' && !ctx.user.personas.includes('R11') && !ctx.user.personas.includes('R05') && !ctx.user.personas.includes('R09')) {
    return asset.stewardUserId === ctx.user.id
  }
  return (
    ctx.user.workspaceIds.includes(asset.workspaceId) ||
    asset.projectIds.some((pid) => ctx.user.projectIds.includes(pid))
  )
}

export function canViewRequest(ctx: ActivePersonaContext, req: CustomerRequest): boolean {
  if (ctx.isInactive) return false
  if (ctx.isExternal) {
    return ctx.user.customerOrgId !== null && req.customerOrgId === ctx.user.customerOrgId
  }
  if (
    ctx.isOrgAdmin ||
    ctx.user.personas.includes('R03') ||
    ctx.user.personas.includes('R04') ||
    ctx.user.personas.includes('R05') ||
    ctx.user.personas.includes('R13') ||
    ctx.user.personas.includes('R14')
  ) {
    return true
  }
  return req.linkedProjectId !== null && ctx.user.projectIds.includes(req.linkedProjectId)
}

export function canMutateProject(ctx: ActivePersonaContext, project: Project): boolean {
  if (ctx.isInactive || ctx.isExternal || ctx.isReadOnly) return false
  if (ctx.isOrgAdmin || ctx.user.personas.includes('R03')) return true
  if (ctx.user.permissions.includes('project:update') && canViewProject(ctx, project)) {
    return project.managerUserId === ctx.user.id || project.memberUserIds.includes(ctx.user.id)
  }
  return false
}

export function getEffectiveWorkspacePermissions(ctx: ActivePersonaContext): string[] {
  if (ctx.isInactive || ctx.isExternal || ctx.isReadOnly) return []
  return [...ctx.user.permissions]
}

/* ── Explicit Allowlist External Projections (ZERO internal leaks) ── */

export function projectCustomerProject(project: Project): ExternalProjectView {
  return {
    id: project.id,
    name: project.name,
    description: project.description,
    phase: project.phase,
    scheduleStatus: project.scheduleStatus,
    acceptanceStatus: project.acceptanceStatus,
    targetEndAt: project.targetEndAt,
  }
}

function summarizeResolutionForCustomer(resolution: CustomerRequest['supplyResolution']): string {
  switch (resolution) {
    case 'complete_reuse':
      return 'قابل تأمین از موجودی آماده سازمان'
    case 'partial_reuse':
      return 'بخشی از موجودی آماده و بخش تکمیلی در حال تهیه است'
    case 'new_acquisition':
      return 'نیازمند جمع‌آوری و آماده‌سازی داده جدید'
    case 'transform_existing':
      return 'در حال پردازش و تطبیق ساختار از داده‌های موجود'
    case 'refresh_stale':
      return 'داده پایه موجود است و نیاز به به‌روزرسانی دارد'
    case 'needs_clarification':
      return 'نیازمند شفاف‌سازی جزئیات با نماینده کارفرما'
    case 'currently_infeasible':
      return 'در حال حاضر محدودیت منبع یا دسترسی دارد'
  }
}

export function projectCustomerRequest(req: CustomerRequest): ExternalRequestView {
  return {
    id: req.id,
    title: req.title,
    description: req.description,
    operationalStatus: req.operationalStatus,
    resolutionSummary: summarizeResolutionForCustomer(req.supplyResolution),
    submittedAt: req.submittedAt,
    updatedAt: req.updatedAt,
  }
}

export function projectCustomerProduct(product: DataProduct, world: SimulationWorld): ExternalProductView {
  const ver = world.productVersions.find((v) => v.id === product.latestVersionId)
  return {
    id: product.id,
    name: product.name,
    description: product.description,
    versionLabel: ver?.versionLabel ?? '1.0.0',
    formats: [...product.formats],
    status: product.status,
  }
}

export function projectCustomerDelivery(delivery: Delivery, world: SimulationWorld): ExternalDeliveryView {
  const latestAcc = world.acceptances
    .filter((a) => a.deliveryId === delivery.id)
    .sort((a, b) => (a.decidedAt < b.decidedAt ? 1 : -1))[0]
  return {
    id: delivery.id,
    title: delivery.title,
    status: delivery.status,
    deliveredAt: delivery.deliveredAt,
    feedbackNote: delivery.feedbackNote,
    acceptanceDecision: latestAcc ? latestAcc.decision : 'awaiting',
  }
}

export function projectCustomerPortal(
  world: SimulationWorld,
  ctx: ActivePersonaContext,
): ExternalCustomerPortalView | null {
  if (!ctx.isExternal || !ctx.customerOrg || !ctx.customerContact) return null
  const orgId = ctx.customerOrg.id

  const projects = world.projects
    .filter((p) => p.customerOrgId === orgId)
    .map(projectCustomerProject)

  const requests = world.requests
    .filter((r) => r.customerOrgId === orgId)
    .map(projectCustomerRequest)

  const products = world.products
    .filter((p) => !p.internalOnly && p.authorizedCustomerOrgIds.includes(orgId))
    .map((p) => projectCustomerProduct(p, world))

  const deliveries = world.deliveries
    .filter((d) => d.customerOrgId === orgId)
    .map((d) => projectCustomerDelivery(d, world))

  const messages = world.messages
    .filter((m) => m.audience === 'external' && m.customerOrgId === orgId)
    .map((m) => ({
      id: m.id,
      contextKind: m.contextKind,
      contextId: m.contextId,
      authorName: m.authorName,
      body: m.body,
      createdAt: m.createdAt,
    }))

  return {
    customerOrgId: orgId,
    customerOrgName: ctx.customerOrg.name,
    contactName: ctx.customerContact.displayName,
    contactTitle: ctx.customerContact.title,
    projects,
    requests,
    products,
    deliveries,
    messages,
  }
}
