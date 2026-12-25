import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, RotateCcw, XCircle } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import type { ExternalCustomerPortalView } from '../domain/types'
import { CollaborationThread } from '../../features/personal/CollaborationThread'
import {
  fetchDailySnapshot,
  invalidatePersonalQueries,
  personalQueryKey,
  postDecisionAction,
} from '../../features/personal/personal-api'
import { Button } from '../../shared/ui/Button'
import { formatDateForCalendar } from '../../shared/calendar/jalali'

async function fetchPortalView(): Promise<ExternalCustomerPortalView> {
  const res = await fetch('/api/v1/_preview/portal', { credentials: 'same-origin' })
  if (!res.ok) throw new Error('portal_unavailable')
  return (await res.json()) as ExternalCustomerPortalView
}

export default function CustomerPreviewView() {
  const { t, i18n } = useTranslation()
  const queryClient = useQueryClient()
  const [notesByDecision, setNotesByDecision] = useState<Record<string, string>>({})
  const [errorByDecision, setErrorByDecision] = useState<Record<string, string>>({})
  const [feedback, setFeedback] = useState<string | null>(null)

  const portalQuery = useQuery({
    queryKey: ['_preview', 'portal'],
    queryFn: fetchPortalView,
    staleTime: 0,
  })

  const dailyQuery = useQuery({
    queryKey: personalQueryKey('daily', 'external-e07'),
    queryFn: () => fetchDailySnapshot('E07'),
    staleTime: 0,
  })

  const decideMutation = useMutation({
    mutationFn: (payload: {
      id: string
      action: 'approved' | 'rejected' | 'correction_requested'
      note: string
    }) => postDecisionAction(payload.id, payload.action, payload.note),
    onSuccess: () => {
      invalidatePersonalQueries(queryClient)
      void queryClient.invalidateQueries({ queryKey: ['_preview', 'portal'] })
      setFeedback(t('personal.decisions.saved'))
    },
    onError: (err: unknown, vars) => {
      setErrorByDecision((prev) => ({
        ...prev,
        [vars.id]: err instanceof Error ? err.message : t('common.requestFailed'),
      }))
    },
  })

  if (portalQuery.isLoading) {
    return (
      <section className="customer-portal-preview">
        <p className="customer-portal-muted">{t('preview.control.portalTitle')}…</p>
      </section>
    )
  }

  const portal = portalQuery.data
  if (!portal) {
    return (
      <section className="customer-portal-preview">
        <p className="customer-portal-muted">{t('preview.control.portalEmpty')}</p>
      </section>
    )
  }

  const cal = i18n.language.startsWith('en') ? 'gregorian' : 'jalali'
  const customerDecisions = dailyQuery.data?.customer?.pendingDecisions ?? []
  const primaryProjectId = portal.projects[0]?.id ?? null

  const triggerDecision = (
    id: string,
    action: 'approved' | 'rejected' | 'correction_requested',
  ) => {
    const note = (notesByDecision[id] ?? '').trim()
    if ((action === 'rejected' || action === 'correction_requested') && !note) {
      setErrorByDecision((prev) => ({
        ...prev,
        [id]: t('personal.decisions.explanationRequired'),
      }))
      return
    }
    setErrorByDecision((prev) => ({ ...prev, [id]: '' }))
    decideMutation.mutate({ id, action, note })
  }

  return (
    <section className="customer-portal-preview" aria-label={t('preview.control.portalTitle')}>
      <header className="customer-portal-header">
        <p className="customer-portal-eyebrow">{t('personal.customer.eyebrow')}</p>
        <h1>{portal.customerOrgName}</h1>
        <p className="customer-portal-muted">
          {`${portal.contactName} — ${portal.contactTitle}. ${t('preview.control.portalIntro')}`}
        </p>
        <p className="customer-portal-note">{t('preview.control.portalSwitchBack')}</p>
      </header>

      {feedback && (
        <div className="fp-callout is-info" role="status">
          <CheckCircle2 size={15} aria-hidden="true" />
          <span>{feedback}</span>
        </div>
      )}

      {/* Restricted E07 pending acceptance / approval decisions */}
      {customerDecisions.length > 0 && (
        <div className="customer-portal-section">
          <h2>{t('personal.customer.pendingDecisions')}</h2>
          <div className="fp-customer-decisions">
            {customerDecisions.map((d) => (
              <article key={d.id} className="fp-decision-box">
                <div className="fp-detail-eyebrow">
                  <span>{t(`personal.decisions.kinds.${d.kind}`, { defaultValue: d.kind })}</span>
                  {d.dueAt && (
                    <>
                      <span className="fp-meta-sep">·</span>
                      <span>{formatDateForCalendar(d.dueAt.slice(0, 10), cal, i18n.language, 'short')}</span>
                    </>
                  )}
                </div>
                <h3>{d.title}</h3>
                <p className="fp-muted-line">{d.contextSummary}</p>
                <label className="fp-field-label">
                  <span>{t('personal.decisions.noteLabel')}</span>
                  <textarea
                    rows={2}
                    value={notesByDecision[d.id] ?? ''}
                    onChange={(e) =>
                      setNotesByDecision((prev) => ({ ...prev, [d.id]: e.target.value }))
                    }
                    placeholder={t('personal.decisions.notePlaceholder')}
                  />
                </label>
                {errorByDecision[d.id] && (
                  <p className="fp-form-error" role="alert">{errorByDecision[d.id]}</p>
                )}
                <div className="fp-action-row">
                  <Button
                    size="sm"
                    type="button"
                    disabled={decideMutation.isPending}
                    onClick={() => triggerDecision(d.id, 'approved')}
                  >
                    <CheckCircle2 size={13} aria-hidden="true" />
                    <span>{t('personal.decisions.actions.approve')}</span>
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    type="button"
                    disabled={decideMutation.isPending}
                    onClick={() => triggerDecision(d.id, 'correction_requested')}
                  >
                    <RotateCcw size={13} aria-hidden="true" />
                    <span>{t('personal.decisions.actions.requestCorrection')}</span>
                  </Button>
                  <Button
                    variant="destructive"
                    size="sm"
                    type="button"
                    disabled={decideMutation.isPending}
                    onClick={() => triggerDecision(d.id, 'rejected')}
                  >
                    <XCircle size={13} aria-hidden="true" />
                    <span>{t('personal.decisions.actions.reject')}</span>
                  </Button>
                </div>
              </article>
            ))}
          </div>
        </div>
      )}

      <div className="customer-portal-section">
        <h2>{t('preview.control.portalProjects')}</h2>
        {portal.projects.length === 0 ? (
          <p className="customer-portal-muted">{t('preview.control.portalEmpty')}</p>
        ) : (
          <ul className="customer-portal-list">
            {portal.projects.map((p) => (
              <li key={p.id}>
                <strong>{p.name}</strong>
                <span>{p.description}</span>
                <small>{`${p.phase} · ${p.scheduleStatus} · ${p.acceptanceStatus}`}</small>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="customer-portal-section">
        <h2>{t('preview.control.portalRequests')}</h2>
        {portal.requests.length === 0 ? (
          <p className="customer-portal-muted">{t('preview.control.portalEmpty')}</p>
        ) : (
          <ul className="customer-portal-list">
            {portal.requests.map((r) => (
              <li key={r.id}>
                <strong>{r.title}</strong>
                <span>{r.resolutionSummary}</span>
                <small>{r.operationalStatus}</small>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="customer-portal-section">
        <h2>{t('preview.control.portalProducts')}</h2>
        {portal.products.length === 0 ? (
          <p className="customer-portal-muted">{t('preview.control.portalEmpty')}</p>
        ) : (
          <ul className="customer-portal-list">
            {portal.products.map((p) => (
              <li key={p.id}>
                <strong>{p.name}</strong>
                <span>{`${p.versionLabel} · ${p.formats.join(', ')}`}</span>
                <small>{p.status}</small>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="customer-portal-section">
        <h2>{t('preview.control.portalDeliveries')}</h2>
        {portal.deliveries.length === 0 ? (
          <p className="customer-portal-muted">{t('preview.control.portalEmpty')}</p>
        ) : (
          <ul className="customer-portal-list">
            {portal.deliveries.map((d) => (
              <li key={d.id}>
                <strong>{d.title}</strong>
                {d.feedbackNote && <span>{d.feedbackNote}</span>}
                <small>{`${d.status} · ${d.acceptanceDecision}`}</small>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="customer-portal-section">
        <h2>{t('preview.control.portalMessages')}</h2>
        {portal.messages.length === 0 ? (
          <p className="customer-portal-muted">{t('preview.control.portalEmpty')}</p>
        ) : (
          <ul className="customer-portal-list">
            {portal.messages.map((m) => (
              <li key={m.id}>
                <strong>{m.authorName}</strong>
                <span>{m.body}</span>
                <small>{formatDateForCalendar(m.createdAt.slice(0, 10), cal, i18n.language, 'short')}</small>
              </li>
            ))}
          </ul>
        )}
      </div>

      {primaryProjectId && (
        <div className="customer-portal-section">
          <CollaborationThread
            entityKind="project"
            entityId={primaryProjectId}
            allowExternalToggle={false}
            defaultAudience="external"
            compact
          />
        </div>
      )}
    </section>
  )
}
