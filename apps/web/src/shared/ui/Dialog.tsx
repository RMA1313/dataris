import { useEffect, useId, useRef, type ReactNode } from 'react'
import { X } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { cn } from './cn'

export function Dialog({
  open,
  title,
  description,
  onClose,
  busy = false,
  className,
  children,
}: {
  open: boolean
  title: ReactNode
  description?: ReactNode
  onClose: () => void
  busy?: boolean
  className?: string
  children: ReactNode
}) {
  const { t } = useTranslation()
  const titleId = useId()
  const descId = useId()
  const containerRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (!open) return
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !busy) {
        event.preventDefault()
        onClose()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [open, busy, onClose])

  if (!open) return null

  return (
    <div
      className="confirm-backdrop"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget && !busy) onClose()
      }}
    >
      <div
        ref={containerRef}
        className={cn('confirm-dialog editorial-dialog', className)}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description ? descId : undefined}
      >
        <div className="editorial-dialog-head">
          <div className="editorial-dialog-titles">
            <h2 id={titleId} className="confirm-title">{title}</h2>
            {description && (
              <p id={descId} className="confirm-description">{description}</p>
            )}
          </div>
          <button
            type="button"
            className="editorial-dialog-close"
            aria-label={t('common.close')}
            disabled={busy}
            onClick={onClose}
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>
        {children}
      </div>
    </div>
  )
}
