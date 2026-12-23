import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { cn } from './cn'

export type BreadcrumbItem = {
  label: ReactNode
  to?: string
}

export function PageHeader({
  eyebrow,
  title,
  meta,
  description,
  breadcrumbs,
  mark,
  actions,
  className,
}: {
  eyebrow?: ReactNode
  title: ReactNode
  meta?: ReactNode
  description?: ReactNode
  breadcrumbs?: BreadcrumbItem[]
  mark?: ReactNode
  actions?: ReactNode
  className?: string
}) {
  return (
    <header className={cn('editorial-header', className)}>
      {breadcrumbs && breadcrumbs.length > 0 && (
        <nav className="editorial-breadcrumbs" aria-label="Breadcrumb">
          {breadcrumbs.map((item, index) => (
            <span key={index} className="editorial-crumb">
              {index > 0 && (
                <span className="editorial-crumb-sep" aria-hidden="true">
                  /
                </span>
              )}
              {item.to ? (
                <Link to={item.to}>{item.label}</Link>
              ) : (
                <span aria-current={index === breadcrumbs.length - 1 ? 'page' : undefined}>
                  {item.label}
                </span>
              )}
            </span>
          ))}
        </nav>
      )}
      <div className="editorial-header-row">
        <div className="editorial-header-lead">
          {mark && <div className="editorial-header-mark">{mark}</div>}
          <div className="editorial-header-copy">
            {eyebrow && <div className="editorial-eyebrow">{eyebrow}</div>}
            <div className="editorial-title-line">
              <h1>{title}</h1>
              {meta && <span className="editorial-title-meta">{meta}</span>}
            </div>
            {description && <p className="editorial-description">{description}</p>}
          </div>
        </div>
        {actions && <div className="editorial-header-actions">{actions}</div>}
      </div>
    </header>
  )
}
