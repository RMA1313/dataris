import type {
  ExternalCustomerPortalView,
  ScenarioKey,
  SimulationState,
} from './domain/types'
import {
  resetWorldCommand,
  switchPersonaCommand,
  switchScenarioCommand,
} from './commands'
import {
  getEffectiveWorkspacePermissions,
  projectCustomerPortal,
  resolveActivePersona,
  type ActivePersonaContext,
} from './permissions/access'
import { getScenarioDefinition, SCENARIO_CATALOG, type ScenarioDefinition } from './scenarios'
import {
  selectVisibleAssets,
  selectVisibleProjects,
  selectVisibleRequests,
  selectVisibleWorkspaces,
} from './selectors'

export interface PreviewPersonaOption {
  id: string
  displayName: string
  title: string
  email: string
  audience: 'internal' | 'external'
  experienceProfile: string
  personas: string[]
  customerOrgId: string | null
  customerOrgName: string | null
  readOnly: boolean
  active: boolean
}

export interface PreviewControlState {
  activePersonaUserId: string
  activePersona: PreviewPersonaOption
  activeScenario: ScenarioKey
  dirty: boolean
  organizationName: string
  counts: {
    workspaces: number
    projects: number
    assets: number
    sources: number
    requests: number
    tasks: number
    products: number
  }
  internalPersonas: PreviewPersonaOption[]
  externalPersonas: PreviewPersonaOption[]
  scenarios: {
    key: ScenarioKey
    labelFa: string
    labelEn: string
    descriptionFa: string
    descriptionEn: string
    category: ScenarioDefinition['category']
  }[]
}

export class PreviewSimulationEngine {
  private state: SimulationState

  constructor() {
    this.state = resetWorldCommand()
  }

  getState(): SimulationState {
    return this.state
  }

  getActiveContext(): ActivePersonaContext {
    return resolveActivePersona(this.state.world, this.state.activePersonaUserId)
  }

  getScenario(): ScenarioDefinition {
    return getScenarioDefinition(this.state.activeScenario)
  }

  switchPersona(userId: string) {
    const res = switchPersonaCommand(this.state, userId)
    if (res.ok) this.state = res.state
    return res
  }

  switchScenario(scenario: ScenarioKey) {
    const exists = SCENARIO_CATALOG.some((s) => s.key === scenario)
    if (!exists) {
      return { ok: false, status: 422, error: 'unknown_scenario', state: this.state }
    }
    const res = switchScenarioCommand(this.state, scenario)
    if (res.ok) this.state = res.state
    return res
  }

  reset(): SimulationState {
    this.state = resetWorldCommand()
    return this.state
  }

  getEffectiveWorkspacePermissions(): string[] {
    return getEffectiveWorkspacePermissions(this.getActiveContext())
  }

  getScopedWorkspaces() {
    return selectVisibleWorkspaces(this.state.world, this.getActiveContext())
  }

  getScopedProjects(workspaceId?: string) {
    if (this.state.activeScenario === 'new_organization') return []
    return selectVisibleProjects(this.state.world, this.getActiveContext(), workspaceId)
  }

  getScopedAssets(opts?: { projectId?: string; q?: string }) {
    if (
      this.state.activeScenario === 'new_organization' ||
      this.state.activeScenario === 'empty_inventory' ||
      (this.state.activeScenario === 'empty_project' && opts?.projectId)
    ) {
      return []
    }
    return selectVisibleAssets(this.state.world, this.getActiveContext(), opts)
  }

  getScopedRequests() {
    if (this.state.activeScenario === 'new_organization') return []
    return selectVisibleRequests(this.state.world, this.getActiveContext())
  }

  getCustomerPortalView(): ExternalCustomerPortalView | null {
    return projectCustomerPortal(this.state.world, this.getActiveContext())
  }

  getControlState(): PreviewControlState {
    const ctx = this.getActiveContext()
    const { world } = this.state
    const orgNameMap = new Map(world.customerOrganizations.map((c) => [c.id, c.name]))

    const internalPersonas: PreviewPersonaOption[] = world.internalUsers.map((u) => ({
      id: u.id,
      displayName: u.displayName,
      title: u.title,
      email: u.email,
      audience: 'internal',
      experienceProfile: u.experienceProfile,
      personas: u.personas,
      customerOrgId: null,
      customerOrgName: null,
      readOnly: u.readOnly,
      active: u.active,
    }))

    const externalPersonas: PreviewPersonaOption[] = world.customerContacts.map((c) => ({
      id: c.id,
      displayName: c.displayName,
      title: c.title,
      email: c.email,
      audience: 'external',
      experienceProfile: 'E07',
      personas: [c.persona],
      customerOrgId: c.customerOrgId,
      customerOrgName: orgNameMap.get(c.customerOrgId) ?? null,
      readOnly: !c.canApproveDelivery && !c.canManageOrg,
      active: true,
    }))

    const activePersona: PreviewPersonaOption = {
      id: ctx.user.id,
      displayName: ctx.user.displayName,
      title: ctx.user.title,
      email: ctx.user.email,
      audience: ctx.isExternal ? 'external' : 'internal',
      experienceProfile: ctx.experienceProfile,
      personas: ctx.personas,
      customerOrgId: ctx.customerOrg?.id ?? null,
      customerOrgName: ctx.customerOrg?.name ?? null,
      readOnly: ctx.isReadOnly,
      active: !ctx.isInactive,
    }

    const visibleProjects = this.getScopedProjects()
    const visibleAssets = this.getScopedAssets()
    const visibleRequests = this.getScopedRequests()

    return {
      activePersonaUserId: this.state.activePersonaUserId,
      activePersona,
      activeScenario: this.state.activeScenario,
      dirty: this.state.dirty,
      organizationName: world.organization.name,
      counts: {
        workspaces: this.getScopedWorkspaces().length,
        projects: visibleProjects.length,
        assets: visibleAssets.length,
        sources: ctx.isExternal || this.state.activeScenario === 'new_organization' ? 0 : world.sources.length,
        requests: visibleRequests.length,
        tasks: ctx.isExternal || this.state.activeScenario === 'new_organization'
          ? 0
          : world.tasks.filter((t) => visibleProjects.some((p) => p.id === t.projectId)).length,
        products: ctx.isExternal
          ? world.products.filter((p) => !p.internalOnly && p.authorizedCustomerOrgIds.includes(ctx.customerOrg?.id ?? '')).length
          : this.state.activeScenario === 'new_organization' ? 0 : world.products.length,
      },
      internalPersonas,
      externalPersonas,
      scenarios: SCENARIO_CATALOG.map((s) => ({
        key: s.key,
        labelFa: s.labelFa,
        labelEn: s.labelEn,
        descriptionFa: s.descriptionFa,
        descriptionEn: s.descriptionEn,
        category: s.category,
      })),
    }
  }
}
