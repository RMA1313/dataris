import { useEffect, useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import { Activity, ChevronLeft, ChevronRight, Database, GitBranch, Layers3, Menu, Moon, Settings2, Sun, Workflow, X } from 'lucide-react'
import { useSystemStatus } from '../api/useSystemStatus'

type Theme = 'light' | 'dark' | 'system'
const futureItems = [
  { label: 'Catalog', icon: Database },
  { label: 'Sources', icon: GitBranch },
  { label: 'Pipelines', icon: Workflow },
  { label: 'Products', icon: Layers3 },
]

export function AppShell() {
  const [collapsed, setCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [theme, setTheme] = useState<Theme>(() => (localStorage.getItem('dataris-theme') as Theme) || 'system')
  const apiStatus = useSystemStatus()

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
      {mobileOpen && <button className="mobile-scrim" aria-label="Close navigation" onClick={() => setMobileOpen(false)} />}
      <aside className={`sidebar ${mobileOpen ? 'mobile-open' : ''}`} aria-label="Main navigation">
        <div className="brand-row">
          <img src="/branding/icon.png" alt="" className="brand-icon" />
          <span className="brand-wordmark">Dataris</span>
          <button className="mobile-close icon-button" aria-label="Close navigation" onClick={() => setMobileOpen(false)}><X size={18} /></button>
        </div>
        <div className="workspace-switcher"><span className="workspace-avatar">D</span><span className="workspace-copy"><strong>Dataris instance</strong><small>Local workbench</small></span><span className="workspace-chevron">⌄</span></div>
        <div className="nav-section-label">WORKSPACE</div>
        <nav className="nav-list">
          <NavLink to="/overview" onClick={() => setMobileOpen(false)} className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`} title="Overview">
            <Activity size={17} /><span>Overview</span><span className="nav-active-mark" />
          </NavLink>
          {futureItems.map(({ label, icon: Icon }) => (
            <div className="nav-item disabled" key={label} aria-disabled="true" title={`${label} unavailable`}>
              <Icon size={17} /><span>{label}</span><span className="nav-coming">Soon</span>
            </div>
          ))}
        </nav>
        <div className="sidebar-spacer" />
        <div className="sidebar-bottom">
          <div className="nav-item disabled settings-item" aria-disabled="true"><Settings2 size={17} /><span>Settings</span><span className="nav-coming">Soon</span></div>
          <div className="sidebar-version"><span className="version-indicator" />{apiStatus.data ? `Dataris ${apiStatus.data.application.version}` : 'Application foundation'}</div>
        </div>
        <button className="collapse-button" onClick={() => setCollapsed(!collapsed)} aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}>
          {collapsed ? <ChevronRight size={16} /> : <><ChevronLeft size={16} /><span>Collapse sidebar</span></>}
        </button>
      </aside>
      <div className="main-column">
        <header className="topbar">
          <div className="topbar-left"><button className="mobile-menu icon-button" aria-label="Open navigation" onClick={() => setMobileOpen(true)}><Menu size={19} /></button><span className="topbar-context">Engineering workbench</span></div>
          <div className="topbar-actions">
            <div className={`connection-state ${apiStatus.isError ? 'connection-error' : ''}`} role="status" aria-live="polite"><span className="connection-dot" /><span>{apiStatus.isError ? (apiStatus.data ? 'Reconnecting' : 'API unavailable') : apiStatus.isPending ? 'Connecting' : 'API connected'}</span></div>
            <span className="topbar-divider" />
            <button className="theme-button" onClick={nextTheme} aria-label={`Theme: ${theme}. Change theme`} title={`Theme: ${theme}`}><ThemeIcon size={16} /><span>{theme === 'system' ? 'System' : theme === 'light' ? 'Light' : 'Dark'}</span><span className="theme-chevron">⌄</span></button>
            <div className="user-mark" aria-label="Local instance">D</div>
          </div>
        </header>
        <main className="main-content"><Outlet /></main>
        <footer className="app-footer"><span>Dataris</span><span>Engineering workbench</span><span>Local instance</span></footer>
      </div>
    </div>
  )
}
