import type { IncomingMessage, ServerResponse } from 'node:http'
import type { Plugin } from 'vite'
import { PreviewSimulationEngine } from './src/preview/engine.ts'
import type { ScenarioKey } from './src/preview/domain/types.ts'
import { handlePersonalPreviewRequest } from './mock-api-personal.ts'
import { handleProjectPreviewRequest } from './mock-api-projects.ts'
import { handleSourceAtlasPreviewRequest } from './mock-api-sources.ts'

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
const DEFAULT_PUBLISHER_ID = '88888888-8888-4888-8888-888888888888'

const PREVIEW_USER = {
  id: '00000000-0000-4000-8000-000000000001',
  display_name: 'Preview User',
  email: 'preview@example.invalid',
  email_verified: false,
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

function errorEnvelope(code: string, message: string) {
  return { error: { code, message } }
}

function createSeedState() {
  const sampleTimestamp = '2026-01-01T00:00:00Z'
  const workspaces: MockWorkspace[] = [
    {
      id: DEFAULT_WORKSPACE_ID,
      name: 'Synthetic Research',
      description: 'Sample workspace for preview mode. No backend is connected.',
      status: 'active',
    },
  ]
  const projects: MockProject[] = [
    {
      id: DEFAULT_PROJECT_ID,
      workspace_id: DEFAULT_WORKSPACE_ID,
      name: 'Climate Observations (Sample)',
      description: 'Sample project backed by synthetic preview fixtures.',
      status: 'active',
    },
  ]
  const catalog: Record<string, MockCatalogEntity[]> = {
    datasets: [
      {
        id: DEFAULT_DATASET_ID,
        name: 'Synthetic observations',
        description: 'Sample dataset from frontend handoff fixtures.',
        metadata: { layer: 'bronze', preview_fixture: true },
      },
    ],
    sources: [
      {
        id: DEFAULT_SOURCE_ID,
        name: 'Sample source record',
        description: 'Synthetic reference source metadata.',
        dataset_id: DEFAULT_DATASET_ID,
        access_method: 'manual',
        metadata: { preview_fixture: true },
      },
    ],
    publishers: [
      {
        id: DEFAULT_PUBLISHER_ID,
        name: 'Dataris Preview Fixtures',
        description: 'Synthetic publisher record for UI preview only.',
        metadata: { preview_fixture: true },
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
        metadata: { columns: ['year', 'month', 'anomaly_c'], preview_fixture: true },
        locations: [
          {
            id: 'loc-preview-1',
            storage_id: DEFAULT_STORAGE_ID,
            availability: 'available',
            integrity_status: 'verified',
            verification: { sha256: 'synthetic-preview-checksum', verified_at: sampleTimestamp },
          },
        ],
      },
    ],
  }

  // Matches OperationItem required fields from docs/frontend-handoff/openapi.json
  // and docs/frontend-handoff/fixtures/operation-failed.json so preview never implies
  // a real backend execution succeeded.
  const operations = [
    {
      operation_id: DEFAULT_OPERATION_ID,
      project_id: DEFAULT_PROJECT_ID,
      type: 'bronze',
      status: 'failed',
      cancellation_requested: false,
      cancellation_requested_at: null,
      status_label: 'Failed (sample fixture)',
      status_label_key: 'operation.failed',
      attempt: 1,
      created_at: sampleTimestamp,
      updated_at: '2026-01-01T00:01:00Z',
      dispatch_handed_off_at: null,
      execution_started_at: null,
      execution_completed_at: null,
      airflow_run_id: 'synthetic-preview-fixture',
      execution_id: null,
      result: null,
      output_asset_ids: [] as string[],
      failure: {
        code: 'preview_fixture',
        message: 'Sample record for preview only; no backend execution occurred.',
      },
      current_checkpoint: null,
      attempt_history: [],
      progress: null,
      progress_known: false,
      checkpoint_available: false,
      checkpoint_eligible: false,
      recovery_eligible: false,
      available_actions: [],
      quota_reservation_state: null,
      resume_eligible: false,
      restart_reason: null,
    },
  ]

  const storageRoots = [
    {
      id: DEFAULT_STORAGE_ID,
      type: 'local_filesystem',
      role: 'preserved_data',
      selected_for: 'preserved_data',
      enabled: true,
      active: true,
      capabilities: {
        mode: 'direct',
        read_only: false,
        direct_read: true,
        direct_write: true,
        range_read: false,
        conditional_create: false,
      },
    },
  ]

  const goldRecipes: {
    id: string
    name: string
    revision: number
    description: string
    configuration: unknown
  }[] = []
  const transformationRecipes: {
    id: string
    name: string
    revision: number
    description: string
    configuration: unknown
    fingerprint: string
    created_by: string
    updated_by: string
    created_at: string
    updated_at: string
  }[] = []
  const schedules: unknown[] = []
  const qualityRules: {
    id: string
    name: string
    description?: string
    current_revision: number
    enabled: boolean
    rule_type: string
    scope: string
    column_name: string | null
    severity: string
    archived_at: string | null
  }[] = []
  const qualityRuleSets: {
    id: string
    name: string
    description: string
    current_revision: number
    enabled: boolean
    archived_at: string | null
  }[] = []
  const qualityEvaluations: {
    id: string
    asset_id: string
    rule_set_id: string
    rule_set_revision: number
    status: string
    created_at: string
  }[] = []
  const acceptanceDecisions: {
    id: string
    asset_id: string
    evaluation_id: string
    decision: string
    policy_ref: string
    policy_revision: string
    reason: string
    created_at: string
  }[] = []
  const pipelines: {
    id: string
    workspace_id: string
    project_id: string
    name: string
    description: string
    revision: number
    definition: unknown
    archived_at: string | null
  }[] = []
  const pipelineRuns: {
    id: string
    run_id: string
    pipeline_id: string
    status: string
    created_at: string
  }[] = []
  const products: {
    id: string
    project_id: string
    name: string
    description: string
    license: string | null
    status: string
    metadata: unknown
  }[] = []
  const productVersions: Record<string, Record<string, unknown>[]> = {}
  const publications: Record<string, unknown>[] = []

  return {
    workspaces,
    projects,
    catalog,
    operations,
    storageRoots,
    goldRecipes,
    transformationRecipes,
    schedules,
    qualityRules,
    qualityRuleSets,
    qualityEvaluations,
    acceptanceDecisions,
    pipelines,
    pipelineRuns,
    products,
    productVersions,
    publications,
  }
}

function sendJson(
  res: ServerResponse,
  status: number,
  payload: unknown,
  headers?: Record<string, string>,
) {
  res.writeHead(status, {
    'Content-Type': 'application/json',
    'X-Dataris-Preview': 'true',
    ...headers,
  })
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

export function createMockApiHandler() {
  const state = createSeedState()
  const sim = new PreviewSimulationEngine()

  function isLegacyDefaultWs(id: string) {
    return id === DEFAULT_WORKSPACE_ID
  }

  function mapSimWorkspace(w: { id: string; name: string; description: string | null; status: string }): MockWorkspace {
    return {
      id: w.id,
      name: w.name,
      description: w.description,
      status: w.status,
    }
  }

  function mapSimProject(p: { id: string; workspaceId: string; name: string; description: string; executionStatus: string }): MockProject {
    return {
      id: p.id,
      workspace_id: p.workspaceId,
      name: p.name,
      description: p.description,
      status: p.executionStatus === 'completed' ? 'completed' : p.executionStatus === 'paused' ? 'paused' : 'active',
    }
  }

  return async function handleMockApiRequest(
    req: IncomingMessage,
    res: ServerResponse,
    next: () => void,
  ): Promise<void> {
    const rawUrl = req.url ?? '/'
    if (!rawUrl.startsWith('/api/')) {
      next()
      return
    }
    const url = new URL(rawUrl, 'http://localhost:3000')
    const pathname = url.pathname
    const method = (req.method ?? 'GET').toUpperCase()

    // Preview-only simulation control namespace (never called in Connected Mode)
    if (pathname === '/api/v1/_preview/state' && method === 'GET') {
      sendJson(res, 200, sim.getControlState())
      return
    }
    if (pathname === '/api/v1/_preview/persona' && method === 'POST') {
      const body = await readBody(req)
      const userId = typeof body.userId === 'string' ? body.userId : ''
      const result = sim.switchPersona(userId)
      if (!result.ok) {
        sendJson(res, result.status, errorEnvelope('not_found', result.error ?? 'Persona not found'))
        return
      }
      sendJson(res, 200, sim.getControlState())
      return
    }
    if (pathname === '/api/v1/_preview/scenario' && method === 'POST') {
      const body = await readBody(req)
      const scenario = typeof body.scenario === 'string' ? (body.scenario as ScenarioKey) : ('default' as ScenarioKey)
      const result = sim.switchScenario(scenario)
      if (!result.ok) {
        sendJson(res, result.status, errorEnvelope('invalid_request', result.error ?? 'Invalid scenario'))
        return
      }
      sendJson(res, 200, sim.getControlState())
      return
    }
    if (pathname === '/api/v1/_preview/reset' && method === 'POST') {
      sim.reset()
      sendJson(res, 200, sim.getControlState())
      return
    }
    if (pathname === '/api/v1/_preview/portal' && method === 'GET') {
      const portal = sim.getCustomerPortalView()
      if (!portal) {
        sendJson(res, 403, errorEnvelope('forbidden', 'Customer portal view is only available for external personas'))
        return
      }
      sendJson(res, 200, portal)
      return
    }
    if (pathname === '/api/v1/_preview/assets' && method === 'GET') {
      const ctx = sim.getActiveContext()
      if (ctx.isExternal || ctx.isInactive) {
        sendJson(res, 403, errorEnvelope('forbidden', 'Internal asset catalog is unavailable for external personas'))
        return
      }
      const q = (url.searchParams.get('q') ?? '').trim()
      const modality = (url.searchParams.get('modality') ?? '').trim()
      const items = sim.getScopedAssets({ q }).filter((a) => !modality || a.modality === modality)
      sendJson(res, 200, {
        items: items.map((a) => ({
          id: a.id,
          name: a.name,
          description: a.description,
          modality: a.modality,
          lifecycle_stage: a.lifecycleStage,
          freshness_status: a.freshnessStatus,
          quality_status: a.qualityStatus,
          reuse_status: a.reuseStatus,
          workspace_id: a.workspaceId,
          project_ids: a.projectIds,
          metadata_complete: a.metadataComplete,
          logical_size_bytes: a.logicalSizeBytes,
          updated_at: a.updatedAt,
        })),
        total: items.length,
      })
      return
    }
    if (pathname === '/api/v1/_preview/sources' && method === 'GET') {
      const ctx = sim.getActiveContext()
      if (ctx.isExternal || ctx.isInactive) {
        sendJson(res, 403, errorEnvelope('forbidden', 'Source atlas is unavailable for external personas'))
        return
      }
      const q = (url.searchParams.get('q') ?? '').trim().toLowerCase()
      const world = sim.getState().world
      const pubMap = new Map(world.publishers.map((p) => [p.id, p.name]))
      const list = sim.getState().activeScenario === 'new_organization'
        ? []
        : world.sources.filter((s) =>
            !q || s.name.toLowerCase().includes(q) || s.description.toLowerCase().includes(q) || s.type.toLowerCase().includes(q),
          )
      sendJson(res, 200, {
        items: list.map((s) => ({
          id: s.id,
          name: s.name,
          description: s.description,
          publisher_name: pubMap.get(s.publisherId) ?? '',
          type: s.type,
          status: s.status,
          access_method: s.accessMethod,
          update_cadence: s.updateCadence,
          output_asset_count: s.outputAssetIds.length,
          last_fetched_at: s.lastFetchedAt,
          schema_changed_at: s.schemaChangedAt,
        })),
        total: list.length,
      })
      return
    }
    if (pathname === '/api/v1/_preview/projects' && method === 'GET') {
      const ctx = sim.getActiveContext()
      if (ctx.isInactive) {
        sendJson(res, 403, errorEnvelope('forbidden', 'Access denied'))
        return
      }
      const q = (url.searchParams.get('q') ?? '').trim().toLowerCase()
      const world = sim.getState().world
      const wsMap = new Map(world.workspaces.map((w) => [w.id, w.name]))
      const items = sim.getScopedProjects().filter((p) =>
        !q || p.name.toLowerCase().includes(q) || p.description.toLowerCase().includes(q),
      )
      sendJson(res, 200, {
        items: items.map((p) => {
          const tasks = world.tasks.filter((t) => t.projectId === p.id && t.status !== 'cancelled')
          const totalW = tasks.reduce((s, t) => s + Math.max(t.weight, 1), 0)
          const doneW = tasks.filter((t) => t.status === 'completed').reduce((s, t) => s + Math.max(t.weight, 1), 0)
          return {
            id: p.id,
            workspace_id: p.workspaceId,
            workspace_name: wsMap.get(p.workspaceId) ?? '',
            name: p.name,
            description: p.description,
            type: p.type,
            phase: p.phase,
            execution_status: p.executionStatus,
            schedule_status: p.scheduleStatus,
            acceptance_status: p.acceptanceStatus,
            execution_progress: totalW > 0 ? Math.round((doneW / totalW) * 100) : null,
            asset_count: p.assetIds.length,
            target_end_at: p.targetEndAt,
          }
        }),
        total: items.length,
      })
      return
    }
    if (pathname === '/api/v1/_preview/tasks' && method === 'GET') {
      const ctx = sim.getActiveContext()
      if (ctx.isExternal || ctx.isInactive) {
        sendJson(res, 403, errorEnvelope('forbidden', 'Internal tasks are unavailable for external personas'))
        return
      }
      const world = sim.getState().world
      const projMap = new Map(world.projects.map((p) => [p.id, p]))
      const visibleProjIds = new Set(sim.getScopedProjects().map((p) => p.id))
      const mine = world.tasks.filter((t) =>
        visibleProjIds.has(t.projectId) &&
        (ctx.isOrgAdmin ? t.status !== 'completed' && t.status !== 'cancelled' : t.assigneeIds.includes(ctx.user.id)),
      )
      sendJson(res, 200, {
        items: mine.slice(0, 60).map((t) => {
          const p = projMap.get(t.projectId)
          return {
            id: t.id,
            title: t.title,
            project_id: t.projectId,
            workspace_id: p?.workspaceId ?? '',
            project_name: p?.name ?? '',
            status: t.status,
            priority: t.priority,
            due_at: t.dueAt,
          }
        }),
        total: mine.length,
      })
      return
    }
    if (
      pathname.startsWith('/api/v1/_preview/personal') &&
      (await handlePersonalPreviewRequest(pathname, method, url, req, res, sim, {
        sendJson,
        readBody,
        errorEnvelope,
      }))
    ) {
      return
    }
    if (
      pathname.startsWith('/api/v1/_preview/projects-v2') &&
      (await handleProjectPreviewRequest(pathname, method, url, req, res, sim, {
        sendJson,
        readBody,
        errorEnvelope,
      }))
    ) {
      return
    }
    if (
      pathname.startsWith('/api/v1/_preview/sources-v2') &&
      (await handleSourceAtlasPreviewRequest(pathname, method, url, req, res, sim, {
        sendJson,
        readBody,
        errorEnvelope,
      }))
    ) {
      return
    }

    // Apply non-destructive scenario overlays (latency / transient error / 403)
    const activeScenario = sim.getScenario()
    if (activeScenario.latencyMs && pathname !== '/api/v1/status' && pathname !== '/api/v1/auth/me') {
      await new Promise((r) => setTimeout(r, activeScenario.latencyMs))
    }
    if (
      activeScenario.forceHttpStatus &&
      pathname !== '/api/v1/status' &&
      !pathname.startsWith('/api/v1/auth/')
    ) {
      sendJson(
        res,
        activeScenario.forceHttpStatus,
        errorEnvelope(
          activeScenario.forceHttpStatus === 403 ? 'forbidden' : 'service_unavailable',
          activeScenario.forceErrorMessage ?? 'Simulated scenario error',
        ),
      )
      return
    }

    // Status (matches SystemStatusResponse)
    if (pathname === '/api/v1/status' && method === 'GET') {
      sendJson(res, 200, {
        application: { status: 'available', version: '0.1.0-preview' },
        engine: { version: 'preview', runtime: 'Simulated preview fixtures' },
        database: { status: 'unavailable' },
        capabilities: {
          identity_provider: 'configuration_required',
          project_data_api: true,
          registry_api: true,
        },
      })
      return
    }

    // Identity endpoints (match IdentityResponse, AuthorizationProbeResponse, LogoutResponse)
    if (pathname === '/api/v1/auth/me' && method === 'GET') {
      const ctx = sim.getActiveContext()
      const userPayload = ctx.user.id === 'usr-01' && sim.getState().activeScenario === 'default'
        ? {
            id: ctx.user.id,
            display_name: ctx.user.displayName,
            email: ctx.user.email,
            email_verified: false,
            experience_profile: ctx.experienceProfile,
            audience: ctx.isExternal ? 'external' : 'internal',
          }
        : {
            id: ctx.user.id,
            display_name: ctx.user.displayName,
            email: ctx.user.email,
            email_verified: false,
            experience_profile: ctx.experienceProfile,
            audience: ctx.isExternal ? 'external' : 'internal',
          }
      sendJson(res, 200, userPayload, {
        'Set-Cookie': 'dataris_csrf=preview-csrf; Path=/; SameSite=Lax',
      })
      return
    }
    if (pathname === '/api/v1/auth/login' && method === 'GET') {
      const dest = url.searchParams.get('next') ?? '/overview'
      const safeDest =
        dest.startsWith('/') && !dest.startsWith('//') && !dest.startsWith('/api/')
          ? dest
          : '/overview'
      res.writeHead(302, {
        Location: safeDest,
        'Set-Cookie': 'dataris_csrf=preview-csrf; Path=/; SameSite=Lax',
        'X-Dataris-Preview': 'true',
      })
      res.end()
      return
    }
    if (pathname === '/api/v1/auth/logout' && method === 'POST') {
      sendJson(res, 200, { status: 'logged_out' })
      return
    }
    if (pathname === '/api/v1/auth/protected' && method === 'GET') {
      const ctx = sim.getActiveContext()
      sendJson(res, 200, { authorized: !ctx.isInactive })
      return
    }
    if (pathname === '/api/v1/members/candidates' && method === 'GET') {
      const ctx = sim.getActiveContext()
      if (ctx.isExternal) {
        sendJson(res, 200, { items: [] })
        return
      }
      sendJson(res, 200, {
        items: sim.getState().world.internalUsers
          .filter((u) => u.active)
          .map((u) => ({
            id: u.id,
            display_name: u.displayName,
            email: u.email,
            email_verified: false,
          })),
      })
      return
    }

    // Workspaces collection
    if (pathname === '/api/v1/workspaces') {
      const ctx = sim.getActiveContext()
      if (method === 'POST') {
        if (ctx.isInactive || ctx.isExternal || ctx.isReadOnly) {
          sendJson(res, 403, errorEnvelope('forbidden', 'Current preview persona cannot create workspaces'))
          return
        }
        const body = await readBody(req)
        const name = typeof body.name === 'string' ? body.name.trim() : ''
        if (!name) {
          sendJson(res, 422, errorEnvelope('invalid_request', 'Request validation failed'))
          return
        }
        const created: MockWorkspace = {
          id: crypto.randomUUID(),
          name,
          description: body.description ? String(body.description) : null,
          status: 'active',
        }
        state.workspaces.push(created)
        sendJson(res, 201, created)
        return
      }
      if (method === 'GET') {
        if (ctx.isExternal || ctx.isInactive) {
          sendJson(res, 200, { items: [] })
          return
        }
        const simItems = sim.getScopedWorkspaces().map(mapSimWorkspace)
        const items = sim.getState().activeScenario === 'new_organization'
          ? []
          : [...simItems, ...state.workspaces.filter((w) => !isLegacyDefaultWs(w.id))]
        sendJson(res, 200, { items })
        return
      }
    }

    // Workspace-scoped routes
    const wsMatch = pathname.match(/^\/api\/v1\/workspaces\/([^/]+)(.*)$/)
    if (wsMatch) {
      const workspaceId = wsMatch[1]
      const rest = wsMatch[2] || ''
      const ctx = sim.getActiveContext()
      const legacyWs = state.workspaces.find((w) => w.id === workspaceId)
      const simWs = sim.getScopedWorkspaces().find((w) => w.id === workspaceId)
      const workspace = simWs ? mapSimWorkspace(simWs) : legacyWs
      if (!workspace) {
        sendJson(res, 404, errorEnvelope('not_found', 'Resource not found'))
        return
      }
      if (!isLegacyDefaultWs(workspaceId) && (ctx.isExternal || ctx.isInactive)) {
        sendJson(res, 403, errorEnvelope('forbidden', 'Access denied for active persona'))
        return
      }

      if (rest === '' && method === 'GET') {
        sendJson(res, 200, workspace)
        return
      }
      if (rest === '/permissions' && method === 'GET') {
        const perms = isLegacyDefaultWs(workspaceId)
          ? ALL_PERMISSIONS
          : sim.getEffectiveWorkspacePermissions()
        sendJson(res, 200, { permissions: perms })
        return
      }
      if (rest === '/members' && method === 'GET') {
        const members = isLegacyDefaultWs(workspaceId)
          ? [{ ...PREVIEW_USER, role: 'workspace_admin' }]
          : sim.getState().world.internalUsers
              .filter((u) => u.workspaceIds.includes(workspaceId))
              .map((u) => ({
                id: u.id,
                display_name: u.displayName,
                email: u.email,
                email_verified: false,
                role: u.roles[0] ?? 'member',
              }))
        sendJson(res, 200, { items: members })
        return
      }
      if (rest === '/registry-project-candidates' && method === 'GET') {
        sendJson(res, 200, { items: [] })
        return
      }
      if (rest === '/storage/registered' && method === 'GET') {
        sendJson(res, 200, { items: state.storageRoots })
        return
      }
      if (rest === '/projects') {
        if (method === 'POST') {
          if (ctx.isInactive || ctx.isExternal || ctx.isReadOnly) {
            sendJson(res, 403, errorEnvelope('forbidden', 'Current preview persona cannot create projects'))
            return
          }
          const body = await readBody(req)
          const name = typeof body.name === 'string' ? body.name.trim() : ''
          if (!name) {
            sendJson(res, 422, errorEnvelope('invalid_request', 'Request validation failed'))
            return
          }
          const created: MockProject = {
            id: crypto.randomUUID(),
            workspace_id: workspaceId,
            name,
            description: body.description ? String(body.description) : null,
            status: 'active',
          }
          state.projects.push(created)
          sendJson(res, 201, created)
          return
        }
        if (method === 'GET') {
          const simProjs = sim.getScopedProjects(workspaceId).map(mapSimProject)
          const legacyProjs = state.projects.filter((p) => p.workspace_id === workspaceId)
          sendJson(res, 200, {
            items: isLegacyDefaultWs(workspaceId) ? legacyProjs : [...simProjs, ...legacyProjs],
          })
          return
        }
      }

      // Project-scoped routes
      const projMatch = rest.match(/^\/projects\/([^/]+)(.*)$/)
      if (projMatch) {
        const projectId = projMatch[1]
        const projRest = projMatch[2] || ''
        const simProject = sim.getScopedProjects(workspaceId).find((p) => p.id === projectId)
        const legacyProject = state.projects.find(
          (p) => p.id === projectId && p.workspace_id === workspaceId,
        )
        const project = simProject ? mapSimProject(simProject) : legacyProject
        if (!project) {
          sendJson(res, 404, errorEnvelope('not_found', 'Resource not found'))
          return
        }

        if (projRest === '') {
          if (method === 'PATCH') {
            if (ctx.isInactive || ctx.isExternal || ctx.isReadOnly) {
              sendJson(res, 403, errorEnvelope('forbidden', 'Current preview persona cannot update projects'))
              return
            }
            const body = await readBody(req)
            if (typeof body.name === 'string' && body.name.trim()) {
              project.name = body.name.trim()
            }
            if (typeof body.description === 'string') {
              project.description = body.description
            }
          }
          if (method === 'GET' || method === 'PATCH') {
            sendJson(res, 200, project)
            return
          }
        }
        if (projRest === '/archive' && method === 'POST') {
          if (ctx.isInactive || ctx.isExternal || ctx.isReadOnly) {
            sendJson(res, 403, errorEnvelope('forbidden', 'Current preview persona cannot archive projects'))
            return
          }
          project.status = 'archived'
          sendJson(res, 200, project)
          return
        }
        if (projRest === '/permissions' && method === 'GET') {
          const perms = isLegacyDefaultWs(workspaceId)
            ? ALL_PERMISSIONS
            : sim.getEffectiveWorkspacePermissions()
          sendJson(res, 200, { permissions: perms })
          return
        }
        if (projRest === '/members' && method === 'GET') {
          sendJson(res, 200, { items: [{ ...PREVIEW_USER, role: 'project_member' }] })
          return
        }
        if (projRest === '/storage' && method === 'GET') {
          sendJson(res, 200, { items: state.storageRoots })
          return
        }
        if (projRest === '/storage/quota' && method === 'GET') {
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
        if (projRest === '/storage/transfers' && method === 'GET') {
          sendJson(res, 200, [])
          return
        }

        // Gated endpoints matching docs/frontend-handoff/fixtures/
        if (projRest === '/acquisitions/url' && method === 'POST') {
          sendJson(res, 501, errorEnvelope('request_error', 'network_acquisition_unavailable'))
          return
        }
        if (projRest === '/operations/crawls' && method === 'POST') {
          sendJson(res, 503, errorEnvelope('request_error', 'Crawl submission is unavailable'))
          return
        }
        if (
          (projRest === '/operations/url' ||
            projRest === '/operations/api' ||
            projRest === '/operations/bronze' ||
            projRest === '/operations/silver' ||
            projRest === '/operations/gold' ||
            projRest === '/acquisitions/upload-sessions' ||
            projRest === '/acquisitions/upload') &&
          method === 'POST'
        ) {
          sendJson(
            res,
            501,
            errorEnvelope(
              'not_implemented',
              'Simulated preview mode does not execute backend operations.',
            ),
          )
          return
        }

        if (projRest === '/catalog/capabilities' && method === 'GET') {
          sendJson(res, 200, {
            can_associate: true,
            can_update: true,
            can_read_asset_content: true,
          })
          return
        }
        const evidenceMatch = projRest.match(/^\/catalog\/datasets\/([^/]+)\/evidence$/)
        if (evidenceMatch && method === 'GET') {
          const datasetExists = state.catalog.datasets.some((d) => d.id === evidenceMatch[1])
          if (!datasetExists) {
            sendJson(res, 404, errorEnvelope('not_found', 'Resource not found'))
            return
          }
          sendJson(res, 200, {
            schema: {
              state: 'available',
              items: [{ format: 'csv', preview_fixture: true, columns: ['year', 'month', 'anomaly_c'] }],
            },
            profiling: { state: 'unavailable', items: [] },
            quality: { state: 'unavailable', items: [] },
            acceptance: { state: 'unavailable', items: [] },
          })
          return
        }
        const assetProfileMatch = projRest.match(/^\/catalog\/assets\/([^/]+)\/profile$/)
        if (assetProfileMatch && method === 'GET') {
          const assetExists = state.catalog.assets.some((a) => a.id === assetProfileMatch[1])
          if (!assetExists) {
            sendJson(res, 404, errorEnvelope('not_found', 'Resource not found'))
            return
          }
          sendJson(res, 200, {
            discovery: null,
            execution_id: null,
            completed_at: null,
            is_current: false,
          })
          return
        }
        const assetPreviewMatch = projRest.match(/^\/catalog\/assets\/([^/]+)\/preview$/)
        if (assetPreviewMatch && method === 'GET') {
          const assetExists = state.catalog.assets.some((a) => a.id === assetPreviewMatch[1])
          if (!assetExists) {
            sendJson(res, 404, errorEnvelope('not_found', 'Resource not found'))
            return
          }
          sendJson(res, 200, {
            state: 'available',
            columns: ['year', 'month', 'anomaly_c'],
            rows: [
              { year: 2024, month: 1, anomaly_c: 1.24 },
              { year: 2024, month: 2, anomaly_c: 1.41 },
            ],
            truncated: true,
          })
          return
        }
        const catalogKindMatch = projRest.match(/^\/catalog\/([^/]+)(?:\/([^/]+))?$/)
        if (catalogKindMatch) {
          const kind = catalogKindMatch[1]
          const entityId = catalogKindMatch[2]
          const list = state.catalog[kind]
          if (!list) {
            sendJson(res, 404, errorEnvelope('not_found', 'Resource not found'))
            return
          }
          if (entityId) {
            const found = list.find((item) => item.id === entityId)
            if (!found) {
              sendJson(res, 404, errorEnvelope('not_found', 'Resource not found'))
              return
            }
            if (method === 'GET') {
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
          }
          if (method === 'POST' && !entityId) {
            const body = await readBody(req)
            const doc = (body.document as Record<string, unknown> | undefined) ?? body
            const created: MockCatalogEntity = {
              ...doc,
              id: typeof doc.id === 'string' ? doc.id : crypto.randomUUID(),
            }
            list.push(created)
            sendJson(res, 201, created)
            return
          }
          if (method === 'GET' && !entityId) {
            const q = (url.searchParams.get('q') ?? '').toLowerCase()
            const baseList: MockCatalogEntity[] =
              kind === 'assets' && !isLegacyDefaultWs(workspaceId)
                ? sim.getScopedAssets({ projectId }).map((a) => ({
                    id: a.id,
                    name: a.name,
                    original_filename: `${a.id}.${a.modality}`,
                    description: a.description,
                    format: a.modality,
                    media_type: a.modality === 'tabular' ? 'text/csv' : 'application/octet-stream',
                    byte_size: a.logicalSizeBytes,
                    metadata: {
                      modality: a.modality,
                      lifecycle_stage: a.lifecycleStage,
                      freshness_status: a.freshnessStatus,
                      quality_status: a.qualityStatus,
                      preview_fixture: true,
                    },
                  }))
                : list
            const filtered = q
              ? baseList.filter(
                  (item) =>
                    String(item.name ?? item.original_filename ?? '')
                      .toLowerCase()
                      .includes(q) ||
                    String(item.description ?? '')
                      .toLowerCase()
                      .includes(q),
                )
              : baseList
            sendJson(res, 200, {
              items: filtered,
              total: filtered.length,
              limit: 50,
              offset: 0,
            })
            return
          }
        }

        // Operations (match OperationList / OperationItem)
        if (projRest === '/operations' && method === 'GET') {
          const assetId = url.searchParams.get('asset_id')
          const items = assetId
            ? state.operations.filter((op) => op.output_asset_ids.includes(assetId))
            : state.operations
          sendJson(res, 200, {
            items,
            limit: 20,
            offset: 0,
            has_more: false,
          })
          return
        }
        const opMatch = projRest.match(/^\/operations\/([^/]+)$/)
        if (opMatch && method === 'GET') {
          const found = state.operations.find((op) => op.operation_id === opMatch[1])
          if (!found) {
            sendJson(res, 404, errorEnvelope('not_found', 'Resource not found'))
            return
          }
          sendJson(res, 200, found)
          return
        }

        if (projRest === '/gold/inputs' && method === 'GET') {
          sendJson(res, 200, {
            items: [
              {
                asset_id: DEFAULT_ASSET_ID,
                location_id: 'loc-preview-1',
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
          if (method === 'GET') {
            sendJson(res, 200, { items: state.goldRecipes })
            return
          }
        }
        if (projRest === '/gold/preview' && method === 'POST') {
          sendJson(res, 200, {
            schema: [
              { name: 'year', type: 'int64' },
              { name: 'anomaly_c', type: 'float64' },
            ],
            rows: [{ year: 2024, anomaly_c: 1.24 }],
            metrics: { rows: 1, preview_fixture: true },
            sampled: true,
          })
          return
        }
        if (projRest === '/transformations/assets' && method === 'GET') {
          sendJson(res, 200, {
            items: [
              {
                asset_id: DEFAULT_ASSET_ID,
                location_id: 'loc-preview-1',
                name: 'observations.csv',
                byte_size: 4096,
                columns: ['year', 'month', 'anomaly_c'],
                media_type: 'text/csv',
              },
            ],
          })
          return
        }
        if (projRest === '/transformation-recipes') {
          if (method === 'POST') {
            const body = await readBody(req)
            const now = '2026-01-01T00:00:00Z'
            const created = {
              id: crypto.randomUUID(),
              name: String(body.name ?? 'Silver recipe'),
              description: String(body.description ?? ''),
              configuration: body.configuration,
              fingerprint: 'preview-fp',
              revision: 1,
              created_by: PREVIEW_USER.id,
              updated_by: PREVIEW_USER.id,
              created_at: now,
              updated_at: now,
            }
            state.transformationRecipes.push(created)
            sendJson(res, 201, created)
            return
          }
          if (method === 'GET') {
            sendJson(res, 200, { items: state.transformationRecipes })
            return
          }
        }
        if (projRest === '/schedules' && method === 'GET') {
          sendJson(res, 200, { items: state.schedules })
          return
        }
        if (projRest === '/crawls/candidates' && method === 'GET') {
          sendJson(res, 200, { items: [], limit: 25, offset: 0, has_more: false })
          return
        }

        // Quality & acceptance preview fixtures
        if (projRest === '/quality/capabilities' && method === 'GET') {
          sendJson(res, 200, {
            items: [
              'required',
              'missing_threshold',
              'type',
              'unique',
              'allowed_values',
              'numeric_range',
              'temporal_range',
              'pattern',
              'record_count',
            ].map((id) => ({
              id,
              available: true,
              scope: id === 'record_count' ? 'dataset' : 'column',
            })),
          })
          return
        }
        if (projRest === '/quality/rules') {
          if (method === 'GET') {
            sendJson(res, 200, { items: state.qualityRules.filter((r) => !r.archived_at) })
            return
          }
          if (method === 'POST') {
            const body = await readBody(req)
            const created = {
              id: crypto.randomUUID(),
              name: String(body.name ?? 'Rule'),
              description: String(body.description ?? ''),
              current_revision: 1,
              enabled: true,
              rule_type: String(body.rule_type ?? 'required'),
              scope: String(body.scope ?? 'column'),
              column_name: typeof body.column_name === 'string' ? body.column_name : null,
              severity: String(body.severity ?? 'error'),
              archived_at: null,
            }
            state.qualityRules.push(created)
            sendJson(res, 201, { id: created.id, revision: 1 })
            return
          }
        }
        const qRuleArchive = projRest.match(/^\/quality\/rules\/([^/]+)\/archive$/)
        if (qRuleArchive && method === 'POST') {
          const found = state.qualityRules.find((r) => r.id === qRuleArchive[1])
          if (!found) {
            sendJson(res, 404, errorEnvelope('not_found', 'Resource not found'))
            return
          }
          found.archived_at = '2026-01-01T00:00:00Z'
          sendJson(res, 200, { id: found.id, status: 'archived' })
          return
        }
        if (projRest === '/quality/rule-sets') {
          if (method === 'GET') {
            sendJson(res, 200, { items: state.qualityRuleSets.filter((rs) => !rs.archived_at) })
            return
          }
          if (method === 'POST') {
            const body = await readBody(req)
            const created = {
              id: crypto.randomUUID(),
              name: String(body.name ?? 'Rule set'),
              description: String(body.description ?? ''),
              current_revision: 1,
              enabled: true,
              archived_at: null,
            }
            state.qualityRuleSets.push(created)
            sendJson(res, 201, { id: created.id, revision: 1 })
            return
          }
        }
        if (projRest === '/quality/rule-sets/validate' && method === 'POST') {
          const body = await readBody(req)
          const valid = Array.isArray(body.bindings)
          sendJson(res, 200, { valid, errors: valid ? [] : [{ message: 'bindings must be an array' }] })
          return
        }
        const qRuleSetArchive = projRest.match(/^\/quality\/rule-sets\/([^/]+)\/archive$/)
        if (qRuleSetArchive && method === 'POST') {
          const found = state.qualityRuleSets.find((rs) => rs.id === qRuleSetArchive[1])
          if (!found) {
            sendJson(res, 404, errorEnvelope('not_found', 'Resource not found'))
            return
          }
          found.archived_at = '2026-01-01T00:00:00Z'
          sendJson(res, 200, { id: found.id, status: 'archived' })
          return
        }
        if (projRest === '/quality/evaluations') {
          if (method === 'GET') {
            sendJson(res, 200, { items: state.qualityEvaluations })
            return
          }
          if (method === 'POST') {
            const body = await readBody(req)
            const created = {
              id: crypto.randomUUID(),
              asset_id: String(body.asset_id ?? ''),
              rule_set_id: String(body.rule_set_id ?? ''),
              rule_set_revision: Number(body.rule_set_revision ?? 1),
              status: 'preview_fixture',
              created_at: '2026-01-01T00:00:00Z',
            }
            state.qualityEvaluations.push(created)
            sendJson(res, 201, { id: created.id, status: created.status, outcome: 'preview_fixture' })
            return
          }
        }
        const qEvalDetail = projRest.match(/^\/quality\/evaluations\/([^/]+)$/)
        if (qEvalDetail && method === 'GET') {
          const found = state.qualityEvaluations.find((ev) => ev.id === qEvalDetail[1])
          if (!found) {
            sendJson(res, 404, errorEnvelope('not_found', 'Resource not found'))
            return
          }
          sendJson(res, 200, { evaluation: found, results: [] })
          return
        }
        const qEligibility = projRest.match(/^\/quality\/acceptance-eligibility\/([^/]+)\/([^/]+)$/)
        if (qEligibility && method === 'GET') {
          sendJson(res, 200, {
            eligible: true,
            reasons: [],
            automatic_decision: false,
          })
          return
        }
        if (projRest === '/quality/acceptance-decisions') {
          if (method === 'GET') {
            sendJson(res, 200, { items: state.acceptanceDecisions })
            return
          }
          if (method === 'POST') {
            const body = await readBody(req)
            const created = {
              id: crypto.randomUUID(),
              asset_id: String(body.asset_id ?? ''),
              evaluation_id: String(body.evaluation_id ?? ''),
              decision: String(body.decision ?? 'accept'),
              policy_ref: String(body.policy_ref ?? 'policy'),
              policy_revision: String(body.policy_revision ?? '1'),
              reason: String(body.reason ?? ''),
              created_at: '2026-01-01T00:00:00Z',
            }
            state.acceptanceDecisions.push(created)
            sendJson(res, 201, { id: created.id, decision: created.decision, created_at: created.created_at })
            return
          }
        }

        // Pipelines preview fixtures
        if (projRest === '/pipelines/capabilities' && method === 'GET') {
          sendJson(res, 200, {
            nodes: ['source', 'transform', 'quality_gate', 'gold_view'],
            limits: { nodes: 200, edges: 500 },
            planning_side_effects: false,
          })
          return
        }
        if (projRest === '/pipelines') {
          if (method === 'GET') {
            sendJson(res, 200, { items: state.pipelines.filter((p) => !p.archived_at) })
            return
          }
          if (method === 'POST') {
            const body = await readBody(req)
            const created = {
              id: crypto.randomUUID(),
              workspace_id: workspaceId,
              project_id: projectId,
              name: String(body.name ?? 'Pipeline'),
              description: String(body.description ?? ''),
              revision: 1,
              definition: body.definition ?? { nodes: [], edges: [] },
              archived_at: null,
            }
            state.pipelines.push(created)
            sendJson(res, 201, created)
            return
          }
        }
        if (projRest === '/pipelines/validate' && method === 'POST') {
          const body = await readBody(req)
          const valid = Boolean(body.definition && typeof body.definition === 'object')
          sendJson(res, 200, { valid })
          return
        }
        const pipeArchive = projRest.match(/^\/pipelines\/([^/]+)\/archive$/)
        if (pipeArchive && method === 'POST') {
          const found = state.pipelines.find((p) => p.id === pipeArchive[1])
          if (!found) {
            sendJson(res, 404, errorEnvelope('not_found', 'Resource not found'))
            return
          }
          found.archived_at = '2026-01-01T00:00:00Z'
          sendJson(res, 200, { id: found.id, status: 'archived' })
          return
        }
        if (/^\/pipelines\/[^/]+\/runs$/.test(projRest) && method === 'POST') {
          sendJson(
            res,
            501,
            errorEnvelope(
              'not_implemented',
              'Simulated preview mode does not execute pipeline runs.',
            ),
          )
          return
        }
        if (projRest === '/pipeline-runs' && method === 'GET') {
          sendJson(res, 200, { items: state.pipelineRuns })
          return
        }

        // Products, packages & publications preview fixtures
        if (projRest === '/products/capabilities' && method === 'GET') {
          sendJson(res, 200, {
            formats: ['bagit', 'frictionless-data-package-v2'],
            publication: ['local_archive'],
            s3_publication: false,
          })
          return
        }
        if (projRest === '/products') {
          if (method === 'GET') {
            sendJson(res, 200, { items: state.products })
            return
          }
          if (method === 'POST') {
            const body = await readBody(req)
            const created = {
              id: crypto.randomUUID(),
              project_id: projectId,
              name: String(body.name ?? 'Product'),
              description: String(body.description ?? ''),
              license: typeof body.license === 'string' && body.license ? body.license : null,
              status: 'active',
              metadata: body.metadata ?? {},
            }
            state.products.push(created)
            sendJson(res, 201, created)
            return
          }
        }
        const prodMatch = projRest.match(/^\/products\/([^/]+)$/)
        if (prodMatch && method === 'DELETE') {
          const found = state.products.find((p) => p.id === prodMatch[1])
          if (!found) {
            sendJson(res, 404, errorEnvelope('not_found', 'Resource not found'))
            return
          }
          found.status = 'archived'
          sendJson(res, 200, { id: found.id, status: 'archived' })
          return
        }
        const prodVerMatch = projRest.match(/^\/products\/([^/]+)\/versions$/)
        if (prodVerMatch) {
          const productId = prodVerMatch[1]
          if (method === 'GET') {
            sendJson(res, 200, { items: state.productVersions[productId] ?? [] })
            return
          }
          if (method === 'POST') {
            const body = await readBody(req)
            const created = {
              id: crypto.randomUUID(),
              asset_id: String(body.asset_id ?? ''),
              acceptance_id: String(body.acceptance_id ?? ''),
              descriptor: body.descriptor ?? {},
              created_at: '2026-01-01T00:00:00Z',
            }
            state.productVersions[productId] = [...(state.productVersions[productId] ?? []), created]
            sendJson(res, 201, created)
            return
          }
        }
        if (projRest === '/publications' && method === 'GET') {
          sendJson(res, 200, { items: state.publications })
          return
        }
        if ((projRest === '/packages' || projRest === '/publications') && method === 'POST') {
          sendJson(
            res,
            501,
            errorEnvelope(
              'not_implemented',
              'Simulated preview mode does not execute packaging or publication dispatch.',
            ),
          )
          return
        }
      }
    }

    // Fail visibly for endpoints outside the preview fixture scope
    if (method === 'GET') {
      sendJson(
        res,
        404,
        errorEnvelope('not_found', 'Endpoint not included in preview fixtures'),
      )
      return
    }
    sendJson(
      res,
      501,
      errorEnvelope('not_implemented', 'Operation not supported in preview mode'),
    )
  }
}

export function mockApiPlugin(): Plugin {
  const handleRequest = createMockApiHandler()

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
