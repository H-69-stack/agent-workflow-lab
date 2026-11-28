import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// The API defaults to 8100 (see backend/lab/serve.py).  Proxying keeps the browser on a
// single origin, so the SSE stream needs no CORS preflight and the dev server can be
// reached from another machine on the LAN without extra configuration.
export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5273,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8100',
        changeOrigin: true,
        // SSE must not be buffered by the proxy or the stream appears to hang.
        configure: (proxy) => {
          proxy.on('proxyRes', (proxyRes) => {
            if (String(proxyRes.headers['content-type'] || '').includes('event-stream')) {
              proxyRes.headers['cache-control'] = 'no-cache'
            }
          })
        },
      },
    },
  },
})
