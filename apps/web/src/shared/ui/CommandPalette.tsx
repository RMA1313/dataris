import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { CornerDownLeft, Search, X } from 'lucide-react'
import { matchesSearchQuery } from '../search/normalize'
import type { ResolvedNavItem } from '../navigation/registry'
import type { QuickAccessItem } from '../navigation/quickAccess'

export interface CommandSearchEntity {
  id: string
  kind: 'workspace' | 'project' | 'asset' | 'source'
  title: string
  subtitle?: string
  to: string
}

export interface CommandPaletteProps {
  open: boolean
  onClose: () => void
  navItems: ResolvedNavItem[]
  recentItems: QuickAccessItem[]
  localEntities: CommandSearchEntity[]
  onSearchRemote?: (query: string, signal: AbortSignal) => Promise<CommandSearchEntity[]>
  onSelectItem?: (item: { id: string; kind: string; title: string; to: string; subtitle?: string }) => void
}

interface GroupedEntry {
  key: string
  group: 'recent' | 'navigation' | 'entities'
  id: string
  kind: string
  title: string
  subtitle?: string
  shortcut?: string
  to: string
}

export function CommandPalette(props: CommandPaletteProps) {
  if (!props.open) return null
  return <CommandPaletteDialog {...props} />
}

function CommandPaletteDialog({
  onClose,
  navItems,
  recentItems,
  localEntities,
  onSearchRemote,
  onSelectItem,
}: CommandPaletteProps) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const inputRef = useRef<HTMLInputElement | null>(null)
  const previousActiveRef = useRef<HTMLElement | null>(null)
  const [query, setQuery] = useState('')
  const [activeIndex, setActiveIndex] = useState(0)
  const [remoteState, setRemoteState] = useState<{ query: string; items: CommandSearchEntity[] }>({
    query: '',
    items: [],
  })

  useEffect(() => {
    previousActiveRef.current = (document.activeElement as HTMLElement | null) ?? null
    const id = window.setTimeout(() => inputRef.current?.focus(), 0)
    return () => {
      window.clearTimeout(id)
      const prev = previousActiveRef.current
      if (prev && typeof prev.focus === 'function') prev.focus({ preventScroll: true })
    }
  }, [])

  useEffect(() => {
    if (!onSearchRemote) return
    const trimmed = query.trim()
    if (!trimmed) return
    const controller = new AbortController()
    const timer = window.setTimeout(() => {
      onSearchRemote(trimmed, controller.signal)
        .then((items) => {
          if (!controller.signal.aborted) {
            setRemoteState({ query: trimmed, items })
          }
        })
        .catch(() => {
          if (!controller.signal.aborted) {
            setRemoteState({ query: trimmed, items: [] })
          }
        })
    }, 120)
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [query, onSearchRemote])

  const trimmedQuery = query.trim()
  const remoteItems = useMemo(
    () => (trimmedQuery && remoteState.query === trimmedQuery ? remoteState.items : []),
    [trimmedQuery, remoteState],
  )
  const searching = Boolean(onSearchRemote && trimmedQuery && remoteState.query !== trimmedQuery)

  const entries = useMemo<GroupedEntry[]>(() => {
    const out: GroupedEntry[] = []
    const q = query.trim()

    if (!q && recentItems.length > 0) {
      for (const r of recentItems.slice(0, 5)) {
        out.push({
          key: `recent:${r.kind}:${r.id}`,
          group: 'recent',
          id: r.id,
          kind: r.kind,
          title: r.title,
          subtitle: r.subtitle,
          to: r.to,
        })
      }
    }

    const matchedNav = navItems.filter((item) => {
      if (!q) return true
      return matchesSearchQuery(q, t(item.labelKey), ...item.searchAliases)
    })
    for (const item of matchedNav.slice(0, q ? 10 : 8)) {
      out.push({
        key: `nav:${item.id}`,
        group: 'navigation',
        id: item.id,
        kind: 'page',
        title: t(item.labelKey),
        shortcut: item.shortcut,
        to: item.resolvedTo,
      })
    }

    const seen = new Set<string>()
    const combinedEntities = [...localEntities, ...remoteItems]
    for (const ent of combinedEntities) {
      const k = `${ent.kind}:${ent.id}`
      if (seen.has(k)) continue
      seen.add(k)
      if (!q || matchesSearchQuery(q, ent.title, ent.subtitle, ent.kind)) {
        out.push({
          key: `ent:${k}`,
          group: 'entities',
          id: ent.id,
          kind: ent.kind,
          title: ent.title,
          subtitle: ent.subtitle,
          to: ent.to,
        })
      }
      if (out.filter((x) => x.group === 'entities').length >= 12) break
    }

    return out
  }, [query, recentItems, navItems, localEntities, remoteItems, t])

  const currentActiveIndex = entries.length === 0 ? 0 : Math.min(activeIndex, entries.length - 1)

  const executeEntry = (entry: GroupedEntry) => {
    onSelectItem?.({
      id: entry.id,
      kind: entry.kind,
      title: entry.title,
      subtitle: entry.subtitle,
      to: entry.to,
    })
    onClose()
    navigate(entry.to)
  }

  const handleKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === 'Escape') {
      event.preventDefault()
      onClose()
      return
    }
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      setActiveIndex((prev) => {
        const current = entries.length === 0 ? 0 : Math.min(prev, entries.length - 1)
        return entries.length === 0 ? 0 : (current + 1) % entries.length
      })
      return
    }
    if (event.key === 'ArrowUp') {
      event.preventDefault()
      setActiveIndex((prev) => {
        const current = entries.length === 0 ? 0 : Math.min(prev, entries.length - 1)
        return entries.length === 0 ? 0 : (current - 1 + entries.length) % entries.length
      })
      return
    }
    if (event.key === 'Enter' && entries[currentActiveIndex]) {
      event.preventDefault()
      executeEntry(entries[currentActiveIndex])
    }
  }

  const groups: Array<{ id: GroupedEntry['group']; labelKey: string }> = [
    { id: 'recent', labelKey: 'command.groupRecent' },
    { id: 'navigation', labelKey: 'command.groupNavigation' },
    { id: 'entities', labelKey: 'command.groupEntities' },
  ]

  let runningIndex = -1

  return (
    <div className="cmd-layer" role="presentation">
      <button
        type="button"
        className="cmd-scrim"
        aria-label={t('common.close')}
        onClick={onClose}
      />
      <div
        className="cmd-dialog"
        role="dialog"
        aria-modal="true"
        aria-label={t('command.title')}
        onKeyDown={handleKeyDown}
      >
        <div className="cmd-input-row">
          <Search size={16} aria-hidden="true" className="cmd-search-icon" />
          <input
            ref={inputRef}
            type="search"
            className="cmd-input"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value)
              setActiveIndex(0)
            }}
            placeholder={t('command.placeholder')}
            aria-label={t('command.placeholder')}
            autoComplete="off"
          />
          <button
            type="button"
            className="icon-button"
            aria-label={t('common.close')}
            onClick={onClose}
          >
            <X size={15} aria-hidden="true" />
          </button>
        </div>

        <div className="cmd-results" role="listbox" aria-label={t('command.results')}>
          {entries.length === 0 ? (
            <div className="cmd-empty">
              {searching ? t('common.loading') : t('command.noResults')}
            </div>
          ) : (
            groups.map((grp) => {
              const items = entries.filter((e) => e.group === grp.id)
              if (items.length === 0) return null
              return (
                <div key={grp.id} className="cmd-group">
                  <div className="cmd-group-label">{t(grp.labelKey)}</div>
                  {items.map((entry) => {
                    runningIndex += 1
                    const idx = runningIndex
                    const selected = idx === currentActiveIndex
                    return (
                      <button
                        key={entry.key}
                        type="button"
                        role="option"
                        aria-selected={selected}
                        className={`cmd-item${selected ? ' is-selected' : ''}`}
                        onMouseEnter={() => setActiveIndex(idx)}
                        onClick={() => executeEntry(entry)}
                      >
                        <span className="cmd-item-copy">
                          <strong className="cmd-item-title"><bdi>{entry.title}</bdi></strong>
                          {entry.subtitle && (
                            <small className="cmd-item-sub"><bdi>{entry.subtitle}</bdi></small>
                          )}
                        </span>
                        <span className="cmd-item-hint">
                          {entry.shortcut && <kbd dir="ltr">{entry.shortcut}</kbd>}
                          {selected && <CornerDownLeft size={13} aria-hidden="true" />}
                        </span>
                      </button>
                    )
                  })}
                </div>
              )
            })
          )}
        </div>

        <footer className="cmd-foot">
          <span>{t('command.hintArrows')}</span>
          <span>{t('command.hintEsc')}</span>
        </footer>
      </div>
    </div>
  )
}
