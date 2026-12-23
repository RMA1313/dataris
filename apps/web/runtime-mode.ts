export type RuntimeMode = 'preview' | 'connected'

export interface ResolveRuntimeModeOptions {
  command: 'build' | 'serve'
  mode: string
  isPreview?: boolean
  env: Record<string, string | undefined>
}

export interface ResolvedRuntimeMode {
  runtimeMode: RuntimeMode
  apiOrigin: string | undefined
  proxyTarget: string | undefined
  enableMockApi: boolean
}

const DEFAULT_DEV_API_ORIGIN = 'http://127.0.0.1:8000'

function validateOrigin(raw: string): string {
  let parsed: URL
  try {
    parsed = new URL(raw)
  } catch {
    throw new Error(
      `Invalid DATARIS_API_ORIGIN "${raw}". Expected an absolute http:// or https:// URL.`,
    )
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    throw new Error(
      `Invalid DATARIS_API_ORIGIN protocol "${parsed.protocol}". Expected "http:" or "https:".`,
    )
  }
  return parsed.origin
}

/**
 * Resolves whether Vite runs in explicit Preview mode (synthetic fixtures) or
 * Connected mode (real backend proxy or same-origin routing).
 *
 * Preview mode NEVER activates implicitly when DATARIS_API_ORIGIN is unset;
 * it requires DATARIS_PREVIEW_MODE=true and is rejected during production builds.
 */
export function resolveRuntimeMode({
  command,
  mode,
  isPreview = false,
  env,
}: ResolveRuntimeModeOptions): ResolvedRuntimeMode {
  const rawPreview = (env.DATARIS_PREVIEW_MODE ?? '').trim().toLowerCase()
  const rawOrigin = (env.DATARIS_API_ORIGIN ?? '').trim()

  if (rawPreview !== '' && rawPreview !== 'true' && rawPreview !== 'false') {
    throw new Error(
      `Invalid DATARIS_PREVIEW_MODE value "${env.DATARIS_PREVIEW_MODE}". Expected "true" or "false".`,
    )
  }

  const previewRequested = rawPreview === 'true'
  const apiOrigin = rawOrigin ? validateOrigin(rawOrigin) : undefined

  if (mode === 'test') {
    return {
      runtimeMode: 'connected',
      apiOrigin,
      proxyTarget: undefined,
      enableMockApi: false,
    }
  }

  if (previewRequested && command === 'build') {
    throw new Error(
      'Refusing to run production build with DATARIS_PREVIEW_MODE=true. Preview mode is restricted to dev and preview servers.',
    )
  }

  if (previewRequested && apiOrigin) {
    throw new Error(
      'Conflicting configuration: DATARIS_PREVIEW_MODE=true cannot be combined with DATARIS_API_ORIGIN.',
    )
  }

  if (previewRequested) {
    return {
      runtimeMode: 'preview',
      apiOrigin: undefined,
      proxyTarget: undefined,
      enableMockApi: true,
    }
  }

  // Connected mode:
  // - In `vite` dev server: proxy /api to DATARIS_API_ORIGIN or default local API (http://127.0.0.1:8000).
  // - In `vite preview`: proxy /api only when DATARIS_API_ORIGIN is explicitly provided;
  //   otherwise rely on same-origin routing with NO mock fallback.
  // - In `vite build`: no dev proxy, no mock API.
  const proxyTarget =
    command === 'serve'
      ? isPreview
        ? apiOrigin
        : (apiOrigin ?? DEFAULT_DEV_API_ORIGIN)
      : undefined

  return {
    runtimeMode: 'connected',
    apiOrigin,
    proxyTarget,
    enableMockApi: false,
  }
}
