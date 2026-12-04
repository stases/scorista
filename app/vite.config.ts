import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

// The renderer. `npm run web` serves web.html, the browser-only entry, together with the sample bundle.
export default defineConfig({
  base: './',
  cacheDir: '.cache/vite',
  plugins: [react()],
  build: { outDir: 'dist', emptyOutDir: true, rollupOptions: { input: 'index.html' } },
  server: { host: '127.0.0.1' },
  test: { include: ['tests/**/*.test.ts'], environment: 'node' },
});
