import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const target = process.env.API_PROXY_TARGET || 'http://127.0.0.1:8080';
const apiPaths = ['/auth', '/products', '/cart', '/orders', '/payments', '/reviews', '/health'];

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: Object.fromEntries(apiPaths.map((path) => [path, { target, changeOrigin: true }])),
  },
  build: { sourcemap: false },
});
