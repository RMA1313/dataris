import { apiRequest, isItemsEnvelope } from '../../shared/api/http'

export type PipelineCapabilities = {
  nodes: Record<string, unknown> | unknown[]
  limits?: { nodes?: number; edges?: number }
  planning_side_effects?: boolean
}

export type PipelineRecord = {
  id: string
  workspace_id?: string
  project_id?: string
  name: string
  description?: string
  revision?: number
  current_revision?: number
  created_at?: string | null
  [key: string]: unknown
}

export type PipelineRun = {
  id?: string
  run_id?: string
  pipeline_id?: string
  pipeline_revision?: number
  status?: string
  created_at?: string | null
  updated_at?: string | null
  [key: string]: unknown
}

export function pipelinesPrefix(workspaceId: string, projectId: string) {
  return `/workspaces/${workspaceId}/projects/${projectId}`
}

export function listPipelines(workspaceId: string, projectId: string) {
  return apiRequest<{ items: PipelineRecord[] }>(`${pipelinesPrefix(workspaceId, projectId)}/pipelines`, {
    validate: isItemsEnvelope,
  })
}

export function listPipelineRuns(workspaceId: string, projectId: string) {
  return apiRequest<{ items: PipelineRun[] }>(`${pipelinesPrefix(workspaceId, projectId)}/pipeline-runs`, {
    validate: isItemsEnvelope,
  })
}

export function getPipelineCapabilities(workspaceId: string, projectId: string) {
  return apiRequest<PipelineCapabilities>(`${pipelinesPrefix(workspaceId, projectId)}/pipelines/capabilities`)
}
