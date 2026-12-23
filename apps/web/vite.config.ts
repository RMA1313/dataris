import { defineConfig, type ViteUserConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import type { PluginOption } from 'vite'
import { resolveRuntimeMode } from './runtime-mode.ts'

export default defineConfig(async ({ command, mode, isPreview }): Promise<ViteUserConfig> => {
  if (mode === 'test') process.env.NODE_ENV = 'test'

  const runtime = resolveRuntimeMode({
    command,
    mode,
    isPreview: Boolean(isPreview),
    env: process.env,
  })

  const plugins: PluginOption[] = [react()]
  if (runtime.enableMockApi) {
    const { mockApiPlugin } = await import('./mock-api.ts')
    plugins.push(mockApiPlugin())
  }

  const proxy = runtime.proxyTarget
    ? {
        '/api': {
          target: runtime.proxyTarget,
          changeOrigin: true,
        },
      }
    : undefined

  return {
    plugins,
    define: {
      __DATARIS_PREVIEW_MODE__: JSON.stringify(runtime.enableMockApi),
    },
    server: {
      host: '0.0.0.0',
      port: 3000,
      allowedHosts: true,
      ...(proxy ? { proxy } : {}),
    },
    preview: {
      host: '0.0.0.0',
      port: 3000,
      allowedHosts: true,
      ...(proxy ? { proxy } : {}),
    },
    test: {
      environment: 'jsdom',
      setupFiles: './src/test/setup.ts',
      restoreMocks: true,
    },
  }
})
