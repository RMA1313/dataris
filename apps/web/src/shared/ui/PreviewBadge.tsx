import { Info } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { isPreviewMode } from '../runtime'

export function PreviewBadge({ compact = false }: { compact?: boolean }) {
  const { t } = useTranslation()
  if (!isPreviewMode()) return null

  const label = t('preview.label')
  const description = t('preview.description')
  const visibleText = compact ? t('preview.shortLabel') : label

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
