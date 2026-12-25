import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useSearchParams } from 'react-router-dom'
import { Plus, UserCheck } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { formatCount } from '../../shared/format'
import { Button } from '../../shared/ui/Button'
import { Dialog } from '../../shared/ui/Dialog'
import { SectionTabs, type SectionTabItem } from '../../shared/ui/SectionTabs'
import { EmptyPlate, ErrorNotice, LoadingPlates } from '../../shared/ui/StateViews'
import { Toast } from '../../shared/ui/Toast'
import { OrganizationLayout, useCanLoadOrgPreview } from './OrganizationLayout'
import { AssignResponsibilityDialog } from './OrganizationModals'
import {
  fetchOrgResponsibilities,
  invalidateOrgQueries,
  orgQueryKey,
  transferOrgResponsibility,
} from './organization-api'

type RespTab = 'all' | 'unowned' | 'expiring' | 'inactive'

export function ResponsibilitiesPage() {
  const { t, i18n } = useTranslation()
  const queryClient = useQueryClient()
  const canLoad = useCanLoadOrgPreview()
  const [searchParams, setSearchParams] = useSearchParams()
  const initialFilter = (searchParams.get('filter') as RespTab) || 'all'
  const [activeTab, setActiveTab] = useState<RespTab>(
    initialFilter === 'unowned' || initialFilter === 'expiring' || initialFilter === 'inactive'
      ? initialFilter
      : 'all',
  )
  const [typeFilter, setTypeFilter] = useState('')
  const [assignTarget, setAssignTarget] = useState<{
    open: boolean
    entity?: { kind: 'asset' | 'source' | 'product' | 'pipeline'; id: string; name: string; type: string } | null
  }>({ open: false, entity: null })
  const [transferTarget, setTransferTarget] = useState<{ id: string; entityName: string } | null>(null)
  const [nextAssigneeId, setNextAssigneeId] = useState('')
  const [toast, setToast] = useState<string | null>(null)

  const respQuery = useQuery({
    queryKey: orgQueryKey('responsibilities'),
    queryFn: fetchOrgResponsibilities,
    enabled: canLoad,
  })

  const transferMutation = useMutation({
    mutationFn: () => transferOrgResponsibility(transferTarget!.id, nextAssigneeId, 'user'),
    onSuccess: () => {
      invalidateOrgQueries(queryClient)
      setTransferTarget(null)
      setToast(t('org.resp.transferred'))
    },
  })

  const data = respQuery.data
  const expiringItems = (data?.items ?? []).filter((i) => i.status === 'expiring')
  const inactiveItems = (data?.items ?? []).filter((i) => !i.assignee_active)

  const tabs: SectionTabItem<RespTab>[] = [
    { id: 'all', label: t('org.resp.tabAll'), count: data ? formatCount(data.items.length, i18n.language) : undefined },
    { id: 'unowned', label: t('org.resp.tabUnowned'), count: data ? formatCount(data.unowned.length, i18n.language) : undefined },
    { id: 'expiring', label: t('org.resp.tabExpiring'), count: data ? formatCount(expiringItems.length, i18n.language) : undefined },
    { id: 'inactive', label: t('org.resp.tabInactive'), count: data ? formatCount(inactiveItems.length, i18n.language) : undefined },
  ]

  const changeTab = (tab: RespTab) => {
    setActiveTab(tab)
    const next = new URLSearchParams(searchParams)
    if (tab === 'all') next.delete('filter')
    else next.set('filter', tab)
    setSearchParams(next, { replace: true })
  }

  const displayedItems = (
    activeTab === 'expiring'
      ? expiringItems
      : activeTab === 'inactive'
        ? inactiveItems
        : data?.items ?? []
  ).filter((i) => !typeFilter || i.type === typeFilter)

  return (
    <OrganizationLayout
      title={t('org.resp.title')}
      description={t('org.resp.subtitle')}
      variant="wide"
      actions={
        data?.can_manage ? (
          <Button type="button" size="sm" onClick={() => setAssignTarget({ open: true, entity: null })}>
            <Plus size={14} aria-hidden="true" />
            <span>{t('org.resp.assignAction')}</span>
          </Button>
        ) : undefined
      }
    >
      {respQuery.isPending ? (
        <LoadingPlates count={2} label={t('common.loading')} />
      ) : respQuery.isError || !data ? (
        <ErrorNotice message={t('common.unavailable')} onRetry={() => void respQuery.refetch()} />
      ) : (
        <>
          <SectionTabs
            items={tabs}
            activeId={activeTab}
            onChange={changeTab}
            ariaLabel={t('org.resp.title')}
          />

          {activeTab === 'unowned' ? (
            data.unowned.length === 0 ? (
              <EmptyPlate title={t('org.resp.noUnowned')} />
            ) : (
              <div className="org-table-wrap">
                <table className="org-dense-table">
                  <thead>
                    <tr>
                      <th>{t('org.resp.colEntity')}</th>
                      <th>{t('org.resp.entityKindLabel')}</th>
                      <th>{t('org.resp.recommended')}</th>
                      {data.can_manage && <th aria-label={t('common.actions')} />}
                    </tr>
                  </thead>
                  <tbody>
                    {data.unowned.map((item) => (
                      <tr key={`${item.entity_kind}-${item.entity_id}`}>
                        <td><strong>{item.entity_name}</strong></td>
                        <td>{t(`org.resp.entityKinds.${item.entity_kind}`)}</td>
                        <td>{t(`org.resp.types.${item.recommended_type}`)}</td>
                        {data.can_manage && (
                          <td className="org-col-actions">
                            <Button
                              type="button"
                              variant="secondary"
                              size="sm"
                              onClick={() =>
                                setAssignTarget({
                                  open: true,
                                  entity: {
                                    kind: item.entity_kind,
                                    id: item.entity_id,
                                    name: item.entity_name,
                                    type: item.recommended_type,
                                  },
                                })
                              }
                            >
                              <UserCheck size={13} aria-hidden="true" />
                              <span>{t('org.resp.assignShort')}</span>
                            </Button>
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          ) : (
            <>
              <div className="toolbar-row">
                <select
                  className="org-select"
                  value={typeFilter}
                  aria-label={t('org.resp.typeLabel')}
                  onChange={(e) => setTypeFilter(e.target.value)}
                >
                  <option value="">{t('org.resp.allTypes')}</option>
                  {[
                    'data_owner',
                    'data_steward',
                    'technical_custodian',
                    'source_maintainer',
                    'quality_reviewer',
                    'data_product_owner',
                    'pipeline_maintainer',
                  ].map((rt) => (
                    <option key={rt} value={rt}>{t(`org.resp.types.${rt}`)}</option>
                  ))}
                </select>
              </div>

              {displayedItems.length === 0 ? (
                <EmptyPlate title={t('org.resp.emptyTitle')} />
              ) : (
                <div className="org-table-wrap">
                  <table className="org-dense-table">
                    <thead>
                      <tr>
                        <th>{t('org.resp.colType')}</th>
                        <th>{t('org.resp.colEntity')}</th>
                        <th>{t('org.resp.colAssignee')}</th>
                        <th>{t('org.resp.colBackup')}</th>
                        <th>{t('org.people.colStatus')}</th>
                        {data.can_manage && <th aria-label={t('common.actions')} />}
                      </tr>
                    </thead>
                    <tbody>
                      {displayedItems.map((item) => (
                        <tr key={item.id}>
                          <td>{t(`org.resp.types.${item.type}`)}</td>
                          <td>
                            <div className="org-person-meta">
                              <strong>{item.entity_name}</strong>
                              <span>{t(`org.resp.entityKinds.${item.entityKind}`)}</span>
                            </div>
                          </td>
                          <td>
                            <span>{item.assignee_name}</span>
                            {!item.assignee_active && (
                              <span className="subtle-state-tag is-warn org-inline-tag">
                                {t('org.people.statusInactive')}
                              </span>
                            )}
                          </td>
                          <td>{item.backup_name ?? '—'}</td>
                          <td>
                            <span className={item.status === 'expiring' ? 'subtle-state-tag is-warn' : 'subtle-state-tag'}>
                              {item.status === 'expiring' ? t('org.resp.expiring') : t('common.active')}
                            </span>
                          </td>
                          {data.can_manage && (
                            <td className="org-col-actions">
                              <Button
                                type="button"
                                variant="ghost"
                                size="sm"
                                onClick={() => {
                                  setNextAssigneeId(data.people[0]?.id ?? '')
                                  setTransferTarget({ id: item.id, entityName: item.entity_name })
                                }}
                              >
                                {t('org.resp.transferAction')}
                              </Button>
                            </td>
                          )}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </>
      )}

      {assignTarget.open && data && (
        <AssignResponsibilityDialog
          open={assignTarget.open}
          initialEntity={assignTarget.entity}
          people={data.people}
          teams={data.teams}
          onClose={() => setAssignTarget({ open: false, entity: null })}
          onSaved={(msg) => setToast(msg)}
        />
      )}

      {transferTarget && data && (
        <Dialog
          open
          title={t('org.resp.transferTitle')}
          description={transferTarget.entityName}
          onClose={() => setTransferTarget(null)}
          busy={transferMutation.isPending}
        >
          <div className="org-form">
            <label className="field">
              <span>{t('org.resp.nextAssignee')}</span>
              <select value={nextAssigneeId} onChange={(e) => setNextAssigneeId(e.target.value)}>
                {data.people.map((p) => (
                  <option key={p.id} value={p.id}>{p.display_name}</option>
                ))}
              </select>
            </label>
            <div className="org-dialog-actions">
              <Button type="button" variant="ghost" onClick={() => setTransferTarget(null)}>
                {t('common.cancel')}
              </Button>
              <Button
                type="button"
                disabled={!nextAssigneeId || transferMutation.isPending}
                onClick={() => transferMutation.mutate()}
              >
                {t('org.resp.transferConfirm')}
              </Button>
            </div>
          </div>
        </Dialog>
      )}

      {toast && <Toast message={toast} onDismiss={() => setToast(null)} />}
    </OrganizationLayout>
  )
}
