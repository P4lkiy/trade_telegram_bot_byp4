import react from '@vitejs/plugin-react'
import { fileURLToPath } from 'node:url'
import { defineConfig, loadEnv, type ViteDevServer } from 'vite'

const projectRoot = fileURLToPath(new URL('../..', import.meta.url))

const miniappApiPaths = [
  'health',
  'auth/telegram-miniapp',
  'me(?:/(?:preferred-language|notification-preferences))?',
  'access-codes/redeem',
  'catalog/products(?:/[a-zA-Z0-9_-]+)?',
  'cart(?:/items/[a-fA-F0-9-]+)?',
  'delivery-methods',
  'orders(?:/checkout|/[a-fA-F0-9-]+)?',
]
const miniappApiPattern = `^/api/(?:${miniappApiPaths.join('|')})(?=\\?|$)`
const miniappApiMatcher = new RegExp(miniappApiPattern)

function configureApiBoundary(server: Pick<ViteDevServer, 'middlewares'>) {
  server.middlewares.use((request, response, next) => {
    const path = request.url ?? ''
    if (path.startsWith('/api/') && !miniappApiMatcher.test(path)) {
      response.statusCode = 404
      response.setHeader('Content-Type', 'text/plain')
      response.end('Not found')
      return
    }
    next()
  })
}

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
  const miniappUrl = publicUrl(
    loadEnv(mode, projectRoot, 'CUSTOMER_MINIAPP_URL').CUSTOMER_MINIAPP_URL,
    'CUSTOMER_MINIAPP_URL',
  )

  return {
    plugins: [
      react(),
      {
        name: 'miniapp-api-boundary',
        configureServer: configureApiBoundary,
        configurePreviewServer: configureApiBoundary,
      },
    ],
    define: {
      'import.meta.env.VITE_SUPPORT_URL': JSON.stringify(
        publicUrl(links.MINIAPP_SUPPORT_URL, 'MINIAPP_SUPPORT_URL'),
      ),
      'import.meta.env.VITE_FEEDBACK_URL': JSON.stringify(
        publicUrl(links.MINIAPP_FEEDBACK_URL, 'MINIAPP_FEEDBACK_URL'),
      ),
    },
    server: {
      allowedHosts: miniappUrl ? [new URL(miniappUrl).hostname] : [],
      proxy: {
        [miniappApiPattern]: {
          target: 'http://127.0.0.1:8000',
          changeOrigin: true,
          rewrite: (path) => path.replace(/^\/api/, ''),
        },
      },
    },
  }
})
