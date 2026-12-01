import { defineConfig } from 'vite'
import { readFileSync } from 'node:fs'

const allowed = new Set([
  'localhost:8791',
  '127.0.0.1:8791'
])

export default defineConfig({
  plugins: [{
    name: 'chronos-local-control',
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        if (!allowed.has(req.headers.host || '')) {
          res.statusCode = 403
          res.end('Host denied')
          return
        }

        if (req.url?.startsWith('/api/')) {
          const origin = req.headers.origin

          if (origin && ![
            'http://localhost:8791',
            'http://127.0.0.1:8791'
          ].includes(origin)) {
            res.statusCode = 403
            res.end('Origin denied')
            return
          }

          if (req.method === 'POST' &&
              req.headers['sec-fetch-site'] === 'cross-site') {
            res.statusCode = 403
            res.end('Cross-site request denied')
            return
          }
        }

        next()
      })
    }
  }],
  server: {
    host: '127.0.0.1',
    port: 8791,
    strictPort: true,
    cors: false,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8790',
        changeOrigin: true,
        configure(proxy) {
          proxy.on('proxyReq', request => {
            request.setHeader(
              'Authorization',
              'Bearer ' + readFileSync(
                new URL('../storage/.api-token', import.meta.url),
                'utf8'
              ).trim()
            )
            request.removeHeader('Origin')
          })
        }
      }
    }
  }
})
