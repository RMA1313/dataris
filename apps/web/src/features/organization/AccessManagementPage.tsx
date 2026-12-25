import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useSearchParams } from 'react-router-dom'
import { Check, RefreshCw, ShieldAlert, Trash2, UserPlus } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { formatCount } from '../../shared/format'
import { Button } from '../../shared/ui/Button'
import { SectionTabs, type SectionTabItem } from '../../shared/ui/SectionTabs'
import { ErrorNotice, LoadingPlates } from '../../shared/ui/StateViews'
import { Toast } from '../../shared/ui/Toast'
import { OrganizationLayout, useCanLoadOrgPreview } from './OrganizationLayout'
import { InviteMemberDialog } from './OrganizationModals'
import {
  fetchOrgAccess,
  invalidateOrgQueries,
  orgQueryKey,
  resendOrgInvitation,
  revokeOrgInvitation,
  revokeOrgRole,
} from './organization-api'

type AccessTab = 'roles' | 'effective' | 'invitations'

const OPERATIONS = [
  'view',
  'create',
  'edit',
  'manage_members',
  'assign_responsibility',
  'execute',
  'review',
  'approve',
  'publish',
  'export',
  'manage_access',
  'archive',
] as const

export function AccessManagementPage() {
  const { t, i18n } = useTranslation()
  const queryClient = useQueryClient()
  const canLoad = useCanLoadOrgPreview()
  const [searchParams, setSearchParams] = useSearchParams()
  const initialTab = (searchParams.get('tab') as AccessTab) || 'roles'
  const [activeTab, setActiveTab] = useState<AccessTab>(
    initialTab === 'effective' || initialTab === 'invitations' ? initialTab : 'roles',
  )
  const [compareA, setCompareA] = useState('')
  const [compareB, setCompareB] = useState('')
  const [inviteOpen, setInviteOpen] = useState(false)
  const [toast, setToast] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const accessQuery = useQuery({
    queryKey: orgQueryKey('access'),
    queryFn: fetchOrgAccess,
    enabled: canLoad,
  })

  const revokeRoleMutation = useMutation({
    mutationFn: (id: string) => revokeOrgRole(id),
    onSuccess: () => {
      invalidateOrgQueries(queryClient)
      setError(null)
      setToast(t('org.access.roleRevoked'))
    },
    onError: (err: Error) => setError(err.message),
  })

  const resendMutation = useMutation({
    mutationFn: (id: string) => resendOrgInvitation(id),
    onSuccess: () => {
      invalidateOrgQueries(queryClient)
      setToast(t('org.access.inviteResent'))
    },
    onError: (err: Error) => setError(err.message),
  })

  const revokeInviteMutation = useMutation({
    mutationFn: (id: string) => revokeOrgInvitation(id),
    onSuccess: () => {
      invalidateOrgQueries(queryClient)
      setToast(t('org.access.inviteRevoked'))
    },
    onError: (err: Error) => setError(err.message),
  })

  const data = accessQuery.data
  const roleA = data?.roles.find((r) => r.id === compareA)
  const roleB = data?.roles.find((r) => r.id === compareB)

  const tabs: SectionTabItem<AccessTab>[] = [
    { id: 'roles', label: t('org.access.tabRoles'), count: data ? formatCount(data.roles.length, i18n.language) : undefined },
    { id: 'effective', label: t('org.access.tabEffective') },
    { id: 'invitations', label: t('org.access.tabInvitations'), count: data ? formatCount(data.invitations.length, i18n.language) : undefined },
  ]

  const changeTab = (tab: AccessTab) => {
    setActiveTab(tab)
    const next = new URLSearchParams(searchParams)
    if (tab === 'roles') next.delete('tab')
    else next.set('tab', tab)
    setSearchParams(next, { replace: true })
  }

  return (
    <OrganizationLayout
      title={t('org.access.title')}
      description={t('org.access.subtitle')}
      variant="wide"
      actions={
        data?.can_manage ? (
          <Button type="button" size="sm" onClick={() => setInviteOpen(true)}>
            <UserPlus size={14} aria-hidden="true" />
            <span>{t('org.access.inviteAction')}</span>
          </Button>
        ) : undefined
      }
    >
      {accessQuery.isPending ? (
        <LoadingPlates count={2} label={t('common.loading')} />
      ) : accessQuery.isError || !data ? (
        <ErrorNotice message={t('common.unavailable')} onRetry={() => void accessQuery.refetch()} />
      ) : (
        <>
          <SectionTabs
            items={tabs}
            activeId={activeTab}
            onChange={changeTab}
            ariaLabel={t('org.access.title')}
          />

          {error && (
            <p className="org-form-error" role="alert">
              <ShieldAlert size={14} aria-hidden="true" /> {error}
            </p>
          )}

          {activeTab === 'roles' && (
            <div className="org-tab-body">
              <div className="org-matrix-wrap">
                <table className="org-matrix-table">
                  <thead>
                    <tr>
                      <th className="org-sticky-col">{t('org.access.roleLabel')}</th>
                      <th>{t('org.access.scopeLabel')}</th>
                      <th>{t('org.teams.members')}</th>
                      {OPERATIONS.map((op) => (
                        <th key={op}>
                          <span className="org-matrix-head-label">{t(`org.access.ops.${op}`)}</span>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {data.roles.map((role) => (
                      <tr key={role.id}>
                        <td className="org-sticky-col">
                          <div className="org-role-name-cell">
                            <strong>{role.name}</strong>
                            <span>
                              {role.isExternal ? t('org.access.externalRole') : role.origin === 'built_in' ? t('org.access.builtIn') : t('org.access.previewRole')}
                            </span>
                          </div>
                        </td>
                        <td>{t(`org.access.scopes.${role.scope}`)}</td>
                        <td className="org-num-cell">{formatCount(role.member_count, i18n.language)}</td>
                        {OPERATIONS.map((op) => {
                          const has = role.operations.includes(op)
                          return (
                            <td key={op} className={has ? 'org-matrix-cell is-granted' : 'org-matrix-cell is-empty'}>
                              {has ? <Check size={14} aria-label={t('org.access.allowed')} /> : '·'}
                            </td>
                          )
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <section className="org-section">
                <div className="org-section-head">
                  <h2>{t('org.access.compareTitle')}</h2>
                </div>
                <div className="toolbar-row org-filter-bar">
                  <select className="org-select" value={compareA} onChange={(e) => setCompareA(e.target.value)} aria-label={t('org.access.roleA')}>
                    <option value="">{t('org.access.selectRole')}</option>
                    {data.roles.map((r) => (
                      <option key={r.id} value={r.id}>{r.name}</option>
                    ))}
                  </select>
                  <select className="org-select" value={compareB} onChange={(e) => setCompareB(e.target.value)} aria-label={t('org.access.roleB')}>
                    <option value="">{t('org.access.selectRole')}</option>
                    {data.roles.map((r) => (
                      <option key={r.id} value={r.id}>{r.name}</option>
                    ))}
                  </select>
                </div>
                {roleA && roleB && (
                  <div className="org-table-wrap">
                    <table className="org-dense-table">
                      <thead>
                        <tr>
                          <th>{t('org.access.operation')}</th>
                          <th>{roleA.name}</th>
                          <th>{roleB.name}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {OPERATIONS.map((op) => {
                          const aHas = roleA.operations.includes(op)
                          const bHas = roleB.operations.includes(op)
                          if (!aHas && !bHas) return null
                          return (
                            <tr key={op} className={aHas !== bHas ? 'org-row-diff' : undefined}>
                              <td>{t(`org.access.ops.${op}`)}</td>
                              <td>{aHas ? <Check size={14} aria-hidden="true" /> : '—'}</td>
                              <td>{bHas ? <Check size={14} aria-hidden="true" /> : '—'}</td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            </div>
          )}

          {activeTab === 'effective' && (
            <div className="org-tab-body">
              <p className="org-muted-copy">{t('org.access.effectiveHint')}</p>
              <div className="org-table-wrap">
                <table className="org-dense-table">
                  <thead>
                    <tr>
                      <th>{t('org.people.colName')}</th>
                      <th>{t('org.access.roleLabel')}</th>
                      <th>{t('org.access.scopeLabel')}</th>
                      <th>{t('org.access.sourceLabel')}</th>
                      {data.can_manage && <th aria-label={t('common.actions')} />}
                    </tr>
                  </thead>
                  <tbody>
                    {data.effective_reports.flatMap((rep) =>
                      rep.assignments.map((a) => (
                        <tr key={a.id}>
                          <td><strong>{rep.displayName}</strong></td>
                          <td>{a.roleName}</td>
                          <td>{a.scopeEntityName}</td>
                          <td>{t(`org.access.sources.${a.source}`)}</td>
                          {data.can_manage && (
                            <td className="org-col-actions">
                              {a.source === 'direct' && (
                                <button
                                  type="button"
                                  className="icon-button"
                                  aria-label={`${t('org.access.revokeRole')} ${rep.displayName}`}
                                  disabled={revokeRoleMutation.isPending}
                                  onClick={() => revokeRoleMutation.mutate(a.id)}
                                >
                                  <Trash2 size={14} aria-hidden="true" />
                                </button>
                              )}
                            </td>
                          )}
                        </tr>
                      )),
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {activeTab === 'invitations' && (
            <div className="org-tab-body">
              <div className="org-table-wrap">
                <table className="org-dense-table">
                  <thead>
                    <tr>
                      <th>{t('org.access.inviteName')}</th>
                      <th>{t('org.access.inviteEmail')}</th>
                      <th>{t('common.workspace')}</th>
                      <th>{t('org.access.roleLabel')}</th>
                      <th>{t('org.people.colStatus')}</th>
                      {data.can_manage && <th aria-label={t('common.actions')} />}
                    </tr>
                  </thead>
                  <tbody>
                    {data.invitations.map((inv) => (
                      <tr key={inv.id}>
                        <td><strong>{inv.displayName}</strong></td>
                        <td dir="ltr">{inv.email}</td>
                        <td>{inv.workspace_name}</td>
                        <td>{inv.role_name}</td>
                        <td>
                          <span className={
                            inv.status === 'expired'
                              ? 'subtle-state-tag is-warn'
                              : inv.status === 'revoked'
                                ? 'subtle-state-tag is-inactive'
                                : 'subtle-state-tag'
                          }>
                            {t(`org.access.invStatus.${inv.status}`)}
                          </span>
                        </td>
                        {data.can_manage && (
                          <td className="org-col-actions">
                            {(inv.status === 'pending' || inv.status === 'expired') && (
                              <button
                                type="button"
                                className="icon-button"
                                title={t('org.access.resend')}
                                aria-label={`${t('org.access.resend')} ${inv.displayName}`}
                                onClick={() => resendMutation.mutate(inv.id)}
                              >
                                <RefreshCw size={14} aria-hidden="true" />
                              </button>
                            )}
                            {inv.status === 'pending' && (
                              <button
                                type="button"
                                className="icon-button"
                                title={t('org.access.revokeInvite')}
                                aria-label={`${t('org.access.revokeInvite')} ${inv.displayName}`}
                                onClick={() => revokeInviteMutation.mutate(inv.id)}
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
            </div>
          )}
        </>
      )}

      {inviteOpen && data && (
        <InviteMemberDialog
          open={inviteOpen}
          workspaces={data.workspaces}
          teams={data.teams}
          roles={data.roles}
          onClose={() => setInviteOpen(false)}
          onInvited={(msg) => setToast(msg)}
        />
      )}

      {toast && <Toast message={toast} onDismiss={() => setToast(null)} />}
    </OrganizationLayout>
  )
}
