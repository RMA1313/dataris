import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  ArrowLeft,
  CalendarDays,
  ChevronDown,
  ChevronRight,
  LayoutList,
  Rows3,
  Search,
  Sparkles,
  X,
} from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { isPreviewMode } from '../../shared/runtime'
import { useIdentity } from '../identity/identity-context'
import { loadPreferredExperience } from '../../shared/navigation/preferences'
import { PageContainer } from '../../shared/ui/PageContainer'
import { Button } from '../../shared/ui/Button'
import { EmptyPlate, PermissionDeniedState, UnavailableState } from '../../shared/ui/StateViews'
import { Toast } from '../../shared/ui/Toast'
import { matchesSearchQuery } from '../../shared/search/normalize'
import { formatDateForCalendar } from '../../shared/calendar/jalali'
import { WorkItemInspector } from './WorkItemInspector'
import {
  IS_PREVIEW_BUILD,
  fetchDailySnapshot,
  fetchMyWork,
  personalQueryKey,
  type MyWorkGroupKey,
  type UnifiedWorkItemDTO,
} from './personal-api'

const GROUP_ORDER: MyWorkGroupKey[] = [
  'overdue',
  'today',
  'blocked',
  'awaiting_review',
  'in_progress',
  'this_week',
  'no_due_date',
  'completed',
]

const PRIORITY_RANK: Record<string, number> = { high: 0, medium: 1, low: 2 }

export function PersonalDailyPage() {
  const { t, i18n } = useTranslation()
  const identity = useIdentity()
  const userId = identity.user?.id ?? ''
  const identityMeta = identity.user as { audience?: string; experience_profile?: string } | null
  const previewActive = IS_PREVIEW_BUILD && isPreviewMode()
  const isExternal = identityMeta?.audience === 'external'

  const [searchParams, setSearchParams] = useSearchParams()
  const [toast, setToast] = useState<string | null>(null)
  const [collapsedGroups, setCollapsedGroups] = useState<Record<string, boolean>>({
    completed: true,
    no_due_date: false,
  })

  const activeTab = searchParams.get('tab') === 'work' ? 'work' : 'daily'
  const scope = (searchParams.get('scope') === 'team' || searchParams.get('scope') === 'all')
    ? (searchParams.get('scope') as 'team' | 'all')
    : 'mine'
  const searchQuery = searchParams.get('q') ?? ''
  const filterProject = searchParams.get('project') ?? ''
  const filterWorkspace = searchParams.get('workspace') ?? ''
  const filterWorkType = searchParams.get('type') ?? ''
  const filterPriority = searchParams.get('priority') ?? ''
  const filterStatus = searchParams.get('status') ?? ''
  const filterDue = searchParams.get('due') ?? ''
  const sortBy = searchParams.get('sort') ?? 'due'
  const density = searchParams.get('density') === 'compact' ? 'compact' : 'comfortable'
  const inspectId = searchParams.get('inspect') ?? ''

  const effectiveProfile = useMemo(() => {
    const saved = loadPreferredExperience(userId)
    if (saved && saved !== 'E07') return saved
    const raw = identityMeta?.experience_profile
    if (raw && raw !== 'E07') return raw
    return 'E01'
  }, [userId, identityMeta?.experience_profile])

  const dailyQuery = useQuery({
    queryKey: personalQueryKey('daily', userId, effectiveProfile),
    queryFn: () => fetchDailySnapshot(effectiveProfile),
    enabled: previewActive && !isExternal,
    staleTime: 0,
  })

  const workQuery = useQuery({
    queryKey: personalQueryKey('work', userId, scope),
    queryFn: () => fetchMyWork(scope),
    enabled: previewActive && !isExternal,
    staleTime: 0,
  })

  const updateParam = (patch: Record<string, string | null>) => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev)
      for (const [k, v] of Object.entries(patch)) {
        if (!v) next.delete(k)
        else next.set(k, v)
      }
      return next
    }, { replace: true })
  }

  const allItems = useMemo(() => workQuery.data?.items ?? [], [workQuery.data?.items])
  const workTypes = useMemo(() => {
    const set = new Set<string>()
    for (const item of allItems) set.add(item.workType)
    return Array.from(set).sort()
  }, [allItems])

  const filteredItems = useMemo(() => {
    const todayYmd = workQuery.data?.today ?? '2026-12-20'
    const out = allItems.filter((item) => {
      if (searchQuery) {
        const hay = `${item.title} ${item.description} ${item.projectName} ${item.workspaceName} ${item.assigneeNames.join(' ')}`
        if (!matchesSearchQuery(searchQuery, hay)) return false
      }
      if (filterProject && item.projectId !== filterProject) return false
      if (filterWorkspace && item.workspaceId !== filterWorkspace) return false
      if (filterWorkType && item.workType !== filterWorkType) return false
      if (filterPriority && item.priority !== filterPriority) return false
      if (filterStatus && item.status !== filterStatus) return false
      if (filterDue === 'overdue' && item.group !== 'overdue') return false
      if (filterDue === 'today' && item.group !== 'today') return false
      if (filterDue === 'this_week' && item.group !== 'this_week') return false
      if (filterDue === 'none' && item.dueAt) return false
      if (filterDue === 'has_due' && (!item.dueAt || item.dueAt.slice(0, 10) < todayYmd)) return false
      return true
    })

    return [...out].sort((a, b) => {
      if (sortBy === 'priority') {
        const diff = (PRIORITY_RANK[a.priority] ?? 9) - (PRIORITY_RANK[b.priority] ?? 9)
        if (diff !== 0) return diff
      } else if (sortBy === 'title') {
        return a.title.localeCompare(b.title, i18n.language)
      } else if (sortBy === 'project') {
        return a.projectName.localeCompare(b.projectName, i18n.language)
      }
      const ad = a.dueAt ? a.dueAt.slice(0, 10) : '9999-12-31'
      const bd = b.dueAt ? b.dueAt.slice(0, 10) : '9999-12-31'
      if (ad !== bd) return ad.localeCompare(bd)
      return (PRIORITY_RANK[a.priority] ?? 9) - (PRIORITY_RANK[b.priority] ?? 9)
    })
  }, [
    allItems,
    workQuery.data?.today,
    searchQuery,
    filterProject,
    filterWorkspace,
    filterWorkType,
    filterPriority,
    filterStatus,
    filterDue,
    sortBy,
    i18n.language,
  ])

  const groupedItems = useMemo(() => {
    const map = new Map<MyWorkGroupKey, UnifiedWorkItemDTO[]>()
    for (const g of GROUP_ORDER) map.set(g, [])
    for (const item of filteredItems) {
      const bucket = map.get(item.group) ?? []
      bucket.push(item)
      map.set(item.group, bucket)
    }
    return GROUP_ORDER
      .map((key) => ({ key, items: map.get(key) ?? [] }))
      .filter((g) => g.items.length > 0)
  }, [filteredItems])

  const inspectedItem = useMemo(
    () => (inspectId ? allItems.find((i) => i.originId === inspectId || i.id === inspectId) ?? null : null),
    [inspectId, allItems],
  )

  const hasFilters = Boolean(
    searchQuery || filterProject || filterWorkspace || filterWorkType || filterPriority || filterStatus || filterDue,
  )

  if (!previewActive) {
    return (
      <PageContainer family="editorial">
        <header className="fp-page-head">
          <h1>{t('navigation.myWork')}</h1>
        </header>
        <UnavailableState
          title={t('personal.connectedUnavailableTitle')}
          description={t('personal.connectedUnavailableBody')}
        />
      </PageContainer>
    )
  }

  if (isExternal) {
    return (
      <PageContainer family="editorial">
        <PermissionDeniedState
          title={t('personal.externalDeniedTitle')}
          description={t('personal.externalDeniedBody')}
        />
      </PageContainer>
    )
  }

  const cal = i18n.language.startsWith('en') ? 'gregorian' : 'jalali'
  const todayYmd = dailyQuery.data?.todayYmd ?? '2026-12-20'
  const formattedToday = formatDateForCalendar(todayYmd, cal, i18n.language, 'full')
  const altToday = formatDateForCalendar(todayYmd, cal === 'jalali' ? 'gregorian' : 'jalali', i18n.language, 'full')

  const daily = dailyQuery.data
  const counts = daily?.counts

  const formatDue = (item: UnifiedWorkItemDTO) =>
    item.dueAt ? formatDateForCalendar(item.dueAt.slice(0, 10), cal, i18n.language, 'short') : t('personal.work.noDueDate')

  const renderWorkRow = (item: UnifiedWorkItemDTO) => (
    <button
      key={item.id}
      type="button"
      className={`fp-work-row ${density === 'compact' ? 'is-compact' : ''} ${item.group === 'overdue' ? 'is-overdue' : ''} ${item.blockerState === 'open' ? 'is-blocked' : ''}`}
      onClick={() => updateParam({ inspect: item.originId })}
    >
      <div className="fp-work-row-main">
        <span className={`fp-priority-dot is-${item.priority}`} aria-hidden="true" />
        <div className="fp-work-row-copy">
          <strong className="fp-work-row-title">{item.title}</strong>
          <span className="fp-work-row-meta">
            <span>{t(`personal.work.types.${item.workType}`, { defaultValue: item.workType })}</span>
            <span className="fp-meta-sep">·</span>
            <span>{item.projectName}</span>
            {scope !== 'mine' && item.assigneeNames.length > 0 && (
              <>
                <span className="fp-meta-sep">·</span>
                <span>{item.assigneeNames.join('، ')}</span>
              </>
            )}
          </span>
        </div>
      </div>
      <div className="fp-work-row-tail">
        <span className={`fp-status-text is-${item.status}`}>
          {t(`personal.work.status.${item.status}`, { defaultValue: item.status })}
        </span>
        <span className={`fp-due-text ${item.group === 'overdue' ? 'is-overdue' : ''}`}>
          {formatDue(item)}
        </span>
      </div>
    </button>
  )

  return (
    <PageContainer family="dense" className="fp-page">
      <header className="fp-page-head">
        <div className="fp-page-head-copy">
          <div className="fp-eyebrow-line">
            <span className="fp-date-primary">{formattedToday}</span>
            <span className="fp-meta-sep">·</span>
            <span className="fp-date-secondary">{altToday}</span>
            <span className="fp-meta-sep">·</span>
            <span className="fp-profile-tag">{t(`experience.short.${effectiveProfile}`)}</span>
          </div>
          <h1>{t(`personal.daily.roleHeading.${effectiveProfile}`, { defaultValue: t('personal.daily.title') })}</h1>
          <p className="fp-page-subtitle">
            {t(`personal.daily.roleSubtitle.${effectiveProfile}`, { defaultValue: t('personal.daily.subtitle') })}
          </p>
        </div>
        <div className="fp-page-head-actions">
          <div className="fp-segmented" role="tablist" aria-label={t('personal.daily.viewMode')}>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'daily'}
              className={activeTab === 'daily' ? 'is-active' : ''}
              onClick={() => updateParam({ tab: null })}
            >
              <Sparkles size={14} aria-hidden="true" />
              <span>{t('personal.daily.tabDaily')}</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'work'}
              className={activeTab === 'work' ? 'is-active' : ''}
              onClick={() => updateParam({ tab: 'work' })}
            >
              <LayoutList size={14} aria-hidden="true" />
              <span>{t('personal.daily.tabWork')}</span>
            </button>
          </div>
          <Link to="/inbox" className="fp-head-link">
            <span>{t('navigation.inbox')}</span>
            {counts && counts.unreadInbox > 0 && (
              <span className="fp-inline-count">{counts.unreadInbox}</span>
            )}
          </Link>
        </div>
      </header>

      {daily?.isReadOnly && (
        <div className="fp-readonly-banner" role="status">
          <span>{t('personal.daily.readOnlyBanner')}</span>
        </div>
      )}

      {activeTab === 'daily' ? (
        <div className="fp-daily-layout">
          <div className="fp-daily-primary">
            {counts && (
              <section className="fp-summary-strip" aria-label={t('personal.daily.summaryLabel')}>
                <button type="button" className="fp-summary-cell" onClick={() => updateParam({ tab: 'work', due: 'today' })}>
                  <span>{t('personal.work.groups.today')}</span>
                  <strong>{counts.today}</strong>
                </button>
                <button type="button" className={`fp-summary-cell ${counts.overdue > 0 ? 'is-danger' : ''}`} onClick={() => updateParam({ tab: 'work', due: 'overdue' })}>
                  <span>{t('personal.work.groups.overdue')}</span>
                  <strong>{counts.overdue}</strong>
                </button>
                <button type="button" className={`fp-summary-cell ${counts.blocked > 0 ? 'is-warning' : ''}`} onClick={() => updateParam({ tab: 'work', status: 'blocked' })}>
                  <span>{t('personal.work.groups.blocked')}</span>
                  <strong>{counts.blocked}</strong>
                </button>
                <button type="button" className="fp-summary-cell" onClick={() => updateParam({ tab: 'work', status: 'in_review' })}>
                  <span>{t('personal.work.groups.awaiting_review')}</span>
                  <strong>{counts.awaitingReview}</strong>
                </button>
                <Link to="/decisions" className="fp-summary-cell">
                  <span>{t('navigation.decisions')}</span>
                  <strong>{counts.pendingDecisions}</strong>
                </Link>
              </section>
            )}

            {/* Role-specific focus stream */}
            <section className="fp-section">
              <div className="fp-section-head">
                <h2>{t(`personal.daily.focusHeading.${effectiveProfile}`, { defaultValue: t('personal.daily.focusTitle') })}</h2>
                <button type="button" className="fp-inline-link-btn" onClick={() => updateParam({ tab: 'work' })}>
                  <span>{t('personal.daily.seeAllWork')}</span>
                  <ArrowLeft size={13} className="directional-icon" aria-hidden="true" />
                </button>
              </div>
              {dailyQuery.isLoading ? (
                <p className="fp-muted-line">{t('common.loading')}</p>
              ) : (daily?.focusItems?.length ?? 0) === 0 ? (
                <EmptyPlate
                  title={t('personal.daily.focusEmptyTitle')}
                  description={t('personal.daily.focusEmptyBody')}
                />
              ) : (
                <ul className="fp-editorial-list">
                  {daily?.focusItems?.map((f) => (
                    <li key={f.id}>
                      <Link to={f.to} className={`fp-focus-row is-${f.tone}`}>
                        <div className="fp-focus-copy">
                          <strong>{f.title}</strong>
                          <span>{f.subtitle}</span>
                        </div>
                        <small className="fp-focus-meta">{f.meta}</small>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            {/* Immediate actionable work */}
            <section className="fp-section">
              <div className="fp-section-head">
                <h2>{t('personal.daily.immediateTitle')}</h2>
                <span className="fp-muted-count">{daily?.immediateWork?.length ?? 0}</span>
              </div>
              {(daily?.immediateWork?.length ?? 0) === 0 ? (
                <EmptyPlate
                  title={t('personal.daily.workEmptyTitle')}
                  description={t('personal.daily.workEmptyBody')}
                />
              ) : (
                <div className="fp-work-list">
                  {daily?.immediateWork?.map(renderWorkRow)}
                </div>
              )}
            </section>
          </div>

          <aside className="fp-daily-rail" aria-label={t('personal.daily.contextRail')}>
            <section className="fp-rail-section">
              <div className="fp-section-head">
                <h2>{t('personal.decisions.pendingTitle')}</h2>
                <Link to="/decisions" className="fp-inline-link-btn">
                  <span>{t('common.view')}</span>
                </Link>
              </div>
              {(daily?.pendingDecisions?.length ?? 0) === 0 ? (
                <p className="fp-muted-line">{t('personal.decisions.emptyTitle')}</p>
              ) : (
                <ul className="fp-rail-list">
                  {daily?.pendingDecisions?.slice(0, 4).map((d) => (
                    <li key={d.id}>
                      <Link to={`/decisions?item=${encodeURIComponent(d.id)}`} className="fp-rail-item">
                        <strong>{d.title}</strong>
                        <span>
                          {t(`personal.decisions.kinds.${d.kind}`, { defaultValue: d.kind })}
                          {d.dueAt ? ` · ${formatDateForCalendar(d.dueAt.slice(0, 10), cal, i18n.language, 'short')}` : ''}
                        </span>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="fp-rail-section">
              <div className="fp-section-head">
                <h2>{t('personal.daily.upcomingTitle')}</h2>
                <Link to="/calendar" className="fp-inline-link-btn">
                  <CalendarDays size={13} aria-hidden="true" />
                  <span>{t('navigation.calendar')}</span>
                </Link>
              </div>
              {(daily?.upcomingCommitments?.length ?? 0) === 0 ? (
                <p className="fp-muted-line">{t('personal.daily.noCommitments')}</p>
              ) : (
                <ul className="fp-rail-list">
                  {daily?.upcomingCommitments?.slice(0, 5).map((c) => (
                    <li key={c.id}>
                      <Link to={c.to} className="fp-rail-item">
                        <strong>{c.title}</strong>
                        <span>
                          {formatDateForCalendar(c.dueAt.slice(0, 10), cal, i18n.language, 'short')}
                          {` · ${c.subtitle}`}
                        </span>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="fp-rail-section">
              <div className="fp-section-head">
                <h2>{t('personal.daily.activityTitle')}</h2>
              </div>
              {(daily?.recentActivity?.length ?? 0) === 0 ? (
                <p className="fp-muted-line">{t('personal.daily.noActivity')}</p>
              ) : (
                <ul className="fp-activity-list">
                  {daily?.recentActivity?.slice(0, 6).map((act) => (
                    <li key={act.id}>
                      <strong>{act.actorName}</strong>
                      <p>{act.summary}</p>
                      <time dateTime={act.createdAt}>
                        {formatDateForCalendar(act.createdAt.slice(0, 10), cal, i18n.language, 'short')}
                      </time>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </aside>
        </div>
      ) : (
        <div className="fp-work-view">
          <div className="fp-filter-toolbar">
            <div className="fp-search-field">
              <Search size={14} aria-hidden="true" />
              <input
                type="search"
                value={searchQuery}
                onChange={(e) => updateParam({ q: e.target.value || null })}
                placeholder={t('personal.work.searchPlaceholder')}
                aria-label={t('common.search')}
              />
            </div>

            {workQuery.data?.can_manage_team && (
              <div className="fp-segmented-mini" role="group" aria-label={t('personal.work.scopeLabel')}>
                <button type="button" className={scope === 'mine' ? 'is-active' : ''} onClick={() => updateParam({ scope: null })}>
                  {t('personal.work.scopeMine')}
                </button>
                <button type="button" className={scope === 'team' ? 'is-active' : ''} onClick={() => updateParam({ scope: 'team' })}>
                  {t('personal.work.scopeTeam')}
                </button>
                <button type="button" className={scope === 'all' ? 'is-active' : ''} onClick={() => updateParam({ scope: 'all' })}>
                  {t('personal.work.scopeAll')}
                </button>
              </div>
            )}

            <button
              type="button"
              className="icon-button"
              aria-label={t('personal.work.toggleDensity')}
              title={t('personal.work.toggleDensity')}
              onClick={() => updateParam({ density: density === 'compact' ? null : 'compact' })}
            >
              <Rows3 size={15} aria-hidden="true" />
            </button>
          </div>

          <div className="fp-filter-selects">
            <select aria-label={t('common.project')} value={filterProject} onChange={(e) => updateParam({ project: e.target.value || null })}>
              <option value="">{t('common.project')}: {t('common.all')}</option>
              {(workQuery.data?.projects ?? []).map((p) => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </select>

            <select aria-label={t('common.workspace')} value={filterWorkspace} onChange={(e) => updateParam({ workspace: e.target.value || null })}>
              <option value="">{t('common.workspace')}: {t('common.all')}</option>
              {(workQuery.data?.workspaces ?? []).map((w) => (
                <option key={w.id} value={w.id}>{w.name}</option>
              ))}
            </select>

            <select aria-label={t('personal.work.workTypeLabel')} value={filterWorkType} onChange={(e) => updateParam({ type: e.target.value || null })}>
              <option value="">{t('personal.work.workTypeLabel')}: {t('common.all')}</option>
              {workTypes.map((wt) => (
                <option key={wt} value={wt}>{t(`personal.work.types.${wt}`, { defaultValue: wt })}</option>
              ))}
            </select>

            <select aria-label={t('personal.work.priorityLabel')} value={filterPriority} onChange={(e) => updateParam({ priority: e.target.value || null })}>
              <option value="">{t('personal.work.priorityLabel')}: {t('common.all')}</option>
              <option value="high">{t('personal.work.priority.high')}</option>
              <option value="medium">{t('personal.work.priority.medium')}</option>
              <option value="low">{t('personal.work.priority.low')}</option>
            </select>

            <select aria-label={t('common.status')} value={filterStatus} onChange={(e) => updateParam({ status: e.target.value || null })}>
              <option value="">{t('common.status')}: {t('common.all')}</option>
              <option value="ready">{t('personal.work.status.ready')}</option>
              <option value="in_progress">{t('personal.work.status.in_progress')}</option>
              <option value="blocked">{t('personal.work.status.blocked')}</option>
              <option value="in_review">{t('personal.work.status.in_review')}</option>
              <option value="completed">{t('personal.work.status.completed')}</option>
            </select>

            <select aria-label={t('personal.work.dueDate')} value={filterDue} onChange={(e) => updateParam({ due: e.target.value || null })}>
              <option value="">{t('personal.work.dueDate')}: {t('common.all')}</option>
              <option value="overdue">{t('personal.work.groups.overdue')}</option>
              <option value="today">{t('personal.work.groups.today')}</option>
              <option value="this_week">{t('personal.work.groups.this_week')}</option>
              <option value="none">{t('personal.work.noDueDate')}</option>
            </select>

            <select aria-label={t('personal.work.sortLabel')} value={sortBy} onChange={(e) => updateParam({ sort: e.target.value === 'due' ? null : e.target.value })}>
              <option value="due">{t('personal.work.sortDue')}</option>
              <option value="priority">{t('personal.work.sortPriority')}</option>
              <option value="title">{t('personal.work.sortTitle')}</option>
              <option value="project">{t('personal.work.sortProject')}</option>
            </select>

            {hasFilters && (
              <Button
                variant="secondary"
                size="sm"
                type="button"
                onClick={() =>
                  updateParam({
                    q: null,
                    project: null,
                    workspace: null,
                    type: null,
                    priority: null,
                    status: null,
                    due: null,
                  })
                }
              >
                <X size={13} aria-hidden="true" />
                <span>{t('personal.work.clearFilters')}</span>
              </Button>
            )}
          </div>

          {workQuery.isLoading ? (
            <p className="fp-muted-line">{t('common.loading')}</p>
          ) : groupedItems.length === 0 ? (
            <EmptyPlate
              title={hasFilters ? t('personal.work.noFilterMatchTitle') : t('personal.daily.workEmptyTitle')}
              description={hasFilters ? t('personal.work.noFilterMatchBody') : t('personal.daily.workEmptyBody')}
            />
          ) : (
            <div className="fp-group-stack">
              {groupedItems.map(({ key, items }) => {
                const isCollapsed = Boolean(collapsedGroups[key])
                return (
                  <section key={key} className="fp-group-section">
                    <button
                      type="button"
                      className="fp-group-toggle"
                      aria-expanded={!isCollapsed}
                      onClick={() => setCollapsedGroups((prev) => ({ ...prev, [key]: !prev[key] }))}
                    >
                      {isCollapsed ? (
                        <ChevronRight size={14} className="directional-icon" aria-hidden="true" />
                      ) : (
                        <ChevronDown size={14} aria-hidden="true" />
                      )}
                      <span className={`fp-group-title is-${key}`}>
                        {t(`personal.work.groups.${key}`)}
                      </span>
                      <span className="fp-muted-count">{items.length}</span>
                    </button>
                    {!isCollapsed && (
                      <div className="fp-work-list">
                        {items.map(renderWorkRow)}
                      </div>
                    )}
                  </section>
                )
              })}
            </div>
          )}
        </div>
      )}

      <WorkItemInspector
        item={inspectedItem}
        userId={userId}
        assignees={workQuery.data?.assignees ?? []}
        onClose={() => updateParam({ inspect: null })}
        onToast={(msg) => setToast(msg)}
      />

      <Toast message={toast} onDismiss={() => setToast(null)} />
    </PageContainer>
  )
}
