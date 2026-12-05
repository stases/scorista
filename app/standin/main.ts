// `npm run standin`: the stand-in service on http://127.0.0.1:8765 (or the port given after `--`).

import type { AddressInfo } from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createStandin } from './standin.ts';

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const server = createStandin({ fixture: path.join(root, 'tests', 'data', 'fixtures', 'trio') });
server.listen(Number(process.argv[2] ?? 8765), '127.0.0.1', () =>
  console.log(`stand-in service on http://127.0.0.1:${(server.address() as AddressInfo).port}`));
