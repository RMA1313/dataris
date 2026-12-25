import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bell, CheckCheck } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { useIdentity } from '../identity/identity-context'
import { formatDateForCalendar } from '../../shared/calendar/jalali'
import {
  fetchNotifications,
  invalidatePersonalQueries,
  markNotificationsRead,
  personalQueryKey,
} from './personal-api'

export default function NotificationBell() {
  const { t, i18n } = useTranslation()
  const queryClient = useQueryClient()
  const identity = useIdentity()
  const userId = identity.user?.id ?? ''
  const [open, setOpen] = useState(false)
  const containerRef = useRef<HTMLDivElement | null>(null)

  const query = useQuery({
    queryKey: personalQueryKey('notifications', userId),
    queryFn: fetchNotifications,
    enabled: Boolean(userId),
    staleTime: 10_000,
  })

  const markReadMutation = useMutation({
    mutationFn: (ids: string[] | 'all') => markNotificationsRead(ids),
    onSuccess: () => {
      invalidatePersonalQueries(queryClient)
    },
  })

  useEffect(() => {
    if (!open) return
    const onPointerDown = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false)
      }
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onPointerDown)
    window.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('mousedown', onPointerDown)
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [open])

  const unread = query.data?.unread_count ?? 0
  const items = (query.data?.items ?? []).slice(0, 8)
  const cal = i18n.language.startsWith('en') ? 'gregorian' : 'jalali'

  return (
    <div className="fp-notif-bell-wrap" ref={containerRef}>
      <button
        type="button"
        className="icon-button fp-notif-trigger"
        aria-label={t('personal.notifications.openBell', { count: unread })}
        aria-expanded={open}
        aria-haspopup="dialog"
        onClick={() => setOpen((v) => !v)}
      >
        <Bell size={16} aria-hidden="true" />
        {unread > 0 && (
          <span className="fp-notif-badge" aria-hidden="true">
            {unread > 99 ? '99+' : unread}
          </span>
        )}
      </button>

      {open && (
        <div
          className="fp-notif-popover"
          role="dialog"
          aria-label={t('navigation.notifications')}
        >
          <header className="fp-notif-popover-head">
            <strong>{t('navigation.notifications')}</strong>
            {unread > 0 && (
              <button
                type="button"
                className="fp-inline-action"
                onClick={() => markReadMutation.mutate('all')}
                disabled={markReadMutation.isPending}
              >
                <CheckCheck size={13} aria-hidden="true" />
                <span>{t('personal.notifications.markAllRead')}</span>
              </button>
            )}
          </header>

          {items.length === 0 ? (
            <p className="fp-notif-empty">{t('personal.notifications.emptyTitle')}</p>
          ) : (
            <ul className="fp-notif-list">
              {items.map((n) => (
                <li key={n.id}>
                  <Link
                    to={n.targetRoute}
                    className={`fp-notif-item ${!n.isRead ? 'is-unread' : ''} is-${n.severity}`}
                    onClick={() => {
                      if (!n.isRead) markReadMutation.mutate([n.id])
                      setOpen(false)
                    }}
                  >
                    <div className="fp-notif-item-top">
                      <strong>{n.title}</strong>
                      {n.groupCount > 1 && (
                        <span className="fp-notif-group-count">×{n.groupCount}</span>
                      )}
                    </div>
                    <p>{n.summary}</p>
                    <time dateTime={n.createdAt}>
                      {formatDateForCalendar(n.createdAt.slice(0, 10), cal, i18n.language, 'short')}
                    </time>
                  </Link>
                </li>
              ))}
            </ul>
          )}

          <footer className="fp-notif-popover-foot">
            <Link to="/notifications" onClick={() => setOpen(false)}>
              {t('personal.notifications.viewHistory')}
            </Link>
          </footer>
        </div>
      )}
    </div>
  )
}
