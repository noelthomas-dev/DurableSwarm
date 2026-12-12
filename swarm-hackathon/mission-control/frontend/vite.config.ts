import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Dev: UI on 8201, /api proxied to the backend on 8200 (MC_API_TARGET to override).
const target = process.env.MC_API_TARGET ?? 'http://localhost:8200'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 8201,
    host: true,
    proxy: { '/api': { target, ws: true, changeOrigin: true } },
  },
  build: { chunkSizeWarningLimit: 1200 },
})
