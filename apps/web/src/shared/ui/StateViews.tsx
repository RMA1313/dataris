import type { ReactNode } from 'react'
import { CircleAlert, RefreshCw } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Button } from './Button'
import { cn } from './cn'

export function EmptyPlate({
  title,
  description,
  action,
  glyph,
  className,
}: {
  title: ReactNode
  description?: ReactNode
  action?: ReactNode
  glyph?: ReactNode
  className?: string
}) {
  return (
    <div className={cn('home-empty-plate', className)}>
      {glyph && (
        <div className="home-empty-glyph" aria-hidden="true">
          {glyph}
        </div>
      )}
      <div className="home-empty-body">
        <p className="home-empty-title">{title}</p>
        {description && <p className="home-empty-copy">{description}</p>}
      </div>
      {action}
    </div>
  )
}

export function LoadingPlates({
  count = 2,
  label,
  className,
}: {
  count?: number
  label?: string
  className?: string
}) {
  const { t } = useTranslation()
  return (
    <div
      className={cn('home-spaces-grid', className)}
      role="status"
      aria-label={label ?? t('common.loading')}
    >
      {Array.from({ length: count }, (_, idx) => (
        <div key={idx} className="home-plate-skeleton" />
      ))}
    </div>
  )
}

export function ErrorNotice({
  message,
  onRetry,
  className,
}: {
  message?: ReactNode
  onRetry?: () => void
  className?: string
}) {
  const { t } = useTranslation()
  return (
    <div className={cn('notice notice-error home-inline-notice', className)} role="alert">
      <CircleAlert size={17} aria-hidden="true" />
      <span className="notice-copy">{message ?? t('common.unavailable')}</span>
      {onRetry && (
        <Button variant="secondary" size="sm" type="button" onClick={onRetry}>
          <RefreshCw size={14} aria-hidden="true" />
          <span>{t('common.retry')}</span>
        </Button>
      )}
    </div>
  )
}
