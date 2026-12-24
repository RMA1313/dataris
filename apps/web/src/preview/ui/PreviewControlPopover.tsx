import { useEffect, useMemo, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { RotateCcw, Search, X } from 'lucide-react'
import type { PreviewControlState } from '../engine'

interface PreviewControlPopoverProps {
  onClose: () => void
  returnFocusRef: React.RefObject<HTMLButtonElement | null>
  onPersonaChanged?: (audience: 'internal' | 'external') => void
}

async function fetchControlState(): Promise<PreviewControlState> {
  const res = await fetch('/api/v1/_preview/state', { credentials: 'same-origin' })
  if (!res.ok) throw new Error('preview_state_unavailable')
  return (await res.json()) as PreviewControlState
}

async function postControl(path: string, body?: unknown): Promise<PreviewControlState> {
  const res = await fetch(path, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined,
  })
  if (!res.ok) throw new Error('preview_action_failed')
  return (await res.json()) as PreviewControlState
}

export default function PreviewControlPopover({
  onClose,
  returnFocusRef,
  onPersonaChanged,
}: PreviewControlPopoverProps) {
  const { t, i18n } = useTranslation()
  const isFa = !i18n.language.startsWith('en')
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const panelRef = useRef<HTMLDivElement | null>(null)
  const [search, setSearch] = useState('')
  const [pendingScenario, setPendingScenario] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const stateQuery = useQuery({
    queryKey: ['_preview', 'state'],
    queryFn: fetchControlState,
    staleTime: 0,
  })

  const state = stateQuery.data

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        onClose()
        returnFocusRef.current?.focus()
      }
    }
    const onPointerDown = (event: MouseEvent) => {
      const target = event.target as Node
      if (
        panelRef.current &&
        !panelRef.current.contains(target) &&
        !returnFocusRef.current?.contains(target)
      ) {
        onClose()
      }
    }
    document.addEventListener('keydown', onKeyDown)
    document.addEventListener('mousedown', onPointerDown)
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      document.removeEventListener('mousedown', onPointerDown)
    }
  }, [onClose, returnFocusRef])

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    const match = (p: { displayName: string; title: string; customerOrgName: string | null }) =>
      !q ||
      p.displayName.toLowerCase().includes(q) ||
      p.title.toLowerCase().includes(q) ||
      (p.customerOrgName ?? '').toLowerCase().includes(q)
    return {
      internal: (state?.internalPersonas ?? []).filter(match),
      external: (state?.externalPersonas ?? []).filter(match),
    }
  }, [search, state])

  async function refreshAppAfterSwitch(nextState: PreviewControlState, shouldNavigateHome: boolean) {
    await queryClient.cancelQueries()
    queryClient.clear()
    queryClient.setQueryData(['_preview', 'state'], nextState)
    onPersonaChanged?.(nextState.activePersona.audience)
    if (shouldNavigateHome) {
      navigate('/overview', { replace: true })
    }
  }

  async function handleSelectPersona(userId: string) {
    if (busy || !state || userId === state.activePersonaUserId) return
    setBusy(true)
    try {
      const next = await postControl('/api/v1/_preview/persona', { userId })
      await refreshAppAfterSwitch(next, true)
      onClose()
    } finally {
      setBusy(false)
    }
  }

  async function applyScenario(scenario: string) {
    if (busy) return
    setBusy(true)
    setPendingScenario(null)
    try {
      const next = await postControl('/api/v1/_preview/scenario', { scenario })
      await refreshAppAfterSwitch(next, true)
    } finally {
      setBusy(false)
    }
  }

  function handleScenarioChange(nextKey: string) {
    if (!state || nextKey === state.activeScenario) return
    if (state.dirty) {
      setPendingScenario(nextKey)
      return
    }
    void applyScenario(nextKey)
  }

  async function handleReset() {
    if (busy) return
    setBusy(true)
    setPendingScenario(null)
    try {
      const next = await postControl('/api/v1/_preview/reset')
      await refreshAppAfterSwitch(next, true)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      ref={panelRef}
      className="preview-popover"
      role="dialog"
      aria-label={t('preview.control.title')}
    >
      <div className="preview-popover-head">
        <div>
          <strong>{t('preview.control.title')}</strong>
          {state && (
            <p className="preview-popover-sub">
              {t('preview.control.countsSummary', {
                projects: state.counts.projects,
                assets: state.counts.assets,
                requests: state.counts.requests,
              })}
            </p>
          )}
        </div>
        <button
          type="button"
          className="icon-button"
          aria-label={t('preview.control.close')}
          onClick={() => {
            onClose()
            returnFocusRef.current?.focus()
          }}
        >
          <X size={15} aria-hidden="true" />
        </button>
      </div>

      {state && (
        <>
          <div className="preview-popover-section">
            <label htmlFor="preview-scenario-select" className="preview-popover-label">
              {t('preview.control.scenario')}
            </label>
            <select
              id="preview-scenario-select"
              className="preview-popover-select"
              value={state.activeScenario}
              disabled={busy}
              onChange={(e) => handleScenarioChange(e.target.value)}
            >
              {state.scenarios.map((s) => (
                <option key={s.key} value={s.key}>
                  {isFa ? s.labelFa : s.labelEn}
                </option>
              ))}
            </select>
            {pendingScenario && (
              <div className="preview-popover-confirm" role="alertdialog">
                <p>{t('preview.control.confirmScenario')}</p>
                <div className="preview-popover-confirm-actions">
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => setPendingScenario(null)}
                  >
                    {t('preview.control.cancel')}
                  </button>
                  <button
                    type="button"
                    className="btn-primary"
                    onClick={() => void applyScenario(pendingScenario)}
                  >
                    {t('preview.control.confirm')}
                  </button>
                </div>
              </div>
            )}
          </div>

          <div className="preview-popover-section">
            <span className="preview-popover-label">{t('preview.control.viewAs')}</span>
            <div className="preview-popover-search">
              <Search size={14} aria-hidden="true" />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder={t('preview.control.searchPlaceholder')}
              />
            </div>

            <div className="preview-popover-list">
              <div className="preview-popover-group">{t('preview.control.internalMembers')}</div>
              {filtered.internal.map((p) => {
                const selected = p.id === state.activePersonaUserId
                return (
                  <button
                    key={p.id}
                    type="button"
                    className={`preview-persona-row${selected ? ' is-active' : ''}`}
                    onClick={() => void handleSelectPersona(p.id)}
                    disabled={busy}
                  >
                    <span className="preview-persona-main">
                      <strong>{p.displayName}</strong>
                      <small>{p.title}</small>
                    </span>
                    <span className="preview-persona-meta">
                      {!p.active && <span>{t('preview.control.inactiveTag')}</span>}
                      {p.active && p.readOnly && <span>{t('preview.control.readOnlyTag')}</span>}
                    </span>
                  </button>
                )
              })}

              <div className="preview-popover-group">{t('preview.control.customerReps')}</div>
              {filtered.external.map((p) => {
                const selected = p.id === state.activePersonaUserId
                return (
                  <button
                    key={p.id}
                    type="button"
                    className={`preview-persona-row${selected ? ' is-active' : ''}`}
                    onClick={() => void handleSelectPersona(p.id)}
                    disabled={busy}
                  >
                    <span className="preview-persona-main">
                      <strong>{p.displayName}</strong>
                      <small>{p.customerOrgName ?? p.title}</small>
                    </span>
                    <span className="preview-persona-meta">
                      <span>{t('preview.control.portalTag')}</span>
                    </span>
                  </button>
                )
              })}
            </div>
          </div>

          <div className="preview-popover-foot">
            <button
              type="button"
              className="preview-reset-btn"
              onClick={() => void handleReset()}
              disabled={busy}
            >
              <RotateCcw size={13} aria-hidden="true" />
              <span>{t('preview.control.reset')}</span>
            </button>
          </div>
        </>
      )}
    </div>
  )
}
