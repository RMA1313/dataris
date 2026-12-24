import { Suspense, lazy, useRef, useState } from 'react'
import { ChevronDown, Info } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { isPreviewMode } from '../runtime'

const LazyPreviewControlPopover =
  typeof __DATARIS_PREVIEW_MODE__ !== 'undefined' && __DATARIS_PREVIEW_MODE__ === true
    ? lazy(() => import('../../preview/ui/PreviewControlPopover'))
    : null

export function PreviewBadge({
  compact = false,
  onPersonaChanged,
}: {
  compact?: boolean
  onPersonaChanged?: (audience: 'internal' | 'external') => void
}) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const triggerRef = useRef<HTMLButtonElement | null>(null)

  if (!isPreviewMode()) return null

  const label = t('preview.label')
  const description = t('preview.description')
  const visibleText = compact ? t('preview.shortLabel') : label

  if (!LazyPreviewControlPopover) {
    return (
      <span
        className={compact ? 'preview-indicator preview-indicator-compact' : 'preview-indicator'}
        role="note"
        aria-label={`${label} ${description}`}
        title={`${label} ${description}`}
      >
        <Info size={13} aria-hidden="true" />
        <span>{visibleText}</span>
      </span>
    )
  }

  return (
    <div className="preview-control-anchor">
      <button
        ref={triggerRef}
        type="button"
        className={compact ? 'preview-indicator preview-indicator-compact preview-indicator-btn' : 'preview-indicator preview-indicator-btn'}
        role="note"
        aria-label={`${label} ${description}`}
        aria-expanded={open}
        aria-haspopup="dialog"
        title={`${label} ${description}`}
        onClick={() => setOpen((prev) => !prev)}
      >
        <Info size={13} aria-hidden="true" />
        <span>{visibleText}</span>
        <ChevronDown size={12} aria-hidden="true" />
      </button>
      {open && (
        <Suspense fallback={null}>
          <LazyPreviewControlPopover
            onClose={() => setOpen(false)}
            returnFocusRef={triggerRef}
            onPersonaChanged={onPersonaChanged}
          />
        </Suspense>
      )}
    </div>
  )
}
