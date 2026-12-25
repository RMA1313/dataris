import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { ArrowRightLeft, RotateCcw, UserX } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { formatCount } from '../../shared/format'
import { Button } from '../../shared/ui/Button'
import { SectionTabs, type SectionTabItem } from '../../shared/ui/SectionTabs'
import { ErrorNotice, LoadingPlates } from '../../shared/ui/StateViews'
import { Toast } from '../../shared/ui/Toast'
import { AvatarInitials } from './components/AvatarInitials'
import { OrganizationLayout, useCanLoadOrgPreview } from './OrganizationLayout'
import { OffboardingWizardDialog, TransferMemberDialog } from './OrganizationModals'
import {
  fetchOrgPeople,
  fetchOrgPerson,
  fetchOrgTeams,
  invalidateOrgQueries,
  orgQueryKey,
  reactivateOrgPerson,
} from './organization-api'

type ProfileTab = 'overview' | 'tasks' | 'projects' | 'skills' | 'responsibilities' | 'access' | 'history'

export function PersonProfilePage() {
  const { personId = '' } = useParams()
  const { t, i18n } = useTranslation()
  const queryClient = useQueryClient()
  const canLoad = useCanLoadOrgPreview()
  const [activeTab, setActiveTab] = useState<ProfileTab>('overview')
  const [transferOpen, setTransferOpen] = useState(false)
  const [offboardOpen, setOffboardOpen] = useState(false)
  const [toast, setToast] = useState<string | null>(null)

  const profileQuery = useQuery({
    queryKey: orgQueryKey('person', personId),
    queryFn: () => fetchOrgPerson(personId),
    enabled: canLoad && Boolean(personId),
  })
  const teamsQuery = useQuery({
    queryKey: orgQueryKey('teams'),
    queryFn: fetchOrgTeams,
    enabled: canLoad && transferOpen,
  })
  const peopleQuery = useQuery({
    queryKey: orgQueryKey('people'),
    queryFn: fetchOrgPeople,
    enabled: canLoad && offboardOpen,
  })

  const reactivateMutation = useMutation({
    mutationFn: () => reactivateOrgPerson(personId),
    onSuccess: () => {
      invalidateOrgQueries(queryClient)
      setToast(t('org.profile.reactivated'))
    },
  })

  const data = profileQuery.data
  const person = data?.person

  const tabs: SectionTabItem<ProfileTab>[] = [
    { id: 'overview', label: t('org.profile.tabs.overview') },
    { id: 'tasks', label: t('org.profile.tabs.tasks'), count: data ? formatCount(data.tasks.length, i18n.language) : undefined },
    { id: 'projects', label: t('org.profile.tabs.projects'), count: data ? formatCount(data.projects.length, i18n.language) : undefined },
    { id: 'skills', label: t('org.profile.tabs.skills'), count: data ? formatCount(data.skills.length, i18n.language) : undefined },
    { id: 'responsibilities', label: t('org.profile.tabs.responsibilities'), count: data ? formatCount(data.responsibilities.length, i18n.language) : undefined },
    ...(data?.access ? [{ id: 'access' as const, label: t('org.profile.tabs.access') }] : []),
    { id: 'history', label: t('org.profile.tabs.history') },
  ]

  const utilPct =
    data?.capacity.utilizationRatio !== null && data?.capacity.utilizationRatio !== undefined
      ? Math.round(data.capacity.utilizationRatio * 100)
      : null

  return (
    <OrganizationLayout
      title={person?.display_name ?? t('org.profile.title')}
      description={person?.title}
      variant="wide"
      actions={
        data && person && (data.can_manage_org || data.can_manage_teams) ? (
          <>
            {person.active && person.teams.length > 0 && data.can_manage_teams && (
              <Button type="button" variant="secondary" size="sm" onClick={() => setTransferOpen(true)}>
                <ArrowRightLeft size={14} aria-hidden="true" />
                <span>{t('org.transfer.action')}</span>
              </Button>
            )}
            {person.active && data.can_manage_org && (
              <Button type="button" variant="destructive" size="sm" onClick={() => setOffboardOpen(true)}>
                <UserX size={14} aria-hidden="true" />
                <span>{t('org.offboard.action')}</span>
              </Button>
            )}
            {!person.active && data.can_manage_org && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={reactivateMutation.isPending}
                onClick={() => reactivateMutation.mutate()}
              >
                <RotateCcw size={14} aria-hidden="true" />
                <span>{t('org.profile.reactivate')}</span>
              </Button>
            )}
          </>
        ) : undefined
      }
    >
      {profileQuery.isPending ? (
        <LoadingPlates count={2} label={t('common.loading')} />
      ) : profileQuery.isError || !data || !person ? (
        <ErrorNotice message={t('common.unavailable')} onRetry={() => void profileQuery.refetch()} />
      ) : (
        <div className="org-profile-shell">
          <div className="org-profile-identity">
            <AvatarInitials name={person.display_name} seed={person.id} size="lg" inactive={!person.active} />
            <div className="org-profile-meta-grid">
              <div className="org-ledger-item">
                <span className="org-ledger-label">{t('org.people.colStatus')}</span>
                <strong className="org-ledger-value">
                  {!person.active
                    ? t('org.people.statusInactive')
                    : person.handover_status === 'transitioning'
                      ? t('org.people.statusTransitioning')
                      : t('common.active')}
                </strong>
              </div>
              <div className="org-ledger-item">
                <span className="org-ledger-label">{t('org.people.colUnit')}</span>
                <strong className="org-ledger-value">{person.org_unit_name ?? '—'}</strong>
              </div>
              <div className="org-ledger-item">
                <span className="org-ledger-label">{t('org.profile.reportsTo')}</span>
                <strong className="org-ledger-value">
                  {person.reports_to_user_id ? (
                    <Link to={`/organization/people/${person.reports_to_user_id}`} className="org-inline-link">
                      {person.reports_to_name}
                    </Link>
                  ) : '—'}
                </strong>
              </div>
              <div className="org-ledger-item">
                <span className="org-ledger-label">{t('org.profile.weeklyLoad')}</span>
                <strong className={data.capacity.overAllocationHours > 0 ? 'org-ledger-value is-over' : 'org-ledger-value'}>
                  {utilPct !== null ? `${formatCount(utilPct, i18n.language)}%` : t('org.capacity.zeroShort')}
                  <span className="org-inline-meta">
                    ({formatCount(data.capacity.plannedAllocationHours, i18n.language)} /{' '}
                    {formatCount(data.capacity.availableCapacityHours, i18n.language)} {t('org.units.hoursShort')})
                  </span>
                </strong>
              </div>
            </div>
          </div>

          {person.handover_note && (
            <div className="org-inline-callout">
              <strong>{t('org.profile.handoverNote')}:</strong> {person.handover_note}
            </div>
          )}

          <SectionTabs
            items={tabs}
            activeId={activeTab}
            onChange={setActiveTab}
            ariaLabel={t('org.profile.title')}
          />

          <div className="org-tab-body">
            {activeTab === 'overview' && (
              <div className="org-two-col">
                <section className="org-section">
                  <div className="org-section-head">
                    <h2>{t('org.tabs.teams')}</h2>
                  </div>
                  {person.teams.length === 0 ? (
                    <p className="org-quiet-note">{t('org.profile.noTeams')}</p>
                  ) : (
                    <ul className="org-ledger-list">
                      {person.teams.map((tm) => (
                        <li key={tm.id} className="org-simple-row">
                          <Link to={`/organization/teams/${tm.id}`} className="org-inline-link">
                            {tm.name}
                          </Link>
                          <span className="org-muted-copy">{t(`org.teamRoles.${tm.role}`)}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>

                <section className="org-section">
                  <div className="org-section-head">
                    <h2>{t('navigation.workspaces')}</h2>
                  </div>
                  {person.workspaces.length === 0 ? (
                    <p className="org-quiet-note">{t('org.profile.noWorkspaces')}</p>
                  ) : (
                    <ul className="org-ledger-list">
                      {person.workspaces.map((ws) => (
                        <li key={ws.id} className="org-simple-row">
                          <Link to={`/workspaces/${ws.id}`} className="org-inline-link">
                            {ws.name}
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>

                {person.email && (
                  <section className="org-section">
                    <div className="org-section-head">
                      <h2>{t('org.profile.contact')}</h2>
                    </div>
                    <p className="org-quiet-note" dir="ltr">{person.email}</p>
                  </section>
                )}
              </div>
            )}

            {activeTab === 'tasks' && (
              <div className="org-table-wrap">
                {data.tasks.length === 0 ? (
                  <p className="org-quiet-note">{t('org.profile.noTasks')}</p>
                ) : (
                  <table className="org-dense-table">
                    <thead>
                      <tr>
                        <th>{t('org.profile.colTask')}</th>
                        <th>{t('common.project')}</th>
                        <th>{t('org.people.colStatus')}</th>
                        <th>{t('org.profile.colDue')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.tasks.map((tk) => (
                        <tr key={tk.id}>
                          <td>{tk.title}</td>
                          <td>{tk.project_name}</td>
                          <td><span className="subtle-state-tag">{tk.status}</span></td>
                          <td dir="ltr">{tk.due_at ? tk.due_at.slice(0, 10) : '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            )}

            {activeTab === 'projects' && (
              <div className="org-table-wrap">
                {data.projects.length === 0 ? (
                  <p className="org-quiet-note">{t('org.profile.noProjects')}</p>
                ) : (
                  <table className="org-dense-table">
                    <thead>
                      <tr>
                        <th>{t('common.project')}</th>
                        <th>{t('org.people.colRole')}</th>
                        <th>{t('org.people.colStatus')}</th>
                        <th>{t('org.profile.openTasks')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.projects.map((p) => (
                        <tr key={p.id}>
                          <td>
                            <Link to={`/workspaces/${p.workspace_id}/projects/${p.id}`} className="org-inline-link">
                              {p.name}
                            </Link>
                          </td>
                          <td>{p.role === 'manager' ? t('org.profile.manager') : t('org.profile.member')}</td>
                          <td>{p.execution_status}</td>
                          <td className="org-num-cell">{formatCount(p.open_tasks, i18n.language)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            )}

            {activeTab === 'skills' && (
              <div className="org-table-wrap">
                {data.skills.length === 0 ? (
                  <p className="org-quiet-note">{t('org.profile.noSkills')}</p>
                ) : (
                  <table className="org-dense-table">
                    <thead>
                      <tr>
                        <th>{t('org.skills.colSkill')}</th>
                        <th>{t('org.skills.colCategory')}</th>
                        <th>{t('org.skills.colLevel')}</th>
                        <th>{t('org.skills.colVerification')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.skills.map((s) => (
                        <tr key={s.id}>
                          <td><strong>{s.name}</strong></td>
                          <td>{t(`org.skills.categories.${s.category}`)}</td>
                          <td>{s.proficiency ? t(`org.skills.levels.${s.proficiency}`) : t('org.skills.unknown')}</td>
                          <td>{s.verification === 'verified' ? t('org.skills.verified') : t('org.skills.selfReported')}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            )}

            {activeTab === 'responsibilities' && (
              <div className="org-table-wrap">
                {data.responsibilities.length === 0 ? (
                  <p className="org-quiet-note">{t('org.profile.noResponsibilities')}</p>
                ) : (
                  <table className="org-dense-table">
                    <thead>
                      <tr>
                        <th>{t('org.resp.colType')}</th>
                        <th>{t('org.resp.colEntity')}</th>
                        <th>{t('org.resp.colBackup')}</th>
                        <th>{t('org.people.colStatus')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.responsibilities.map((r) => (
                        <tr key={r.id}>
                          <td>{t(`org.resp.types.${r.type}`)}</td>
                          <td>{r.entity_name}</td>
                          <td>{r.backup_name ?? '—'}</td>
                          <td><span className={r.status === 'expiring' ? 'subtle-state-tag is-warn' : 'subtle-state-tag'}>{r.status}</span></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            )}

            {activeTab === 'access' && data.access && (
              <div className="org-section">
                <p className="org-muted-copy">{t('org.access.effectiveHint')}</p>
                <div className="org-table-wrap">
                  <table className="org-dense-table">
                    <thead>
                      <tr>
                        <th>{t('org.access.roleLabel')}</th>
                        <th>{t('org.access.scopeLabel')}</th>
                        <th>{t('org.access.sourceLabel')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.access.assignments.map((a) => (
                        <tr key={a.id}>
                          <td><strong>{a.roleName}</strong></td>
                          <td>{a.scopeEntityName}</td>
                          <td>{t(`org.access.sources.${a.source}`)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {activeTab === 'history' && (
              <ul className="org-ledger-list">
                {data.history.length === 0 ? (
                  <li className="org-quiet-note">{t('org.profile.noHistory')}</li>
                ) : (
                  data.history.map((ev) => (
                    <li key={ev.id} className="org-activity-row">
                      <div className="org-activity-body">
                        <strong>{ev.summary}</strong>
                        <span>{ev.actor_name}</span>
                      </div>
                      <time className="org-activity-time" dir="ltr">{ev.created_at.slice(0, 10)}</time>
                    </li>
                  ))
                )}
              </ul>
            )}
          </div>
        </div>
      )}

      {transferOpen && person && teamsQuery.data && (
        <TransferMemberDialog
          open={transferOpen}
          personId={person.id}
          personName={person.display_name}
          currentTeamIds={person.teams.map((tm) => tm.id)}
          teams={teamsQuery.data.items.filter((tm) => tm.status === 'active').map((tm) => ({ id: tm.id, name: tm.name }))}
          onClose={() => setTransferOpen(false)}
          onDone={(msg) => setToast(msg)}
        />
      )}

      {offboardOpen && person && peopleQuery.data && (
        <OffboardingWizardDialog
          open={offboardOpen}
          personId={person.id}
          personName={person.display_name}
          successorOptions={peopleQuery.data.items.filter((p) => p.active).map((p) => ({ id: p.id, display_name: p.display_name }))}
          onClose={() => setOffboardOpen(false)}
          onDone={(msg) => setToast(msg)}
        />
      )}

      {toast && <Toast message={toast} onDismiss={() => setToast(null)} />}
    </OrganizationLayout>
  )
}
