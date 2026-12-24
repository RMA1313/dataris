import { useState } from 'react'
import { Check, Copy } from 'lucide-react'
import { useTranslation } from 'react-i18next'

export function CopyIdButton({ value, className }: { value: string; className?: string }) {
  const { t } = useTranslation()
  const [copied, setCopied] = useState(false)

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(value)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1600)
    } catch {
      // Clipboard API may be unavailable in restricted contexts
    }
  }

  return (
    <button
      type="button"
      className={className ? `copy-id-btn ${className}` : 'copy-id-btn'}
      onClick={() => void handleCopy()}
      aria-label={copied ? t('common.copied') : t('common.copyId')}
      title={copied ? t('common.copied') : t('common.copyId')}
    >
      {copied ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
      <span>{copied ? t('common.copied') : t('common.copyId')}</span>
    </button>
  )
}
