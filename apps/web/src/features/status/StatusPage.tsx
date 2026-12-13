import { Activity, Check, CircleAlert, Database, RefreshCw, Server, Terminal } from 'lucide-react'
import { useSystemStatus } from '../../shared/api/useSystemStatus'
import { Button } from '../../shared/ui/Button'
import { Card } from '../../shared/ui/Card'

export function StatusPage() {
  const status = useSystemStatus()

  if (status.isPending) {
    return (
      <section aria-labelledby="overview-title" className="page-stack">
        <PageHeading />
        <div className="loading-panel" role="status" aria-live="polite">
          <span className="spinner" aria-hidden="true" />
          <div><strong>Connecting to Dataris</strong><span>Reading live service status…</span></div>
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
            <strong>Application API is unavailable</strong>
            <span>Check that the Dataris API is running. This page will reconnect automatically.</span>
          </div>
          <Button variant="secondary" size="sm" className="button-secondary" onClick={() => void status.refetch()}>
            <RefreshCw size={15} aria-hidden="true" /> Try again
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
          <span>Live refresh failed. Showing the last successful status while reconnecting.</span>
          <Button variant="link" size="sm" className="text-button" onClick={() => void status.refetch()}>Retry</Button>
        </div>
      )}

      <div className="overview-intro">
        <div>
          <div className={`status-label ${online ? 'is-healthy' : 'is-degraded'}`}>
            <span className="status-dot" />{online ? 'Services operational' : 'Service degraded'}
          </div>
          <h2 id="overview-title">System overview</h2>
          <p>Live application and runtime readiness for this Dataris instance.</p>
        </div>
        <div className="updated-time">
          <span className="live-mark" />Live status
          <span className="updated-separator">·</span>
          <span>{status.isFetching ? 'Refreshing' : 'Auto refresh 15s'}</span>
        </div>
      </div>

      <div className="status-grid" aria-label="Service status">
        <StatusCard icon={<Activity />} label="Application" value={online ? 'Available' : 'Degraded'} detail={`Dataris ${data.application.version}`} healthy={online} />
        <StatusCard icon={<Terminal />} label="Engineering engine" value={data.engine.version} detail={`Runtime ${data.engine.runtime}`} healthy />
        <StatusCard icon={<Database />} label="Database readiness" value={databaseReady ? 'Ready' : 'Unavailable'} detail={databaseReady ? 'Connection check passed' : 'Connection check failed'} healthy={databaseReady} />
      </div>

      <div className="lower-grid">
        <Card className="panel capability-panel" aria-labelledby="capabilities-title">
          <div className="panel-heading">
            <div className="panel-icon"><Server size={17} /></div>
            <div><h3 id="capabilities-title">Application capabilities</h3><p>Available at this boundary</p></div>
          </div>
          <ul className="capability-list">
            <Capability label="Identity provider" detail={data.capabilities.identity_provider === 'configuration_required' ? 'Configuration required' : 'Configured'} />
            <Capability label="Project data API" detail={data.capabilities.project_data_api ? 'Available' : 'Not exposed'} />
            <Capability label="Registry API" detail={data.capabilities.registry_api ? 'Available' : 'Not exposed'} />
          </ul>
        </Card>
        <Card className="panel boundary-panel" aria-labelledby="boundary-title">
          <div className="boundary-heading"><span className="boundary-mark" /><span>ACCESS BOUNDARY</span></div>
          <h3 id="boundary-title">Instance status only</h3>
          <p>Catalog records and project data remain protected until identity and authorization are enabled.</p>
        </Card>
      </div>
    </section>
  )
}

function PageHeading() {
  return <div className="page-heading"><div className="breadcrumbs"><span>Workbench</span><span aria-hidden="true">/</span><strong>Overview</strong></div></div>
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
  return (
    <article className="status-card">
      <div className="status-card-top"><span className="service-icon">{icon}</span><span className={`service-state ${healthy ? 'is-healthy' : 'is-degraded'}`}><span className="status-dot" />{healthy ? 'Healthy' : 'Needs attention'}</span></div>
      <span className="service-label">{label}</span>
      <strong className="service-value">{value}</strong>
      <span className="service-detail">{detail}</span>
    </article>
  )
}
