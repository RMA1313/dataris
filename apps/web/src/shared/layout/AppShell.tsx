import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate, useParams } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  Menu,
  Moon,
  Pin,
  Search,
  Sun,
  Trash2,
  X,
} from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { useSystemStatus } from '../api/useSystemStatus'
import { apiRequest, isItemsEnvelope } from '../api/http'
import { useIdentity } from '../../features/identity/identity-context'
import { isPreviewMode } from '../runtime'
import {
  EXPERIENCE_PROFILES,
  resolveBreadcrumbs,
  resolveNavigation,
  type ExperienceProfileId,
  type ResolvedNavItem,
} from '../navigation/registry'
import {
  applyUiDensity,
  loadPreferredExperience,
  loadSidebarCollapsed,
  loadUiDensity,
  savePreferredExperience,
  saveSidebarCollapsed,
  saveUiDensity,
  type UiDensity,
} from '../navigation/preferences'
import {
  clearRecentItems,
  filterAuthorizedQuickAccess,
  loadQuickAccess,
  recordRecentItem,
  removePinnedItem,
} from '../navigation/quickAccess'
import { Breadcrumb } from '../ui/Breadcrumb'
import { CommandPalette, type CommandSearchEntity } from '../ui/CommandPalette'
import { PreviewBadge } from '../ui/PreviewBadge'
import { WorkspaceMark } from '../ui/WorkspaceMark'

const IS_PREVIEW_BUILD =
  typeof __DATARIS_PREVIEW_MODE__ !== 'undefined' && __DATARIS_PREVIEW_MODE__ === true

const LazyCustomerPreviewView = IS_PREVIEW_BUILD
  ? lazy(() => import('../../preview/ui/CustomerPreviewView'))
  : null

const LazyNotificationBell = IS_PREVIEW_BUILD
  ? lazy(() => import('../../features/personal/NotificationBell'))
  : null

type Theme = 'light' | 'dark' | 'system'
type WorkspaceOption = { id: string; name: string; status?: string }
type ProjectOption = { id: string; workspace_id: string; name: string; status?: string }

function normalizeProfile(raw: string | undefined | null): ExperienceProfileId {
  if (raw === 'E01' || raw === 'E02' || raw === 'E03' || raw === 'E04' || raw === 'E05' || raw === 'E06' || raw === 'E07') {
    return raw
  }
  return 'E01'
}

export function AppShell() {
  const { t, i18n } = useTranslation()
  const [collapsed, setCollapsed] = useState<boolean>(() => loadSidebarCollapsed())
  const [density, setDensity] = useState<UiDensity>(() => loadUiDensity())
  const [mobileOpen, setMobileOpen] = useState(false)
  const [commandOpen, setCommandOpen] = useState(false)
  const [quickOpen, setQuickOpen] = useState(true)
  const [theme, setTheme] = useState<Theme>(() => (localStorage.getItem('dataris-theme') as Theme) || 'system')
  const [quickTick, setQuickTick] = useState(0)

  const apiStatus = useSystemStatus()
  const preview = isPreviewMode()
  const identity = useIdentity()
  const userId = identity.user?.id ?? ''
  const identityMeta = identity.user as { audience?: string; experience_profile?: string } | null
  const [previewAudienceState, setPreviewAudienceState] = useState<{
    userId: string
    audience: 'internal' | 'external'
  } | null>(null)
  const [selectedProfileState, setSelectedProfileState] = useState<{
    userId: string
    profile: ExperienceProfileId
  } | null>(null)

  const previewAudience =
    previewAudienceState && previewAudienceState.userId === userId
      ? previewAudienceState.audience
      : null
  const selectedProfile =
    selectedProfileState && selectedProfileState.userId === userId
      ? selectedProfileState.profile
      : null

  const isCustomerPreview =
    preview &&
    Boolean(LazyCustomerPreviewView) &&
    (previewAudience === 'external' || (previewAudience === null && identityMeta?.audience === 'external'))

  const effectiveProfile: ExperienceProfileId = useMemo(() => {
    if (isCustomerPreview) return 'E07'
    if (selectedProfile) return selectedProfile
    const saved = loadPreferredExperience(userId)
    if (saved) return normalizeProfile(saved)
    return normalizeProfile(identityMeta?.experience_profile)
  }, [isCustomerPreview, selectedProfile, userId, identityMeta?.experience_profile])

  const [profileOpen, setProfileOpen] = useState(false)
  const profileRef = useRef<HTMLDivElement | null>(null)
  const { workspaceId, projectId } = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  const isHome = location.pathname === '/overview' || location.pathname === '/'
  const fromContext = new URLSearchParams(location.search).get('from')

  useEffect(() => {
    applyUiDensity(density)
  }, [density])

  useEffect(() => {
    saveSidebarCollapsed(collapsed)
  }, [collapsed])

  useEffect(() => {
    const onQuickChange = () => setQuickTick((v) => v + 1)
    window.addEventListener('dataris:quick-access-changed', onQuickChange)
    return () => window.removeEventListener('dataris:quick-access-changed', onQuickChange)
  }, [])

  const workspaceQuery = useQuery({
    queryKey: ['workspaces'],
    queryFn: () =>
      apiRequest<{ items: WorkspaceOption[] }>('/workspaces', {
        validate: isItemsEnvelope,
      }),
    enabled: !isCustomerPreview,
  })
  const projectQuery = useQuery({
    queryKey: ['projects', workspaceId],
    queryFn: () =>
      apiRequest<{ items: ProjectOption[] }>(`/workspaces/${workspaceId}/projects`, {
        validate: isItemsEnvelope,
      }),
    enabled: Boolean(workspaceId) && !isCustomerPreview,
    staleTime: 30_000,
  })

  const workspaces = useMemo(
    () => (Array.isArray(workspaceQuery.data?.items) ? workspaceQuery.data.items : []),
    [workspaceQuery.data],
  )
  const projects = useMemo(
    () =>
      Array.isArray(projectQuery.data?.items)
        ? projectQuery.data.items.filter((p) => p.status !== 'archived')
        : [],
    [projectQuery.data],
  )

  const selectedWorkspace = workspaces.find((ws) => ws.id === workspaceId)
  const selectedProject = projects.find((p) => p.id === projectId)
  const hasWorkspaceContext = Boolean(workspaceId)
  const hasProjectContext = Boolean(workspaceId && projectId)

  // Track authorized entity recents scoped strictly to active user
  useEffect(() => {
    if (!userId || isCustomerPreview) return
    if (selectedProject && workspaceId) {
      recordRecentItem(userId, {
        id: selectedProject.id,
        kind: 'project',
        title: selectedProject.name,
        subtitle: selectedWorkspace?.name,
        to: `/workspaces/${workspaceId}/projects/${selectedProject.id}`,
      })
      window.dispatchEvent(new CustomEvent('dataris:quick-access-changed'))
    } else if (selectedWorkspace && !projectId) {
      recordRecentItem(userId, {
        id: selectedWorkspace.id,
        kind: 'workspace',
        title: selectedWorkspace.name,
        to: `/workspaces/${selectedWorkspace.id}`,
      })
      window.dispatchEvent(new CustomEvent('dataris:quick-access-changed'))
    }
  }, [userId, isCustomerPreview, selectedProject, selectedWorkspace, workspaceId, projectId])

  const quickAccess = useMemo(() => {
    void quickTick
    const raw = loadQuickAccess(userId)
    return filterAuthorizedQuickAccess(raw, {
      workspaceIds: workspaceQuery.isSuccess ? new Set(workspaces.map((w) => w.id)) : null,
      projectIds: null,
    })
  }, [quickTick, userId, workspaceQuery.isSuccess, workspaces])

  const navigation = useMemo(
    () =>
      resolveNavigation({
        audience: isCustomerPreview ? 'external' : 'internal',
        runtimeMode: preview ? 'preview' : 'connected',
        profile: effectiveProfile,
        workspaceId,
        projectId,
      }),
    [isCustomerPreview, preview, effectiveProfile, workspaceId, projectId],
  )

  const breadcrumbs = useMemo(
    () =>
      isCustomerPreview
        ? [{ label: t('customerNav.home') }]
        : resolveBreadcrumbs({
            pathname: location.pathname,
            workspaceId,
            projectId,
            workspaceName: selectedWorkspace?.name,
            projectName: selectedProject?.name,
            fromContext,
            t,
          }),
    [isCustomerPreview, location.pathname, workspaceId, projectId, selectedWorkspace?.name, selectedProject?.name, fromContext, t],
  )

  const localEntities = useMemo<CommandSearchEntity[]>(() => {
    if (isCustomerPreview) return []
    const out: CommandSearchEntity[] = []
    for (const ws of workspaces) {
      out.push({
        id: ws.id,
        kind: 'workspace',
        title: ws.name,
        to: `/workspaces/${ws.id}`,
      })
    }
    for (const proj of projects) {
      out.push({
        id: proj.id,
        kind: 'project',
        title: proj.name,
        subtitle: selectedWorkspace?.name,
        to: `/workspaces/${proj.workspace_id}/projects/${proj.id}`,
      })
    }
    return out
  }, [isCustomerPreview, workspaces, projects, selectedWorkspace?.name])

  const handleSearchRemote = useCallback(
    async (query: string, signal: AbortSignal): Promise<CommandSearchEntity[]> => {
      if (!IS_PREVIEW_BUILD || !preview || isCustomerPreview) return []
      const encoded = encodeURIComponent(query)
      const [projRes, assetRes] = await Promise.all([
        fetch(`/api/v1/_preview/projects?q=${encoded}`, { signal, credentials: 'same-origin' }),
        fetch(`/api/v1/_preview/assets?q=${encoded}`, { signal, credentials: 'same-origin' }),
      ])
      const results: CommandSearchEntity[] = []
      if (projRes.ok) {
        const pj = (await projRes.json()) as { items?: { id: string; workspace_id: string; workspace_name: string; name: string }[] }
        for (const p of pj.items ?? []) {
          results.push({
            id: p.id,
            kind: 'project',
            title: p.name,
            subtitle: p.workspace_name,
            to: `/workspaces/${p.workspace_id}/projects/${p.id}`,
          })
        }
      }
      if (assetRes.ok) {
        const aj = (await assetRes.json()) as { items?: { id: string; name: string; modality: string; workspace_id: string; project_ids: string[] }[] }
        for (const a of (aj.items ?? []).slice(0, 8)) {
          const target = a.project_ids[0]
            ? `/workspaces/${a.workspace_id}/projects/${a.project_ids[0]}/catalog?from=catalog`
            : '/catalog'
          results.push({
            id: a.id,
            kind: 'asset',
            title: a.name,
            subtitle: a.modality,
            to: target,
          })
        }
      }
      return results
    },
    [preview, isCustomerPreview],
  )

  useEffect(() => {
    const preference = window.matchMedia('(prefers-color-scheme: dark)')
    const applyTheme = () => {
      document.documentElement.dataset.theme = theme === 'system'
        ? preference.matches ? 'dark' : 'light'
        : theme
    }
    applyTheme()
    localStorage.setItem('dataris-theme', theme)
    if (theme === 'system') preference.addEventListener('change', applyTheme)
    return () => preference.removeEventListener('change', applyTheme)
  }, [theme])

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setCommandOpen((open) => !open)
        return
      }
      if (event.key === 'Escape') {
        setProfileOpen(false)
        setMobileOpen(false)
      }
    }
    const onPointerDown = (event: MouseEvent) => {
      if (profileRef.current && !profileRef.current.contains(event.target as Node)) {
        setProfileOpen(false)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    document.addEventListener('mousedown', onPointerDown)
    return () => {
      window.removeEventListener('keydown', onKeyDown)
      document.removeEventListener('mousedown', onPointerDown)
    }
  }, [])

  const navClass = ({ isActive }: { isActive: boolean }) =>
    isActive ? 'nav-item active' : 'nav-item'

  const closeMobile = () => setMobileOpen(false)
  const nextTheme = () => setTheme(theme === 'light' ? 'dark' : theme === 'dark' ? 'system' : 'light')
  const ThemeIcon = theme === 'dark' ? Moon : Sun
  const toggleDensity = () => {
    const next: UiDensity = density === 'compact' ? 'comfortable' : 'compact'
    setDensity(next)
    saveUiDensity(next)
  }

  const statusData = apiStatus.data
  const appAvailable = statusData?.application.status === 'available'
  const databaseReady = statusData?.database.status === 'ready'
  const identityNeedsConfig = statusData?.capabilities.identity_provider === 'configuration_required'
  const connectedHealthy = appAvailable && databaseReady && !identityNeedsConfig

  const connectionTone = apiStatus.isPending
    ? 'neutral'
    : apiStatus.isError
      ? 'error'
      : !connectedHealthy
        ? 'warning'
        : 'healthy'

  const connectionLabel = apiStatus.isPending
    ? t('navigation.connecting')
    : apiStatus.isError && !statusData
      ? t('navigation.apiUnavailable')
      : apiStatus.isError
        ? t('navigation.reconnecting')
        : connectedHealthy
          ? t('navigation.connected')
          : t('navigation.needsReview')

  const ConnectionIcon =
    connectionTone === 'healthy'
      ? CheckCircle2
      : connectionTone === 'error'
        ? CircleAlert
        : AlertTriangle

  const renderNavItem = (item: ResolvedNavItem) => {
    const Icon = item.icon
    const label = t(item.labelKey)
    return (
      <NavLink
        key={item.id}
        to={item.resolvedTo}
        end={item.end}
        onClick={closeMobile}
        className={navClass}
        title={label}
      >
        {({ isActive }) => (
          <>
            {isActive && <span className="nav-active-mark" aria-hidden="true" />}
            <Icon size={16} aria-hidden="true" />
            <span>{label}</span>
          </>
        )}
      </NavLink>
    )
  }

  const showQuickAccess = !isCustomerPreview && !collapsed && (quickAccess.pinned.length > 0 || quickAccess.recent.length > 0)

  return (
    <div className={`app-frame ${collapsed ? 'sidebar-collapsed' : ''} ${isCustomerPreview ? 'is-customer-shell' : ''}`}>
      <a href="#main-content" className="skip-link">{t('navigation.skipToMain')}</a>

      {mobileOpen && (
        <button
          type="button"
          className="mobile-scrim"
          aria-label={t('navigation.close')}
          onClick={closeMobile}
        />
      )}

      <aside className={`sidebar ${mobileOpen ? 'mobile-open' : ''}`} aria-label={t('navigation.open')}>
        <div className="brand-row">
          <NavLink to="/overview" className="brand-link" onClick={closeMobile}>
            <img src="/branding/icon.png" alt="" className="brand-icon" />
            <span className="brand-wordmark">{t('common.brand')}</span>
          </NavLink>
          <button
            type="button"
            className="mobile-close icon-button"
            aria-label={t('navigation.close')}
            onClick={closeMobile}
          >
            <X size={18} aria-hidden="true" />
          </button>
        </div>

        {!isCustomerPreview && (
          <button
            type="button"
            className="sidebar-search-btn"
            onClick={() => {
              closeMobile()
              setCommandOpen(true)
            }}
            aria-label={t('command.open')}
            title={t('command.open')}
          >
            <Search size={14} aria-hidden="true" />
            <span className="sidebar-search-label">{t('command.triggerLabel')}</span>
            <kbd className="sidebar-search-kbd" dir="ltr">⌘K</kbd>
          </button>
        )}

        {isCustomerPreview ? (
          <nav className="nav-group customer-sidebar-nav" aria-label={t('customerNav.portalLabel')}>
            {navigation.customer.map(renderNavItem)}
          </nav>
        ) : (
          <>
            <div className="workspace-switcher-zone">
              <label className="workspace-switcher" title={t('navigation.selectWorkspace')}>
                <span className="workspace-switcher-label">{t('common.workspace')}</span>
                <span className={`workspace-select-wrap ${selectedWorkspace ? 'has-mark' : ''}`}>
                  {selectedWorkspace && (
                    <WorkspaceMark
                      seed={`${selectedWorkspace.id}:${selectedWorkspace.name}`}
                      size={16}
                      className="workspace-select-mark"
                    />
                  )}
                  <select
                    aria-label={t('navigation.selectWorkspace')}
                    value={workspaceId ?? ''}
                    onChange={(event) => {
                      closeMobile()
                      navigate(event.target.value ? `/workspaces/${event.target.value}` : '/workspaces')
                    }}
                  >
                    <option value="">{t('common.select')}</option>
                    {workspaces.map((workspace) => (
                      <option key={workspace.id} value={workspace.id}>{workspace.name}</option>
                    ))}
                  </select>
                  <ChevronDown size={14} className="workspace-select-chevron" aria-hidden="true" />
                </span>
              </label>

              {hasWorkspaceContext && projects.length > 0 && (
                <label className="workspace-switcher workspace-project-switcher" title={t('navigation.selectProject')}>
                  <span className="workspace-switcher-label">{t('common.project')}</span>
                  <span className="workspace-select-wrap">
                    <select
                      aria-label={t('navigation.selectProject')}
                      value={projectId ?? ''}
                      onChange={(event) => {
                        closeMobile()
                        if (event.target.value) {
                          navigate(`/workspaces/${workspaceId}/projects/${event.target.value}`)
                        } else {
                          navigate(`/workspaces/${workspaceId}`)
                        }
                      }}
                    >
                      <option value="">{t('common.select')}</option>
                      {projects.map((proj) => (
                        <option key={proj.id} value={proj.id}>{proj.name}</option>
                      ))}
                    </select>
                    <ChevronDown size={14} className="workspace-select-chevron" aria-hidden="true" />
                  </span>
                </label>
              )}
            </div>

            {hasProjectContext ? (
              <div className="sidebar-nav-scroll">
                <NavLink
                  to={`/workspaces/${workspaceId}`}
                  onClick={closeMobile}
                  className="nav-back-link"
                  title={selectedWorkspace?.name ?? t('navigation.workspaces')}
                >
                  <ArrowLeft size={13} className="directional-icon" aria-hidden="true" />
                  <span><bdi>{selectedWorkspace?.name ?? t('navigation.workspaces')}</bdi></span>
                </NavLink>
                <div className="nav-section-label">{t('navigation.projectLifecycle')}</div>
                <nav className="nav-group" aria-label={t('navigation.projectLifecycle')}>
                  {navigation.project.map(renderNavItem)}
                </nav>
              </div>
            ) : (
              <div className="sidebar-nav-scroll">
                <div className="nav-section-label">{t('navigation.personal')}</div>
                <nav className="nav-group" aria-label={t('navigation.personal')}>
                  {navigation.personal.map(renderNavItem)}
                </nav>

                <div className="nav-section-label">{t('common.workspace')}</div>
                <nav className="nav-group" aria-label={t('common.workspace')}>
                  {navigation.workspace.map(renderNavItem)}
                </nav>

                {showQuickAccess && (
                  <div className="quick-access-section">
                    <button
                      type="button"
                      className="quick-access-toggle"
                      aria-expanded={quickOpen}
                      onClick={() => setQuickOpen((v) => !v)}
                    >
                      <span>{t('quickAccess.title')}</span>
                      <ChevronDown size={13} className={quickOpen ? 'is-open' : ''} aria-hidden="true" />
                    </button>
                    {quickOpen && (
                      <div className="quick-access-body">
                        {quickAccess.pinned.length > 0 && (
                          <div className="quick-access-group">
                            <span className="quick-access-label">{t('quickAccess.pinned')}</span>
                            {quickAccess.pinned.map((item) => (
                              <div key={`pin:${item.kind}:${item.id}`} className="quick-access-row">
                                <NavLink to={item.to} onClick={closeMobile} className="quick-access-link" title={item.title}>
                                  <Pin size={12} aria-hidden="true" />
                                  <span><bdi>{item.title}</bdi></span>
                                </NavLink>
                                <button
                                  type="button"
                                  className="quick-access-remove"
                                  aria-label={t('quickAccess.unpin')}
                                  onClick={() => {
                                    removePinnedItem(userId, item.kind, item.id)
                                    setQuickTick((v) => v + 1)
                                  }}
                                >
                                  <X size={11} aria-hidden="true" />
                                </button>
                              </div>
                            ))}
                          </div>
                        )}
                        {quickAccess.recent.length > 0 && (
                          <div className="quick-access-group">
                            <div className="quick-access-label-row">
                              <span className="quick-access-label">{t('quickAccess.recent')}</span>
                              <button
                                type="button"
                                className="quick-access-clear"
                                aria-label={t('quickAccess.clearRecent')}
                                onClick={() => {
                                  clearRecentItems(userId)
                                  setQuickTick((v) => v + 1)
                                }}
                              >
                                <Trash2 size={11} aria-hidden="true" />
                              </button>
                            </div>
                            {quickAccess.recent.slice(0, 4).map((item) => (
                              <NavLink
                                key={`rec:${item.kind}:${item.id}`}
                                to={item.to}
                                onClick={closeMobile}
                                className="quick-access-link is-recent"
                                title={item.title}
                              >
                                <span><bdi>{item.title}</bdi></span>
                              </NavLink>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
          </>
        )}

        <div className="sidebar-spacer" />

        <div className="sidebar-bottom">
          {!isCustomerPreview && navigation.admin.map(renderNavItem)}
          <div className="sidebar-version">
            {statusData ? <bdi dir="ltr">{`Dataris ${statusData.application.version}`}</bdi> : t('navigation.foundation')}
          </div>
        </div>

        <button
          type="button"
          className="collapse-button"
          onClick={() => setCollapsed(!collapsed)}
          aria-label={collapsed ? t('navigation.expand') : t('navigation.collapse')}
          title={collapsed ? t('navigation.expand') : t('navigation.collapse')}
        >
          {collapsed ? (
            <ChevronRight size={16} className="directional-icon" aria-hidden="true" />
          ) : (
            <>
              <ChevronLeft size={16} className="directional-icon" aria-hidden="true" />
              <span>{t('navigation.collapse')}</span>
            </>
          )}
        </button>
      </aside>

      <div className="main-column">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="mobile-menu icon-button"
              aria-label={t('navigation.open')}
              onClick={() => setMobileOpen(true)}
            >
              <Menu size={18} aria-hidden="true" />
            </button>
            <Breadcrumb items={breadcrumbs} className="topbar-breadcrumb" />
            {preview ? (
              <PreviewBadge
                compact={isHome}
                onPersonaChanged={(aud) => setPreviewAudienceState({ userId, audience: aud })}
              />
            ) : (
              <div className={`connection-state tone-${connectionTone}`} role="status" aria-live="polite">
                {connectionTone !== 'neutral' && <ConnectionIcon size={13} aria-hidden="true" />}
                <span>{connectionLabel}</span>
              </div>
            )}
          </div>
          <div className="topbar-actions">
            {!isCustomerPreview && preview && LazyNotificationBell && (
              <Suspense fallback={null}>
                <LazyNotificationBell />
              </Suspense>
            )}
            {!isCustomerPreview && (
              <button
                type="button"
                className="topbar-search-btn icon-button"
                aria-label={t('command.open')}
                title={t('command.open')}
                onClick={() => setCommandOpen(true)}
              >
                <Search size={15} aria-hidden="true" />
              </button>
            )}
            <label className="language-switcher">
              <span className="sr-only">{t('language.label')}</span>
              <select
                aria-label={t('language.label')}
                value={i18n.language.startsWith('en') ? 'en' : 'fa'}
                onChange={(event) => { void i18n.changeLanguage(event.target.value) }}
              >
                <option value="fa">{t('language.persian')}</option>
                <option value="en">{t('language.english')}</option>
              </select>
            </label>
            <button
              type="button"
              className="theme-button"
              onClick={nextTheme}
              aria-label={`${t('navigation.theme')}: ${t(`navigation.${theme}`)}. ${t('navigation.theme')}`}
              title={`${t('navigation.theme')}: ${t(`navigation.${theme}`)}`}
            >
              <ThemeIcon size={15} aria-hidden="true" />
              <span>{t(`navigation.${theme}`)}</span>
            </button>
            <div className="profile-menu" ref={profileRef}>
              <button
                type="button"
                className="profile-trigger"
                aria-expanded={profileOpen}
                aria-haspopup="menu"
                onClick={() => setProfileOpen(!profileOpen)}
              >
                <span className="user-mark" aria-hidden="true">{identity.user?.display_name.slice(0, 1).toUpperCase()}</span>
                <span className="profile-name">{identity.user?.display_name}</span>
              </button>
              {profileOpen && (
                <div className="profile-popover" role="menu">
                  <strong>{identity.user?.display_name}</strong>
                  {identity.user?.email && <span><bdi dir="ltr">{identity.user.email}</bdi></span>}

                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      toggleDensity()
                    }}
                  >
                    {density === 'compact' ? t('density.switchComfortable') : t('density.switchCompact')}
                  </button>

                  {!isCustomerPreview && (
                    <div className="profile-experience-block">
                      <span className="profile-experience-label">{t('experience.label')}</span>
                      <select
                        aria-label={t('experience.label')}
                        className="profile-experience-select"
                        value={effectiveProfile}
                        onChange={(e) => {
                          const next = normalizeProfile(e.target.value)
                          setSelectedProfileState({ userId, profile: next })
                          savePreferredExperience(userId, next)
                        }}
                      >
                        {EXPERIENCE_PROFILES.filter((ep) => ep.id !== 'E07').map((ep) => (
                          <option key={ep.id} value={ep.id}>{t(ep.labelKey)}</option>
                        ))}
                      </select>
                    </div>
                  )}

                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      void identity.signOut()
                      setProfileOpen(false)
                    }}
                  >
                    {t('navigation.signOut')}
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        <main id="main-content" className="main-content" tabIndex={-1}>
          {isCustomerPreview && LazyCustomerPreviewView ? (
            <Suspense fallback={null}>
              <LazyCustomerPreviewView />
            </Suspense>
          ) : (
            <Outlet />
          )}
        </main>
      </div>

      {!isCustomerPreview && (
        <CommandPalette
          open={commandOpen}
          onClose={() => setCommandOpen(false)}
          navItems={navigation.allCommandItems}
          recentItems={quickAccess.recent}
          localEntities={localEntities}
          onSearchRemote={IS_PREVIEW_BUILD && preview ? handleSearchRemote : undefined}
          onSelectItem={(item) => {
            if (userId && (item.kind === 'workspace' || item.kind === 'project' || item.kind === 'asset' || item.kind === 'source')) {
              recordRecentItem(userId, {
                id: item.id,
                kind: item.kind,
                title: item.title,
                subtitle: item.subtitle,
                to: item.to,
              })
              setQuickTick((v) => v + 1)
            }
          }}
        />
      )}
    </div>
  )
}
