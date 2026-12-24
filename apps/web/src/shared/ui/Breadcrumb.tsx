import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import type { ResolvedBreadcrumb } from '../navigation/registry'
import { cn } from './cn'

export function Breadcrumb({
  items,
  className,
}: {
  items: ResolvedBreadcrumb[]
  className?: string
}) {
  const { t } = useTranslation()
  if (items.length === 0) return null

  return (
    <nav className={cn('context-breadcrumb', className)} aria-label={t('navigation.breadcrumb')}>
      <ol>
        {items.map((item, index) => {
          const isLast = index === items.length - 1
          return (
            <li key={`${index}-${item.label}`}>
              {index > 0 && (
                <span className="context-breadcrumb-sep" aria-hidden="true">
                  /
                </span>
              )}
              {item.to && !isLast ? (
                <Link to={item.to} className="context-breadcrumb-link">
                  <bdi>{item.label}</bdi>
                </Link>
              ) : (
                <span
                  className={cn('context-breadcrumb-text', isLast && 'is-current')}
                  aria-current={isLast ? 'page' : undefined}
                >
                  <bdi>{item.label}</bdi>
                </span>
              )}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
