export interface SystemStatus {
  application: {
    status: 'available' | 'degraded'
    version: string
  }
  engine: {
    version: string
    runtime: string
  }
  database: {
    status: 'ready' | 'unavailable'
  }
  capabilities: {
    identity_provider: 'configuration_required' | 'configured'
    project_data_api: boolean
    registry_api: boolean
  }
}

export async function fetchSystemStatus(signal?: AbortSignal): Promise<SystemStatus> {
  const response = await fetch('/api/v1/status', {
    headers: { Accept: 'application/json' },
    signal,
  })
  if (!response.ok) {
    throw new Error(`Status request failed (${response.status})`)
  }
  return (await response.json()) as SystemStatus
}
