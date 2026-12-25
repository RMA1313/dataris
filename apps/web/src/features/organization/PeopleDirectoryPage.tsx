import { useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import { ArrowRightLeft, Eye, Search, UserPlus } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { matchesSearchQuery } from '../../shared/search/normalize'
import { formatCount } from '../../shared/format'
import { Button } from '../../shared/ui/Button'
import { InspectorPanel } from '../../shared/ui/InspectorPanel'
import { EmptyPlate, ErrorNotice, LoadingPlates } from '../../shared/ui/StateViews'
import { Toast } from '../../shared/ui/Toast'
import { AvatarInitials } from './components/AvatarInitials'
import { OrganizationLayout, useCanLoadOrgPreview } from './OrganizationLayout'
import { InviteMemberDialog } from './OrganizationModals'
import {
  fetchOrgAccess,
  fetchOrgPeople,
  fetchOrgTeams,
  invalidateOrgQueries,
  orgQueryKey,
  transferOrgMember,
  type OrgPersonRowDTO,
} from './organization-api'

type PeopleTab = 'internal' | 'external'
type SortKey = 'name' | 'capacity_free' | 'capacity_load' | 'projects'

export function PeopleDirectoryPage() {
  const { t, i18n } = useTranslation()
  const queryClient = useQueryClient()
  const canLoad = useCanLoadOrgPreview()
  const [searchParams, setSearchParams] = useSearchParams()
  const [activeTab, setActiveTab] = useState<PeopleTab>('internal')
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [inspectedPerson, setInspectedPerson] = useState<OrgPersonRowDTO | null>(null)
  const [inviteOpen, setInviteOpen] = useState(false)
  const [bulkTeamId, setBulkTeamId] = useState('')
  const [toast, setToast] = useState<string | null>(null)
  const lastTriggerRef = useRef<HTMLButtonElement | null>(null)

  const q = searchParams.get('q') ?? ''
  const teamFilter = searchParams.get('team') ?? ''
  const statusFilter = searchParams.get('status') ?? 'active'
  const capacityFilter = searchParams.get('capacity') ?? ''
  const sortBy = (searchParams.get('sort') as SortKey) || 'name'

  const updateParam = (key: string, value: string) => {
    const next = new URLSearchParams(searchParams)
    if (value) next.set(key, value)
    else next.delete(key)
    setSearchParams(next, { replace: true })
  }

  const peopleQuery = useQuery({
    queryKey: orgQueryKey('people'),
    queryFn: fetchOrgPeople,
    enabled: canLoad,
  })
  const teamsQuery = useQuery({
    queryKey: orgQueryKey('teams'),
    queryFn: fetchOrgTeams,
    enabled: canLoad,
  })
  const accessQuery = useQuery({
    queryKey: orgQueryKey('access'),
    queryFn: fetchOrgAccess,
    enabled: canLoad && inviteOpen,
  })

  const bulkTransferMutation = useMutation({
    mutationFn: async () => {
      if (!bulkTeamId || !peopleQuery.data) return
      for (const uid of selectedIds) {
        const person = peopleQuery.data.items.find((p) => p.id === uid)
        if (!person || !person.primary_team_id || person.primary_team_id === bulkTeamId) continue
        await transferOrgMember({
          userId: uid,
          fromTeamId: person.primary_team_id,
          toTeamId: bulkTeamId,
          keepSourceMembership: false,
        })
      }
    },
    onSuccess: () => {
      invalidateOrgQueries(queryClient)
      setSelectedIds([])
      setToast(t('org.people.bulkMoved'))
    },
  })

  const filtered = useMemo(() => {
    const list = peopleQuery.data?.items ?? []
    const matched = list.filter((p) => {
      if (statusFilter === 'active' && !p.active) return false
      if (statusFilter === 'inactive' && p.active) return false
      if (statusFilter === 'transitioning' && p.handover_status !== 'transitioning') return false
      if (teamFilter && !p.team_ids.includes(teamFilter)) return false
      if (capacityFilter === 'free' && p.capacity.remainingCapacityHours < 4) return false
      if (capacityFilter === 'over_allocated' && p.capacity.overAllocationHours <= 0) return false
      if (capacityFilter === 'no_project' && p.active_project_count > 0) return false
      if (capacityFilter === 'unknown_effort' && !p.capacity.hasUnknownEffort) return false
      if (q.trim()) {
        const hay = [
          p.display_name,
          p.title,
          p.primary_team_name ?? '',
          p.org_unit_name ?? '',
          p.primary_role_label ?? '',
          ...p.skills.map((s) => s.name),
        ].join(' ')
        if (!matchesSearchQuery(hay, q)) return false
      }
      return true
    })

    return [...matched].sort((a, b) => {
      if (sortBy === 'capacity_free') {
        return b.capacity.remainingCapacityHours - a.capacity.remainingCapacityHours
      }
      if (sortBy === 'capacity_load') {
        return (b.capacity.utilizationRatio ?? -1) - (a.capacity.utilizationRatio ?? -1)
      }
      if (sortBy === 'projects') {
        return b.active_project_count - a.active_project_count
      }
      return a.display_name.localeCompare(b.display_name, 'fa')
    })
  }, [peopleQuery.data, q, teamFilter, statusFilter, capacityFilter, sortBy])

  const allSelected = filtered.length > 0 && filtered.every((p) => selectedIds.includes(p.id))
  const toggleAll = () => {
    setSelectedIds(allSelected ? [] : filtered.map((p) => p.id))
  }
  const toggleOne = (id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  const canManageTeams = peopleQuery.data?.permissions.can_manage_teams ?? false
  const canManageAccess = peopleQuery.data?.permissions.can_manage_access ?? false
  const externalContacts = peopleQuery.data?.external_contacts ?? []

  return (
    <OrganizationLayout
      title={t('org.people.title')}
      description={t('org.people.subtitle')}
      meta={peopleQuery.data ? formatCount(filtered.length, i18n.language) : undefined}
      variant="wide"
      actions={
        canManageAccess ? (
          <Button type="button" size="sm" onClick={() => setInviteOpen(true)}>
            <UserPlus size={14} aria-hidden="true" />
            <span>{t('org.access.inviteAction')}</span>
          </Button>
        ) : undefined
      }
    >
      {peopleQuery.isPending ? (
        <LoadingPlates count={3} label={t('common.loading')} className="gallery-grid-3" />
      ) : peopleQuery.isError || !peopleQuery.data ? (
        <ErrorNotice message={t('common.unavailable')} onRetry={() => void peopleQuery.refetch()} />
      ) : (
        <>
          {externalContacts.length > 0 && (
            <div className="segment-filter org-subtabs" role="tablist" aria-label={t('org.people.audienceTab')}>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'internal'}
                className={activeTab === 'internal' ? 'segment-btn is-active' : 'segment-btn'}
                onClick={() => setActiveTab('internal')}
              >
                {t('org.people.internalTab')} ({formatCount(peopleQuery.data.items.length, i18n.language)})
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'external'}
                className={activeTab === 'external' ? 'segment-btn is-active' : 'segment-btn'}
                onClick={() => setActiveTab('external')}
              >
                {t('org.people.externalTab')} ({formatCount(externalContacts.length, i18n.language)})
              </button>
            </div>
          )}

          {activeTab === 'external' ? (
            <div className="org-table-wrap">
              <table className="org-dense-table">
                <thead>
                  <tr>
                    <th>{t('org.people.colName')}</th>
                    <th>{t('org.people.colTitle')}</th>
                    <th>{t('org.people.colCustomerOrg')}</th>
                    <th>{t('org.people.colApproval')}</th>
                  </tr>
                </thead>
                <tbody>
                  {externalContacts.map((c) => (
                    <tr key={c.id}>
                      <td>
                        <div className="org-person-cell">
                          <AvatarInitials name={c.display_name} seed={c.id} size="sm" />
                          <strong>{c.display_name}</strong>
                        </div>
                      </td>
                      <td>{c.title}</td>
                      <td>{c.customer_org_name}</td>
                      <td>{c.can_approve_delivery ? t('org.people.canApprove') : t('org.people.viewOnly')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <>
              <div className="toolbar-row org-filter-bar">
                <div className="toolbar-search">
                  <Search size={14} aria-hidden="true" />
                  <input
                    type="search"
                    value={q}
                    onChange={(e) => updateParam('q', e.target.value)}
                    placeholder={t('org.people.searchPlaceholder')}
                    aria-label={t('org.people.searchPlaceholder')}
                  />
                </div>
                <select
                  className="org-select"
                  value={teamFilter}
                  aria-label={t('org.teams.singular')}
                  onChange={(e) => updateParam('team', e.target.value)}
                >
                  <option value="">{t('org.people.allTeams')}</option>
                  {(teamsQuery.data?.items ?? []).map((tm) => (
                    <option key={tm.id} value={tm.id}>{tm.name}</option>
                  ))}
                </select>
                <select
                  className="org-select"
                  value={statusFilter}
                  aria-label={t('org.people.colStatus')}
                  onChange={(e) => updateParam('status', e.target.value)}
                >
                  <option value="active">{t('common.active')}</option>
                  <option value="transitioning">{t('org.people.statusTransitioning')}</option>
                  <option value="inactive">{t('org.people.statusInactive')}</option>
                  <option value="all">{t('common.all')}</option>
                </select>
                <select
                  className="org-select"
                  value={capacityFilter}
                  aria-label={t('org.people.colCapacity')}
                  onChange={(e) => updateParam('capacity', e.target.value)}
                >
                  <option value="">{t('org.people.allCapacities')}</option>
                  <option value="free">{t('org.people.filterFree')}</option>
                  <option value="over_allocated">{t('org.people.filterOver')}</option>
                  <option value="no_project">{t('org.people.filterNoProject')}</option>
                  <option value="unknown_effort">{t('org.people.filterUnknownEffort')}</option>
                </select>
                <select
                  className="org-select"
                  value={sortBy}
                  aria-label={t('org.people.sortBy')}
                  onChange={(e) => updateParam('sort', e.target.value)}
                >
                  <option value="name">{t('org.people.sortName')}</option>
                  <option value="capacity_free">{t('org.people.sortFree')}</option>
                  <option value="capacity_load">{t('org.people.sortLoad')}</option>
                  <option value="projects">{t('org.people.sortProjects')}</option>
                </select>
              </div>

              {selectedIds.length > 0 && canManageTeams && (
                <div className="org-bulk-bar" role="region" aria-label={t('org.people.bulkActions')}>
                  <span>
                    {formatCount(selectedIds.length, i18n.language)} {t('org.people.selectedCount')}
                  </span>
                  <div className="org-bulk-controls">
                    <select
                      className="org-select"
                      value={bulkTeamId}
                      onChange={(e) => setBulkTeamId(e.target.value)}
                      aria-label={t('org.transfer.toTeam')}
                    >
                      <option value="">{t('org.people.chooseTargetTeam')}</option>
                      {(teamsQuery.data?.items ?? [])
                        .filter((tm) => tm.status === 'active')
                        .map((tm) => (
                          <option key={tm.id} value={tm.id}>{tm.name}</option>
                        ))}
                    </select>
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      disabled={!bulkTeamId || bulkTransferMutation.isPending}
                      onClick={() => bulkTransferMutation.mutate()}
                    >
                      <ArrowRightLeft size={13} aria-hidden="true" />
                      <span>{t('org.people.moveTeam')}</span>
                    </Button>
                    <Button type="button" size="sm" variant="ghost" onClick={() => setSelectedIds([])}>
                      {t('common.clear')}
                    </Button>
                  </div>
                </div>
              )}

              {filtered.length === 0 ? (
                <EmptyPlate
                  title={t('org.people.emptyTitle')}
                  action={
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setSearchParams({}, { replace: true })}
                    >
                      {t('common.clear')}
                    </Button>
                  }
                />
              ) : (
                <div className="org-table-wrap">
                  <table className="org-dense-table">
                    <thead>
                      <tr>
                        {canManageTeams && (
                          <th className="org-col-check">
                            <input
                              type="checkbox"
                              checked={allSelected}
                              onChange={toggleAll}
                              aria-label={t('org.people.selectAll')}
                            />
                          </th>
                        )}
                        <th>{t('org.people.colName')}</th>
                        <th>{t('org.people.colTeam')}</th>
                        <th>{t('org.people.colRole')}</th>
                        <th>{t('org.people.colProjects')}</th>
                        <th>{t('org.people.colCapacity')}</th>
                        <th>{t('org.people.colStatus')}</th>
                        <th aria-label={t('common.actions')} />
                      </tr>
                    </thead>
                    <tbody>
                      {filtered.map((person) => {
                        const cap = person.capacity
                        const capText =
                          cap.utilizationRatio !== null
                            ? `${formatCount(Math.round(cap.utilizationRatio * 100), i18n.language)}%`
                            : t('org.capacity.zeroShort')
                        return (
                          <tr key={person.id} className={!person.active ? 'is-muted-row' : undefined}>
                            {canManageTeams && (
                              <td className="org-col-check">
                                <input
                                  type="checkbox"
                                  checked={selectedIds.includes(person.id)}
                                  onChange={() => toggleOne(person.id)}
                                  aria-label={person.display_name}
                                />
                              </td>
                            )}
                            <td>
                              <Link to={`/organization/people/${person.id}`} className="org-person-cell org-person-link">
                                <AvatarInitials name={person.display_name} seed={person.id} size="sm" inactive={!person.active} />
                                <div className="org-person-meta">
                                  <strong>{person.display_name}</strong>
                                  <span>{person.title}</span>
                                </div>
                              </Link>
                            </td>
                            <td>
                              <span>{person.primary_team_name ?? '—'}</span>
                              {person.team_ids.length > 1 && (
                                <span className="org-inline-meta">
                                  +{formatCount(person.team_ids.length - 1, i18n.language)}
                                </span>
                              )}
                            </td>
                            <td>{person.primary_role_label ?? '—'}</td>
                            <td className="org-num-cell">
                              {formatCount(person.active_project_count, i18n.language)}
                            </td>
                            <td>
                              <div className="org-cap-cell">
                                <span
                                  className={
                                    cap.overAllocationHours > 0
                                      ? 'org-cap-text is-over'
                                      : cap.remainingCapacityHours >= 6
                                        ? 'org-cap-text is-free'
                                        : 'org-cap-text'
                                  }
                                >
                                  {capText}
                                </span>
                                <span className="org-cap-sub">
                                  {cap.overAllocationHours > 0
                                    ? `+${formatCount(cap.overAllocationHours, i18n.language)} ${t('org.units.hoursShort')}`
                                    : `${formatCount(cap.remainingCapacityHours, i18n.language)} ${t('org.people.freeHours')}`}
                                  {cap.hasUnknownEffort ? ` · ${t('org.capacity.unknownFlag')}` : ''}
                                </span>
                              </div>
                            </td>
                            <td>
                              <span className={
                                !person.active
                                  ? 'subtle-state-tag is-inactive'
                                  : person.handover_status === 'transitioning'
                                    ? 'subtle-state-tag is-warn'
                                    : 'subtle-state-tag'
                              }>
                                {!person.active
                                  ? t('org.people.statusInactive')
                                  : person.handover_status === 'transitioning'
                                    ? t('org.people.statusTransitioning')
                                    : t('common.active')}
                              </span>
                            </td>
                            <td className="org-col-actions">
                              <button
                                type="button"
                                className="icon-button"
                                aria-label={`${t('org.people.quickInspect')} ${person.display_name}`}
                                onClick={(e) => {
                                  lastTriggerRef.current = e.currentTarget
                                  setInspectedPerson(person)
                                }}
                              >
                                <Eye size={15} aria-hidden="true" />
                              </button>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </>
      )}

      <InspectorPanel
        open={Boolean(inspectedPerson)}
        title={inspectedPerson?.display_name ?? ''}
        subtitle={inspectedPerson?.title}
        fullPageTo={inspectedPerson ? `/organization/people/${inspectedPerson.id}` : undefined}
        returnFocusRef={lastTriggerRef}
        onClose={() => setInspectedPerson(null)}
      >
        {inspectedPerson && (
          <div className="org-inspector-body">
            <div className="org-inspector-row">
              <span>{t('org.people.colTeam')}</span>
              <strong>{inspectedPerson.primary_team_name ?? '—'}</strong>
            </div>
            <div className="org-inspector-row">
              <span>{t('org.people.colUnit')}</span>
              <strong>{inspectedPerson.org_unit_name ?? '—'}</strong>
            </div>
            <div className="org-inspector-row">
              <span>{t('org.people.colRole')}</span>
              <strong>{inspectedPerson.primary_role_label ?? '—'}</strong>
            </div>
            <div className="org-inspector-row">
              <span>{t('org.people.colProjects')}</span>
              <strong>{formatCount(inspectedPerson.active_project_count, i18n.language)}</strong>
            </div>
            <div className="org-inspector-row">
              <span>{t('org.people.colResponsibilities')}</span>
              <strong>{formatCount(inspectedPerson.responsibility_count, i18n.language)}</strong>
            </div>
            <div className="org-inspector-row">
              <span>{t('org.people.colCapacity')}</span>
              <strong>
                {formatCount(inspectedPerson.capacity.plannedAllocationHours, i18n.language)} /{' '}
                {formatCount(inspectedPerson.capacity.availableCapacityHours, i18n.language)} {t('org.units.hoursShort')}
              </strong>
            </div>
            {inspectedPerson.skills.length > 0 && (
              <div className="org-inspector-section">
                <h3>{t('org.tabs.skills')}</h3>
                <ul className="org-plain-list">
                  {inspectedPerson.skills.map((s) => (
                    <li key={s.id}>
                      <span>{s.name}</span>
                      <span className="org-muted-copy">
                        {s.proficiency ? t(`org.skills.levels.${s.proficiency}`) : t('org.skills.unknown')}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </InspectorPanel>

      {inviteOpen && accessQuery.data && (
        <InviteMemberDialog
          open={inviteOpen}
          workspaces={accessQuery.data.workspaces}
          teams={accessQuery.data.teams}
          roles={accessQuery.data.roles}
          onClose={() => setInviteOpen(false)}
          onInvited={(msg) => setToast(msg)}
        />
      )}

      {toast && <Toast message={toast} onDismiss={() => setToast(null)} />}
    </OrganizationLayout>
  )
}
