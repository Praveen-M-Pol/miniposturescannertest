import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

// The API requires X-API-Key to start scans. In production nginx adds it; in
// development this proxy does, reading the key the backend generates on first
// start (backend/.api_key, git-ignored) or GAUNTLET_API_KEY if set.
const KEY_FILE = fileURLToPath(new URL('../backend/.api_key', import.meta.url));

function devApiKey(): string | undefined {
  if (process.env.GAUNTLET_API_KEY) return process.env.GAUNTLET_API_KEY;
  try {
    return readFileSync(KEY_FILE, 'utf8').trim() || undefined;
  } catch {
    return undefined; // backend not started yet; read again on the next request
  }
}

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        configure: (proxy) => {
          proxy.on('proxyReq', (proxyReq) => {
            const key = devApiKey();
            if (key) proxyReq.setHeader('X-API-Key', key);
          });
        },
      },
    },
  },
  build: {
    sourcemap: false,
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    css: false,
  },
});
