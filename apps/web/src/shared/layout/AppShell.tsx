import { useEffect, useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import { Activity, ChevronLeft, ChevronRight, Database, Layers3, Menu, Moon, Settings2, Sun, Workflow, X, ListChecks, Combine } from 'lucide-react'
import { useSystemStatus } from '../api/useSystemStatus'
import { useIdentity } from '../../features/identity/identity-context'
import { useState as useMenuState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useNavigate, useParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

type Theme = 'light' | 'dark' | 'system'
const futureItems = [
  { label: 'Pipelines', icon: Workflow },
  { label: 'Products', icon: Layers3 },
]

export function AppShell() {
  const { t, i18n } = useTranslation()
  const [collapsed, setCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [theme, setTheme] = useState<Theme>(() => (localStorage.getItem('dataris-theme') as Theme) || 'system')
  const apiStatus = useSystemStatus()
  const identity = useIdentity()
  const [profileOpen, setProfileOpen] = useMenuState(false)
  const { workspaceId, projectId } = useParams()
  const navigate = useNavigate()
  const workspaceQuery = useQuery({ queryKey: ['workspaces'], queryFn: async () => { const response = await fetch('/api/v1/workspaces', { credentials: 'same-origin' }); if (!response.ok) throw new Error('Unable to load workspaces'); return response.json() as Promise<{ items: { id: string; name: string }[] }> } })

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

  const nextTheme = () => setTheme((current) => current === 'system' ? 'light' : current === 'light' ? 'dark' : 'system')
  const ThemeIcon = theme === 'dark' ? Moon : Sun

  return (
    <div className={`app-frame ${collapsed ? 'sidebar-collapsed' : ''}`}>
      {mobileOpen && <button className="mobile-scrim" aria-label={t('navigation.close')} onClick={() => setMobileOpen(false)} />}
      <aside className={`sidebar ${mobileOpen ? 'mobile-open' : ''}`} aria-label={t('navigation.open')}>
        <div className="brand-row">
          <img src="/branding/icon.png" alt="" className="brand-icon" />
          <span className="brand-wordmark">Dataris</span>
          <button className="mobile-close icon-button" aria-label={t('navigation.close')} onClick={() => setMobileOpen(false)}><X size={18} /></button>
        </div>
        <label className="workspace-switcher"><span className="workspace-avatar">D</span><span className="workspace-copy"><strong>{t('common.workspace')}</strong><small>{t('navigation.currentContext')}</small></span><select aria-label={t('navigation.selectWorkspace')} value={workspaceId ?? ''} onChange={(event) => navigate(event.target.value ? `/workspaces/${event.target.value}` : '/workspaces')}><option value="">{t('common.select')}</option>{workspaceQuery.data?.items.map((workspace) => <option key={workspace.id} value={workspace.id}>{workspace.name}</option>)}</select></label>
        <div className="nav-section-label">WORKSPACE</div>
        <nav className="nav-list">
          <NavLink to="/overview" onClick={() => setMobileOpen(false)} className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`} title={t('navigation.overview')}>
            <Activity size={17} /><span>{t('navigation.overview')}</span><span className="nav-active-mark" />
          </NavLink>
          <NavLink to="/workspaces" onClick={() => setMobileOpen(false)} className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`} title={t('navigation.workspaces')}><Layers3 size={17} /><span>{t('navigation.workspaces')}</span></NavLink>
          {workspaceId && projectId ? <NavLink to={`/workspaces/${workspaceId}/projects/${projectId}/catalog`} onClick={() => setMobileOpen(false)} className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`} title={t('navigation.dataCatalog')}><Database size={17} /><span>{t('navigation.dataCatalog')}</span></NavLink> : <div className="nav-item disabled" aria-disabled="true" title={t('navigation.selectProjectCatalog')}><Database size={17} /><span>{t('navigation.dataCatalog')}</span><span className="nav-coming">{t('navigation.selectWorkspace')}</span></div>}
          {workspaceId && projectId ? <NavLink to={`/workspaces/${workspaceId}/projects/${projectId}/operations`} onClick={() => setMobileOpen(false)} className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`} title={t('navigation.operations')}><ListChecks size={17} /><span>{t('navigation.operations')}</span></NavLink> : <div className="nav-item disabled" aria-disabled="true" title={t('navigation.selectProjectOperations')}><ListChecks size={17} /><span>{t('navigation.operations')}</span><span className="nav-coming">{t('navigation.selectWorkspace')}</span></div>}
          {workspaceId && projectId && <NavLink to={`/workspaces/${workspaceId}/projects/${projectId}/gold-studio`} onClick={() => setMobileOpen(false)} className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}><Combine size={17} /><span>{i18n.language.startsWith('fa') ? 'کارگاه Gold' : 'Gold Studio'}</span></NavLink>}
          {futureItems.map(({ label, icon: Icon }) => (
            <div className="nav-item disabled" key={label} aria-disabled="true" title={`${label} unavailable`}>
              <Icon size={17} /><span>{label}</span><span className="nav-coming">{t('navigation.soon')}</span>
            </div>
          ))}
        </nav>
        <div className="sidebar-spacer" />
        <div className="sidebar-bottom">
          <div className="nav-item disabled settings-item" aria-disabled="true"><Settings2 size={17} /><span>{t('navigation.settings')}</span><span className="nav-coming">{t('navigation.soon')}</span></div>
          <div className="sidebar-version"><span className="version-indicator" />{apiStatus.data ? `Dataris ${apiStatus.data.application.version}` : 'Application foundation'}</div>
        </div>
        <button className="collapse-button" onClick={() => setCollapsed(!collapsed)} aria-label={collapsed ? t('navigation.expand') : t('navigation.collapse')} title={collapsed ? t('navigation.expand') : t('navigation.collapse')}>
          {collapsed ? <ChevronRight size={16} className="directional-icon" /> : <><ChevronLeft size={16} className="directional-icon" /><span>{t('navigation.collapse')}</span></>}
        </button>
      </aside>
      <div className="main-column">
        <header className="topbar">
          <div className="topbar-left"><button className="mobile-menu icon-button" aria-label={t('navigation.open')} onClick={() => setMobileOpen(true)}><Menu size={19} /></button><span className="topbar-context">{t('navigation.topContext')}</span></div>
          <div className="topbar-actions">
            <label className="language-switcher"><span className="sr-only">{t('language.label')}</span><select aria-label={t('language.label')} value={i18n.language.startsWith('en') ? 'en' : 'fa'} onChange={(event) => { void i18n.changeLanguage(event.target.value) }}><option value="fa">{t('language.persian')}</option><option value="en">{t('language.english')}</option></select></label>
            <div className={`connection-state ${apiStatus.isError ? 'connection-error' : ''}`} role="status" aria-live="polite"><span className="connection-dot" /><span>{apiStatus.isError ? (apiStatus.data ? t('navigation.reconnecting') : t('navigation.apiUnavailable')) : apiStatus.isPending ? t('navigation.connecting') : t('navigation.connected')}</span></div>
            <span className="topbar-divider" />
            <button className="theme-button" onClick={nextTheme} aria-label={`${t('navigation.theme')}: ${t(`navigation.${theme}`)}. ${t('navigation.theme')}`} title={`${t('navigation.theme')}: ${t(`navigation.${theme}`)}`}><ThemeIcon size={16} /><span>{t(`navigation.${theme}`)}</span><span className="theme-chevron">⌄</span></button>
            <div className="profile-menu">
              <button className="profile-trigger" aria-expanded={profileOpen} aria-haspopup="menu" onClick={() => setProfileOpen(!profileOpen)}>
                <span className="user-mark" aria-hidden="true">{identity.user?.display_name.slice(0, 1).toUpperCase()}</span><span className="profile-name">{identity.user?.display_name}</span>
              </button>
              {profileOpen && <div className="profile-popover" role="menu"><strong>{identity.user?.display_name}</strong>{identity.user?.email && <span>{identity.user.email}</span>}<button role="menuitem" onClick={() => { void identity.signOut(); setProfileOpen(false) }}>{t('navigation.signOut')}</button></div>}
            </div>
          </div>
        </header>
        <main className="main-content"><Outlet /></main>
        <footer className="app-footer"><span>Dataris</span><span>{t('navigation.topContext')}</span><span>{i18n.language.startsWith('fa') ? 'نمونه محلی' : 'Local instance'}</span></footer>
      </div>
    </div>
  )
}
