import { useEffect, useMemo, useState } from 'react'
import { Bookmark, Clock, Search, Trash2, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { isPreviewMode } from '../../shared/runtime'
import { useIdentity } from '../identity/identity-context'
import { PageContainer } from '../../shared/ui/PageContainer'
import { Button } from '../../shared/ui/Button'
import { EmptyPlate, PermissionDeniedState, UnavailableState } from '../../shared/ui/StateViews'
import { Toast } from '../../shared/ui/Toast'
import { matchesSearchQuery } from '../../shared/search/normalize'
import {
  clearRecentItems,
  loadQuickAccess,
  removePinnedItem,
  removeRecentItem,
  type QuickAccessItem,
  type QuickAccessKind,
} from '../../shared/navigation/quickAccess'
import { IS_PREVIEW_BUILD } from './personal-api'

export function BookmarksPage() {
  const { t, i18n } = useTranslation()
  const identity = useIdentity()
  const userId = identity.user?.id ?? ''
  const isExternal = (identity.user as { audience?: string } | null)?.audience === 'external'
  const previewActive = IS_PREVIEW_BUILD && isPreviewMode()

  const [tick, setTick] = useState(0)
  const [search, setSearch] = useState('')
  const [sortBy, setSortBy] = useState<'recent' | 'title' | 'kind'>('recent')
  const [toast, setToast] = useState<string | null>(null)

  useEffect(() => {
    const handler = () => setTick((v) => v + 1)
    window.addEventListener('dataris:quick-access-changed', handler)
    return () => window.removeEventListener('dataris:quick-access-changed', handler)
  }, [])

  const bucket = useMemo(() => {
    void tick
    return loadQuickAccess(userId)
  }, [tick, userId])

  const sortItems = (list: QuickAccessItem[]) => {
    return [...list].sort((a, b) => {
      if (sortBy === 'title') return a.title.localeCompare(b.title, i18n.language)
      if (sortBy === 'kind') return a.kind.localeCompare(b.kind)
      return b.updatedAt - a.updatedAt
    })
  }

  const filterList = (list: QuickAccessItem[]) =>
    sortItems(
      list.filter((item) => {
        if (!search) return true
        return matchesSearchQuery(search, `${item.title} ${item.subtitle ?? ''} ${item.kind}`)
      }),
    )

  const pinnedGrouped = useMemo(() => {
    const items = filterList(bucket.pinned)
    const map = new Map<QuickAccessKind, QuickAccessItem[]>()
    for (const item of items) {
      const group = map.get(item.kind) ?? []
      group.push(item)
      map.set(item.kind, group)
    }
    return Array.from(map.entries())
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bucket.pinned, search, sortBy, i18n.language])

  const recentItems = useMemo(
    () => filterList(bucket.recent),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [bucket.recent, search, sortBy, i18n.language],
  )

  if (!previewActive) {
    return (
      <PageContainer family="editorial">
        <header className="fp-page-head"><h1>{t('navigation.bookmarks')}</h1></header>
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

  const handleRemovePin = (kind: QuickAccessKind, id: string) => {
    removePinnedItem(userId, kind, id)
    window.dispatchEvent(new CustomEvent('dataris:quick-access-changed'))
    setToast(t('personal.bookmarks.removed'))
  }

  const handleRemoveRecent = (kind: QuickAccessKind, id: string) => {
    removeRecentItem(userId, kind, id)
    window.dispatchEvent(new CustomEvent('dataris:quick-access-changed'))
  }

  const handleClearRecents = () => {
    clearRecentItems(userId)
    window.dispatchEvent(new CustomEvent('dataris:quick-access-changed'))
    setToast(t('personal.bookmarks.recentCleared'))
  }

  return (
    <PageContainer family="editorial" className="fp-page">
      <header className="fp-page-head">
        <div className="fp-page-head-copy">
          <h1>{t('navigation.bookmarks')}</h1>
          <p className="fp-page-subtitle">{t('personal.bookmarks.subtitle')}</p>
        </div>
      </header>

      <div className="fp-filter-toolbar">
        <div className="fp-search-field">
          <Search size={14} aria-hidden="true" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t('personal.bookmarks.searchPlaceholder')}
            aria-label={t('common.search')}
          />
        </div>
        <select
          aria-label={t('personal.work.sortLabel')}
          className="fp-compact-select"
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value as 'recent' | 'title' | 'kind')}
        >
          <option value="recent">{t('personal.bookmarks.sortRecent')}</option>
          <option value="title">{t('personal.work.sortTitle')}</option>
          <option value="kind">{t('personal.bookmarks.sortKind')}</option>
        </select>
      </div>

      <section className="fp-section">
        <div className="fp-section-head">
          <div className="fp-title-with-icon">
            <Bookmark size={15} aria-hidden="true" />
            <h2>{t('quickAccess.pinned')}</h2>
          </div>
          <span className="fp-muted-count">{bucket.pinned.length}</span>
        </div>

        {pinnedGrouped.length === 0 ? (
          <EmptyPlate
            title={t('personal.bookmarks.emptyPinnedTitle')}
            description={t('personal.bookmarks.emptyPinnedBody')}
          />
        ) : (
          <div className="fp-bookmark-groups">
            {pinnedGrouped.map(([kind, list]) => (
              <div key={kind} className="fp-bookmark-group">
                <h3 className="fp-bookmark-kind-heading">
                  {t(`personal.bookmarks.kinds.${kind}`, { defaultValue: kind })}
                </h3>
                <ul className="fp-bookmark-list">
                  {list.map((item) => (
                    <li key={`${item.kind}:${item.id}`} className="fp-bookmark-row">
                      <Link to={item.to} className="fp-bookmark-link">
                        <strong><bdi>{item.title}</bdi></strong>
                        {item.subtitle && <span><bdi>{item.subtitle}</bdi></span>}
                      </Link>
                      <button
                        type="button"
                        className="icon-button"
                        aria-label={t('personal.bookmarks.remove')}
                        onClick={() => handleRemovePin(item.kind, item.id)}
                      >
                        <X size={14} aria-hidden="true" />
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="fp-section">
        <div className="fp-section-head">
          <div className="fp-title-with-icon">
            <Clock size={15} aria-hidden="true" />
            <h2>{t('quickAccess.recent')}</h2>
          </div>
          {bucket.recent.length > 0 && (
            <Button variant="secondary" size="sm" type="button" onClick={handleClearRecents}>
              <Trash2 size={13} aria-hidden="true" />
              <span>{t('quickAccess.clearRecent')}</span>
            </Button>
          )}
        </div>

        {recentItems.length === 0 ? (
          <EmptyPlate
            title={t('personal.bookmarks.emptyRecentTitle')}
            description={t('personal.bookmarks.emptyRecentBody')}
          />
        ) : (
          <ul className="fp-bookmark-list">
            {recentItems.map((item) => (
              <li key={`${item.kind}:${item.id}`} className="fp-bookmark-row">
                <Link to={item.to} className="fp-bookmark-link">
                  <strong><bdi>{item.title}</bdi></strong>
                  <span>
                    {t(`personal.bookmarks.kinds.${item.kind}`, { defaultValue: item.kind })}
                    {item.subtitle ? ` · ${item.subtitle}` : ''}
                  </span>
                </Link>
                <button
                  type="button"
                  className="icon-button"
                  aria-label={t('common.delete')}
                  onClick={() => handleRemoveRecent(item.kind, item.id)}
                >
                  <X size={14} aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <Toast message={toast} onDismiss={() => setToast(null)} />
    </PageContainer>
  )
}
