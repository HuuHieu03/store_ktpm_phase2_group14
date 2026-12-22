import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig(({ mode }) => {
  const target = loadEnv(mode, process.cwd(), 'API_').API_TARGET || 'http://127.0.0.1:18080'
  const proxy = { '/api': { target, changeOrigin: true } }
  return { plugins: [react()], server: { proxy }, preview: { proxy } }
})
