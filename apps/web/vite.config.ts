import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import { mockApiPlugin } from './mock-api'

export default defineConfig(({ mode }) => {
  if (mode === 'test') process.env.NODE_ENV = 'test'

  const apiOrigin = process.env.DATARIS_API_ORIGIN

  return {
    plugins: [react(), ...(apiOrigin ? [] : [mockApiPlugin()])],
    server: {
      host: '0.0.0.0',
      port: 3000,
      allowedHosts: true,
      ...(apiOrigin
        ? {
            proxy: {
              '/api': {
                target: apiOrigin,
                changeOrigin: true,
              },
            },
          }
        : {}),
    },
    preview: {
      host: '0.0.0.0',
      port: 3000,
      allowedHosts: true,
    },
    test: {
      environment: 'jsdom',
      setupFiles: './src/test/setup.ts',
      restoreMocks: true,
    },
  }
})
