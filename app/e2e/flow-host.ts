// The simple flow's host for the browser entry (web.html?host=<address>), for the browser end-to-end test: the same
// documents, engine (the stand-in) and readings as in the Electron app (src/main), served over HTTP to the page. Files
// dropped on the page are uploaded here and saved before they are opened; exports are written to a folder.

import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs';
import { createServer, type IncomingMessage, type Server } from 'node:http';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { Engine, engineCommand, modelsFolder } from '../src/main/engine';
import { Host } from '../src/main/host';
import { Library } from '../src/main/library';
import { mxl } from '../src/main/mxl';
import { EXPORTS, type ExportFormat } from '../src/shared/flow';

export interface FlowHost {
  server: Server;
  address: string;
  data: string;
  exports: string;
  engine: Engine;
  close(): Promise<void>;
}

const body = (req: IncomingMessage) => new Promise<Buffer>((resolve) => {
  const chunks: Buffer[] = [];
  req.on('data', (c: Buffer) => chunks.push(c));
  req.on('end', () => resolve(Buffer.concat(chunks)));
});

export async function startFlowHost(repo: string, env: NodeJS.ProcessEnv = process.env): Promise<FlowHost> {
  const data = mkdtempSync(path.join(tmpdir(), 'scorista-web-'));
  const exports = path.join(data, 'exports'), uploads = path.join(data, 'uploads');
  mkdirSync(exports, { recursive: true });
  const library = new Library(data);
  const where = { packaged: false, resources: '', repo, env };
  const engine = new Engine((token) => engineCommand(where, { projects: library.projects, models: modelsFolder(where) }, token, process.pid),
    path.join(data, 'logs', 'engine-process.log'));
  const events: { n: number; channel: string; value: unknown }[] = [];
  const waiting: (() => void)[] = [];
  const emit = (channel: string, value: unknown) => {
    events.push({ n: events.length + 1, channel, value });
    waiting.splice(0).forEach((f) => f());
  };
  const host = new Host(library, engine, { documents: (list) => emit('documents', list), reading: (r) => emit('reading', r) });
  engine.on('state', (s) => emit('engine', s));
  await engine.start();

  const calls: Record<string, (...args: never[]) => unknown> = {
    state: async () => ({ documents: await host.list(), readings: host.currentReadings(), engine: engine.state, show: null }),
    get: async (doc: string, route: string) => {
      const r = await host.get(doc, route);
      return { status: r.status, type: r.type, body: Buffer.from(r.body).toString('base64') };
    },
    stop: (doc: string) => host.stop(doc),
    rename: (doc: string, name: string) => host.rename(doc, name),
    remove: (doc: string) => host.remove(doc),
    about: async () => ({ version: 'web', models: null }),
    export: async (doc: string, format: ExportFormat, payload?: string) => {
      const kind = EXPORTS.find((e) => e.format === format)!;
      const info = await library.get(doc);
      const bytes = format === 'mxl' ? mxl(await host.musicxml(doc)) : format === 'musicxml' ? Buffer.from(await host.musicxml(doc))
        : format === 'midi' && payload ? Buffer.from(payload, 'base64') : null;
      if (!bytes) return { ok: false, error: 'Not in the browser.' };
      writeFileSync(path.join(exports, `${info!.name}.${kind.extension}`), bytes);
      return { ok: true };
    },
  };

  const server = createServer(async (req, res) => {
    res.setHeader('access-control-allow-origin', '*');
    res.setHeader('access-control-allow-headers', 'content-type');
    if (req.method === 'OPTIONS') return void res.end();
    const url = new URL(req.url!, 'http://x');
    try {
      let result: unknown;
      if (url.pathname === '/events') {
        const since = Number(url.searchParams.get('since') ?? 0);
        if (events.length <= since) await new Promise<void>((resolve) => {
          waiting.push(resolve);
          setTimeout(resolve, 10000);
        });
        result = events.slice(since);
      } else if (url.pathname === '/drop') {
        const files = JSON.parse((await body(req)).toString()) as { name: string; data: string }[];
        const dir = mkdtempSync(path.join(uploads + '-'));
        const paths = files.map((f) => {
          const p = path.join(dir, path.basename(f.name));
          writeFileSync(p, Buffer.from(f.data, 'base64'));
          return p;
        });
        const { documents, refused } = await host.open(paths);
        if (documents.length) emit('show', documents[0].id);
        if (refused.length) emit('refused', refused.map((p) => path.basename(p)));
        result = null;
      } else {
        const fn = calls[url.pathname.slice(1)];
        if (!fn) throw new Error(`no call ${url.pathname}`);
        result = (await fn(...(JSON.parse((await body(req)).toString() || '[]') as never[]))) ?? null;
      }
      res.setHeader('content-type', 'application/json');
      res.end(JSON.stringify(result));
    } catch (error) {
      res.statusCode = 500;
      res.end(JSON.stringify({ error: error instanceof Error ? error.message : String(error) }));
    }
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  const port = (server.address() as { port: number }).port;
  return {
    server, address: `http://127.0.0.1:${port}`, data, exports, engine,
    close: async () => {
      waiting.splice(0).forEach((f) => f());
      server.closeAllConnections();
      await new Promise((resolve) => server.close(resolve));
      await engine.stop();
    },
  };
}
