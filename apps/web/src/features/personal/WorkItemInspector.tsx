import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  Bookmark,
  CalendarDays,
  Check,
  CheckCircle2,
  Copy,
  ExternalLink,
  GitBranch,
  Play,
  Send,
  UserRound,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { InspectorPanel } from '../../shared/ui/InspectorPanel'
import { Button } from '../../shared/ui/Button'
import { isItemPinned, togglePinnedItem } from '../../shared/navigation/quickAccess'
import { formatDateForCalendar } from '../../shared/calendar/jalali'
import { CollaborationThread } from './CollaborationThread'
import {
  invalidatePersonalQueries,
  postWorkItemAction,
  type UnifiedWorkItemDTO,
} from './personal-api'

import {
  ProjectTaskDetailsSection,
  type ProjectInspectorContext,
} from '../projects/ProjectTaskDetailsSection'

export interface WorkItemInspectorProps {
  item: UnifiedWorkItemDTO | null
  userId: string
  assignees: Array<{ id: string; displayName: string; title: string }>
  onClose: () => void
  onToast?: (message: string) => void
  projectContext?: ProjectInspectorContext
}

export function WorkItemInspector(props: WorkItemInspectorProps) {
  if (!props.item) return null
  return (
    <WorkItemInspectorBody
      key={`${props.userId}:${props.item.originId}`}
      {...props}
      item={props.item}
    />
  )
}

function WorkItemInspectorBody({
  item,
  userId,
  assignees,
  onClose,
  onToast,
  projectContext,
}: Omit<WorkItemInspectorProps, 'item'> & { item: UnifiedWorkItemDTO }) {
  const { t, i18n } = useTranslation()
  const queryClient = useQueryClient()
  const [actionMode, setActionMode] = useState<
    null | 'block' | 'resolve_blocker' | 'submit_review' | 'correction' | 'complete'
  >(null)
  const [note, setNote] = useState('')
  const [evidenceNote, setEvidenceNote] = useState(item.evidenceNote ?? '')
  const [deadlineDraft, setDeadlineDraft] = useState(item.dueAt ? item.dueAt.slice(0, 10) : '')
  const [reassignDraft, setReassignDraft] = useState(item.assigneeIds[0] ?? '')
  const [actionError, setActionError] = useState<string | null>(null)
  const [pinned, setPinned] = useState(() =>
    userId
      ? isItemPinned(userId, item.originKind === 'decision' ? 'decision' : 'work_item', item.originId)
      : false,
  )

  const mutation = useMutation({
    mutationFn: (payload: {
      action: string
      note?: string
      evidenceNote?: string
      assigneeId?: string
      dueAt?: string | null
    }) => postWorkItemAction(item.originId, payload),
    onSuccess: () => {
      setActionMode(null)
      setNote('')
      setActionError(null)
      invalidatePersonalQueries(queryClient)
      onToast?.(t('personal.work.actionSaved'))
    },
    onError: (err: unknown) => {
      setActionError(err instanceof Error ? err.message : t('common.requestFailed'))
    },
  })

  const cal = i18n.language.startsWith('en') ? 'gregorian' : 'jalali'
  const dueDisplay = item.dueAt
    ? formatDateForCalendar(item.dueAt.slice(0, 10), cal, i18n.language, 'full')
    : t('personal.work.noDueDate')

  const isDirty = Boolean(note.trim()) || (actionMode !== null && actionMode !== 'complete')

  const handleToggleBookmark = () => {
    if (!userId) return
    const kind = item.originKind === 'decision' ? 'decision' : 'work_item'
    togglePinnedItem(userId, {
      id: item.originId,
      kind,
      title: item.title,
      subtitle: item.projectName || undefined,
      to: item.originKind === 'decision'
        ? `/decisions?item=${encodeURIComponent(item.originId)}`
        : `/my-work?inspect=${encodeURIComponent(item.originId)}`,
    })
    window.dispatchEvent(new CustomEvent('dataris:quick-access-changed'))
    setPinned((v) => !v)
    onToast?.(pinned ? t('personal.bookmarks.removed') : t('personal.bookmarks.added'))
  }

  const handleCopySafeLink = () => {
    const path = item.originKind === 'decision'
      ? `/decisions?item=${encodeURIComponent(item.originId)}`
      : `/my-work?inspect=${encodeURIComponent(item.originId)}`
    if (navigator.clipboard?.writeText) {
      void navigator.clipboard.writeText(`${window.location.origin}${path}`)
    }
    onToast?.(t('common.copied'))
  }

  const submitModeAction = (e: React.FormEvent) => {
    e.preventDefault()
    if (!actionMode) return
    if ((actionMode === 'block' || actionMode === 'correction') && !note.trim()) {
      setActionError(t('personal.work.explanationRequired'))
      return
    }
    if (actionMode === 'complete' && item.requiresEvidence && !evidenceNote.trim() && !item.evidenceNote) {
      setActionError(t('personal.work.evidenceRequired'))
      return
    }
    if (actionMode === 'block') {
      mutation.mutate({ action: 'report_blocker', note: note.trim() })
    } else if (actionMode === 'resolve_blocker') {
      mutation.mutate({ action: 'resolve_blocker', note: note.trim() })
    } else if (actionMode === 'submit_review') {
      mutation.mutate({ action: 'submit_review', note: note.trim(), evidenceNote: evidenceNote.trim() || undefined })
    } else if (actionMode === 'correction') {
      mutation.mutate({ action: 'request_correction', note: note.trim() })
    } else if (actionMode === 'complete') {
      mutation.mutate({ action: 'complete', note: note.trim(), evidenceNote: evidenceNote.trim() || undefined })
    }
  }

  const headerActions = (
    <>
      <button
        type="button"
        className={`icon-button ${pinned ? 'is-pinned' : ''}`}
        aria-label={pinned ? t('personal.bookmarks.remove') : t('personal.bookmarks.add')}
        aria-pressed={pinned}
        title={pinned ? t('personal.bookmarks.remove') : t('personal.bookmarks.add')}
        onClick={handleToggleBookmark}
      >
        <Bookmark size={15} fill={pinned ? 'currentColor' : 'none'} aria-hidden="true" />
      </button>
      <button
        type="button"
        className="icon-button"
        aria-label={t('personal.work.copyLink')}
        title={t('personal.work.copyLink')}
        onClick={handleCopySafeLink}
      >
        <Copy size={15} aria-hidden="true" />
      </button>
    </>
  )

  return (
    <InspectorPanel
      open
      title={item.title}
      subtitle={`${t(`personal.work.types.${item.workType}`, { defaultValue: item.workType })} · ${item.projectName}`}
      fullPageTo={item.targetRoute}
      headerActions={headerActions}
      dirty={isDirty}
      onClose={onClose}
      className="fp-work-inspector"
    >
      <div className="fp-inspector-stack">
        <div className="fp-inspector-status-row">
          <span className={`fp-status-text is-${item.status}`}>
            {t(`personal.work.status.${item.status}`, { defaultValue: item.status })}
          </span>
          <span className={`fp-priority-text is-${item.priority}`}>
            {t(`personal.work.priority.${item.priority}`, { defaultValue: item.priority })}
          </span>
          <span className="fp-group-label">
            {t(`personal.work.groups.${item.group}`, { defaultValue: item.group })}
          </span>
        </div>

        {item.description && <p className="fp-inspector-desc">{item.description}</p>}

        {item.blockerState === 'open' && item.blockerNote && (
          <div className="fp-callout is-danger" role="alert">
            <AlertTriangle size={15} aria-hidden="true" />
            <div>
              <strong>{t('personal.work.blockerTitle')}</strong>
              <p>{item.blockerNote}</p>
            </div>
          </div>
        )}

        {item.correctionNote && (
          <div className="fp-callout is-warning">
            <AlertTriangle size={15} aria-hidden="true" />
            <div>
              <strong>{t('personal.work.correctionTitle')}</strong>
              <p>{item.correctionNote}</p>
            </div>
          </div>
        )}

        {item.blockerState === 'resolved' && item.blockerResponseNote && (
          <div className="fp-callout is-info">
            <CheckCircle2 size={15} aria-hidden="true" />
            <div>
              <strong>{t('personal.work.blockerResolvedTitle')}</strong>
              <p>{item.blockerResponseNote}</p>
            </div>
          </div>
        )}

        <dl className="fp-meta-grid">
          <div>
            <dt>{t('personal.work.dueDate')}</dt>
            <dd>
              <CalendarDays size={13} aria-hidden="true" />
              <span>{dueDisplay}</span>
            </dd>
          </div>
          <div>
            <dt>{t('personal.work.assignees')}</dt>
            <dd>
              <UserRound size={13} aria-hidden="true" />
              <span>{item.assigneeNames.join('، ') || t('common.none')}</span>
            </dd>
          </div>
          <div>
            <dt>{t('personal.work.reviewer')}</dt>
            <dd><span>{item.reviewerName || t('common.none')}</span></dd>
          </div>
          <div>
            <dt>{t('common.workspace')}</dt>
            <dd><span>{item.workspaceName || t('common.none')}</span></dd>
          </div>
        </dl>

        {item.acceptanceCriteria.length > 0 && (
          <section className="fp-inspector-section">
            <h3>{t('personal.work.acceptanceCriteria')}</h3>
            <ul className="fp-criteria-list">
              {item.acceptanceCriteria.map((c, idx) => (
                <li key={idx}>
                  <Check size={13} aria-hidden="true" />
                  <span>{c}</span>
                </li>
              ))}
            </ul>
          </section>
        )}

        {item.dependencies.length > 0 && (
          <section className="fp-inspector-section">
            <h3>
              <GitBranch size={13} aria-hidden="true" />
              <span>{t('personal.work.dependencies')}</span>
            </h3>
            <ul className="fp-dep-list">
              {item.dependencies.map((dep) => (
                <li key={dep.id}>
                  <span>{dep.title}</span>
                  <small>{t(`personal.work.status.${dep.status}`, { defaultValue: dep.status })}</small>
                </li>
              ))}
            </ul>
          </section>
        )}

        {(item.relatedAssetNames.length > 0 || item.relatedSourceName) && (
          <section className="fp-inspector-section">
            <h3>{t('personal.work.relatedContext')}</h3>
            <div className="fp-related-links">
              {item.relatedAssetNames.map((name, i) => (
                <span key={i} className="fp-related-text">{name}</span>
              ))}
              {item.relatedSourceName && <span className="fp-related-text">{item.relatedSourceName}</span>}
              <Link to={item.targetRoute} className="fp-inline-link">
                <ExternalLink size={12} aria-hidden="true" />
                <span>{t('personal.work.openEntity')}</span>
              </Link>
            </div>
          </section>
        )}

        {item.evidenceNote && (
          <section className="fp-inspector-section">
            <h3>{t('personal.work.evidenceLabel')}</h3>
            <p className="fp-muted-line">{item.evidenceNote}</p>
          </section>
        )}

        {/* Lifecycle actions */}
        <section className="fp-inspector-section fp-inspector-actions">
          <h3>{t('common.actions')}</h3>
          <div className="fp-action-row">
            {item.canStart && (
              <Button
                size="sm"
                type="button"
                disabled={mutation.isPending}
                onClick={() => mutation.mutate({ action: item.status === 'in_progress' ? 'continue' : 'start' })}
              >
                <Play size={13} aria-hidden="true" />
                <span>{item.status === 'in_progress' ? t('personal.work.actions.continue') : t('personal.work.actions.start')}</span>
              </Button>
            )}
            {item.canSubmitReview && (
              <Button
                variant="secondary"
                size="sm"
                type="button"
                onClick={() => setActionMode('submit_review')}
              >
                <Send size={13} aria-hidden="true" />
                <span>{t('personal.work.actions.submitReview')}</span>
              </Button>
            )}
            {item.canRequestCorrection && (
              <Button
                variant="secondary"
                size="sm"
                type="button"
                onClick={() => setActionMode('correction')}
              >
                <span>{t('personal.work.actions.requestCorrection')}</span>
              </Button>
            )}
            {item.canComplete && (
              <Button
                variant="default"
                size="sm"
                type="button"
                onClick={() => {
                  if (item.requiresEvidence && !item.evidenceNote) {
                    setActionMode('complete')
                  } else {
                    mutation.mutate({ action: 'complete' })
                  }
                }}
              >
                <CheckCircle2 size={13} aria-hidden="true" />
                <span>{t('personal.work.actions.complete')}</span>
              </Button>
            )}
            {item.canReportBlocker && item.blockerState !== 'open' && (
              <Button
                variant="secondary"
                size="sm"
                type="button"
                onClick={() => setActionMode('block')}
              >
                <AlertTriangle size={13} aria-hidden="true" />
                <span>{t('personal.work.actions.reportBlocker')}</span>
              </Button>
            )}
            {item.canResolveBlocker && item.blockerState === 'open' && (
              <Button
                variant="secondary"
                size="sm"
                type="button"
                onClick={() => setActionMode('resolve_blocker')}
              >
                <span>{t('personal.work.actions.resolveBlocker')}</span>
              </Button>
            )}
          </div>

          {item.workType === 'processing_failure' && (
            <p className="fp-guard-note">{t('personal.work.processingGuard')}</p>
          )}
          {item.requiresEvidence && item.status !== 'completed' && (
            <p className="fp-guard-note">{t('personal.work.evidenceGuard')}</p>
          )}

          {actionMode && (
            <form className="fp-action-form" onSubmit={submitModeAction}>
              <label>
                <span>
                  {actionMode === 'block'
                    ? t('personal.work.blockerNoteLabel')
                    : actionMode === 'resolve_blocker'
                      ? t('personal.work.blockerResolutionLabel')
                      : actionMode === 'correction'
                        ? t('personal.work.correctionNoteLabel')
                        : actionMode === 'submit_review'
                          ? t('personal.work.reviewNoteLabel')
                          : t('personal.work.completionNoteLabel')}
                </span>
                <textarea
                  rows={2}
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  required={actionMode === 'block' || actionMode === 'correction'}
                />
              </label>
              {(actionMode === 'submit_review' || actionMode === 'complete') && (
                <label>
                  <span>{t('personal.work.evidenceInputLabel')}</span>
                  <input
                    type="text"
                    value={evidenceNote}
                    onChange={(e) => setEvidenceNote(e.target.value)}
                    placeholder={t('personal.work.evidencePlaceholder')}
                    required={actionMode === 'complete' && item.requiresEvidence && !item.evidenceNote}
                  />
                </label>
              )}
              <div className="fp-action-form-buttons">
                <Button type="button" variant="secondary" size="sm" onClick={() => setActionMode(null)}>
                  {t('common.cancel')}
                </Button>
                <Button type="submit" size="sm" disabled={mutation.isPending}>
                  {t('common.confirm')}
                </Button>
              </div>
            </form>
          )}

          {actionError && <p className="fp-form-error" role="alert">{actionError}</p>}

          {(item.canReassign || item.canEditDeadline) && (
            <div className="fp-inline-editors">
              {item.canEditDeadline && (
                <label className="fp-inline-editor">
                  <span>{t('personal.work.reschedule')}</span>
                  <div className="fp-inline-editor-row">
                    <input
                      type="date"
                      value={deadlineDraft}
                      onChange={(e) => setDeadlineDraft(e.target.value)}
                    />
                    <Button
                      size="sm"
                      variant="secondary"
                      type="button"
                      disabled={mutation.isPending}
                      onClick={() => mutation.mutate({ action: 'update_deadline', dueAt: deadlineDraft || null })}
                    >
                      {t('common.save')}
                    </Button>
                  </div>
                </label>
              )}
              {item.canReassign && assignees.length > 0 && (
                <label className="fp-inline-editor">
                  <span>{t('personal.work.reassign')}</span>
                  <div className="fp-inline-editor-row">
                    <select value={reassignDraft} onChange={(e) => setReassignDraft(e.target.value)}>
                      {assignees.map((a) => (
                        <option key={a.id} value={a.id}>{a.displayName}</option>
                      ))}
                    </select>
                    <Button
                      size="sm"
                      variant="secondary"
                      type="button"
                      disabled={mutation.isPending || !reassignDraft}
                      onClick={() => mutation.mutate({ action: 'reassign', assigneeId: reassignDraft })}
                    >
                      {t('common.confirm')}
                    </Button>
                  </div>
                </label>
              )}
            </div>
          )}
        </section>

        {projectContext && (
          <ProjectTaskDetailsSection ctx={projectContext} onToast={onToast} />
        )}

        <CollaborationThread
          entityKind={item.originKind === 'decision' ? 'decision' : 'task'}
          entityId={item.originId}
          compact
        />
      </div>
    </InspectorPanel>
  )
}
