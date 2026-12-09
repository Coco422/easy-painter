import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'
import { parseChangelog } from './src/lib/release'
import { easyPainterMock } from './mock/plugin'

const projectRoot = fileURLToPath(new URL('..', import.meta.url))
const appVersion = readFileSync(resolve(projectRoot, 'VERSION'), 'utf-8').trim()
const appReleases = parseChangelog(readFileSync(resolve(projectRoot, 'CHANGELOG.md'), 'utf-8'))
const apiProxyTarget = process.env.VITE_API_PROXY_TARGET || 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [vue(), tailwindcss(), easyPainterMock()],
  define: {
    __APP_VERSION__: JSON.stringify(appVersion || 'dev'),
    __APP_RELEASES__: JSON.stringify(appReleases),
  },
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes('node_modules')) return
          if (id.includes('/vue-router/') || id.includes('/@vue/') || id.includes('/vue/')) return 'vue-vendor'
          if (id.includes('/lucide-vue-next/')) return 'lucide-icons'
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      '^/(llms(-full)?\\.txt|mcp/(install\\.md|skill/SKILL\\.md|easy-painter-skill\\.zip))$': { target: apiProxyTarget, changeOrigin: true },
      '/.well-known': { target: apiProxyTarget, changeOrigin: true },
      '/api': {
        target: apiProxyTarget,
        changeOrigin: true,
      },
    },
  },
})
