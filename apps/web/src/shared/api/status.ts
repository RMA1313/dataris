import type { components } from '../../api/schema'
import { apiRequest, isRecord } from './http'

export type SystemStatus = components['schemas']['SystemStatusResponse']

function isSystemStatus(value: unknown): value is SystemStatus {
  return (
    isRecord(value) &&
    isRecord(value.application) &&
    isRecord(value.engine) &&
    isRecord(value.database) &&
    isRecord(value.capabilities)
  )
}

export async function fetchSystemStatus(signal?: AbortSignal): Promise<SystemStatus> {
  return apiRequest<SystemStatus>('/status', {
    signal,
    validate: isSystemStatus,
  })
}

