import type { components } from '../../api/schema'
import { apiRequest, type ApiRequestInit } from '../../shared/api/http'

type OpenApiRecipeResponse = components['schemas']['RecipeResponse']

export type Step = { source: string; name: string; type: 'string' | 'boolean' | 'int64' | 'float64' | 'decimal' | 'date' | 'timestamp'; trim_whitespace?: boolean; null_values?: string[]; format?: string; decimal_precision?: number; decimal_scale?: number; enabled: boolean; semantic?: { rule_id: string; rule_version: string; authority: string; provenance: string; unmapped?: 'error' | 'preserve' | 'reject'; mappings?: { source: string; target: string; concept_id?: string; match_type: 'exact' | 'approximate' }[]; source_unit?: string; target_unit?: string } }
export type AlignmentRule = { rule_id: string; method: 'identifier' | 'label' | 'alias' | 'crosswalk' | 'composite'; source_columns: string[]; reference_index: number; reference_key_columns?: string[]; output_column: string; outcome_column?: string; scope?: string }
export type Reference = { asset_id: string; version: string; namespace: string; id_column: string; label_column: string; key_columns?: string[]; aliases_column?: string; mapping_predicate_column?: string }
export type Configuration = { contract_version: '1.0'; kind: 'silver_transformation' | 'silver_semantic_transformation' | 'silver_reference_alignment'; columns: Step[]; alignment?: { rule_id: string; authority: string; provenance: string; structural_asset_id: string; references: Reference[]; rules: AlignmentRule[]; unmatched?: 'preserve' | 'reject' | 'fail'; ambiguous?: 'reject' | 'fail' | 'unresolved' }; format?: 'parquet'; skip_rows?: number; encoding?: 'preserve' | 'utf-8' | 'utf-8-sig' }
export type Recipe = Omit<OpenApiRecipeResponse, 'configuration' | 'archived_at'> & { configuration: Configuration; archived_at?: string | null }
export type Preview = { valid: boolean; errors: { step: number | null; path: (string | number)[]; message: string }[]; before: { columns: string[]; rows: Record<string, unknown>[] }; after: { columns: string[]; rows: Record<string, unknown>[] }; schema: { name: string; type: string }[]; changes?: { added: string[]; removed: string[]; renamed: { from: string; to: string }[] }; sample: { rows: number; coverage: string } }
export type AssetOption = { asset_id: string; location_id: string; name: string; byte_size: number; columns: string[]; media_type: string }
export type AlignmentPreview = { valid: boolean; sample: { rows: number; coverage: string }; alignment_counts: Record<string, number>; before: { columns: string[]; rows: Record<string, unknown>[] }; after: { columns: string[]; rows: Record<string, unknown>[] }; errors: { step: number | null; path: (string | number)[]; message: string }[] }

export async function transformationApi<T>(
  path: string,
  init?: ApiRequestInit,
): Promise<T> {
  return apiRequest<T>(path, init)
}
export function transformationPrefix(workspace: string, project: string) { return `/workspaces/${workspace}/projects/${project}/transformations` }
export function recipesPrefix(workspace: string, project: string) { return `/workspaces/${workspace}/projects/${project}/transformation-recipes` }
