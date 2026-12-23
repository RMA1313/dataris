import { useEffect, useRef, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate, useParams } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  Database,
  Download,
  FolderKanban,
  HardDrive,
  Home,
  Layers3,
  ListChecks,
  Menu,
  Moon,
  Package,
  Shield,
  ShieldCheck,
  Sun,
  Workflow,
  X,
} from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { useSystemStatus } from '../api/useSystemStatus'
import { apiRequest, isItemsEnvelope } from '../api/http'
import { useIdentity } from '../../features/identity/identity-context'
import { isPreviewMode } from '../runtime'
import { PreviewBadge } from '../ui/PreviewBadge'
import { WorkspaceMark } from '../ui/WorkspaceMark'

type Theme = 'light' | 'dark' | 'system'
type WorkspaceOption = { id: string; name: string; status?: string }
type ProjectOption = { id: string; workspace_id: string; name: string; status?: string }

export function AppShell() {
  const { t, i18n } = useTranslation()
  const [collapsed, setCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [theme, setTheme] = useState<Theme>(() => (localStorage.getItem('dataris-theme') as Theme) || 'system')
  const apiStatus = useSystemStatus()
  const preview = isPreviewMode()
  const identity = useIdentity()
  const [profileOpen, setProfileOpen] = useState(false)
  const profileRef = useRef<HTMLDivElement | null>(null)
  const { workspaceId, projectId } = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  const isHome = location.pathname === '/overview' || location.pathname === '/'

  const workspaceQuery = useQuery({
    queryKey: ['workspaces'],
    queryFn: () =>
      apiRequest<{ items: WorkspaceOption[] }>('/workspaces', {
        validate: isItemsEnvelope,
      }),
  })
  const projectQuery = useQuery({
    queryKey: ['projects', workspaceId],
    queryFn: () =>
      apiRequest<{ items: ProjectOption[] }>(`/workspaces/${workspaceId}/projects`, {
        validate: isItemsEnvelope,
      }),
    enabled: Boolean(workspaceId),
    staleTime: 30_000,
  })

  const workspaces = Array.isArray(workspaceQuery.data?.items) ? workspaceQuery.data.items : []
  const projects = Array.isArray(projectQuery.data?.items)
    ? projectQuery.data.items.filter((p) => p.status !== 'archived')
    : []
  const selectedWorkspace = workspaces.find((ws) => ws.id === workspaceId)
  const hasWorkspaceContext = Boolean(workspaceId)
  const hasProjectContext = Boolean(workspaceId && projectId)

  // Match active specialist sub-routes under unified Processing / Operations groups
  const pathname = location.pathname
  const isProcessingRoute =
    /\/(pipelines|transformations|gold-studio|schedules)(\/|$)/.test(pathname)
  const isOperationsRoute = /\/(operations|crawls)(\/|$)/.test(pathname)
  const isCatalogRoute = /\/catalog(\/|$)/.test(pathname)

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
    if (!profileOpen && !mobileOpen) return
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setProfileOpen(false)
        setMobileOpen(false)
      }
    }
    const handlePointerDown = (event: MouseEvent) => {
      if (profileOpen && profileRef.current && !profileRef.current.contains(event.target as Node)) {
        setProfileOpen(false)
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    document.addEventListener('mousedown', handlePointerDown)
    return () => {
      window.removeEventListener('keydown', handleKeyDown)
      document.removeEventListener('mousedown', handlePointerDown)
    }
  }, [profileOpen, mobileOpen])

  const nextTheme = () => setTheme((current) => current === 'system' ? 'light' : current === 'light' ? 'dark' : 'system')
  const ThemeIcon = theme === 'dark' ? Moon : Sun
  const closeMobile = () => setMobileOpen(false)
  const navClass = ({ isActive }: { isActive: boolean }) => `nav-item ${isActive ? 'active' : ''}`

  // Honest connected-mode status (never displayed alongside PreviewBadge)
  const statusData = apiStatus.data
  const connectedHealthy =
    statusData?.application.status === 'available' &&
    statusData?.database.status === 'ready' &&
    statusData?.capabilities.identity_provider !== 'configuration_required'

  const connectionTone = apiStatus.isPending
    ? 'neutral'
    : apiStatus.isError && !statusData
      ? 'error'
      : apiStatus.isError || !connectedHealthy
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

  const projectBase = `/workspaces/${workspaceId}/projects/${projectId}`

  return (
    <div className={`app-frame ${collapsed ? 'sidebar-collapsed' : ''}`}>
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

        {/* Context Switchers: Workspace always accessible when workspaces exist or in workspace context */}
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

        {/* Tier 3: Project Context Navigation */}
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

            <nav className="nav-list" aria-label={t('common.project')}>
              <NavLink to={projectBase} end onClick={closeMobile} className={navClass} title={t('navigation.projectOverview')}>
                {({ isActive }) => (
                  <>
                    {isActive && <span className="nav-active-mark" aria-hidden="true" />}
                    <FolderKanban size={16} aria-hidden="true" />
                    <span>{t('navigation.projectOverview')}</span>
                  </>
                )}
              </NavLink>
            </nav>

            <div className="nav-section-label nav-section-project">{t('navigation.dataDiscovery')}</div>
            <nav className="nav-list" aria-label={t('navigation.dataDiscovery')}>
              <NavLink
                to={`${projectBase}/catalog`}
                onClick={closeMobile}
                className={() => `nav-item ${isCatalogRoute ? 'active' : ''}`}
                title={t('navigation.dataCatalog')}
              >
                {isCatalogRoute && <span className="nav-active-mark" aria-hidden="true" />}
                <Database size={16} aria-hidden="true" />
                <span>{t('navigation.dataCatalog')}</span>
              </NavLink>
              <NavLink to={`${projectBase}/acquisitions`} onClick={closeMobile} className={navClass} title={t('navigation.acquisition')}>
                {({ isActive }) => (
                  <>
                    {isActive && <span className="nav-active-mark" aria-hidden="true" />}
                    <Download size={16} aria-hidden="true" />
                    <span>{t('navigation.acquisition')}</span>
                  </>
                )}
              </NavLink>
            </nav>

            <div className="nav-section-label nav-section-project">{t('navigation.engineering')}</div>
            <nav className="nav-list" aria-label={t('navigation.engineering')}>
              <NavLink
                to={`${projectBase}/pipelines`}
                onClick={closeMobile}
                className={() => `nav-item ${isProcessingRoute ? 'active' : ''}`}
                title={t('navigation.processing')}
              >
                {isProcessingRoute && <span className="nav-active-mark" aria-hidden="true" />}
                <Workflow size={16} aria-hidden="true" />
                <span>{t('navigation.processing')}</span>
              </NavLink>
              <NavLink to={`${projectBase}/quality`} onClick={closeMobile} className={navClass} title={t('navigation.quality')}>
                {({ isActive }) => (
                  <>
                    {isActive && <span className="nav-active-mark" aria-hidden="true" />}
                    <ShieldCheck size={16} aria-hidden="true" />
                    <span>{t('navigation.quality')}</span>
                  </>
                )}
              </NavLink>
              <NavLink to={`${projectBase}/storage`} onClick={closeMobile} className={navClass} title={t('navigation.storage')}>
                {({ isActive }) => (
                  <>
                    {isActive && <span className="nav-active-mark" aria-hidden="true" />}
                    <HardDrive size={16} aria-hidden="true" />
                    <span>{t('navigation.storage')}</span>
                  </>
                )}
              </NavLink>
            </nav>

            <div className="nav-section-label nav-section-project">{t('navigation.delivery')}</div>
            <nav className="nav-list" aria-label={t('navigation.delivery')}>
              <NavLink to={`${projectBase}/products`} onClick={closeMobile} className={navClass} title={t('navigation.products')}>
                {({ isActive }) => (
                  <>
                    {isActive && <span className="nav-active-mark" aria-hidden="true" />}
                    <Package size={16} aria-hidden="true" />
                    <span>{t('navigation.products')}</span>
                  </>
                )}
              </NavLink>
              <NavLink
                to={`${projectBase}/operations`}
                onClick={closeMobile}
                className={() => `nav-item ${isOperationsRoute ? 'active' : ''}`}
                title={t('navigation.operations')}
              >
                {isOperationsRoute && <span className="nav-active-mark" aria-hidden="true" />}
                <ListChecks size={16} aria-hidden="true" />
                <span>{t('navigation.operations')}</span>
              </NavLink>
            </nav>
          </div>
        ) : (
          /* Tier 1 & Tier 2: System & Workspace Context Navigation */
          <>
            <div className="nav-section-label">{t('navigation.workspaceSection')}</div>
            <nav className="nav-list" aria-label={t('navigation.workspaceSection')}>
              <NavLink to="/overview" onClick={closeMobile} className={navClass} title={t('navigation.overview')}>
                {({ isActive }) => (
                  <>
                    {isActive && <span className="nav-active-mark" aria-hidden="true" />}
                    <Home size={16} aria-hidden="true" />
                    <span>{t('navigation.overview')}</span>
                  </>
                )}
              </NavLink>
              <NavLink to="/workspaces" end onClick={closeMobile} className={navClass} title={t('navigation.workspaces')}>
                {({ isActive }) => (
                  <>
                    {isActive && <span className="nav-active-mark" aria-hidden="true" />}
                    <Layers3 size={16} aria-hidden="true" />
                    <span>{t('navigation.workspaces')}</span>
                  </>
                )}
              </NavLink>
              {hasWorkspaceContext && (
                <NavLink
                  to={`/workspaces/${workspaceId}`}
                  end
                  onClick={closeMobile}
                  className={navClass}
                  title={selectedWorkspace?.name ?? t('navigation.workspaceOverview')}
                >
                  {({ isActive }) => (
                    <>
                      {isActive && <span className="nav-active-mark" aria-hidden="true" />}
                      <FolderKanban size={16} aria-hidden="true" />
                      <span><bdi>{selectedWorkspace?.name ?? t('navigation.workspaceOverview')}</bdi></span>
                    </>
                  )}
                </NavLink>
              )}
            </nav>
          </>
        )}

        <div className="sidebar-spacer" />

        <div className="sidebar-bottom">
          <NavLink to="/admin" onClick={closeMobile} className={navClass} title={t('navigation.administration')}>
            {({ isActive }) => (
              <>
                {isActive && <span className="nav-active-mark" aria-hidden="true" />}
                <Shield size={16} aria-hidden="true" />
                <span>{t('navigation.administration')}</span>
              </>
            )}
          </NavLink>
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
            {preview ? (
              <PreviewBadge compact={isHome} />
            ) : (
              <div className={`connection-state tone-${connectionTone}`} role="status" aria-live="polite">
                {connectionTone !== 'neutral' && <ConnectionIcon size={13} aria-hidden="true" />}
                <span>{connectionLabel}</span>
              </div>
            )}
          </div>
          <div className="topbar-actions">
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

        <main className="main-content"><Outlet /></main>
      </div>
    </div>
  )
}
