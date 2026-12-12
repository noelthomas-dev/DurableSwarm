import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Dev: UI on 8301, /api proxied to the agent-ops backend on 8300 (AGENT_OPS_API_TARGET to override).
const target = process.env.AGENT_OPS_API_TARGET ?? 'http://localhost:8300'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 8301,
    host: true,
    proxy: { '/api': { target, ws: true, changeOrigin: true } },
  },
  preview: { port: 8301, host: true, proxy: { '/api': { target, ws: true, changeOrigin: true } } },
})
