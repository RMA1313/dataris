import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { Archive, Trash2, UserPlus } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { formatCount } from '../../shared/format'
import { Button } from '../../shared/ui/Button'
import { ConfirmDialog } from '../../shared/ui/ConfirmDialog'
import { ErrorNotice, LoadingPlates } from '../../shared/ui/StateViews'
import { Toast } from '../../shared/ui/Toast'
import { AvatarInitials } from './components/AvatarInitials'
import { TeamMark } from './components/TeamMark'
import { OrganizationLayout, useCanLoadOrgPreview } from './OrganizationLayout'
import {
  addOrgTeamMember,
  archiveOrgTeam,
  fetchOrgTeamDetail,
  invalidateOrgQueries,
  orgQueryKey,
  removeOrgTeamMember,
} from './organization-api'

export function TeamDetailPage() {
  const { teamId = '' } = useParams()
  const { t, i18n } = useTranslation()
  const queryClient = useQueryClient()
  const canLoad = useCanLoadOrgPreview()
  const [candidateId, setCandidateId] = useState('')
  const [candidateRole, setCandidateRole] = useState('member')
  const [confirmArchive, setConfirmArchive] = useState(false)
  const [toast, setToast] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const detailQuery = useQuery({
    queryKey: orgQueryKey('team', teamId),
    queryFn: () => fetchOrgTeamDetail(teamId),
    enabled: canLoad && Boolean(teamId),
  })

  const addMutation = useMutation({
    mutationFn: () => addOrgTeamMember(teamId, candidateId, candidateRole),
    onSuccess: () => {
      invalidateOrgQueries(queryClient)
      setCandidateId('')
      setError(null)
      setToast(t('org.teams.memberAdded'))
    },
    onError: (err: Error) => setError(err.message),
  })

  const removeMutation = useMutation({
    mutationFn: (userId: string) => removeOrgTeamMember(teamId, userId),
    onSuccess: () => {
      invalidateOrgQueries(queryClient)
      setError(null)
      setToast(t('org.teams.memberRemoved'))
    },
    onError: (err: Error) => setError(err.message),
  })

  const archiveMutation = useMutation({
    mutationFn: () => archiveOrgTeam(teamId),
    onSuccess: () => {
      invalidateOrgQueries(queryClient)
      setConfirmArchive(false)
      setToast(t('org.teams.archived'))
    },
    onError: (err: Error) => {
      setConfirmArchive(false)
      setError(err.message)
    },
  })

  const data = detailQuery.data

  return (
    <OrganizationLayout
      title={data?.team.name ?? t('org.teams.detail')}
      description={data?.team.mission}
      variant="wide"
      actions={
        data?.can_manage && data.team.status === 'active' ? (
          <Button type="button" variant="destructive" size="sm" onClick={() => setConfirmArchive(true)}>
            <Archive size={14} aria-hidden="true" />
            <span>{t('org.teams.archiveAction')}</span>
          </Button>
        ) : undefined
      }
    >
      {detailQuery.isPending ? (
        <LoadingPlates count={2} label={t('common.loading')} />
      ) : detailQuery.isError || !data ? (
        <ErrorNotice message={t('common.unavailable')} onRetry={() => void detailQuery.refetch()} />
      ) : (
        <div className="org-team-detail">
          <div className="org-team-detail-banner">
            <TeamMark seed={data.team.mark_seed} size={42} crossUnit={data.team.is_cross_unit} />
            <div className="org-ledger-item">
              <span className="org-ledger-label">{t('org.teams.scopeLabel')}</span>
              <strong className="org-ledger-value">{data.team.scope || '—'}</strong>
            </div>
            <div className="org-ledger-item">
              <span className="org-ledger-label">{t('org.people.colStatus')}</span>
              <strong className="org-ledger-value">
                {data.team.status === 'archived' ? t('common.archived') : t('common.active')}
              </strong>
            </div>
            {data.team.is_cross_unit && (
              <span className="subtle-state-tag">{t('org.teams.crossUnit')}</span>
            )}
          </div>

          {error && <p className="org-form-error" role="alert">{error}</p>}

          <section className="org-section">
            <div className="org-section-head">
              <h2>{t('org.teams.members')}</h2>
              <span className="org-section-count">{formatCount(data.members.length, i18n.language)}</span>
            </div>

            {data.can_manage && data.all_candidates.length > 0 && data.team.status === 'active' && (
              <div className="inline-add-bar">
                <label className="inline-add-field">
                  <span>{t('org.teams.addMemberLabel')}</span>
                  <select value={candidateId} onChange={(e) => setCandidateId(e.target.value)}>
                    <option value="">{t('org.teams.selectMember')}</option>
                    {data.all_candidates.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.display_name} · {c.title}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="inline-add-field inline-add-role">
                  <span>{t('org.people.colRole')}</span>
                  <select value={candidateRole} onChange={(e) => setCandidateRole(e.target.value)}>
                    <option value="member">{t('org.teamRoles.member')}</option>
                    <option value="senior">{t('org.teamRoles.senior')}</option>
                    <option value="contributor">{t('org.teamRoles.contributor')}</option>
                  </select>
                </label>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={!candidateId || addMutation.isPending}
                  onClick={() => addMutation.mutate()}
                >
                  <UserPlus size={14} aria-hidden="true" />
                  <span>{t('org.teams.addAction')}</span>
                </Button>
              </div>
            )}

            <div className="org-table-wrap">
              <table className="org-dense-table">
                <thead>
                  <tr>
                    <th>{t('org.people.colName')}</th>
                    <th>{t('org.people.colRole')}</th>
                    <th>{t('org.people.colCapacity')}</th>
                    {data.can_manage && <th aria-label={t('common.actions')} />}
                  </tr>
                </thead>
                <tbody>
                  {data.members.map((m) => (
                    <tr key={m.id}>
                      <td>
                        <Link to={`/organization/people/${m.id}`} className="org-person-cell org-person-link">
                          <AvatarInitials name={m.display_name} seed={m.id} size="sm" inactive={!m.active} />
                          <div className="org-person-meta">
                            <strong>{m.display_name}</strong>
                            <span>{m.title}</span>
                          </div>
                        </Link>
                      </td>
                      <td>{t(`org.teamRoles.${m.team_role}`)}</td>
                      <td>
                        {m.capacity.utilizationRatio !== null
                          ? `${formatCount(Math.round(m.capacity.utilizationRatio * 100), i18n.language)}%`
                          : '—'}
                      </td>
                      {data.can_manage && (
                        <td className="org-col-actions">
                          {m.id !== data.team.lead_user_id && (
                            <button
                              type="button"
                              className="icon-button"
                              aria-label={`${t('workspace.remove')} ${m.display_name}`}
                              disabled={removeMutation.isPending}
                              onClick={() => removeMutation.mutate(m.id)}
                            >
                              <Trash2 size={14} aria-hidden="true" />
                            </button>
                          )}
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <div className="org-two-col">
            <section className="org-section">
              <div className="org-section-head">
                <h2>{t('org.tabs.projects')}</h2>
                <span className="org-section-count">{formatCount(data.projects.length, i18n.language)}</span>
              </div>
              <ul className="org-ledger-list">
                {data.projects.map((p) => (
                  <li key={p.id} className="org-simple-row">
                    <Link to={`/workspaces/${p.workspace_id}/projects/${p.id}`} className="org-inline-link">
                      {p.name}
                    </Link>
                    <span className="org-muted-copy">{p.is_lead_team ? t('org.teams.leadTeam') : p.phase}</span>
                  </li>
                ))}
              </ul>
            </section>

            <section className="org-section">
              <div className="org-section-head">
                <h2>{t('org.tabs.skills')}</h2>
                <span className="org-section-count">{formatCount(data.skills.length, i18n.language)}</span>
              </div>
              <ul className="org-ledger-list">
                {data.skills.slice(0, 10).map((s) => (
                  <li key={s.id} className="org-simple-row">
                    <span>{s.name}</span>
                    <span className="org-muted-copy">
                      {formatCount(s.member_count, i18n.language)} {t('org.teams.membersUnit')}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={confirmArchive}
        title={t('org.teams.archiveTitle')}
        description={t('org.teams.archiveDesc')}
        confirmLabel={t('org.teams.archiveAction')}
        cancelLabel={t('common.cancel')}
        destructive
        pending={archiveMutation.isPending}
        onCancel={() => setConfirmArchive(false)}
        onConfirm={() => archiveMutation.mutate()}
      />

      {toast && <Toast message={toast} onDismiss={() => setToast(null)} />}
    </OrganizationLayout>
  )
}
