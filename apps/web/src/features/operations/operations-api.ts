export type Operation = {
  operation_id: string
  project_id: string
  type: string
  status: string
  cancellation_requested: boolean
  cancellation_requested_at: string | null
  status_label: string
  status_label_key: string
  attempt: number
  created_at: string
  updated_at: string
  dispatch_handed_off_at: string | null
  execution_started_at: string | null
  execution_completed_at: string | null
  airflow_run_id: string
  execution_id: string | null
  result: Record<string, unknown> | null
  output_asset_ids: string[]
  failure: Record<string, unknown>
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
  progress: Record<string, unknown> | null
  progress_known: boolean
  checkpoint_available: boolean
  checkpoint_eligible: boolean
  recovery_eligible: boolean
  available_actions: string[]
  retry_available?: boolean
  quota_reservation_state: string | null
  resume_eligible: boolean
  restart_reason: string | null
}

export type OperationPage = { items: Operation[]; limit: number; offset: number; has_more: boolean }

export class OperationApiError extends Error {
  constructor(readonly status: number, message: string) { super(message); this.name = 'OperationApiError' }
}

export async function operationApi<T>(path: string, init?: RequestInit): Promise<T> {
  const csrf = document.cookie.split('; ').find((part) => part.startsWith('dataris_csrf='))?.split('=').slice(1).join('=')
  const response = await fetch(`/api/v1${path}`, {
    credentials: 'same-origin',
    ...init,
    headers: {
      Accept: 'application/json',
      ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
      ...(csrf && init?.method && init.method !== 'GET' ? { 'X-CSRF-Token': decodeURIComponent(csrf) } : {}),
      ...init?.headers,
    },
  })
  if (!response.ok) {
    const messages: Record<number, string> = {
      401: i18n.language.startsWith('fa') ? 'نشست شما منقضی شده است. برای ادامه دوباره وارد شوید.' : 'Your session has expired. Sign in again to continue.',
      403: i18n.language.startsWith('fa') ? 'اجازه انجام این کنش عملیاتی را ندارید.' : 'You do not have permission for this operation action.',
      404: i18n.language.startsWith('fa') ? 'این پروژه یا عملیات در دسترس نیست.' : 'This project or operation is unavailable.',
      409: i18n.language.startsWith('fa') ? 'عملیات هنگام مشاهده شما تغییر کرده است. وضعیت فعلی دوباره بارگیری شد.' : 'The operation changed while you were viewing it. Its current state has been refreshed.',
    }
    throw new OperationApiError(response.status, messages[response.status] ?? 'The operation request could not be completed. Try again.')
  }
  return response.json() as Promise<T>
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
import i18n from '../../shared/i18n'
