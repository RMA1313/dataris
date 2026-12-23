import { useState, type FormEvent } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Shield } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { apiRequest } from '../../shared/api/http'
import { Button } from '../../shared/ui/Button'
import { ConfirmDialog } from '../../shared/ui/ConfirmDialog'
import { PageHeader } from '../../shared/ui/PageHeader'

type GrantRoleResponse = { status: string }

export function AdminPage() {
  const { t } = useTranslation()
  const [userId, setUserId] = useState('')
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [feedback, setFeedback] = useState('')
  const [error, setError] = useState('')

  const grantRole = useMutation({
    mutationFn: (targetUserId: string) =>
      apiRequest<GrantRoleResponse>(`/admin/users/${encodeURIComponent(targetUserId)}/roles`, {
        method: 'POST',
      }),
    onSuccess: () => {
      setConfirmOpen(false)
      setError('')
      setFeedback(`${t('admin.assigned')} · ${userId.trim()}`)
      setUserId('')
    },
    onError: (cause) => {
      setConfirmOpen(false)
      setFeedback('')
      setError(cause.message)
    },
  })

  const trimmedUserId = userId.trim()

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault()
    if (!trimmedUserId) return
    setConfirmOpen(true)
  }

  return (
    <div className="page-canvas page-canvas-narrow">
      <PageHeader
        eyebrow={t('navigation.administration')}
        title={t('admin.title')}
        description={t('admin.intro')}
        mark={
          <span className="project-plate-icon" aria-hidden="true">
            <Shield size={19} strokeWidth={1.6} />
          </span>
        }
      />

      <p className="editorial-note">{t('admin.note')}</p>

      <form className="settings-section" onSubmit={handleSubmit}>
        <div className="settings-section-head">
          <h2>{t('admin.grantRole')}</h2>
        </div>
        <label className="home-field">
          <span>{t('admin.userId')}</span>
          <input
            value={userId}
            onChange={(event) => setUserId(event.target.value)}
            required
            dir="ltr"
            placeholder="00000000-0000-4000-8000-000000000000"
            autoComplete="off"
          />
        </label>
        {feedback && <p role="status" className="settings-success">{feedback}</p>}
        {error && <p role="alert" className="home-form-error">{error}</p>}
        <div className="form-actions">
          <Button type="submit" disabled={grantRole.isPending || !trimmedUserId}>
            {t('admin.grantRole')}
          </Button>
        </div>
      </form>

      <ConfirmDialog
        open={confirmOpen}
        title={t('admin.confirmTitle')}
        description={t('admin.confirmDesc', { userId: trimmedUserId })}
        confirmLabel={t('admin.grantRole')}
        destructive
        pending={grantRole.isPending}
        onCancel={() => setConfirmOpen(false)}
        onConfirm={() => {
          if (trimmedUserId) grantRole.mutate(trimmedUserId)
        }}
      />
    </div>
  )
}
