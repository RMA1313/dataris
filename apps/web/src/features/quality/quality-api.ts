import { apiRequest, isItemsEnvelope } from '../../shared/api/http'

export type QualityCapability = {
  id: string
  available: boolean
  scope?: string
  description?: string
  [key: string]: unknown
}

export type QualityRule = {
  id: string
  name: string
  description?: string
  current_revision?: number
  revision?: number
  enabled?: boolean
  rule_type?: string
  scope?: 'column' | 'dataset'
  column_name?: string | null
  severity?: 'info' | 'warning' | 'error' | 'critical'
  archived_at?: string | null
  [key: string]: unknown
}

export type QualityRuleSet = {
  id: string
  name: string
  description?: string
  current_revision?: number
  revision?: number
  enabled?: boolean
  archived_at?: string | null
  [key: string]: unknown
}

export type QualityEvaluation = {
  id: string
  asset_id?: string
  rule_set_id?: string
  rule_set_revision?: number
  status?: string
  outcome?: string
  created_at?: string | null
  [key: string]: unknown
}

export type QualityEvaluationDetail = {
  evaluation: Record<string, unknown>
  results: Record<string, unknown>[]
}

export type AcceptanceEligibility = {
  eligible: boolean
  reasons: string[]
  automatic_decision: boolean
}

export type AcceptanceDecision = {
  id: string
  asset_id?: string
  evaluation_id?: string
  decision?: string
  policy_ref?: string
  policy_revision?: string
  reason?: string
  created_at?: string | null
  [key: string]: unknown
}

export function qualityPrefix(workspaceId: string, projectId: string) {
  return `/workspaces/${workspaceId}/projects/${projectId}/quality`
}

export function listQualityCapabilities(workspaceId: string, projectId: string) {
  return apiRequest<{ items: QualityCapability[] }>(`${qualityPrefix(workspaceId, projectId)}/capabilities`, {
    validate: isItemsEnvelope,
  })
}

export function listQualityRules(workspaceId: string, projectId: string) {
  return apiRequest<{ items: QualityRule[] }>(`${qualityPrefix(workspaceId, projectId)}/rules`, {
    validate: isItemsEnvelope,
  })
}

export function listQualityRuleSets(workspaceId: string, projectId: string) {
  return apiRequest<{ items: QualityRuleSet[] }>(`${qualityPrefix(workspaceId, projectId)}/rule-sets`, {
    validate: isItemsEnvelope,
  })
}

export function listQualityEvaluations(workspaceId: string, projectId: string) {
  return apiRequest<{ items: QualityEvaluation[] }>(`${qualityPrefix(workspaceId, projectId)}/evaluations`, {
    validate: isItemsEnvelope,
  })
}

export function listAcceptanceDecisions(workspaceId: string, projectId: string) {
  return apiRequest<{ items: AcceptanceDecision[] }>(`${qualityPrefix(workspaceId, projectId)}/acceptance-decisions`, {
    validate: isItemsEnvelope,
  })
}
