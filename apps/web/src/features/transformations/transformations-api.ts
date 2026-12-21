export type Step = { source: string; name: string; type: 'string' | 'boolean' | 'int64' | 'float64' | 'decimal' | 'date' | 'timestamp'; trim_whitespace?: boolean; null_values?: string[]; format?: string; decimal_precision?: number; decimal_scale?: number; enabled: boolean; semantic?: { rule_id: string; rule_version: string; authority: string; provenance: string; unmapped?: 'error' | 'preserve' | 'reject'; mappings?: { source: string; target: string; concept_id?: string; match_type: 'exact' | 'approximate' }[]; source_unit?: string; target_unit?: string } }
export type Configuration = { contract_version: '1.0'; kind: 'silver_transformation' | 'silver_semantic_transformation' | 'silver_reference_alignment'; columns: Step[]; alignment?: Record<string, unknown>; format?: 'parquet'; skip_rows?: number; encoding?: 'preserve' | 'utf-8' | 'utf-8-sig' }
export type Recipe = { id: string; name: string; description: string; configuration: Configuration; fingerprint: string; revision: number; created_by: string; updated_by: string; created_at: string; updated_at: string }
export type Preview = { valid: boolean; errors: { step: number | null; path: (string | number)[]; message: string }[]; before: { columns: string[]; rows: Record<string, unknown>[] }; after: { columns: string[]; rows: Record<string, unknown>[] }; schema: { name: string; type: string }[]; changes?: { added: string[]; removed: string[]; renamed: { from: string; to: string }[] }; sample: { rows: number; coverage: string } }

export async function transformationApi<T>(path: string, init?: RequestInit): Promise<T> {
  const csrf = document.cookie.split('; ').find((part) => part.startsWith('dataris_csrf='))?.split('=').slice(1).join('=')
  const response = await fetch(`/api/v1${path}`, { credentials: 'same-origin', ...init, headers: { Accept: 'application/json', ...(init?.body ? { 'Content-Type': 'application/json' } : {}), ...(csrf && init?.method && init.method !== 'GET' ? { 'X-CSRF-Token': decodeURIComponent(csrf) } : {}), ...init?.headers } })
  if (!response.ok) throw new Error(`Transformation request failed (${response.status})`)
  return response.status === 204 ? undefined as T : response.json() as Promise<T>
}
export function transformationPrefix(workspace: string, project: string) { return `/workspaces/${workspace}/projects/${project}/transformations` }
export function recipesPrefix(workspace: string, project: string) { return `/workspaces/${workspace}/projects/${project}/transformation-recipes` }
