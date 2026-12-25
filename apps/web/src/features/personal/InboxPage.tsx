import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Archive,
  ArchiveRestore,
  ArrowRight,
  Check,
  Clock,
  ExternalLink,
  Mail,
  MailOpen,
  Scale,
} from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { isPreviewMode } from '../../shared/runtime'
import { useIdentity } from '../identity/identity-context'
import { PageContainer } from '../../shared/ui/PageContainer'
import { Button } from '../../shared/ui/Button'
import { EmptyPlate, PermissionDeniedState, UnavailableState } from '../../shared/ui/StateViews'
import { Toast } from '../../shared/ui/Toast'
import { addDaysYmd, formatDateForCalendar } from '../../shared/calendar/jalali'
import { CollaborationThread } from './CollaborationThread'
import { DecisionsWorkspace } from './DecisionsPage'
import {
  IS_PREVIEW_BUILD,
  fetchInbox,
  invalidatePersonalQueries,
  personalQueryKey,
  postDecisionAction,
  postInboxState,
  type InboxItemDTO,
} from './personal-api'

type InboxFilter = 'all' | 'unread' | 'action' | 'assigned' | 'sent' | 'waiting' | 'completed' | 'archived'

export function InboxPage() {
  const { t, i18n } = useTranslation()
  const queryClient = useQueryClient()
  const identity = useIdentity()
  const userId = identity.user?.id ?? ''
  const isExternal = (identity.user as { audience?: string } | null)?.audience === 'external'
  const previewActive = IS_PREVIEW_BUILD && isPreviewMode()

  const [searchParams, setSearchParams] = useSearchParams()
  const [toast, setToast] = useState<string | null>(null)
  const [decisionNote, setDecisionNote] = useState('')
  const [decisionError, setDecisionError] = useState<string | null>(null)

  const mainTab = searchParams.get('tab') === 'decisions' ? 'decisions' : 'inbox'
  const activeFilter = (searchParams.get('filter') as InboxFilter) || 'all'
  const selectedId = searchParams.get('item') ?? ''

  const inboxQuery = useQuery({
    queryKey: personalQueryKey('inbox', userId),
    queryFn: fetchInbox,
    enabled: previewActive && !isExternal,
    staleTime: 0,
  })

  const stateMutation = useMutation({
    mutationFn: (payload: {
      id: string
      action: 'read' | 'unread' | 'archive' | 'restore' | 'resolve' | 'snooze'
      snoozeUntil?: string
    }) => postInboxState(payload.id, payload.action, payload.snoozeUntil),
    onSuccess: (_data, vars) => {
      invalidatePersonalQueries(queryClient)
      setToast(t(`personal.inbox.toasts.${vars.action}`, { defaultValue: t('common.saved') }))
    },
  })

  const decisionMutation = useMutation({
    mutationFn: (payload: {
      id: string
      action: 'approved' | 'rejected' | 'correction_requested'
      note: string
    }) => postDecisionAction(payload.id, payload.action, payload.note),
    onSuccess: () => {
      setDecisionNote('')
      setDecisionError(null)
      invalidatePersonalQueries(queryClient)
      setToast(t('personal.decisions.saved'))
    },
    onError: (err: unknown) => {
      setDecisionError(err instanceof Error ? err.message : t('common.requestFailed'))
    },
  })

  const updateParam = (patch: Record<string, string | null>) => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev)
      for (const [k, v] of Object.entries(patch)) {
        if (!v) next.delete(k)
        else next.set(k, v)
      }
      return next
    }, { replace: true })
  }

  const allItems = useMemo(() => inboxQuery.data?.items ?? [], [inboxQuery.data?.items])
  const decisions = useMemo(() => inboxQuery.data?.decisions ?? [], [inboxQuery.data?.decisions])
  const todayYmd = inboxQuery.data?.today ?? '2026-12-20'

  const filteredItems = useMemo(() => {
    return allItems.filter((item) => {
      if (activeFilter === 'archived') return item.isArchived
      if (item.isArchived) return false
      if (activeFilter === 'unread') return !item.isRead
      if (activeFilter === 'action') return item.actionRequired && item.status === 'open'
      if (activeFilter === 'assigned') return item.kind === 'task_assigned' || item.kind === 'review_requested'
      if (activeFilter === 'sent') return item.isSentByMe
      if (activeFilter === 'waiting') return item.status === 'open' && !item.isSentByMe && item.actionRequired
      if (activeFilter === 'completed') return item.status === 'completed' || item.isResolved
      return true
    })
  }, [allItems, activeFilter])

  const selectedItem: InboxItemDTO | null = useMemo(
    () => (selectedId ? allItems.find((i) => i.id === selectedId) ?? null : filteredItems[0] ?? null),
    [allItems, selectedId, filteredItems],
  )

  if (!previewActive) {
    return (
      <PageContainer family="editorial">
        <header className="fp-page-head"><h1>{t('navigation.inbox')}</h1></header>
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

  const cal = i18n.language.startsWith('en') ? 'gregorian' : 'jalali'
  const filters: InboxFilter[] = ['all', 'unread', 'action', 'assigned', 'sent', 'waiting', 'completed', 'archived']

  const handleSelectItem = (item: InboxItemDTO) => {
    updateParam({ item: item.id })
    setDecisionNote('')
    setDecisionError(null)
    if (!item.isRead) {
      stateMutation.mutate({ id: item.id, action: 'read' })
    }
  }

  const triggerInlineDecision = (action: 'approved' | 'rejected' | 'correction_requested') => {
    if (!selectedItem?.decision) return
    if ((action === 'rejected' || action === 'correction_requested') && !decisionNote.trim()) {
      setDecisionError(t('personal.decisions.explanationRequired'))
      return
    }
    decisionMutation.mutate({ id: selectedItem.decision.id, action, note: decisionNote.trim() })
  }

  return (
    <PageContainer family="dense" className="fp-page">
      <header className="fp-page-head">
        <div className="fp-page-head-copy">
          <h1>{t('navigation.inbox')}</h1>
          <p className="fp-page-subtitle">{t('personal.inbox.subtitle')}</p>
        </div>
        <div className="fp-page-head-actions">
          <div className="fp-segmented" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={mainTab === 'inbox'}
              className={mainTab === 'inbox' ? 'is-active' : ''}
              onClick={() => updateParam({ tab: null, item: null })}
            >
              <Mail size={14} aria-hidden="true" />
              <span>{t('personal.inbox.tabMessages')}</span>
              {(inboxQuery.data?.unread_count ?? 0) > 0 && (
                <span className="fp-inline-count">{inboxQuery.data?.unread_count}</span>
              )}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mainTab === 'decisions'}
              className={mainTab === 'decisions' ? 'is-active' : ''}
              onClick={() => updateParam({ tab: 'decisions', item: null })}
            >
              <Scale size={14} aria-hidden="true" />
              <span>{t('navigation.decisions')}</span>
              {(inboxQuery.data?.pending_decisions_count ?? 0) > 0 && (
                <span className="fp-inline-count">{inboxQuery.data?.pending_decisions_count}</span>
              )}
            </button>
          </div>
        </div>
      </header>

      {mainTab === 'decisions' ? (
        <DecisionsWorkspace
          decisions={decisions}
          selectedId={selectedId}
          onSelect={(id) => updateParam({ item: id })}
          onToast={(msg) => setToast(msg)}
        />
      ) : (
        <div className={`fp-master-detail ${selectedId ? 'has-selection' : ''}`}>
          <div className="fp-md-list">
            <div className="fp-filter-pills" role="group" aria-label={t('personal.inbox.filtersLabel')}>
              {filters.map((f) => (
                <button
                  key={f}
                  type="button"
                  className={activeFilter === f ? 'is-active' : ''}
                  onClick={() => updateParam({ filter: f === 'all' ? null : f, item: null })}
                >
                  {t(`personal.inbox.filters.${f}`)}
                </button>
              ))}
            </div>

            {inboxQuery.isLoading ? (
              <p className="fp-muted-line">{t('common.loading')}</p>
            ) : filteredItems.length === 0 ? (
              <EmptyPlate
                title={t('personal.inbox.emptyTitle')}
                description={t('personal.inbox.emptyBody')}
              />
            ) : (
              <ul className="fp-item-list">
                {filteredItems.map((item) => {
                  const isSelected = selectedItem?.id === item.id
                  return (
                    <li key={item.id}>
                      <button
                        type="button"
                        className={`fp-item-row ${isSelected ? 'is-selected' : ''} ${!item.isRead ? 'is-unread' : ''}`}
                        onClick={() => handleSelectItem(item)}
                      >
                        <div className="fp-item-row-top">
                          <span className="fp-item-kind">
                            {t(`personal.inbox.kinds.${item.kind}`, { defaultValue: item.kind })}
                          </span>
                          {item.actionRequired && item.status === 'open' && (
                            <span className="fp-action-dot">{t('personal.inbox.actionRequired')}</span>
                          )}
                        </div>
                        <strong className="fp-item-row-title">{item.title}</strong>
                        <p className="fp-item-row-summary">{item.summary}</p>
                        <div className="fp-item-row-foot">
                          <span>{item.senderName}</span>
                          <span>{formatDateForCalendar(item.createdAt.slice(0, 10), cal, i18n.language, 'short')}</span>
                        </div>
                      </button>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>

          <div className="fp-md-detail">
            {!selectedItem ? (
              <EmptyPlate
                title={t('personal.inbox.selectTitle')}
                description={t('personal.inbox.selectBody')}
              />
            ) : (
              <div className="fp-detail-stack">
                <button
                  type="button"
                  className="fp-mobile-back"
                  onClick={() => updateParam({ item: null })}
                >
                  <ArrowRight size={14} className="directional-icon" aria-hidden="true" />
                  <span>{t('common.back')}</span>
                </button>

                <header className="fp-detail-head">
                  <div className="fp-detail-eyebrow">
                    <span>{t(`personal.inbox.kinds.${selectedItem.kind}`, { defaultValue: selectedItem.kind })}</span>
                    {selectedItem.projectName && (
                      <>
                        <span className="fp-meta-sep">·</span>
                        <span>{selectedItem.projectName}</span>
                      </>
                    )}
                    <span className="fp-meta-sep">·</span>
                    <span className={`fp-status-text is-${selectedItem.status}`}>
                      {t(`personal.inbox.businessStatus.${selectedItem.status}`, { defaultValue: selectedItem.status })}
                    </span>
                  </div>
                  <h2>{selectedItem.title}</h2>
                  <p className="fp-detail-summary">{selectedItem.summary}</p>
                </header>

                <div className="fp-inbox-toolbar">
                  <Button
                    variant="secondary"
                    size="sm"
                    type="button"
                    onClick={() => stateMutation.mutate({ id: selectedItem.id, action: selectedItem.isRead ? 'unread' : 'read' })}
                  >
                    {selectedItem.isRead ? <Mail size={13} aria-hidden="true" /> : <MailOpen size={13} aria-hidden="true" />}
                    <span>{selectedItem.isRead ? t('personal.inbox.markUnread') : t('personal.inbox.markRead')}</span>
                  </Button>

                  <Button
                    variant="secondary"
                    size="sm"
                    type="button"
                    onClick={() => stateMutation.mutate({ id: selectedItem.id, action: 'resolve' })}
                  >
                    <Check size={13} aria-hidden="true" />
                    <span>{t('personal.inbox.resolveAttention')}</span>
                  </Button>

                  <Button
                    variant="secondary"
                    size="sm"
                    type="button"
                    onClick={() =>
                      stateMutation.mutate({
                        id: selectedItem.id,
                        action: selectedItem.isArchived ? 'restore' : 'archive',
                      })
                    }
                  >
                    {selectedItem.isArchived ? <ArchiveRestore size={13} aria-hidden="true" /> : <Archive size={13} aria-hidden="true" />}
                    <span>{selectedItem.isArchived ? t('personal.inbox.restore') : t('common.archive')}</span>
                  </Button>

                  <Button
                    variant="secondary"
                    size="sm"
                    type="button"
                    onClick={() =>
                      stateMutation.mutate({
                        id: selectedItem.id,
                        action: 'snooze',
                        snoozeUntil: addDaysYmd(todayYmd, 1),
                      })
                    }
                  >
                    <Clock size={13} aria-hidden="true" />
                    <span>{t('personal.inbox.snoozeTomorrow')}</span>
                  </Button>

                  <Link to={selectedItem.targetRoute} className="fp-head-link">
                    <ExternalLink size={13} aria-hidden="true" />
                    <span>{t('personal.work.openEntity')}</span>
                  </Link>
                </div>

                <p className="fp-guard-note">{t('personal.inbox.independenceNote')}</p>

                {selectedItem.snoozedUntil && (
                  <p className="fp-muted-line">
                    {t('personal.inbox.snoozedUntilLabel')}: {formatDateForCalendar(selectedItem.snoozedUntil.slice(0, 10), cal, i18n.language, 'full')}
                  </p>
                )}

                {selectedItem.decision && (
                  <section className="fp-decision-box">
                    <h3>{t('personal.decisions.recordAction')}</h3>
                    <p className="fp-muted-line">{selectedItem.decision.contextSummary}</p>
                    <label className="fp-field-label">
                      <span>{t('personal.decisions.noteLabel')}</span>
                      <textarea
                        rows={2}
                        value={decisionNote}
                        onChange={(e) => setDecisionNote(e.target.value)}
                        placeholder={t('personal.decisions.notePlaceholder')}
                      />
                    </label>
                    {decisionError && <p className="fp-form-error" role="alert">{decisionError}</p>}
                    <div className="fp-action-row">
                      <Button size="sm" type="button" disabled={decisionMutation.isPending} onClick={() => triggerInlineDecision('approved')}>
                        {t('personal.decisions.actions.approve')}
                      </Button>
                      <Button variant="secondary" size="sm" type="button" disabled={decisionMutation.isPending} onClick={() => triggerInlineDecision('correction_requested')}>
                        {t('personal.decisions.actions.requestCorrection')}
                      </Button>
                      <Button variant="destructive" size="sm" type="button" disabled={decisionMutation.isPending} onClick={() => triggerInlineDecision('rejected')}>
                        {t('personal.decisions.actions.reject')}
                      </Button>
                    </div>
                  </section>
                )}

                <CollaborationThread
                  entityKind={selectedItem.entityKind}
                  entityId={selectedItem.entityId}
                  compact
                />
              </div>
            )}
          </div>
        </div>
      )}

      <Toast message={toast} onDismiss={() => setToast(null)} />
    </PageContainer>
  )
}
