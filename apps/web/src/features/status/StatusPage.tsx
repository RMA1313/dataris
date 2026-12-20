import { Activity, Check, CircleAlert, Database, RefreshCw, Server, Terminal } from 'lucide-react'
import { useSystemStatus } from '../../shared/api/useSystemStatus'
import { Button } from '../../shared/ui/Button'
import { Card } from '../../shared/ui/Card'
import { useTranslation } from 'react-i18next'

export function StatusPage() {
  const { t } = useTranslation()
  const status = useSystemStatus()

  if (status.isPending) {
    return (
      <section aria-labelledby="overview-title" className="page-stack">
        <PageHeading />
        <div className="loading-panel" role="status" aria-live="polite">
          <span className="spinner" aria-hidden="true" />
          <div><strong>{t('status.connecting')}</strong><span>{t('status.reading')}</span></div>
        </div>
        <div className="skeleton-grid" aria-hidden="true"><i /><i /><i /></div>
      </section>
    )
  }

  if (status.isError && !status.data) {
    return (
      <section aria-labelledby="overview-title" className="page-stack">
        <PageHeading />
        <div className="notice notice-error" role="alert">
          <CircleAlert size={19} aria-hidden="true" />
          <div className="notice-copy">
            <strong>{t('status.apiUnavailable')}</strong>
            <span>{t('status.apiHelp')}</span>
          </div>
          <Button variant="secondary" size="sm" className="button-secondary" onClick={() => void status.refetch()}>
            <RefreshCw size={15} aria-hidden="true" /> {t('status.retry')}
          </Button>
        </div>
      </section>
    )
  }

  const data = status.data!
  const online = data.application.status === 'available'
  const databaseReady = data.database.status === 'ready'

  return (
    <section aria-labelledby="overview-title" className="page-stack">
      <PageHeading />
      {status.isError && (
        <div className="notice notice-warning" role="status">
          <CircleAlert size={18} aria-hidden="true" />
          <span>{t('status.refreshFailed')}</span>
          <Button variant="link" size="sm" className="text-button" onClick={() => void status.refetch()}>{t('common.retry')}</Button>
        </div>
      )}

      <div className="overview-intro">
        <div>
          <div className={`status-label ${online ? 'is-healthy' : 'is-degraded'}`}>
            <span className="status-dot" />{online ? t('status.services') : t('status.degraded')}
          </div>
          <h2 id="overview-title">{t('status.overview')}</h2>
          <p>{t('status.summary')}</p>
        </div>
        <div className="updated-time">
          <span className="live-mark" />{t('status.live')}
          <span className="updated-separator">·</span>
          <span>{status.isFetching ? t('status.refreshing') : t('status.autoRefresh')}</span>
        </div>
      </div>

      <div className="status-grid" aria-label="Service status">
        <StatusCard icon={<Activity />} label={t('status.application')} value={online ? t('status.available') : t('status.degraded')} detail={`Dataris ${data.application.version}`} healthy={online} />
        <StatusCard icon={<Terminal />} label={t('status.engine')} value={data.engine.version} detail={`Runtime ${data.engine.runtime}`} healthy />
        <StatusCard icon={<Database />} label={t('status.database')} value={databaseReady ? t('status.ready') : t('status.apiUnavailable')} detail={databaseReady ? t('status.connectionPassed') : t('status.connectionFailed')} healthy={databaseReady} />
      </div>

      <div className="lower-grid">
        <Card className="panel capability-panel" aria-labelledby="capabilities-title">
          <div className="panel-heading">
            <div className="panel-icon"><Server size={17} /></div>
            <div><h3 id="capabilities-title">{t('status.capabilities')}</h3><p>{t('status.boundary')}</p></div>
          </div>
          <ul className="capability-list">
            <Capability label={t('status.identityProvider')} detail={data.capabilities.identity_provider === 'configuration_required' ? t('status.configurationRequired') : t('status.configured')} />
            <Capability label={t('status.projectDataApi')} detail={data.capabilities.project_data_api ? t('status.available') : t('status.notExposed')} />
            <Capability label={t('status.registryApi')} detail={data.capabilities.registry_api ? t('status.available') : t('status.notExposed')} />
          </ul>
        </Card>
        <Card className="panel boundary-panel" aria-labelledby="boundary-title">
          <div className="boundary-heading"><span className="boundary-mark" /><span>{t('status.boundaryLabel')}</span></div>
          <h3 id="boundary-title">{t('status.instanceOnly')}</h3>
          <p>{t('status.boundaryCopy')}</p>
        </Card>
      </div>
    </section>
  )
}

function PageHeading() {
  const { t } = useTranslation()
  return <div className="page-heading"><div className="breadcrumbs"><span>{t('common.workbench')}</span><span aria-hidden="true">/</span><strong>{t('navigation.overview')}</strong></div></div>
}

function Capability({ label, detail }: { label: string; detail: string }) {
  return <li><Check size={15} className="text-accent" aria-hidden="true" /><span>{label} <span className="capability-detail">· {detail}</span></span></li>
}

interface StatusCardProps {
  icon: React.ReactNode
  label: string
  value: string
  detail: string
  healthy: boolean
}

function StatusCard({ icon, label, value, detail, healthy }: StatusCardProps) {
  const { t } = useTranslation()
  return (
    <article className="status-card">
      <div className="status-card-top"><span className="service-icon">{icon}</span><span className={`service-state ${healthy ? 'is-healthy' : 'is-degraded'}`}><span className="status-dot" />{healthy ? t('status.healthy') : t('status.attention')}</span></div>
      <span className="service-label">{label}</span>
      <strong className="service-value">{value}</strong>
      <span className="service-detail">{detail}</span>
    </article>
  )
}
