import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

export default defineConfig(({ mode }) => {
  if (mode === 'test') process.env.NODE_ENV = 'test'

  return {
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target: process.env.DATARIS_API_ORIGIN ?? 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: './src/test/setup.ts',
    restoreMocks: true,
  },
  }
})
