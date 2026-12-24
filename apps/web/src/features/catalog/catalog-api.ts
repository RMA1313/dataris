import { apiRequest, type ApiRequestInit } from '../../shared/api/http'

export type EntityKind =
  | 'datasets'
  | 'sources'
  | 'publishers'
  | 'collectors'
  | 'assets'
  | 'releases'
  | 'snapshots'
  | 'distributions'

export type CatalogLocation = {
  id: string
  storage_id: string
  availability: string
  integrity_status: string
  verification?: Record<string, unknown> | null
}

export type CatalogEntity = {
  id: string
  name?: string | null
  description?: string | null
  dataset_id?: string
  source_id?: string | null
  byte_size?: number
  original_filename?: string | null
  format?: string | null
  media_type?: string | null
  metadata?: Record<string, unknown>
  locations?: CatalogLocation[]
  [key: string]: unknown
}

export type CatalogPageEnvelope<T> = { items: T[]; total: number; limit: number; offset: number }
export type CatalogCapabilities = { can_associate: boolean; can_update: boolean; can_read_asset_content: boolean }

export const catalogSections: { kind: EntityKind; title: keyof CatalogEntity }[] = [
  { kind: 'datasets', title: 'name' },
  { kind: 'sources', title: 'name' },
  { kind: 'publishers', title: 'name' },
  { kind: 'releases', title: 'version' },
  { kind: 'collectors', title: 'name' },
  { kind: 'snapshots', title: 'id' },
  { kind: 'distributions', title: 'format' },
  { kind: 'assets', title: 'original_filename' },
]

export function catalogApi<T>(path: string, init?: ApiRequestInit): Promise<T> {
  return apiRequest<T>(path, init)
}

export function catalogRoot(workspaceId: string, projectId: string): string {
  return `/workspaces/${workspaceId}/projects/${projectId}/catalog`
}

export function labelOf(item: CatalogEntity, kind: EntityKind): string {
  return String(
    item.name ||
      item.original_filename ||
      item.version ||
      item.format ||
      item.media_type ||
      `${kind.slice(0, -1)} record`,
  )
}
