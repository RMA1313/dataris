import type { components } from '../../api/schema'
import { apiRequest, isPaginatedEnvelope, isRecord, type ApiRequestInit } from '../../shared/api/http'
import i18n from '../../shared/i18n'

type OpenApiOperationItem = components['schemas']['OperationItem']
type OpenApiOperationList = components['schemas']['OperationList']

export type Operation = Omit<OpenApiOperationItem, 'current_checkpoint' | 'attempt_history'> & {
  current_checkpoint: {
    attempt: number
    stage: string
    execution_id: string
    committed_progress: Record<string, unknown>
    verified_outputs: { asset_id: string; sha256?: string; byte_size?: number }[]
    resume_eligible: boolean
    checkpointed_at: string
  } | null
  attempt_history: { attempt: number; stage?: string; execution_id?: string; checkpointed_at?: string; checkpoint?: null }[]
  retry_available?: boolean
}

export type OperationPage = Omit<OpenApiOperationList, 'items'> & { items: Operation[] }

export class OperationApiError extends Error {
  constructor(readonly status: number, message: string) {
    super(message)
    this.name = 'OperationApiError'
  }
}

export function isOperation(value: unknown): value is Operation {
  return (
    isRecord(value) &&
    typeof value.operation_id === 'string' &&
    typeof value.type === 'string' &&
    typeof value.status === 'string' &&
    Array.isArray(value.output_asset_ids) &&
    isRecord(value.failure) &&
    Array.isArray(value.available_actions)
  )
}

export function isOperationList(value: unknown): value is OperationPage {
  return isPaginatedEnvelope(value, isOperation)
}

export async function operationApi<T>(
  path: string,
  init?: ApiRequestInit,
): Promise<T> {
  const statusMessages: Partial<Record<number, string>> = {
    403: i18n.t('operations.forbidden'),
    404: i18n.t('operations.notFound'),
    409: i18n.t('operations.conflict'),
    500: i18n.t('operations.requestFailed'),
    502: i18n.t('operations.requestFailed'),
    503: i18n.t('operations.requestFailed'),
    504: i18n.t('operations.requestFailed'),
    ...init?.statusMessages,
  }
  return apiRequest<T>(path, { ...init, statusMessages }).catch((error: unknown) => {
    if (error && typeof error === 'object' && 'status' in error && typeof error.status === 'number' && error instanceof Error) {
      throw new OperationApiError(error.status, error.message)
    }
    throw error
  })
}

export function operationPrefix(workspaceId: string, projectId: string) {
  return `/workspaces/${workspaceId}/projects/${projectId}/operations`
}

export function isActiveOperation(status: string) {
  return status === 'queued' || status === 'running'
}

export function actionPath(action: 'retry' | 'recover') {
  return action === 'retry' ? 'retry' : 'recover'
}

