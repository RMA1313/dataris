import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import {
  AlertCircle,
  ArrowLeft,
  Calendar,
  Edit3,
  Globe,
  ShieldCheck,
  UserPlus,
  Users,
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { formatCount } from '../../shared/format'
import { Button } from '../../shared/ui/Button'
import { ErrorNotice, LoadingPlates } from '../../shared/ui/StateViews'
import { Toast } from '../../shared/ui/Toast'
import { OrganizationLayout, useCanLoadOrgPreview } from './OrganizationLayout'
import { EditOrgDialog, InviteMemberDialog } from './OrganizationModals'
import {
  fetchOrgAccess,
  fetchOrgOverview,
  fetchOrgPeople,
  orgQueryKey,
} from './organization-api'

function formatShortDate(iso: string, lang: string): string {
  try {
    return new Intl.DateTimeFormat(lang.startsWith('fa') ? 'fa-IR' : 'en-US', {
      month: 'short',
      day: 'numeric',
    }).format(new Date(iso))
  } catch {
    return iso.slice(0, 10)
  }
}

export function OrganizationOverviewPage() {
  const { t, i18n } = useTranslation()
  const canLoad = useCanLoadOrgPreview()
  const [editOpen, setEditOpen] = useState(false)
  const [inviteOpen, setInviteOpen] = useState(false)
  const [toast, setToast] = useState<string | null>(null)

  const overviewQuery = useQuery({
    queryKey: orgQueryKey('overview'),
    queryFn: fetchOrgOverview,
    enabled: canLoad,
  })
  const peopleQuery = useQuery({
    queryKey: orgQueryKey('people'),
    queryFn: fetchOrgPeople,
    enabled: canLoad && editOpen,
  })
  const accessQuery = useQuery({
    queryKey: orgQueryKey('access'),
    queryFn: fetchOrgAccess,
    enabled: canLoad && inviteOpen,
  })

  const data = overviewQuery.data
  const utilPct =
    data?.summary.capacity.utilization_ratio !== null && data?.summary.capacity.utilization_ratio !== undefined
      ? Math.round(data.summary.capacity.utilization_ratio * 100)
      : null

  return (
    <OrganizationLayout
      title={data?.organization.name ?? t('navigation.organization')}
      description={data?.organization.summary ?? t('org.overview.subtitle')}
      variant="wide"
      actions={
        data?.can_edit ? (
          <>
            <Button type="button" variant="secondary" size="sm" onClick={() => setInviteOpen(true)}>
              <UserPlus size={14} aria-hidden="true" />
              <span>{t('org.access.inviteAction')}</span>
            </Button>
            <Button type="button" size="sm" onClick={() => setEditOpen(true)}>
              <Edit3 size={14} aria-hidden="true" />
              <span>{t('org.overview.editAction')}</span>
            </Button>
          </>
        ) : undefined
      }
    >
      {overviewQuery.isPending ? (
        <LoadingPlates count={3} label={t('common.loading')} className="gallery-grid-3" />
      ) : overviewQuery.isError || !data ? (
        <ErrorNotice message={t('common.unavailable')} onRetry={() => void overviewQuery.refetch()} />
      ) : (
        <div className="org-overview-layout">
          <div className="org-overview-main">
            {/* Editorial identity strip — restrained metadata without nested card soup */}
            <section className="org-ledger-strip" aria-label={t('org.overview.identity')}>
              <div className="org-ledger-item">
                <span className="org-ledger-label">{t('org.overview.domainLabel')}</span>
                <strong className="org-ledger-value">{data.organization.domain}</strong>
              </div>
              <div className="org-ledger-item">
                <span className="org-ledger-label">{t('org.overview.ownerLabel')}</span>
                <strong className="org-ledger-value">{data.organization.owner_name}</strong>
              </div>
              <div className="org-ledger-item">
                <span className="org-ledger-label">{t('org.overview.calendarLabel')}</span>
                <strong className="org-ledger-value">
                  <Calendar size={13} aria-hidden="true" />
                  <span>
                    {data.organization.workingDays.map((d) => t(`org.weekdaysShort.${d}`)).join(' · ')}
                  </span>
                </strong>
              </div>
              <div className="org-ledger-item">
                <span className="org-ledger-label">{t('org.overview.timezoneLabel')}</span>
                <strong className="org-ledger-value">
                  <Globe size={13} aria-hidden="true" />
                  <bdi>{data.organization.timezone}</bdi>
                </strong>
              </div>
            </section>

            {/* Primary factual summary row */}
            <section className="org-metrics-band" aria-label={t('org.overview.summary')}>
              <Link to="/organization/people" className="org-metric-cell">
                <span className="org-metric-label">{t('org.overview.activeMembers')}</span>
                <span className="org-metric-value">
                  {formatCount(data.summary.active_members, i18n.language)}
                </span>
                <span className="org-metric-meta">
                  {t('org.overview.ofTotal')} {formatCount(data.summary.total_members, i18n.language)}
                </span>
              </Link>
              <Link to="/organization/teams" className="org-metric-cell">
                <span className="org-metric-label">{t('org.overview.activeTeams')}</span>
                <span className="org-metric-value">
                  {formatCount(data.summary.active_teams, i18n.language)}
                </span>
                <span className="org-metric-meta">
                  {formatCount(data.summary.total_units, i18n.language)} {t('org.overview.units')}
                </span>
              </Link>
              <Link to="/workspaces" className="org-metric-cell">
                <span className="org-metric-label">{t('org.overview.activeWorkspaces')}</span>
                <span className="org-metric-value">
                  {formatCount(data.summary.active_workspaces, i18n.language)}
                </span>
                <span className="org-metric-meta">
                  {formatCount(data.summary.active_projects, i18n.language)} {t('org.overview.activeProjects')}
                </span>
              </Link>
              <Link to="/organization/capacity" className="org-metric-cell">
                <span className="org-metric-label">{t('org.overview.weeklyCapacity')}</span>
                <span className="org-metric-value">
                  {utilPct !== null ? `${formatCount(utilPct, i18n.language)}%` : '—'}
                </span>
                <span className="org-metric-meta">
                  {formatCount(data.summary.capacity.planned_hours, i18n.language)} /{' '}
                  {formatCount(data.summary.capacity.available_hours, i18n.language)} {t('org.units.hoursShort')}
                </span>
              </Link>
            </section>

            {/* Attention / Exceptions ledger */}
            <section className="org-section">
              <div className="org-section-head">
                <h2>{t('org.overview.attentionTitle')}</h2>
                <span className="org-section-count">
                  {formatCount(data.exceptions.length, i18n.language)}
                </span>
              </div>
              {data.exceptions.length === 0 ? (
                <p className="org-quiet-note">{t('org.overview.noExceptions')}</p>
              ) : (
                <ul className="org-ledger-list">
                  {data.exceptions.map((exc) => (
                    <li key={exc.id}>
                      <Link to={exc.to} className="org-exception-row">
                        <span className={exc.severity === 'warning' ? 'org-exc-dot is-warn' : 'org-exc-dot'} aria-hidden="true" />
                        <span className="org-exc-copy">{t(exc.titleKey)}</span>
                        <span className="org-exc-count">{formatCount(exc.count, i18n.language)}</span>
                        <ArrowLeft size={14} className="directional-icon-flip org-exc-arrow" aria-hidden="true" />
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            {/* Recent organization activity */}
            <section className="org-section">
              <div className="org-section-head">
                <h2>{t('org.overview.recentActivity')}</h2>
              </div>
              <ul className="org-ledger-list">
                {data.recent_events.map((ev) => (
                  <li key={ev.id} className="org-activity-row">
                    <div className="org-activity-body">
                      <strong>{ev.summary}</strong>
                      <span>{ev.actor_name}</span>
                    </div>
                    <time className="org-activity-time" dateTime={ev.created_at}>
                      {formatShortDate(ev.created_at, i18n.language)}
                    </time>
                  </li>
                ))}
              </ul>
            </section>
          </div>

          {/* Quiet right-side index */}
          <aside className="org-overview-rail">
            <div className="org-rail-block">
              <h3 className="org-rail-title">{t('org.overview.quickLinks')}</h3>
              <nav className="org-rail-links" aria-label={t('org.overview.quickLinks')}>
                <Link to="/organization/people" className="org-rail-link">
                  <Users size={15} aria-hidden="true" />
                  <span>{t('org.tabs.people')}</span>
                </Link>
                <Link to="/organization/structure" className="org-rail-link">
                  <AlertCircle size={15} aria-hidden="true" />
                  <span>{t('org.tabs.structure')}</span>
                </Link>
                <Link to="/organization/responsibilities" className="org-rail-link">
                  <ShieldCheck size={15} aria-hidden="true" />
                  <span>{t('org.tabs.responsibilities')}</span>
                </Link>
                <Link to="/organization/access" className="org-rail-link">
                  <UserPlus size={15} aria-hidden="true" />
                  <span>{t('org.tabs.access')}</span>
                </Link>
              </nav>
            </div>

            {data.organization.holidays.length > 0 && (
              <div className="org-rail-block">
                <h3 className="org-rail-title">{t('org.overview.holidays')}</h3>
                <ul className="org-holiday-list">
                  {data.organization.holidays.map((h) => (
                    <li key={h.date}>
                      <span>{h.title}</span>
                      <time dir="ltr">{h.date}</time>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="org-rail-block">
              <h3 className="org-rail-title">{t('org.overview.workWeek')}</h3>
              <p className="org-rail-note">
                {formatCount(data.organization.dailyWorkingHours, i18n.language)} {t('org.overview.hoursPerDay')} ·{' '}
                {t(`org.weekdays.${data.organization.weekStartsOn}`)}
              </p>
            </div>
          </aside>
        </div>
      )}

      {editOpen && data && (
        <EditOrgDialog
          open={editOpen}
          overview={data}
          peopleOptions={
            peopleQuery.data?.items
              .filter((p) => p.active)
              .map((p) => ({ id: p.id, display_name: p.display_name })) ?? [
              { id: data.organization.ownerUserId, display_name: data.organization.owner_name },
            ]
          }
          onClose={() => setEditOpen(false)}
          onSaved={(msg) => setToast(msg)}
        />
      )}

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
