import react from '@vitejs/plugin-react'
import { fileURLToPath } from 'node:url'
import { defineConfig, loadEnv } from 'vite'

const projectRoot = fileURLToPath(new URL('../..', import.meta.url))

function publicUrl(value: string | undefined, name: string): string {
  if (!value?.trim()) return ''

  let url: URL
  try {
    url = new URL(value.trim())
  } catch {
    throw new Error(`${name} must be a valid HTTPS URL`)
  }

  if (url.protocol !== 'https:' || !url.hostname || url.username || url.password) {
    throw new Error(`${name} must be a valid HTTPS URL without credentials`)
  }

  return url.toString()
}

export default defineConfig(({ mode }) => {
  const links = loadEnv(mode, projectRoot, [
    'MINIAPP_SUPPORT_URL',
    'MINIAPP_FEEDBACK_URL',
  ])

  return {
    plugins: [react()],
    define: {
      'import.meta.env.VITE_SUPPORT_URL': JSON.stringify(
        publicUrl(links.MINIAPP_SUPPORT_URL, 'MINIAPP_SUPPORT_URL'),
      ),
      'import.meta.env.VITE_FEEDBACK_URL': JSON.stringify(
        publicUrl(links.MINIAPP_FEEDBACK_URL, 'MINIAPP_FEEDBACK_URL'),
      ),
    },
    server: {
      proxy: {
        '/api': {
          target: 'http://127.0.0.1:8000',
          changeOrigin: true,
          rewrite: (path) => path.replace(/^\/api/, ''),
        },
      },
    },
  }
})
