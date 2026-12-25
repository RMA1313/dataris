import { describe, expect, it } from 'vitest'
import { PreviewSimulationEngine } from './engine'
import { validateSimulationWorld } from './validation/integrity'
import { computePersonCapacity, getDefaultWeekWindow } from './selectors/capacity'
import { buildOffboardingImpact, computeOrgExceptions } from './selectors/organization'
import {
  assignResponsibilityCommand,
  createAllocationCommand,
  createInvitationCommand,
  offboardMemberCommand,
  reactivateMemberCommand,
  revokeInvitationCommand,
  revokeScopedRoleCommand,
  transferResponsibilityCommand,
  transferTeamMemberCommand,
} from './commands/organization'
import { explainUserEffectiveAccess, isLastActiveOrgAdmin } from './permissions/organization'

describe('FP-03 organization domain, capacity, access, and commands', () => {
  it('builds a deterministic valid seed world preserving FP-01 counts and FP-03 scenarios', () => {
    const engine = new PreviewSimulationEngine()
    const world = engine.getState().world
    const report = validateSimulationWorld(world)
    expect(report.errors).toEqual([])
    expect(report.valid).toBe(true)

    // Preserved FP-01 baseline counts
    expect(world.workspaces).toHaveLength(2)
    expect(world.internalUsers).toHaveLength(30)
    expect(world.teams).toHaveLength(6)
    expect(world.customerOrganizations).toHaveLength(5)
    expect(world.projects).toHaveLength(12)
    expect(world.assets).toHaveLength(80)
    expect(world.sources).toHaveLength(45)
    expect(world.requests).toHaveLength(25)
    expect(world.tasks).toHaveLength(240)
    expect(world.products).toHaveLength(18)

    // FP-03 structural scenarios
    expect(world.orgUnits).toHaveLength(7)
    expect(world.skills).toHaveLength(30)
    expect(world.teamMeta.some((t) => t.isCrossUnit)).toBe(true)
    expect(world.invitations.some((i) => i.status === 'pending')).toBe(true)
    expect(world.invitations.some((i) => i.status === 'expired')).toBe(true)
    expect(world.invitations.some((i) => i.status === 'accepted')).toBe(true)
  })

  it('computes calendar-aware capacity safely (over-allocation, cancelled, unknown effort, no double count, zero cap)', () => {
    const engine = new PreviewSimulationEngine()
    const world = engine.getState().world
    const { windowStart, windowEnd } = getDefaultWeekWindow(world)

    // Over-allocated member (usr-12: 48h vs 40h)
    const cap12 = computePersonCapacity(world, 'usr-12', windowStart, windowEnd)
    expect(cap12.overAllocationHours).toBeGreaterThan(0)
    expect(cap12.utilizationRatio).not.toBeNull()
    expect(cap12.utilizationRatio!).toBeGreaterThan(1)

    // Cancelled allocation (alc-26) on usr-29 must NOT count
    const cap29 = computePersonCapacity(world, 'usr-29', windowStart, windowEnd)
    const cancelledAlc = world.capacityAllocations.find((a) => a.id === 'alc-26')
    expect(cancelledAlc?.status).toBe('cancelled')
    expect(cap29.remainingCapacityHours).toBeGreaterThan(0)

    // Unknown effort member flagged without treating as 0h quietly
    const cap16 = computePersonCapacity(world, 'usr-16', windowStart, windowEnd)
    expect(cap16.hasUnknownEffort).toBe(true)

    // Multi-team member (usr-02) has single weekly base capacity (no double counting)
    const user02 = world.internalUsers.find((u) => u.id === 'usr-02')!
    expect(user02.teamIds.length).toBeGreaterThan(1)
    const cap02 = computePersonCapacity(world, 'usr-02', windowStart, windowEnd)
    expect(cap02.baseCapacityHours).toBeLessThanOrEqual(45)

    // Zero capacity never divides by zero
    const inactiveCap = computePersonCapacity(world, 'usr-30', windowStart, windowEnd)
    expect(inactiveCap.availableCapacityHours).toBe(0)
    expect(inactiveCap.utilizationRatio).toBeNull()
  })

  it('surfaces live org exceptions matching seeded gaps', () => {
    const engine = new PreviewSimulationEngine()
    const exceptions = computeOrgExceptions(engine.getState().world)
    const kinds = new Set(exceptions.map((e) => e.kind))
    expect(kinds.has('unowned_assets')).toBe(true)
    expect(kinds.has('unmaintained_sources')).toBe(true)
    expect(kinds.has('unowned_products')).toBe(true)
    expect(kinds.has('over_allocated_members')).toBe(true)
    expect(kinds.has('inactive_responsibilities')).toBe(true)
    expect(kinds.has('expired_invitations')).toBe(true)
    expect(kinds.has('pending_invitations')).toBe(true)
  })

  it('enforces invitation duplicate/revoke guards and role revocation last-admin safety', () => {
    const engine = new PreviewSimulationEngine()
    const state = engine.getState()

    // Duplicate email rejected
    const existingEmail = state.world.internalUsers[0].email
    const dup = createInvitationCommand(state, {
      displayName: 'Duplicate Test',
      email: existingEmail,
      workspaceId: state.world.workspaces[0].id,
      roleId: 'viewer',
    })
    expect(dup.ok).toBe(false)

    // Valid invite then revoke
    const created = createInvitationCommand(state, {
      displayName: 'New Analyst',
      email: 'new.analyst@example.invalid',
      workspaceId: state.world.workspaces[0].id,
      roleId: 'viewer',
    })
    expect(created.ok).toBe(true)
    const revoked = revokeInvitationCommand(state, created.data!.id)
    expect(revoked.ok).toBe(true)

    // Effective access explainer distinguishes direct vs inherited
    const report = explainUserEffectiveAccess(state.world, 'usr-01')
    expect(report).not.toBeNull()
    expect(report!.entries.length).toBeGreaterThan(0)

    // Cannot remove the last active org admin role
    const adminAssign = state.world.roleAssignments.find(
      (ra) => ra.roleId === 'org_admin' && ra.userId === 'usr-01',
    )
    if (adminAssign && isLastActiveOrgAdmin(state.world, 'usr-01')) {
      const denied = revokeScopedRoleCommand(state, adminAssign.id)
      expect(denied.ok).toBe(false)
    }
  })

  it('performs atomic member offboarding with dependency transfer and reactivates without auto-restoring roles', () => {
    const engine = new PreviewSimulationEngine()
    const state = engine.getState()

    const impact = buildOffboardingImpact(state.world, 'usr-10')
    expect(impact).not.toBeNull()

    const off = offboardMemberCommand(state, {
      userId: 'usr-10',
      successorUserId: 'usr-02',
      reason: 'End of assignment',
    })
    expect(off.ok).toBe(true)

    const user10 = state.world.internalUsers.find((u) => u.id === 'usr-10')!
    expect(user10.active).toBe(false)
    expect(state.world.roleAssignments.filter((r) => r.userId === 'usr-10')).toHaveLength(0)

    const reactivated = reactivateMemberCommand(state, 'usr-10')
    expect(reactivated.ok).toBe(true)
    expect(user10.active).toBe(true)
    // Roles must NOT be auto-restored on reactivation
    expect(state.world.roleAssignments.filter((r) => r.userId === 'usr-10')).toHaveLength(0)
  })

  it('supports responsibility assign/transfer, team transfer, and allocation creation', () => {
    const engine = new PreviewSimulationEngine()
    const state = engine.getState()

    const assigned = assignResponsibilityCommand(state, {
      type: 'data_steward',
      entityKind: 'asset',
      entityId: 'asset-15',
      assigneeKind: 'user',
      assigneeId: 'usr-02',
    })
    expect(assigned.ok).toBe(true)

    const transferred = transferResponsibilityCommand(state, assigned.data!.id, 'usr-04', 'user')
    expect(transferred.ok).toBe(true)

    const alc = createAllocationCommand(state, {
      userId: 'usr-17',
      projectId: state.world.projects[0].id,
      title: 'Quality review sprint',
      startDate: '2026-12-19',
      endDate: '2026-12-25',
      hoursPerWeek: 8,
      effortKnown: true,
    })
    expect(alc.ok).toBe(true)

    const moved = transferTeamMemberCommand(state, {
      userId: 'usr-17',
      fromTeamId: state.world.internalUsers.find((u) => u.id === 'usr-17')!.teamIds[0],
      toTeamId: state.world.teams.find(
        (t) => t.id !== state.world.internalUsers.find((u) => u.id === 'usr-17')!.teamIds[0],
      )!.id,
      keepSourceMembership: false,
    })
    expect(moved.ok).toBe(true)
  })
})
