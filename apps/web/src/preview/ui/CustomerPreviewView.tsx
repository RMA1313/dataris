import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import type { ExternalCustomerPortalView } from '../domain/types'

async function fetchPortalView(): Promise<ExternalCustomerPortalView> {
  const res = await fetch('/api/v1/_preview/portal', { credentials: 'same-origin' })
  if (!res.ok) throw new Error('portal_unavailable')
  return (await res.json()) as ExternalCustomerPortalView
}

export default function CustomerPreviewView() {
  const { t } = useTranslation()
  const portalQuery = useQuery({
    queryKey: ['_preview', 'portal'],
    queryFn: fetchPortalView,
    staleTime: 0,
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

  return (
    <section className="customer-portal-preview" aria-label={t('preview.control.portalTitle')}>
      <header className="customer-portal-header">
        <p className="customer-portal-eyebrow">{t('preview.control.portalTitle')}</p>
        <h1>{portal.customerOrgName}</h1>
        <p className="customer-portal-muted">
          {`${portal.contactName} — ${portal.contactTitle}. ${t('preview.control.portalIntro')}`}
        </p>
        <p className="customer-portal-note">{t('preview.control.portalSwitchBack')}</p>
      </header>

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
                <small>{m.createdAt.slice(0, 10)}</small>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}
