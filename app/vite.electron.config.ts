import { defineConfig } from 'vite';

// The main process (--mode main) and the preload script (--mode preload), each one CommonJS file for Node. They are
// built separately because a sandboxed preload script cannot load a second file.
export default defineConfig(({ mode }) => ({
  build: {
    ssr: true,
    target: 'node22',
    outDir: 'dist-electron',
    emptyOutDir: mode === 'main',
    minify: false,
    rollupOptions: {
      input: { [mode]: mode === 'main' ? 'src/main/main.ts' : 'src/preload/preload.ts' },
      external: ['electron', /^node:/],
      output: { format: 'cjs', entryFileNames: '[name].cjs' },
    },
  },
}));
