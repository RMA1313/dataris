import { Link, useLocation } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import {
  Activity,
  Building2,
  CalendarClock,
  GitCompareArrows,
  Library,
  ListChecks,
} from 'lucide-react'
import './sourceAtlas.css'

export function SourceAtlasSubNav() {
  const { pathname } = useLocation()
  const { i18n } = useTranslation()
  const isEn = i18n.language.startsWith('en')

  const items = [
    { to: '/sources', label: isEn ? 'Atlas' : 'اطلس منابع', icon: Library, active: pathname === '/sources' },
    { to: '/sources/queue', label: isEn ? 'Review queue' : 'صف بررسی و اولویت', icon: ListChecks, active: pathname.startsWith('/sources/queue') },
    { to: '/sources/compare', label: isEn ? 'Compare' : 'مقایسه منابع', icon: GitCompareArrows, active: pathname.startsWith('/sources/compare') },
    { to: '/sources/monitoring', label: isEn ? 'Monitoring' : 'پایش و تازگی', icon: Activity, active: pathname.startsWith('/sources/monitoring') },
    { to: '/sources/planning', label: isEn ? 'Acquisition plan' : 'برنامه گردآوری', icon: CalendarClock, active: pathname.startsWith('/sources/planning') },
    { to: '/publishers', label: isEn ? 'Publishers' : 'ناشران و بسترها', icon: Building2, active: pathname.startsWith('/publishers') },
  ]

  return (
    <nav className="sa-subnav" aria-label={isEn ? 'Source atlas sections' : 'بخش‌های اطلس منابع'}>
      {items.map((item) => {
        const Icon = item.icon
        return (
          <Link
            key={item.to}
            to={item.to}
            className={`sa-subnav-link${item.active ? ' is-active' : ''}`}
            aria-current={item.active ? 'page' : undefined}
          >
            <Icon size={15} aria-hidden />
            <span>{item.label}</span>
          </Link>
        )
      })}
    </nav>
  )
}
