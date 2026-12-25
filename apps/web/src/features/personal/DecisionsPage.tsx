import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowRight,
  CheckCircle2,
  Clock,
  RotateCcw,
  XCircle,
} from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { isPreviewMode } from '../../shared/runtime'
import { useIdentity } from '../identity/identity-context'
import { PageContainer } from '../../shared/ui/PageContainer'
import { Button } from '../../shared/ui/Button'
import { EmptyPlate, PermissionDeniedState, UnavailableState } from '../../shared/ui/StateViews'
import { Toast } from '../../shared/ui/Toast'
import { formatDateForCalendar } from '../../shared/calendar/jalali'
import { CollaborationThread } from './CollaborationThread'
import {
  IS_PREVIEW_BUILD,
  fetchDecisions,
  invalidatePersonalQueries,
  personalQueryKey,
  postDecisionAction,
  type DecisionDTO,
} from './personal-api'

export function DecisionsWorkspace({
  decisions,
  selectedId,
  onSelect,
  onToast,
}: {
  decisions: DecisionDTO[]
  selectedId: string
  onSelect: (id: string | null) => void
  onToast?: (msg: string) => void
}) {
  const { t, i18n } = useTranslation()
  const queryClient = useQueryClient()
  const identity = useIdentity()
  const userId = identity.user?.id ?? ''
  const [statusFilter, setStatusFilter] = useState<'all' | 'pending' | 'decided'>('all')
  const [note, setNote] = useState('')
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  const cal = i18n.language.startsWith('en') ? 'gregorian' : 'jalali'

  const filtered = useMemo(() => {
    return decisions.filter((d) => {
      if (statusFilter === 'pending') return d.status === 'pending'
      if (statusFilter === 'decided') return d.status !== 'pending'
      return true
    })
  }, [decisions, statusFilter])

  const selected = useMemo(
    () => (selectedId ? decisions.find((d) => d.id === selectedId) ?? null : filtered[0] ?? null),
    [decisions, selectedId, filtered],
  )

  const selectDecision = (id: string | null) => {
    setNote('')
    setErrorMsg(null)
    onSelect(id)
  }

  const decideMutation = useMutation({
    mutationFn: (payload: {
      id: string
      action: 'approved' | 'rejected' | 'correction_requested' | 'resolved'
      note: string
    }) => postDecisionAction(payload.id, payload.action, payload.note),
    onSuccess: () => {
      setNote('')
      setErrorMsg(null)
      invalidatePersonalQueries(queryClient)
      onToast?.(t('personal.decisions.saved'))
    },
    onError: (err: unknown) => {
      setErrorMsg(err instanceof Error ? err.message : t('common.requestFailed'))
    },
  })

  const canDecide = (d: DecisionDTO) => d.assigneeUserIds.includes(userId)

  const triggerDecision = (action: 'approved' | 'rejected' | 'correction_requested' | 'resolved') => {
    if (!selected) return
    if ((action === 'rejected' || action === 'correction_requested') && !note.trim()) {
      setErrorMsg(t('personal.decisions.explanationRequired'))
      return
    }
    decideMutation.mutate({ id: selected.id, action, note: note.trim() })
  }

  return (
    <div className={`fp-master-detail ${selectedId ? 'has-selection' : ''}`}>
      <div className="fp-md-list">
        <div className="fp-filter-pills" role="group" aria-label={t('personal.decisions.filterLabel')}>
          <button type="button" className={statusFilter === 'all' ? 'is-active' : ''} onClick={() => setStatusFilter('all')}>
            {t('common.all')} ({decisions.length})
          </button>
          <button type="button" className={statusFilter === 'pending' ? 'is-active' : ''} onClick={() => setStatusFilter('pending')}>
            {t('personal.decisions.status.pending')} ({decisions.filter((d) => d.status === 'pending').length})
          </button>
          <button type="button" className={statusFilter === 'decided' ? 'is-active' : ''} onClick={() => setStatusFilter('decided')}>
            {t('personal.decisions.decidedFilter')} ({decisions.filter((d) => d.status !== 'pending').length})
          </button>
        </div>

        {filtered.length === 0 ? (
          <EmptyPlate
            title={t('personal.decisions.emptyTitle')}
            description={t('personal.decisions.emptyBody')}
          />
        ) : (
          <ul className="fp-item-list">
            {filtered.map((d) => {
              const isSelected = selected?.id === d.id
              return (
                <li key={d.id}>
                  <button
                    type="button"
                    className={`fp-item-row ${isSelected ? 'is-selected' : ''} ${d.status === 'pending' ? 'is-unread' : ''}`}
                    onClick={() => selectDecision(d.id)}
                  >
                    <div className="fp-item-row-top">
                      <span className="fp-item-kind">
                        {t(`personal.decisions.kinds.${d.kind}`, { defaultValue: d.kind })}
                      </span>
                      <span className={`fp-status-text is-${d.status}`}>
                        {t(`personal.decisions.status.${d.status}`, { defaultValue: d.status })}
                      </span>
                    </div>
                    <strong className="fp-item-row-title">{d.title}</strong>
                    <p className="fp-item-row-summary">{d.contextSummary}</p>
                    <div className="fp-item-row-foot">
                      {d.dueAt ? (
                        <span>{formatDateForCalendar(d.dueAt.slice(0, 10), cal, i18n.language, 'short')}</span>
                      ) : (
                        <span>{t('personal.work.noDueDate')}</span>
                      )}
                      <span>{d.history.length} {t('personal.decisions.historyEvents')}</span>
                    </div>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </div>

      <div className="fp-md-detail">
        {!selected ? (
          <EmptyPlate
            title={t('personal.decisions.selectTitle')}
            description={t('personal.decisions.selectBody')}
          />
        ) : (
          <div className="fp-detail-stack">
            <button
              type="button"
              className="fp-mobile-back"
              onClick={() => selectDecision(null)}
            >
              <ArrowRight size={14} className="directional-icon" aria-hidden="true" />
              <span>{t('common.back')}</span>
            </button>

            <header className="fp-detail-head">
              <div className="fp-detail-eyebrow">
                <span>{t(`personal.decisions.kinds.${selected.kind}`, { defaultValue: selected.kind })}</span>
                <span className="fp-meta-sep">·</span>
                <span className={`fp-status-text is-${selected.status}`}>
                  {t(`personal.decisions.status.${selected.status}`, { defaultValue: selected.status })}
                </span>
              </div>
              <h2>{selected.title}</h2>
              <p className="fp-detail-summary">{selected.contextSummary}</p>
            </header>

            <dl className="fp-meta-grid">
              <div>
                <dt>{t('personal.decisions.dueDate')}</dt>
                <dd>
                  <Clock size={13} aria-hidden="true" />
                  <span>
                    {selected.dueAt
                      ? formatDateForCalendar(selected.dueAt.slice(0, 10), cal, i18n.language, 'full')
                      : t('personal.work.noDueDate')}
                  </span>
                </dd>
              </div>
              <div>
                <dt>{t('personal.decisions.updatedAt')}</dt>
                <dd>
                  <span>{formatDateForCalendar(selected.updatedAt.slice(0, 10), cal, i18n.language, 'full')}</span>
                </dd>
              </div>
            </dl>

            {selected.evidenceSummary && (
              <section className="fp-inspector-section">
                <h3>{t('personal.decisions.evidence')}</h3>
                <p className="fp-muted-line">{selected.evidenceSummary}</p>
              </section>
            )}

            {canDecide(selected) && (
              <section className="fp-decision-box" aria-label={t('personal.decisions.recordAction')}>
                <h3>{t('personal.decisions.recordAction')}</h3>
                <label className="fp-field-label">
                  <span>{t('personal.decisions.noteLabel')}</span>
                  <textarea
                    rows={3}
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder={t('personal.decisions.notePlaceholder')}
                  />
                </label>
                {errorMsg && <p className="fp-form-error" role="alert">{errorMsg}</p>}
                <div className="fp-action-row">
                  <Button
                    size="sm"
                    type="button"
                    disabled={decideMutation.isPending}
                    onClick={() => triggerDecision('approved')}
                  >
                    <CheckCircle2 size={14} aria-hidden="true" />
                    <span>{t('personal.decisions.actions.approve')}</span>
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    type="button"
                    disabled={decideMutation.isPending}
                    onClick={() => triggerDecision('correction_requested')}
                  >
                    <RotateCcw size={14} aria-hidden="true" />
                    <span>{t('personal.decisions.actions.requestCorrection')}</span>
                  </Button>
                  <Button
                    variant="destructive"
                    size="sm"
                    type="button"
                    disabled={decideMutation.isPending}
                    onClick={() => triggerDecision('rejected')}
                  >
                    <XCircle size={14} aria-hidden="true" />
                    <span>{t('personal.decisions.actions.reject')}</span>
                  </Button>
                </div>
                <p className="fp-guard-note">{t('personal.decisions.explanationHint')}</p>
              </section>
            )}

            <section className="fp-inspector-section">
              <h3>{t('personal.decisions.historyTitle')}</h3>
              {selected.history.length === 0 ? (
                <p className="fp-muted-line">{t('personal.decisions.noHistory')}</p>
              ) : (
                <ol className="fp-history-timeline">
                  {selected.history.map((h) => (
                    <li key={h.id}>
                      <div className="fp-history-row">
                        <strong className={`fp-status-text is-${h.action}`}>
                          {t(`personal.decisions.status.${h.action}`, { defaultValue: h.action })}
                        </strong>
                        <time dateTime={h.createdAt}>
                          {formatDateForCalendar(h.createdAt.slice(0, 10), cal, i18n.language, 'short')}
                        </time>
                      </div>
                      {h.note && <p>{h.note}</p>}
                    </li>
                  ))}
                </ol>
              )}
            </section>

            <CollaborationThread
              entityKind="decision"
              entityId={selected.id}
              compact
            />
          </div>
        )}
      </div>
    </div>
  )
}

export function DecisionsPage() {
  const { t } = useTranslation()
  const identity = useIdentity()
  const userId = identity.user?.id ?? ''
  const isExternal = (identity.user as { audience?: string } | null)?.audience === 'external'
  const previewActive = IS_PREVIEW_BUILD && isPreviewMode()
  const [searchParams, setSearchParams] = useSearchParams()
  const [toast, setToast] = useState<string | null>(null)
  const selectedId = searchParams.get('item') ?? ''

  const query = useQuery({
    queryKey: personalQueryKey('decisions', userId),
    queryFn: fetchDecisions,
    enabled: previewActive && !isExternal,
    staleTime: 0,
  })

  if (!previewActive) {
    return (
      <PageContainer family="editorial">
        <header className="fp-page-head"><h1>{t('navigation.decisions')}</h1></header>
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

  return (
    <PageContainer family="dense" className="fp-page">
      <header className="fp-page-head">
        <div className="fp-page-head-copy">
          <h1>{t('navigation.decisions')}</h1>
          <p className="fp-page-subtitle">{t('personal.decisions.subtitle')}</p>
        </div>
      </header>

      {query.isLoading ? (
        <p className="fp-muted-line">{t('common.loading')}</p>
      ) : (
        <DecisionsWorkspace
          decisions={query.data?.items ?? []}
          selectedId={selectedId}
          onSelect={(id) => {
            setSearchParams((prev) => {
              const next = new URLSearchParams(prev)
              if (id) next.set('item', id)
              else next.delete('item')
              return next
            }, { replace: true })
          }}
          onToast={(msg) => setToast(msg)}
        />
      )}

      <Toast message={toast} onDismiss={() => setToast(null)} />
    </PageContainer>
  )
}
