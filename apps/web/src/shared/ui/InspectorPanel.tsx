import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ExternalLink, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { Button } from './Button'
import { cn } from './cn'

export interface InspectorPanelProps {
  open: boolean
  title: string
  subtitle?: string
  fullPageTo?: string
  headerActions?: ReactNode
  loading?: boolean
  error?: string | null
  dirty?: boolean
  onClose: () => void
  returnFocusRef?: React.RefObject<HTMLElement | null>
  className?: string
  children: ReactNode
}

export function InspectorPanel(props: InspectorPanelProps) {
  if (!props.open) return null
  return <InspectorPanelContent {...props} />
}

function InspectorPanelContent({
  title,
  subtitle,
  fullPageTo,
  headerActions,
  loading = false,
  error = null,
  dirty = false,
  onClose,
  returnFocusRef,
  className,
  children,
}: InspectorPanelProps) {
  const { t } = useTranslation()
  const panelRef = useRef<HTMLElement | null>(null)
  const previousActiveRef = useRef<HTMLElement | null>(null)
  const [confirmClose, setConfirmClose] = useState(false)

  useEffect(() => {
    previousActiveRef.current = (document.activeElement as HTMLElement | null) ?? null
    const explicitReturnTarget = returnFocusRef?.current ?? null
    panelRef.current?.focus({ preventScroll: true })
    return () => {
      const target = explicitReturnTarget ?? previousActiveRef.current
      if (target && typeof target.focus === 'function') {
        target.focus({ preventScroll: true })
      }
    }
  }, [returnFocusRef])

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        if (dirty) {
          setConfirmClose(true)
        } else {
          onClose()
        }
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [dirty, onClose])

  const requestClose = () => {
    if (dirty) {
      setConfirmClose(true)
      return
    }
    onClose()
  }

  return (
    <div className="inspector-layer" role="presentation">
      <button
        type="button"
        className="inspector-scrim"
        aria-label={t('common.close')}
        onClick={requestClose}
      />
      <aside
        ref={panelRef}
        className={cn('inspector-panel', className)}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        tabIndex={-1}
      >
        <header className="inspector-head">
          <div className="inspector-head-copy">
            <h2 className="inspector-title"><bdi>{title}</bdi></h2>
            {subtitle && <p className="inspector-subtitle"><bdi>{subtitle}</bdi></p>}
          </div>
          <div className="inspector-head-actions">
            {headerActions}
            {fullPageTo && (
              <Link
                to={fullPageTo}
                className="inspector-link-btn"
                title={t('inspector.openFull')}
                aria-label={t('inspector.openFull')}
              >
                <ExternalLink size={15} aria-hidden="true" />
              </Link>
            )}
            <button
              type="button"
              className="icon-button"
              aria-label={t('common.close')}
              onClick={requestClose}
            >
              <X size={16} aria-hidden="true" />
            </button>
          </div>
        </header>

        {confirmClose && (
          <div className="inspector-unsaved" role="alertdialog" aria-label={t('inspector.unsavedTitle')}>
            <p>{t('inspector.unsavedBody')}</p>
            <div className="inspector-unsaved-actions">
              <Button variant="secondary" size="sm" type="button" onClick={() => setConfirmClose(false)}>
                {t('common.cancel')}
              </Button>
              <Button
                variant="destructive"
                size="sm"
                type="button"
                onClick={() => {
                  setConfirmClose(false)
                  onClose()
                }}
              >
                {t('inspector.discardAndClose')}
              </Button>
            </div>
          </div>
        )}

        <div className="inspector-body">
          {loading ? (
            <div className="inspector-state" role="status">
              <span className="spinner" />
              <span>{t('common.loading')}</span>
            </div>
          ) : error ? (
            <div className="inspector-state is-error" role="alert">
              <p>{error}</p>
            </div>
          ) : (
            children
          )}
        </div>
      </aside>
    </div>
  )
}
