import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowLeft, Plus } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { formatCount } from '../../shared/format'
import { Button } from '../../shared/ui/Button'
import { EmptyPlate, ErrorNotice, LoadingPlates } from '../../shared/ui/StateViews'
import { Toast } from '../../shared/ui/Toast'
import { AvatarInitials } from './components/AvatarInitials'
import { TeamMark } from './components/TeamMark'
import { OrganizationLayout, useCanLoadOrgPreview } from './OrganizationLayout'
import { CreateTeamDialog } from './OrganizationModals'
import { fetchOrgPeople, fetchOrgTeams, orgQueryKey } from './organization-api'

export function TeamsPage() {
  const { t, i18n } = useTranslation()
  const navigate = useNavigate()
  const canLoad = useCanLoadOrgPreview()
  const [unitFilter, setUnitFilter] = useState('')
  const [createOpen, setCreateOpen] = useState(false)
  const [toast, setToast] = useState<string | null>(null)

  const teamsQuery = useQuery({
    queryKey: orgQueryKey('teams'),
    queryFn: fetchOrgTeams,
    enabled: canLoad,
  })
  const peopleQuery = useQuery({
    queryKey: orgQueryKey('people'),
    queryFn: fetchOrgPeople,
    enabled: canLoad && createOpen,
  })

  const teams = (teamsQuery.data?.items ?? []).filter((tm) => {
    if (unitFilter === 'cross') return tm.is_cross_unit
    if (unitFilter && tm.org_unit_id !== unitFilter) return false
    return true
  })

  return (
    <OrganizationLayout
      title={t('org.teams.title')}
      description={t('org.teams.subtitle')}
      meta={teamsQuery.data ? formatCount(teams.length, i18n.language) : undefined}
      variant="wide"
      actions={
        teamsQuery.data?.can_manage ? (
          <Button type="button" size="sm" onClick={() => setCreateOpen(true)}>
            <Plus size={14} aria-hidden="true" />
            <span>{t('org.teams.createAction')}</span>
          </Button>
        ) : undefined
      }
    >
      {teamsQuery.isPending ? (
        <LoadingPlates count={3} label={t('common.loading')} className="gallery-grid-3" />
      ) : teamsQuery.isError || !teamsQuery.data ? (
        <ErrorNotice message={t('common.unavailable')} onRetry={() => void teamsQuery.refetch()} />
      ) : (
        <>
          <div className="toolbar-row">
            <div className="segment-filter" role="group" aria-label={t('org.teams.filterByUnit')}>
              <button
                type="button"
                className={unitFilter === '' ? 'segment-btn is-active' : 'segment-btn'}
                onClick={() => setUnitFilter('')}
              >
                {t('common.all')}
              </button>
              <button
                type="button"
                className={unitFilter === 'cross' ? 'segment-btn is-active' : 'segment-btn'}
                onClick={() => setUnitFilter('cross')}
              >
                {t('org.teams.crossUnit')}
              </button>
              {teamsQuery.data.units.slice(0, 4).map((u) => (
                <button
                  key={u.id}
                  type="button"
                  className={unitFilter === u.id ? 'segment-btn is-active' : 'segment-btn'}
                  onClick={() => setUnitFilter(u.id)}
                >
                  {u.name}
                </button>
              ))}
            </div>
          </div>

          {teams.length === 0 ? (
            <EmptyPlate title={t('org.teams.emptyTitle')} />
          ) : (
            <ul className="org-teams-grid">
              {teams.map((team) => {
                const utilPct =
                  team.capacity.utilization_ratio !== null
                    ? Math.round(team.capacity.utilization_ratio * 100)
                    : null
                return (
                  <li key={team.id}>
                    <Link to={`/organization/teams/${team.id}`} className="org-team-plate">
                      <div className="org-team-plate-head">
                        <TeamMark seed={team.mark_seed} size={34} crossUnit={team.is_cross_unit} />
                        <div className="org-team-plate-badges">
                          {team.is_cross_unit && (
                            <span className="subtle-state-tag">{t('org.teams.crossUnit')}</span>
                          )}
                          {team.status === 'archived' && (
                            <span className="subtle-state-tag is-inactive">{t('common.archived')}</span>
                          )}
                        </div>
                        <ArrowLeft size={15} className="directional-icon-flip org-team-arrow" aria-hidden="true" />
                      </div>

                      <div className="org-team-plate-body">
                        <strong>{team.name}</strong>
                        <p>{team.mission}</p>
                      </div>

                      <div className="org-team-plate-foot">
                        <div className="org-avatar-stack">
                          {team.member_preview.map((m) => (
                            <AvatarInitials key={m.id} name={m.name} seed={m.id} size="xs" />
                          ))}
                          <span className="org-stack-count">
                            {formatCount(team.member_count, i18n.language)} {t('org.teams.membersUnit')}
                          </span>
                        </div>
                        <div className="org-team-stats">
                          <span>
                            {formatCount(team.active_project_count, i18n.language)} {t('org.overview.activeProjects')}
                          </span>
                          <span className={team.capacity.over_allocated_count > 0 ? 'is-over' : undefined}>
                            {utilPct !== null ? `${formatCount(utilPct, i18n.language)}%` : '—'}
                          </span>
                        </div>
                      </div>
                    </Link>
                  </li>
                )
              })}
            </ul>
          )}
        </>
      )}

      {createOpen && teamsQuery.data && (
        <CreateTeamDialog
          open={createOpen}
          units={teamsQuery.data.units.map((u) => ({ id: u.id, name: u.name }))}
          peopleOptions={(peopleQuery.data?.items ?? [])
            .filter((p) => p.active)
            .map((p) => ({ id: p.id, display_name: p.display_name }))}
          onClose={() => setCreateOpen(false)}
          onCreated={(id) => {
            setToast(t('org.teams.created'))
            navigate(`/organization/teams/${id}`)
          }}
        />
      )}

      {toast && <Toast message={toast} onDismiss={() => setToast(null)} />}
    </OrganizationLayout>
  )
}
