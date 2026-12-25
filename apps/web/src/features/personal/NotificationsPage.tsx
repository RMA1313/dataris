import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCheck } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { isPreviewMode } from '../../shared/runtime'
import { useIdentity } from '../identity/identity-context'
import { PageContainer } from '../../shared/ui/PageContainer'
import { Button } from '../../shared/ui/Button'
import { EmptyPlate, PermissionDeniedState, UnavailableState } from '../../shared/ui/StateViews'
import { Toast } from '../../shared/ui/Toast'
import { formatDateForCalendar } from '../../shared/calendar/jalali'
import {
  IS_PREVIEW_BUILD,
  fetchNotifications,
  invalidatePersonalQueries,
  markNotificationsRead,
  personalQueryKey,
  updateNotificationPreferences,
  type NotificationPrefsDTO,
} from './personal-api'

const PREF_KEYS: Array<keyof NotificationPrefsDTO> = [
  'taskAssigned',
  'mentions',
  'reviews',
  'deadlines',
  'operations',
  'quality',
  'deliveries',
]

export function NotificationsPage() {
  const { t, i18n } = useTranslation()
  const queryClient = useQueryClient()
  const identity = useIdentity()
  const userId = identity.user?.id ?? ''
  const isExternal = (identity.user as { audience?: string } | null)?.audience === 'external'
  const previewActive = IS_PREVIEW_BUILD && isPreviewMode()
  const [toast, setToast] = useState<string | null>(null)

  const query = useQuery({
    queryKey: personalQueryKey('notifications', userId),
    queryFn: fetchNotifications,
    enabled: previewActive && !isExternal,
    staleTime: 0,
  })

  const readMutation = useMutation({
    mutationFn: (ids: string[] | 'all') => markNotificationsRead(ids),
    onSuccess: () => {
      invalidatePersonalQueries(queryClient)
      setToast(t('personal.notifications.markedRead'))
    },
  })

  const prefsMutation = useMutation({
    mutationFn: (patch: Partial<NotificationPrefsDTO>) => updateNotificationPreferences(patch),
    onSuccess: () => {
      invalidatePersonalQueries(queryClient)
      setToast(t('common.saved'))
    },
  })

  if (!previewActive) {
    return (
      <PageContainer family="editorial">
        <header className="fp-page-head"><h1>{t('navigation.notifications')}</h1></header>
        <UnavailableState
          title={t('personal.connectedUnavailableTitle')}
          description={t('personal.connectedUnavailableBody')}
        />
      </PageContainer>
    )
  }

  if (isExternal) {
    return (
      <PageContainer family="editorial">
        <PermissionDeniedState
          title={t('personal.externalDeniedTitle')}
          description={t('personal.externalDeniedBody')}
        />
      </PageContainer>
    )
  }

  const items = query.data?.items ?? []
  const prefs = query.data?.preferences
  const unread = query.data?.unread_count ?? 0
  const cal = i18n.language.startsWith('en') ? 'gregorian' : 'jalali'

  return (
    <PageContainer family="editorial" className="fp-page">
      <header className="fp-page-head">
        <div className="fp-page-head-copy">
          <h1>{t('navigation.notifications')}</h1>
          <p className="fp-page-subtitle">{t('personal.notifications.subtitle')}</p>
        </div>
        {unread > 0 && (
          <Button variant="secondary" size="sm" type="button" onClick={() => readMutation.mutate('all')}>
            <CheckCheck size={14} aria-hidden="true" />
            <span>{t('personal.notifications.markAllRead')}</span>
          </Button>
        )}
      </header>

      <div className="fp-notif-page-grid">
        <section className="fp-section">
          <div className="fp-section-head">
            <h2>{t('personal.notifications.historyTitle')}</h2>
            <span className="fp-muted-count">{items.length}</span>
          </div>

          {query.isLoading ? (
            <p className="fp-muted-line">{t('common.loading')}</p>
          ) : items.length === 0 ? (
            <EmptyPlate
              title={t('personal.notifications.emptyTitle')}
              description={t('personal.notifications.emptyBody')}
            />
          ) : (
            <ul className="fp-notif-history-list">
              {items.map((n) => (
                <li key={n.id} className={`fp-notif-history-row ${!n.isRead ? 'is-unread' : ''} is-${n.severity}`}>
                  <div className="fp-notif-history-copy">
                    <div className="fp-notif-item-top">
                      <Link to={n.targetRoute} onClick={() => { if (!n.isRead) readMutation.mutate([n.id]) }}>
                        <strong>{n.title}</strong>
                      </Link>
                      {n.groupCount > 1 && <span className="fp-notif-group-count">×{n.groupCount}</span>}
                    </div>
                    <p>{n.summary}</p>
                    <small>{formatDateForCalendar(n.createdAt.slice(0, 10), cal, i18n.language, 'full')}</small>
                  </div>
                  {!n.isRead && (
                    <Button variant="secondary" size="sm" type="button" onClick={() => readMutation.mutate([n.id])}>
                      {t('personal.inbox.markRead')}
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>

        <aside className="fp-notif-prefs-rail">
          <h2>{t('personal.notifications.prefsTitle')}</h2>
          <p className="fp-muted-line">{t('personal.notifications.prefsBody')}</p>
          {prefs && (
            <ul className="fp-prefs-list">
              {PREF_KEYS.map((key) => (
                <li key={key}>
                  <label className="fp-pref-toggle">
                    <span>{t(`personal.notifications.prefs.${key}`)}</span>
                    <input
                      type="checkbox"
                      checked={prefs[key]}
                      disabled={prefsMutation.isPending}
                      onChange={(e) => prefsMutation.mutate({ [key]: e.target.checked })}
                    />
                  </label>
                </li>
              ))}
            </ul>
          )}
        </aside>
      </div>

      <Toast message={toast} onDismiss={() => setToast(null)} />
    </PageContainer>
  )
}
