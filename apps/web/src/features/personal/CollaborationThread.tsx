import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AtSign, CheckCircle2, Lock, MessageSquare, Reply, Send } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { isPreviewMode } from '../../shared/runtime'
import { Button } from '../../shared/ui/Button'
import { EmptyPlate } from '../../shared/ui/StateViews'
import { formatDateForCalendar, formatIsoTimestampInTimezone } from '../../shared/calendar/jalali'
import {
  IS_PREVIEW_BUILD,
  fetchCollaboration,
  invalidatePersonalQueries,
  personalQueryKey,
  postCollaborationEntry,
  toggleResolveCollaborationEntry,
  type CollaborationEntryDTO,
} from './personal-api'

export interface CollaborationThreadProps {
  entityKind: string
  entityId: string
  allowExternalToggle?: boolean
  defaultAudience?: 'internal' | 'external'
  compact?: boolean
  onPosted?: () => void
}

export function CollaborationThread({
  entityKind,
  entityId,
  allowExternalToggle = true,
  defaultAudience = 'internal',
  compact = false,
  onPosted,
}: CollaborationThreadProps) {
  const { t, i18n } = useTranslation()
  const queryClient = useQueryClient()
  const enabled = IS_PREVIEW_BUILD && isPreviewMode() && Boolean(entityKind) && Boolean(entityId)

  const [body, setBody] = useState('')
  const [kind, setKind] = useState<CollaborationEntryDTO['kind']>('comment')
  const [audience, setAudience] = useState<'internal' | 'external'>(defaultAudience)
  const [replyToId, setReplyToId] = useState<string | null>(null)
  const [selectedMentions, setSelectedMentions] = useState<string[]>([])
  const [mentionPickerOpen, setMentionPickerOpen] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  const collabQuery = useQuery({
    queryKey: personalQueryKey('collab', entityKind, entityId),
    queryFn: () => fetchCollaboration(entityKind, entityId),
    enabled,
    staleTime: 0,
  })

  const postMutation = useMutation({
    mutationFn: () =>
      postCollaborationEntry({
        entityKind,
        entityId,
        parentId: replyToId,
        kind: replyToId ? 'reply' : kind,
        audience: collabQuery.data?.is_external ? 'external' : audience,
        body: body.trim(),
        mentionedUserIds: selectedMentions,
      }),
    onSuccess: () => {
      setBody('')
      setReplyToId(null)
      setSelectedMentions([])
      setMentionPickerOpen(false)
      setErrorMsg(null)
      invalidatePersonalQueries(queryClient)
      onPosted?.()
    },
    onError: (err: unknown) => {
      setErrorMsg(err instanceof Error ? err.message : t('common.requestFailed'))
    },
  })

  const resolveMutation = useMutation({
    mutationFn: (entryId: string) => toggleResolveCollaborationEntry(entryId),
    onSuccess: () => {
      invalidatePersonalQueries(queryClient)
    },
  })

  const items = useMemo(() => collabQuery.data?.items ?? [], [collabQuery.data?.items])
  const mentionable = useMemo(() => collabQuery.data?.mentionable ?? [], [collabQuery.data?.mentionable])
  const isExternalUser = collabQuery.data?.is_external ?? false
  const canPost = collabQuery.data?.can_post ?? false

  const groupedThreads = useMemo(() => {
    const roots = items.filter((e) => !e.parentId)
    const byParent = new Map<string, CollaborationEntryDTO[]>()
    for (const e of items) {
      if (!e.parentId) continue
      const list = byParent.get(e.parentId) ?? []
      list.push(e)
      byParent.set(e.parentId, list)
    }
    return roots.map((root) => ({
      root,
      replies: byParent.get(root.id) ?? [],
    }))
  }, [items])

  const formatStamp = (iso: string) => {
    const ymd = iso.slice(0, 10)
    const cal = i18n.language.startsWith('en') ? 'gregorian' : 'jalali'
    const datePart = formatDateForCalendar(ymd, cal, i18n.language, 'short')
    const timePart = formatIsoTimestampInTimezone(iso, 'Asia/Tehran', i18n.language)
    return `${datePart} · ${timePart}`
  }

  const toggleMention = (uid: string, name: string) => {
    setSelectedMentions((prev) => {
      if (prev.includes(uid)) return prev.filter((x) => x !== uid)
      if (!body.includes(`@${name}`)) {
        setBody((cur) => `${cur}${cur && !cur.endsWith(' ') ? ' ' : ''}@${name} `)
      }
      return [...prev, uid]
    })
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!body.trim()) return
    postMutation.mutate()
  }

  const effectiveAudience = isExternalUser || kind === 'internal_note'
    ? kind === 'internal_note' ? 'internal' : 'external'
    : audience

  const renderEntry = (entry: CollaborationEntryDTO, isReply = false) => {
    const isResolved = Boolean(entry.resolvedAt)
    const isInternalNote = entry.kind === 'internal_note' || entry.audience === 'internal'
    return (
      <article
        key={entry.id}
        className={`fp-collab-entry ${isReply ? 'is-reply' : ''} ${isResolved ? 'is-resolved' : ''} ${entry.kind === 'internal_note' ? 'is-internal-note' : ''}`}
      >
        <div className="fp-collab-entry-head">
          <div className="fp-collab-author-line">
            <strong className="fp-collab-author">{entry.authorName}</strong>
            <span className="fp-collab-kind">
              {t(`personal.collab.kinds.${entry.kind}`, { defaultValue: entry.kind })}
            </span>
            {!isExternalUser && (
              <span className={`fp-collab-visibility ${entry.audience === 'external' ? 'is-external' : 'is-internal'}`}>
                {entry.audience === 'internal' ? (
                  <>
                    <Lock size={11} aria-hidden="true" />
                    <span>{t('personal.collab.internal')}</span>
                  </>
                ) : (
                  <span>{t('personal.collab.external')}</span>
                )}
              </span>
            )}
            {entry.editedAt && (
              <span className="fp-collab-edited">{t('personal.collab.edited')}</span>
            )}
          </div>
          <time className="fp-collab-time" dateTime={entry.createdAt}>
            {formatStamp(entry.createdAt)}
          </time>
        </div>

        <p className="fp-collab-body">{entry.body}</p>

        <div className="fp-collab-entry-actions">
          {!isReply && canPost && (
            <button
              type="button"
              className="fp-inline-action"
              onClick={() => setReplyToId(replyToId === entry.id ? null : entry.id)}
            >
              <Reply size={12} aria-hidden="true" />
              <span>{t('personal.collab.reply')}</span>
            </button>
          )}
          {!isReply && !isExternalUser && canPost && (entry.kind === 'question' || entry.kind === 'correction_request' || isInternalNote) && (
            <button
              type="button"
              className="fp-inline-action"
              onClick={() => resolveMutation.mutate(entry.id)}
              disabled={resolveMutation.isPending}
            >
              <CheckCircle2 size={12} aria-hidden="true" />
              <span>{isResolved ? t('personal.collab.reopen') : t('personal.collab.markResolved')}</span>
            </button>
          )}
          {isResolved && (
            <span className="fp-collab-resolved-mark">{t('personal.collab.resolved')}</span>
          )}
        </div>
      </article>
    )
  }

  if (!enabled) return null

  return (
    <section className={`fp-collab ${compact ? 'is-compact' : ''}`} aria-label={t('personal.collab.title')}>
      <header className="fp-collab-header">
        <div className="fp-collab-title-wrap">
          <MessageSquare size={15} aria-hidden="true" />
          <h3>{t('personal.collab.title')}</h3>
        </div>
        <span className="fp-muted-count">{items.length}</span>
      </header>

      {collabQuery.isLoading ? (
        <p className="fp-muted-line">{t('common.loading')}</p>
      ) : groupedThreads.length === 0 ? (
        <EmptyPlate
          className="fp-collab-empty"
          title={t('personal.collab.emptyTitle')}
          description={t('personal.collab.emptyBody')}
        />
      ) : (
        <div className="fp-collab-list">
          {groupedThreads.map(({ root, replies }) => (
            <div key={root.id} className="fp-collab-thread">
              {renderEntry(root)}
              {replies.length > 0 && (
                <div className="fp-collab-replies">
                  {replies.map((r) => renderEntry(r, true))}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {canPost && (
        <form className="fp-collab-form" onSubmit={handleSubmit}>
          {replyToId && (
            <div className="fp-collab-replying-bar">
              <span>{t('personal.collab.replyingTo')}</span>
              <button type="button" className="fp-inline-action" onClick={() => setReplyToId(null)}>
                {t('common.cancel')}
              </button>
            </div>
          )}

          {!isExternalUser && !replyToId && (
            <div className="fp-collab-controls">
              <select
                aria-label={t('personal.collab.kindLabel')}
                value={kind}
                onChange={(e) => {
                  const next = e.target.value as CollaborationEntryDTO['kind']
                  setKind(next)
                  if (next === 'internal_note') setAudience('internal')
                }}
              >
                <option value="comment">{t('personal.collab.kinds.comment')}</option>
                <option value="question">{t('personal.collab.kinds.question')}</option>
                <option value="internal_note">{t('personal.collab.kinds.internal_note')}</option>
                <option value="correction_request">{t('personal.collab.kinds.correction_request')}</option>
                <option value="resolution">{t('personal.collab.kinds.resolution')}</option>
              </select>

              {allowExternalToggle && kind !== 'internal_note' && (
                <div className="fp-segmented-mini" role="group" aria-label={t('personal.collab.audienceLabel')}>
                  <button
                    type="button"
                    className={effectiveAudience === 'internal' ? 'is-active' : ''}
                    onClick={() => setAudience('internal')}
                  >
                    <Lock size={11} aria-hidden="true" />
                    <span>{t('personal.collab.internal')}</span>
                  </button>
                  <button
                    type="button"
                    className={effectiveAudience === 'external' ? 'is-active' : ''}
                    onClick={() => setAudience('external')}
                  >
                    <span>{t('personal.collab.external')}</span>
                  </button>
                </div>
              )}
            </div>
          )}

          <textarea
            value={body}
            onChange={(e) => setBody(e.target.value)}
            placeholder={
              effectiveAudience === 'external'
                ? t('personal.collab.placeholderExternal')
                : t('personal.collab.placeholderInternal')
            }
            rows={compact ? 2 : 3}
            aria-label={t('personal.collab.bodyLabel')}
          />

          {errorMsg && <p className="fp-form-error" role="alert">{errorMsg}</p>}

          <div className="fp-collab-form-foot">
            <div className="fp-collab-foot-left">
              {!isExternalUser && mentionable.length > 0 && (
                <div className="fp-mention-wrap">
                  <button
                    type="button"
                    className="fp-inline-action"
                    onClick={() => setMentionPickerOpen((v) => !v)}
                    aria-expanded={mentionPickerOpen}
                  >
                    <AtSign size={13} aria-hidden="true" />
                    <span>{t('personal.collab.mention')}</span>
                  </button>
                  {mentionPickerOpen && (
                    <div className="fp-mention-popover" role="listbox" aria-label={t('personal.collab.mention')}>
                      {mentionable.map((u) => {
                        const active = selectedMentions.includes(u.id)
                        return (
                          <button
                            key={u.id}
                            type="button"
                            role="option"
                            aria-selected={active}
                            className={`fp-mention-option ${active ? 'is-active' : ''}`}
                            onClick={() => toggleMention(u.id, u.displayName)}
                          >
                            <strong>{u.displayName}</strong>
                            <span>{u.title}</span>
                          </button>
                        )
                      })}
                    </div>
                  )}
                </div>
              )}
              {!isExternalUser && effectiveAudience === 'external' && (
                <span className="fp-visibility-hint">{t('personal.collab.externalHint')}</span>
              )}
            </div>

            <Button type="submit" size="sm" disabled={!body.trim() || postMutation.isPending}>
              <Send size={13} aria-hidden="true" />
              <span>{t('personal.collab.send')}</span>
            </Button>
          </div>
        </form>
      )}
    </section>
  )
}
