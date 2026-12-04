// macOS file systems ignore letter case, so two names that differ only by case would collide in a checkout there.

import { readdirSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, it } from 'vitest';

const SKIP = new Set(['node_modules', 'dist', 'dist-electron', 'release', '.cache']);

function clashes(dir: string): string[] {
  const entries = readdirSync(dir, { withFileTypes: true }).filter((e) => !SKIP.has(e.name));
  const seen = new Map<string, string>();
  const found: string[] = [];
  for (const e of entries) {
    const key = e.name.toLowerCase();
    if (seen.has(key)) found.push(`${path.join(dir, seen.get(key)!)} and ${e.name}`);
    seen.set(key, e.name);
    if (e.isDirectory()) found.push(...clashes(path.join(dir, e.name)));
  }
  return found;
}

it('has no two file names in app/ that differ only by letter case', () => {
  expect(clashes(fileURLToPath(new URL('..', import.meta.url)))).toEqual([]);
});
