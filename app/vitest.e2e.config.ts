import { defineConfig } from 'vitest/config';

// End-to-end tests: the browser entry against the stand-in service, in Chromium through Playwright (`npm run e2e`).
export default defineConfig({
  cacheDir: '.cache/vite',
  test: { include: ['e2e/**/*.e2e.ts'], environment: 'node', testTimeout: 60000, hookTimeout: 120000, fileParallelism: false },
});
