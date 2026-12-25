import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import {
  Bookmark,
  Columns3,
  FolderKanban,
  LayoutGrid,
  List,
  Plus,
  Search,
  SlidersHorizontal,
  X,
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { isPreviewMode } from '../../shared/runtime'
import { useIdentity } from '../identity/identity-context'
import { formatCount } from '../../shared/format'
import { formatDateForCalendar } from '../../shared/calendar/jalali'
import { isItemPinned, togglePinnedItem } from '../../shared/navigation/quickAccess'
import { PageContainer } from '../../shared/ui/PageContainer'
import { PageHeader } from '../../shared/ui/PageHeader'
import { Button } from '../../shared/ui/Button'
import { EmptyPlate, LoadingPlates, UnavailableState } from '../../shared/ui/StateViews'
import { Toast } from '../../shared/ui/Toast'
import { GlobalProjectsPage as ConnectedGlobalProjectsPage } from '../global/GlobalPages'
import {
  fetchProjectPortfolio,
  IS_PROJECT_PREVIEW_BUILD,
  matchesMultiWordSearch,
  projectV2QueryKey,
  type ProjectPortfolioItemDTO,
} from './project-api'
import {
  EXECUTION_STATUS_LABELS,
  getLabel,
  PRIORITY_LABELS,
  PROJECT_TYPE_LABELS,
  SCHEDULE_STATUS_LABELS,
} from './projectLabels'
import { ProjectCreateEditDialog } from './ProjectCreateEditDialog'

type ViewMode = 'table' | 'gallery' | 'grouped'
type GroupKey = 'none' | 'workspace' | 'manager' | 'leadTeam' | 'type' | 'executionStatus' | 'domain' | 'customer'

const PAGE_SIZE = 20

export function ProjectPortfolioPage() {
  if (!IS_PROJECT_PREVIEW_BUILD || !isPreviewMode()) {
    return <ConnectedGlobalProjectsPage />
  }
  return <PreviewProjectPortfolio />
}

function PreviewProjectPortfolio() {
  const { i18n } = useTranslation()
  const isFa = !i18n.language.startsWith('en')
  const cal = isFa ? 'jalali' : 'gregorian'
  const navigate = useNavigate()
  const { user } = useIdentity()
  const userId = user?.id ?? ''

  const [params, setParams] = useSearchParams()
  const view = (params.get('view') as ViewMode) || 'table'
  const groupBy = (params.get('group') as GroupKey) || 'workspace'
  const queryText = params.get('q') ?? ''
  const wsFilter = params.get('ws') ?? 'all'
  const typeFilter = params.get('type') ?? 'all'
  const statusFilter = params.get('status') ?? 'all'
  const managerFilter = params.get('manager') ?? 'all'
  const sortBy = params.get('sort') ?? 'updated'
  const showArchived = params.get('archived') === '1'
  const density = params.get('density') === 'compact' ? 'compact' : 'comfortable'

  const [showCreate, setShowCreate] = useState(false)
  const [showCols, setShowCols] = useState(false)
  const [visibleLimit, setVisibleLimit] = useState(PAGE_SIZE)
  const [toast, setToast] = useState<string | null>(null)
  const [pinRev, setPinRev] = useState(0)
  const [visibleCols, setVisibleCols] = useState({
    workspace: true,
    type: true,
    manager: true,
    schedule: true,
    counts: true,
    target: true,
    blockers: true,
  })

  const portfolioQuery = useQuery({
    queryKey: projectV2QueryKey('portfolio', showArchived),
    queryFn: () => fetchProjectPortfolio(showArchived),
  })

  const updateParam = (key: string, value: string | null) => {
    const next = new URLSearchParams(params)
    if (!value || value === 'all' || value === '0') next.delete(key)
    else next.set(key, value)
    setParams(next, { replace: true })
  }

  const clearFilters = () => {
    const next = new URLSearchParams()
    if (view !== 'table') next.set('view', view)
    setParams(next, { replace: true })
  }

  const filtered = useMemo(() => {
    const items = portfolioQuery.data?.items ?? []
    const out = items.filter((p) => {
      if (wsFilter !== 'all' && p.workspaceId !== wsFilter) return false
      if (typeFilter !== 'all' && p.type !== typeFilter) return false
      if (statusFilter !== 'all' && p.executionStatus !== statusFilter) return false
      if (managerFilter !== 'all' && p.managerUserId !== managerFilter) return false
      if (queryText.trim()) {
        const hay = `${p.name} ${p.code} ${p.workspaceName} ${p.managerName} ${p.customerOrgName ?? ''} ${p.dataDomains.join(' ')}`
        if (!matchesMultiWordSearch(hay, queryText)) return false
      }
      return true
    })
    return out.sort((a, b) => {
      if (sortBy === 'name') return a.name.localeCompare(b.name, 'fa')
      if (sortBy === 'target') return (a.targetEndAt ?? '9999').localeCompare(b.targetEndAt ?? '9999')
      if (sortBy === 'blockers') return b.blockedTasks - a.blockedTasks
      if (sortBy === 'tasks') return b.totalTasks - a.totalTasks
      return b.updatedAt.localeCompare(a.updatedAt)
    })
  }, [portfolioQuery.data, wsFilter, typeFilter, statusFilter, managerFilter, queryText, sortBy])

  const grouped = useMemo(() => {
    const map = new Map<string, ProjectPortfolioItemDTO[]>()
    for (const p of filtered.slice(0, visibleLimit)) {
      let key: string
      if (groupBy === 'workspace') key = p.workspaceName
      else if (groupBy === 'manager') key = p.managerName
      else if (groupBy === 'leadTeam') key = p.leadTeamName
      else if (groupBy === 'type') key = getLabel(PROJECT_TYPE_LABELS, p.type, i18n.language)
      else if (groupBy === 'executionStatus') key = getLabel(EXECUTION_STATUS_LABELS, p.executionStatus, i18n.language)
      else if (groupBy === 'domain') key = p.dataDomains[0] ?? (isFa ? 'بدون حوزه' : 'Untagged')
      else if (groupBy === 'customer') key = p.customerOrgName ?? (isFa ? 'پروژه‌های داخلی' : 'Internal projects')
      else key = isFa ? 'همه پروژه‌ها' : 'All projects'
      const arr = map.get(key) ?? []
      arr.push(p)
      map.set(key, arr)
    }
    return [...map.entries()]
  }, [filtered, visibleLimit, groupBy, i18n.language, isFa])

  const hasFilters = Boolean(
    queryText || wsFilter !== 'all' || typeFilter !== 'all' || statusFilter !== 'all' || managerFilter !== 'all' || showArchived,
  )

  const handleTogglePin = (p: ProjectPortfolioItemDTO) => {
    if (!userId) return
    const nextPinned = togglePinnedItem(userId, {
      id: p.id,
      kind: 'project',
      title: p.name,
      subtitle: p.workspaceName,
      to: `/workspaces/${p.workspaceId}/projects/${p.id}`,
    })
    window.dispatchEvent(new CustomEvent('dataris:quick-access-changed'))
    setPinRev((v) => v + 1)
    setToast(nextPinned ? (isFa ? 'پروژه نشانه‌گذاری شد.' : 'Project pinned.') : (isFa ? 'نشان پروژه برداشته شد.' : 'Project unpinned.'))
  }

  const isPinned = (id: string) => {
    void pinRev
    return userId ? isItemPinned(userId, 'project', id) : false
  }

  const options = portfolioQuery.data?.options ?? { workspaces: [], users: [], teams: [], customers: [], assets: [] }
  const visibleItems = filtered.slice(0, visibleLimit)

  return (
    <PageContainer family="dense">
      <PageHeader
        title={isFa ? 'پروژه‌ها' : 'Projects'}
        description={
          isFa
            ? 'سبد سازمان‌محور پروژه‌های داده با وضعیت‌های مستقل اجرا، زمان‌بندی، مسدودیت و بازبینی.'
            : 'Organization-wide data project portfolio with independent execution, schedule, blocker, and review states.'
        }
        actions={
          <div className="pv2-inline-actions">
            <Button type="button" variant="default" onClick={() => setShowCreate(true)}>
              <Plus size={15} />
              <span>{isFa ? 'پروژه جدید' : 'New project'}</span>
            </Button>
          </div>
        }
      />

      <div className="pv2-toolbar">
        <div className="pv2-search-box">
          <Search size={15} aria-hidden="true" />
          <input
            type="search"
            value={queryText}
            onChange={(e) => updateParam('q', e.target.value)}
            placeholder={isFa ? 'جستجوی چندکلمه‌ای (نام، کد، مدیر، کارفرما، حوزه)…' : 'Multi-word search…'}
            aria-label={isFa ? 'جستجوی پروژه‌ها' : 'Search projects'}
          />
        </div>

        <select aria-label={isFa ? 'فیلتر فضای کاری' : 'Workspace filter'} value={wsFilter} onChange={(e) => updateParam('ws', e.target.value)}>
          <option value="all">{isFa ? 'همه فضاهای کاری' : 'All workspaces'}</option>
          {options.workspaces.map((w) => (
            <option key={w.id} value={w.id}>{w.name}</option>
          ))}
        </select>

        <select aria-label={isFa ? 'فیلتر نوع پروژه' : 'Type filter'} value={typeFilter} onChange={(e) => updateParam('type', e.target.value)}>
          <option value="all">{isFa ? 'همه انواع' : 'All types'}</option>
          {Object.keys(PROJECT_TYPE_LABELS).map((k) => (
            <option key={k} value={k}>{getLabel(PROJECT_TYPE_LABELS, k, i18n.language)}</option>
          ))}
        </select>

        <select aria-label={isFa ? 'فیلتر وضعیت اجرا' : 'Execution filter'} value={statusFilter} onChange={(e) => updateParam('status', e.target.value)}>
          <option value="all">{isFa ? 'همه وضعیت‌ها' : 'All states'}</option>
          {Object.keys(EXECUTION_STATUS_LABELS).map((k) => (
            <option key={k} value={k}>{getLabel(EXECUTION_STATUS_LABELS, k, i18n.language)}</option>
          ))}
        </select>

        <select aria-label={isFa ? 'مرتب‌سازی' : 'Sort by'} value={sortBy} onChange={(e) => updateParam('sort', e.target.value)}>
          <option value="updated">{isFa ? 'آخرین تغییر' : 'Recently updated'}</option>
          <option value="name">{isFa ? 'نام پروژه' : 'Name'}</option>
          <option value="target">{isFa ? 'نزدیک‌ترین موعد' : 'Target date'}</option>
          <option value="blockers">{isFa ? 'بیشترین مسدودیت' : 'Most blockers'}</option>
          <option value="tasks">{isFa ? 'بیشترین فعالیت' : 'Most tasks'}</option>
        </select>

        {hasFilters && (
          <Button type="button" variant="ghost" size="sm" onClick={clearFilters}>
            <X size={14} />
            <span>{isFa ? 'پاک‌سازی فیلترها' : 'Clear'}</span>
          </Button>
        )}
      </div>

      <div className="pv2-view-bar">
        <div className="pv2-segmented" role="tablist" aria-label={isFa ? 'حالت نمایش' : 'View mode'}>
          <button type="button" role="tab" aria-selected={view === 'table'} className={view === 'table' ? 'is-active' : ''} onClick={() => updateParam('view', 'table')}>
            <List size={14} />
            <span>{isFa ? 'جدول' : 'List'}</span>
          </button>
          <button type="button" role="tab" aria-selected={view === 'gallery'} className={view === 'gallery' ? 'is-active' : ''} onClick={() => updateParam('view', 'gallery')}>
            <LayoutGrid size={14} />
            <span>{isFa ? 'گالری' : 'Gallery'}</span>
          </button>
          <button type="button" role="tab" aria-selected={view === 'grouped'} className={view === 'grouped' ? 'is-active' : ''} onClick={() => updateParam('view', 'grouped')}>
            <FolderKanban size={14} />
            <span>{isFa ? 'گروه‌بندی' : 'Grouped'}</span>
          </button>
        </div>

        <div className="pv2-inline-actions">
          {view === 'grouped' && (
            <select aria-label={isFa ? 'معیار گروه‌بندی' : 'Group by'} value={groupBy} onChange={(e) => updateParam('group', e.target.value)}>
              <option value="workspace">{isFa ? 'گروه‌بندی: فضای کاری' : 'Group: Workspace'}</option>
              <option value="manager">{isFa ? 'گروه‌بندی: مدیر' : 'Group: Manager'}</option>
              <option value="leadTeam">{isFa ? 'گروه‌بندی: تیم اصلی' : 'Group: Team'}</option>
              <option value="type">{isFa ? 'گروه‌بندی: نوع پروژه' : 'Group: Type'}</option>
              <option value="executionStatus">{isFa ? 'گروه‌بندی: وضعیت اجرا' : 'Group: Lifecycle'}</option>
              <option value="domain">{isFa ? 'گروه‌بندی: حوزه داده' : 'Group: Domain'}</option>
              <option value="customer">{isFa ? 'گروه‌بندی: کارفرما' : 'Group: Customer'}</option>
            </select>
          )}

          <label className="pv2-check-item">
            <input
              type="checkbox"
              checked={showArchived}
              onChange={(e) => updateParam('archived', e.target.checked ? '1' : null)}
            />
            <span>{isFa ? 'نمایش آرشیو' : 'Archived'}</span>
          </label>

          {view === 'table' && (
            <>
              <button
                type="button"
                className="pv2-icon-btn"
                onClick={() => updateParam('density', density === 'compact' ? 'comfortable' : 'compact')}
                title={isFa ? 'تغییر تراکم جدول' : 'Toggle density'}
              >
                <SlidersHorizontal size={14} />
                <span>{density === 'compact' ? (isFa ? 'فشرده' : 'Compact') : (isFa ? 'معمولی' : 'Comfort')}</span>
              </button>
              <div className="pv2-col-menu-wrap">
                <button
                  type="button"
                  className="pv2-icon-btn"
                  onClick={() => setShowCols((v) => !v)}
                >
                  <Columns3 size={14} />
                  <span>{isFa ? 'ستون‌ها' : 'Columns'}</span>
                </button>
                {showCols && (
                  <div className="pv2-col-popover">
                    {Object.entries(visibleCols).map(([k, val]) => (
                      <label key={k} className="pv2-check-item">
                        <input
                          type="checkbox"
                          checked={val}
                          onChange={() => setVisibleCols((prev) => ({ ...prev, [k]: !prev[k as keyof typeof prev] }))}
                        />
                        <span>{k}</span>
                      </label>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}

          <span className="pv2-count-text">
            {isFa
              ? `${formatCount(filtered.length, i18n.language)} پروژه`
              : `${formatCount(filtered.length, i18n.language)} projects`}
          </span>
        </div>
      </div>

      {portfolioQuery.isLoading ? (
        <LoadingPlates count={4} />
      ) : portfolioQuery.isError ? (
        <UnavailableState title={isFa ? 'بارگذاری پروژه‌ها انجام نشد' : 'Unable to load projects'} description={isFa ? 'لطفاً دوباره تلاش کنید.' : 'Please try again.'} />
      ) : filtered.length === 0 ? (
        <EmptyPlate
          title={hasFilters ? (isFa ? 'پروژه‌ای با این فیلتر یافت نشد' : 'No matching projects') : (isFa ? 'هنوز پروژه‌ای ثبت نشده است' : 'No projects yet')}
          description={hasFilters ? (isFa ? 'عبارت جستجو یا فیلترها را تغییر دهید.' : 'Adjust search or filters.') : (isFa ? 'با ایجاد نخستین پروژه شروع کنید.' : 'Create your first project to get started.')}
        />
      ) : view === 'table' ? (
        <div className={`pv2-table-wrap ${density === 'compact' ? 'is-compact' : ''}`}>
          <table className="entity-table pv2-table">
            <thead>
              <tr>
                <th>{isFa ? 'پروژه' : 'Project'}</th>
                {visibleCols.workspace && <th>{isFa ? 'فضای کاری' : 'Workspace'}</th>}
                {visibleCols.type && <th>{isFa ? 'نوع' : 'Type'}</th>}
                <th>{isFa ? 'وضعیت اجرا' : 'Execution'}</th>
                {visibleCols.schedule && <th>{isFa ? 'زمان‌بندی' : 'Schedule'}</th>}
                {visibleCols.counts && <th>{isFa ? 'فعالیت‌های تکمیل‌شده' : 'Completed'}</th>}
                {visibleCols.blockers && <th>{isFa ? 'مانع / بازبینی' : 'Blockers / Review'}</th>}
                {visibleCols.manager && <th>{isFa ? 'مدیر' : 'Manager'}</th>}
                {visibleCols.target && <th>{isFa ? 'موعد هدف' : 'Target'}</th>}
                <th />
              </tr>
            </thead>
            <tbody>
              {visibleItems.map((p) => (
                <tr key={p.id}>
                  <td>
                    <Link to={`/workspaces/${p.workspaceId}/projects/${p.id}`} className="pv2-project-link">
                      <span className="pv2-code">{p.code}</span>
                      <span className="pv2-project-name">{p.name}</span>
                    </Link>
                    {p.customerOrgName && <div className="pv2-subtext">{p.customerOrgName}</div>}
                  </td>
                  {visibleCols.workspace && <td>{p.workspaceName}</td>}
                  {visibleCols.type && <td>{getLabel(PROJECT_TYPE_LABELS, p.type, i18n.language)}</td>}
                  <td>{getLabel(EXECUTION_STATUS_LABELS, p.executionStatus, i18n.language)}</td>
                  {visibleCols.schedule && (
                    <td className={`pv2-state-${p.scheduleStatus}`}>
                      {getLabel(SCHEDULE_STATUS_LABELS, p.scheduleStatus, i18n.language)}
                    </td>
                  )}
                  {visibleCols.counts && (
                    <td className="pv2-num">
                      {isFa
                        ? `${formatCount(p.completedTasks, i18n.language)} از ${formatCount(p.totalTasks, i18n.language)}`
                        : `${formatCount(p.completedTasks, i18n.language)} / ${formatCount(p.totalTasks, i18n.language)}`}
                    </td>
                  )}
                  {visibleCols.blockers && (
                    <td className="pv2-num">
                      {p.blockedTasks > 0 ? (
                        <span className="pv2-attn-text">
                          {isFa ? `${formatCount(p.blockedTasks, i18n.language)} مسدود` : `${p.blockedTasks} blocked`}
                        </span>
                      ) : (
                        <span className="pv2-muted-inline">—</span>
                      )}
                      {p.inReviewTasks > 0 && (
                        <span className="pv2-subtext">
                          {isFa ? ` · ${formatCount(p.inReviewTasks, i18n.language)} بازبینی` : ` · ${p.inReviewTasks} review`}
                        </span>
                      )}
                    </td>
                  )}
                  {visibleCols.manager && <td>{p.managerName}</td>}
                  {visibleCols.target && (
                    <td className="pv2-num">
                      {p.targetEndAt ? formatDateForCalendar(p.targetEndAt.slice(0, 10), cal, i18n.language, 'short') : '—'}
                    </td>
                  )}
                  <td>
                    <button
                      type="button"
                      className={`pv2-pin-btn ${isPinned(p.id) ? 'is-pinned' : ''}`}
                      onClick={() => handleTogglePin(p)}
                      aria-label={isFa ? 'نشانه‌گذاری پروژه' : 'Pin project'}
                    >
                      <Bookmark size={14} fill={isPinned(p.id) ? 'currentColor' : 'none'} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : view === 'gallery' ? (
        <div className="pv2-gallery">
          {visibleItems.map((p) => (
            <article key={p.id} className="pv2-gallery-item">
              <div className="pv2-gallery-head">
                <span className="pv2-code">{p.code}</span>
                <span className="pv2-muted-inline">{p.workspaceName}</span>
                <button
                  type="button"
                  className={`pv2-pin-btn ${isPinned(p.id) ? 'is-pinned' : ''}`}
                  onClick={() => handleTogglePin(p)}
                  aria-label={isFa ? 'نشانه‌گذاری' : 'Pin'}
                >
                  <Bookmark size={14} fill={isPinned(p.id) ? 'currentColor' : 'none'} />
                </button>
              </div>
              <Link to={`/workspaces/${p.workspaceId}/projects/${p.id}`} className="pv2-gallery-title">
                {p.name}
              </Link>
              <p className="pv2-gallery-purpose">{p.purpose || p.description}</p>
              <div className="pv2-gallery-meta">
                <span>{getLabel(EXECUTION_STATUS_LABELS, p.executionStatus, i18n.language)}</span>
                <span>·</span>
                <span className={`pv2-state-${p.scheduleStatus}`}>{getLabel(SCHEDULE_STATUS_LABELS, p.scheduleStatus, i18n.language)}</span>
                <span>·</span>
                <span>{getLabel(PRIORITY_LABELS, p.priority, i18n.language)}</span>
              </div>
              <div className="pv2-gallery-foot">
                <span>
                  {isFa
                    ? `${formatCount(p.completedTasks, i18n.language)} فعالیت از ${formatCount(p.totalTasks, i18n.language)} تکمیل`
                    : `${p.completedTasks} of ${p.totalTasks} done`}
                </span>
                <span>{p.managerName}</span>
              </div>
            </article>
          ))}
        </div>
      ) : (
        <div className="pv2-grouped-list">
          {grouped.map(([groupLabel, items]) => (
            <section key={groupLabel} className="pv2-group-section">
              <header className="pv2-group-header">
                <h3>{groupLabel}</h3>
                <span>{formatCount(items.length, i18n.language)}</span>
              </header>
              <div className="pv2-group-rows">
                {items.map((p) => (
                  <Link key={p.id} to={`/workspaces/${p.workspaceId}/projects/${p.id}`} className="pv2-group-row">
                    <span className="pv2-code">{p.code}</span>
                    <span className="pv2-project-name">{p.name}</span>
                    <span className="pv2-muted-inline">{getLabel(EXECUTION_STATUS_LABELS, p.executionStatus, i18n.language)}</span>
                    <span className={`pv2-state-${p.scheduleStatus}`}>{getLabel(SCHEDULE_STATUS_LABELS, p.scheduleStatus, i18n.language)}</span>
                    <span className="pv2-num">
                      {formatCount(p.completedTasks, i18n.language)} / {formatCount(p.totalTasks, i18n.language)}
                    </span>
                    <span className="pv2-muted-inline">{p.managerName}</span>
                  </Link>
                ))}
              </div>
            </section>
          ))}
        </div>
      )}

      {filtered.length > visibleLimit && (
        <div className="pv2-load-more">
          <Button type="button" variant="secondary" onClick={() => setVisibleLimit((n) => n + PAGE_SIZE)}>
            {isFa ? 'نمایش پروژه‌های بیشتر' : 'Load more projects'}
          </Button>
        </div>
      )}

      <ProjectCreateEditDialog
        open={showCreate}
        mode="create"
        options={options}
        onClose={() => setShowCreate(false)}
        onSaved={(proj) => {
          setToast(isFa ? `پروژه «${proj.name}» ایجاد شد.` : `Project "${proj.name}" created.`)
          navigate(`/workspaces/${proj.workspaceId}/projects/${proj.id}`)
        }}
      />

      {toast && <Toast message={toast} onDismiss={() => setToast(null)} />}
    </PageContainer>
  )
}
