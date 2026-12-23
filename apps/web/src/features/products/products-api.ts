import { apiRequest, isItemsEnvelope } from '../../shared/api/http'

export type ProductCapabilities = {
  formats: string[]
  publication: string[]
  s3_publication: boolean
}

export type DataProduct = {
  id: string
  project_id?: string
  name: string
  description?: string
  license?: string | null
  status?: string
  metadata?: Record<string, unknown>
  [key: string]: unknown
}

export type ProductVersion = {
  id?: string
  version?: string
  asset_id?: string
  acceptance_id?: string
  descriptor?: Record<string, unknown>
  [key: string]: unknown
}

export type PublicationRecord = {
  id: string
  attempt_id?: string
  outcome?: string
  status?: string
  package_id?: string
  destination_id?: string
  updated_at?: string | null
  [key: string]: unknown
}

export function productsPrefix(workspaceId: string, projectId: string) {
  return `/workspaces/${workspaceId}/projects/${projectId}`
}

export function getProductCapabilities(workspaceId: string, projectId: string) {
  return apiRequest<ProductCapabilities>(`${productsPrefix(workspaceId, projectId)}/products/capabilities`)
}

export function listProducts(workspaceId: string, projectId: string) {
  return apiRequest<{ items: DataProduct[] }>(`${productsPrefix(workspaceId, projectId)}/products`, {
    validate: isItemsEnvelope,
  })
}

export function listProductVersions(workspaceId: string, projectId: string, productId: string) {
  return apiRequest<{ items: ProductVersion[] }>(
    `${productsPrefix(workspaceId, projectId)}/products/${productId}/versions`,
    { validate: isItemsEnvelope },
  )
}

export function listPublications(workspaceId: string, projectId: string) {
  return apiRequest<{ items: PublicationRecord[] }>(`${productsPrefix(workspaceId, projectId)}/publications`, {
    validate: isItemsEnvelope,
  })
}
