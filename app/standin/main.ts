// `npm run standin`: the stand-in service on http://127.0.0.1:8765 (or the port given as the first argument).

import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createStandin } from './standin.ts';

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const port = Number(process.argv[2] ?? 8765);
createStandin({
  fixture: path.join(root, 'tests', 'data', 'fixtures', 'trio'),
  classes: path.join(root, 'src', 'scorista', 'reader', 'classes_v2.json'),
}).listen(port, '127.0.0.1', () => console.log(`stand-in service on http://127.0.0.1:${port}`));
