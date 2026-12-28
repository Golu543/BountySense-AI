import { loadEnv } from 'vite'
import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'

export default defineConfig(({ mode }) => {
  const target = new URL(
    loadEnv(mode, process.cwd(), 'BOUNTYSENSE_').BOUNTYSENSE_API_URL || 'http://127.0.0.1:8002',
  )
  if (
    !['http:', 'https:'].includes(target.protocol) ||
    target.username ||
    target.password ||
    target.pathname !== '/' ||
    target.search ||
    target.hash
  )
    throw Error('Use a backend origin without credentials or a path.')
  const proxy = {
    '^/api/(health|ready|v1/demo|v3/opportunities|miner/v1/search)$': {
      target: target.origin,
      changeOrigin: true,
      rewrite: (url: string) => url.slice(4),
    },
  }
  return {
    plugins: [react(), tailwind()],
    build: {
      rollupOptions: {
        output: { manualChunks: { react: ['react', 'react-dom/client', 'react-router-dom'] } },
      },
    },
    server: { host: '127.0.0.1', proxy },
    preview: { host: '127.0.0.1', proxy },
    test: { environment: 'jsdom', setupFiles: './src/test-setup.ts', restoreMocks: true },
  }
})
