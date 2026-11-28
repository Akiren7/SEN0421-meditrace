import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// https://vite.dev/config/  ·  https://vitest.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // Live mode (default): /api/* → FastAPI backend on port 8000 (prefix removed), including the
    // alarm WebSocket /api/ws/alarms (ws: true). `npm run dev:mock` runs without a backend.
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        ws: true,
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
    // Tests use the mock data source unless a test renders the live mode explicitly.
    env: { VITE_DATA_MODE: 'mock' },
    coverage: {
      provider: 'v8',
      include: ['src/**/*.{ts,tsx}'],
      exclude: ['src/**/*.test.{ts,tsx}', 'src/test/**', 'src/main.tsx', 'src/vite-env.d.ts'],
      reporter: ['text-summary', 'json-summary'],
      reportsDirectory: 'coverage',
      // IEEE 1012 integrity level 2 (ARC-008): line coverage ≥ 60 % (test plan §3).
      thresholds: { lines: 60 },
    },
  },
})
