import type { IncomingMessage, ServerResponse } from 'node:http'
import type { Plugin } from 'vite'

interface MockWorkspace {
  id: string
  name: string
  description: string | null
  status: string
}

interface MockProject {
  id: string
  workspace_id: string
  name: string
  description: string | null
  status: string
}

interface MockCatalogEntity {
  id: string
  name?: string | null
  description?: string | null
  dataset_id?: string
  source_id?: string | null
  original_filename?: string | null
  format?: string | null
  media_type?: string | null
  byte_size?: number
  version?: string
  metadata?: Record<string, unknown>
  locations?: {
    id: string
    storage_id: string
    availability: string
    integrity_status: string
    verification: Record<string, unknown> | null
  }[]
  [key: string]: unknown
}

const DEFAULT_WORKSPACE_ID = '11111111-1111-4111-8111-111111111111'
const DEFAULT_PROJECT_ID = '22222222-2222-4222-8222-222222222222'
const DEFAULT_DATASET_ID = '33333333-3333-4333-8333-333333333333'
const DEFAULT_SOURCE_ID = '44444444-4444-4444-8444-444444444444'
const DEFAULT_ASSET_ID = '55555555-5555-4555-8555-555555555555'
const DEFAULT_STORAGE_ID = '66666666-6666-4666-8666-666666666666'
const DEFAULT_OPERATION_ID = '77777777-7777-4777-8777-777777777777'

const DEMO_USER = {
  id: '00000000-0000-4000-8000-000000000001',
  display_name: 'Dataris Engineer',
  email: 'engineer@dataris.local',
  email_verified: true,
}

const ALL_PERMISSIONS = [
  'project:create',
  'project:update',
  'project:archive',
  'project:associate',
  'project:members',
  'workspace:members',
  'storage:manage',
]

function createSeedState() {
  const now = new Date().toISOString()
  const workspaces: MockWorkspace[] = [
    {
      id: DEFAULT_WORKSPACE_ID,
      name: 'Synthetic Research',
      description: 'In-memory preview workspace (Python/PostgreSQL backend not attached).',
      status: 'active',
    },
  ]
  const projects: MockProject[] = [
    {
      id: DEFAULT_PROJECT_ID,
      workspace_id: DEFAULT_WORKSPACE_ID,
      name: 'Climate Observations',
      description: 'Sample registered project using fixture metadata.',
      status: 'active',
    },
  ]
  const catalog: Record<string, MockCatalogEntity[]> = {
    datasets: [
      {
        id: DEFAULT_DATASET_ID,
        name: 'Synthetic observations',
        description: 'Fixture dataset from Dataris frontend handoff.',
        metadata: { layer: 'bronze', origin: 'mock-stub' },
      },
    ],
    sources: [
      {
        id: DEFAULT_SOURCE_ID,
        name: 'NASA GISTEMP Sample',
        description: 'Reference source metadata.',
        dataset_id: DEFAULT_DATASET_ID,
        access_method: 'manual',
        metadata: {},
      },
    ],
    publishers: [
      {
        id: '88888888-8888-4888-8888-888888888888',
        name: 'Dataris Fixtures',
        description: 'Local preview publisher.',
        metadata: {},
      },
    ],
    releases: [],
    collectors: [],
    snapshots: [],
    distributions: [],
    assets: [
      {
        id: DEFAULT_ASSET_ID,
        dataset_id: DEFAULT_DATASET_ID,
        source_id: DEFAULT_SOURCE_ID,
        original_filename: 'observations.csv',
        media_type: 'text/csv',
        format: 'csv',
        byte_size: 4096,
        metadata: { columns: ['year', 'month', 'anomaly_c'] },
        locations: [
          {
            id: 'loc-1',
            storage_id: DEFAULT_STORAGE_ID,
            availability: 'available',
            integrity_status: 'verified',
            verification: { sha256: 'mock-checksum', verified_at: now },
          },
        ],
      },
    ],
  }
  const operations = [
    {
      operation_id: DEFAULT_OPERATION_ID,
      project_id: DEFAULT_PROJECT_ID,
      type: 'bronze',
      status: 'succeeded',
      cancellation_requested: false,
      cancellation_requested_at: null,
      status_label: 'Succeeded',
      status_label_key: 'succeeded',
      attempt: 1,
      created_at: now,
      updated_at: now,
      dispatch_handed_off_at: now,
      execution_started_at: now,
      execution_completed_at: now,
      airflow_run_id: 'manual__mock_preview',
      execution_id: 'exec-mock-1',
      result: { rows_processed: 120 },
      output_asset_ids: [DEFAULT_ASSET_ID],
      failure: {},
      current_checkpoint: null,
      attempt_history: [
        { attempt: 1, stage: 'completed', execution_id: 'exec-mock-1', checkpointed_at: now, checkpoint: null },
      ],
      progress: { processed: 120, total: 120 },
      progress_known: true,
      checkpoint_available: false,
      checkpoint_eligible: false,
      recovery_eligible: false,
      available_actions: [],
      retry_available: false,
      quota_reservation_state: 'settled',
      resume_eligible: false,
      restart_reason: null,
    },
  ]
  const storageRoots = [
    {
      id: DEFAULT_STORAGE_ID,
      type: 'local',
      role: 'primary',
      selected_for: 'preserved_data',
      enabled: true,
      capabilities: { readable: true, writable: true, capacity: true },
    },
  ]
  const goldRecipes: { id: string; name: string; revision: number; description: string; configuration: unknown }[] = []
  const transformationRecipes: { id: string; name: string; revision: number; description: string; configuration: unknown; fingerprint: string; created_by: string; updated_by: string; created_at: string; updated_at: string }[] = []
  const schedules: unknown[] = []
  return { workspaces, projects, catalog, operations, storageRoots, goldRecipes, transformationRecipes, schedules }
}

function sendJson(res: ServerResponse, status: number, payload: unknown, headers?: Record<string, string>) {
  res.writeHead(status, { 'Content-Type': 'application/json', ...headers })
  res.end(JSON.stringify(payload))
}

function readBody(req: IncomingMessage): Promise<Record<string, unknown>> {
  return new Promise((resolve) => {
    const chunks: Buffer[] = []
    req.on('data', (chunk: Buffer) => chunks.push(chunk))
    req.on('end', () => {
      if (chunks.length === 0) {
        resolve({})
        return
      }
      try {
        resolve(JSON.parse(Buffer.concat(chunks).toString('utf-8')) as Record<string, unknown>)
      } catch {
        resolve({})
      }
    })
    req.on('error', () => resolve({}))
  })
}

export function mockApiPlugin(): Plugin {
  const state = createSeedState()

  const handleRequest = async (req: IncomingMessage, res: ServerResponse, next: () => void) => {
    const rawUrl = req.url ?? '/'
    if (!rawUrl.startsWith('/api/')) {
      next()
      return
    }
    const url = new URL(rawUrl, 'http://localhost:3000')
    const pathname = url.pathname
    const method = (req.method ?? 'GET').toUpperCase()

    // Status & Identity
    if (pathname === '/api/v1/status') {
      sendJson(res, 200, {
        application: { status: 'available', version: '0.1.0-preview' },
        engine: { version: 'in-memory', runtime: 'Node.js mock stub' },
        database: { status: 'ready' },
        capabilities: {
          identity_provider: 'configured',
          project_data_api: true,
          registry_api: true,
        },
      })
      return
    }
    if (pathname === '/api/v1/auth/me') {
      sendJson(res, 200, DEMO_USER, { 'Set-Cookie': 'dataris_csrf=mock-csrf; Path=/; SameSite=Lax' })
      return
    }
    if (pathname === '/api/v1/auth/login') {
      const dest = url.searchParams.get('next') ?? '/overview'
      const safeDest = dest.startsWith('/') && !dest.startsWith('//') && !dest.startsWith('/api/') ? dest : '/overview'
      res.writeHead(302, { Location: safeDest, 'Set-Cookie': 'dataris_csrf=mock-csrf; Path=/; SameSite=Lax' })
      res.end()
      return
    }
    if (pathname === '/api/v1/auth/logout') {
      res.writeHead(204)
      res.end()
      return
    }
    if (pathname === '/api/v1/auth/protected') {
      sendJson(res, 200, { authorized: true })
      return
    }
    if (pathname === '/api/v1/members/candidates') {
      sendJson(res, 200, { items: [DEMO_USER] })
      return
    }

    // Workspaces collection
    if (pathname === '/api/v1/workspaces') {
      if (method === 'POST') {
        const body = await readBody(req)
        const created: MockWorkspace = {
          id: crypto.randomUUID(),
          name: String(body.name ?? 'New Workspace'),
          description: body.description ? String(body.description) : null,
          status: 'active',
        }
        state.workspaces.push(created)
        sendJson(res, 201, created)
        return
      }
      sendJson(res, 200, { items: state.workspaces })
      return
    }

    // Workspace-scoped routes
    const wsMatch = pathname.match(/^\/api\/v1\/workspaces\/([^/]+)(.*)$/)
    if (wsMatch) {
      const workspaceId = wsMatch[1]
      const rest = wsMatch[2] || ''
      const workspace = state.workspaces.find((w) => w.id === workspaceId) ?? state.workspaces[0]

      if (rest === '') {
        sendJson(res, 200, workspace)
        return
      }
      if (rest === '/permissions') {
        sendJson(res, 200, { permissions: ALL_PERMISSIONS })
        return
      }
      if (rest === '/members') {
        sendJson(res, 200, { items: [{ ...DEMO_USER, role: 'workspace_admin' }] })
        return
      }
      if (rest === '/registry-project-candidates') {
        sendJson(res, 200, { items: [] })
        return
      }
      if (rest === '/storage/registered') {
        sendJson(res, 200, { items: state.storageRoots })
        return
      }
      if (rest === '/projects') {
        if (method === 'POST') {
          const body = await readBody(req)
          const created: MockProject = {
            id: crypto.randomUUID(),
            workspace_id: workspaceId,
            name: String(body.name ?? 'New Project'),
            description: body.description ? String(body.description) : null,
            status: 'active',
          }
          state.projects.push(created)
          sendJson(res, 201, created)
          return
        }
        sendJson(res, 200, { items: state.projects.filter((p) => p.workspace_id === workspaceId) })
        return
      }

      // Project-scoped routes
      const projMatch = rest.match(/^\/projects\/([^/]+)(.*)$/)
      if (projMatch) {
        const projectId = projMatch[1]
        const projRest = projMatch[2] || ''
        const project = state.projects.find((p) => p.id === projectId) ?? state.projects[0]

        if (projRest === '') {
          if (method === 'PATCH') {
            const body = await readBody(req)
            if (typeof body.name === 'string') project.name = body.name
            if (typeof body.description === 'string') project.description = body.description
          }
          sendJson(res, 200, project)
          return
        }
        if (projRest === '/archive') {
          project.status = 'archived'
          sendJson(res, 200, project)
          return
        }
        if (projRest === '/permissions') {
          sendJson(res, 200, { permissions: ALL_PERMISSIONS })
          return
        }
        if (projRest === '/members') {
          sendJson(res, 200, { items: [{ ...DEMO_USER, role: 'project_member' }] })
          return
        }
        if (projRest === '/storage') {
          sendJson(res, 200, { items: state.storageRoots })
          return
        }
        if (projRest === '/storage/quota') {
          sendJson(res, 200, {
            quota_bytes: 10 * 1024 * 1024 * 1024,
            committed_bytes: 4096,
            reserved_bytes: 0,
            available_bytes: 10 * 1024 * 1024 * 1024 - 4096,
            operation_limit_bytes: 100 * 1024 * 1024,
            temporary_limit_bytes: 100 * 1024 * 1024,
          })
          return
        }
        if (projRest.endsWith('/validate')) {
          sendJson(res, 200, { status: 'connected', capacity: { state: 'ok', free_bytes: 10737418240 } })
          return
        }
        if (projRest === '/catalog/capabilities') {
          sendJson(res, 200, { can_associate: true, can_update: true, can_read_asset_content: true })
          return
        }
        if (projRest === '/catalog/datasets/' + DEFAULT_DATASET_ID + '/evidence' || /^\/catalog\/datasets\/[^/]+\/evidence$/.test(projRest)) {
          sendJson(res, 200, { schema: { status: 'verified' }, quality: { status: 'passed' } })
          return
        }
        const assetPreviewMatch = projRest.match(/^\/catalog\/assets\/([^/]+)\/preview$/)
        if (assetPreviewMatch) {
          sendJson(res, 200, {
            columns: ['year', 'month', 'anomaly_c'],
            rows: [
              { year: 2024, month: 1, anomaly_c: 1.24 },
              { year: 2024, month: 2, anomaly_c: 1.41 },
            ],
          })
          return
        }
        const catalogKindMatch = projRest.match(/^\/catalog\/([^/]+)(?:\/([^/]+))?$/)
        if (catalogKindMatch) {
          const kind = catalogKindMatch[1]
          const entityId = catalogKindMatch[2]
          const list = state.catalog[kind] ?? []
          if (entityId) {
            const found = list.find((item) => item.id === entityId) ?? list[0]
            if (!found) {
              sendJson(res, 404, { detail: 'Not found' })
              return
            }
            if (kind === 'datasets') {
              sendJson(res, 200, {
                ...found,
                sources: state.catalog.sources,
                publishers: state.catalog.publishers,
                collectors: state.catalog.collectors,
                releases: state.catalog.releases,
                snapshots: state.catalog.snapshots,
                distributions: state.catalog.distributions,
                assets: state.catalog.assets,
              })
              return
            }
            sendJson(res, 200, found)
            return
          }
          if (method === 'POST') {
            const body = await readBody(req)
            const doc = (body.document as Record<string, unknown> | undefined) ?? body
            const created: MockCatalogEntity = {
              ...doc,
              id: typeof doc.id === 'string' ? doc.id : crypto.randomUUID(),
            }
            if (!state.catalog[kind]) state.catalog[kind] = []
            state.catalog[kind].push(created)
            sendJson(res, 201, created)
            return
          }
          const q = (url.searchParams.get('q') ?? '').toLowerCase()
          const filtered = q
            ? list.filter((item) =>
                String(item.name ?? item.original_filename ?? '').toLowerCase().includes(q) ||
                String(item.description ?? '').toLowerCase().includes(q),
              )
            : list
          sendJson(res, 200, { items: filtered, total: filtered.length, limit: 50, offset: 0 })
          return
        }
        if (projRest === '/operations') {
          sendJson(res, 200, { items: state.operations, limit: 20, offset: 0, has_more: false })
          return
        }
        const opMatch = projRest.match(/^\/operations\/([^/]+)$/)
        if (opMatch) {
          const found = state.operations.find((op) => op.operation_id === opMatch[1]) ?? state.operations[0]
          sendJson(res, 200, found)
          return
        }
        if (projRest === '/gold/inputs') {
          sendJson(res, 200, {
            items: [
              {
                asset_id: DEFAULT_ASSET_ID,
                location_id: 'loc-1',
                name: 'observations.csv',
                fields: [
                  { name: 'year', type: 'int64' },
                  { name: 'month', type: 'int64' },
                  { name: 'anomaly_c', type: 'float64' },
                ],
              },
            ],
          })
          return
        }
        if (projRest === '/gold/recipes') {
          if (method === 'POST') {
            const body = await readBody(req)
            const created = {
              id: crypto.randomUUID(),
              name: String(body.name ?? 'Gold recipe'),
              description: String(body.description ?? ''),
              revision: 1,
              configuration: body.configuration,
            }
            state.goldRecipes.push(created)
            sendJson(res, 201, created)
            return
          }
          sendJson(res, 200, { items: state.goldRecipes })
          return
        }
        if (projRest === '/gold/preview') {
          sendJson(res, 200, {
            schema: [{ name: 'year', type: 'int64' }, { name: 'anomaly_c', type: 'float64' }],
            rows: [{ year: 2024, anomaly_c: 1.24 }],
            metrics: { rows: 1, mode: 'in-memory-preview' },
            sampled: true,
          })
          return
        }
        if (projRest === '/transformation-recipes') {
          if (method === 'POST') {
            const body = await readBody(req)
            const now = new Date().toISOString()
            const created = {
              id: crypto.randomUUID(),
              name: String(body.name ?? 'Silver recipe'),
              description: String(body.description ?? ''),
              configuration: body.configuration,
              fingerprint: 'mock-fp',
              revision: 1,
              created_by: DEMO_USER.id,
              updated_by: DEMO_USER.id,
              created_at: now,
              updated_at: now,
            }
            state.transformationRecipes.push(created)
            sendJson(res, 201, created)
            return
          }
          sendJson(res, 200, { items: state.transformationRecipes })
          return
        }
        if (projRest === '/schedules') {
          sendJson(res, 200, { items: state.schedules })
          return
        }
        if (projRest === '/crawls/candidates') {
          sendJson(res, 200, { items: [], total: 0, limit: 50, offset: 0 })
          return
        }
      }
    }

    // Generic fallback for unmigrated backend endpoints
    if (method === 'GET') {
      sendJson(res, 200, { items: [], total: 0, limit: 50, offset: 0, has_more: false })
      return
    }
    sendJson(res, 501, { error: 'Not migrated to in-memory preview stub', path: pathname })
  }

  return {
    name: 'dataris-mock-api',
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        void handleRequest(req, res, next)
      })
    },
    configurePreviewServer(server) {
      server.middlewares.use((req, res, next) => {
        void handleRequest(req, res, next)
      })
    },
  }
}
