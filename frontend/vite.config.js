import { defineConfig } from 'vite';

const BACKEND_TARGET = process.env.VITE_BACKEND_URL || 'http://127.0.0.1:8001';

export default defineConfig({
  server: {
    host: '0.0.0.0',
    port: 5173,
    proxy: {
      '/documents': { target: BACKEND_TARGET, changeOrigin: true },
      '/health': { target: BACKEND_TARGET, changeOrigin: true },
      '/stats': { target: BACKEND_TARGET, changeOrigin: true },
      '/search': { target: BACKEND_TARGET, changeOrigin: true },
      '/cross-verify': { target: BACKEND_TARGET, changeOrigin: true },
      '/export': { target: BACKEND_TARGET, changeOrigin: true },
    },
  },
});
