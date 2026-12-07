// The reading host against an engine stand-in in memory: stopping a document that waits, stopping one while its file is
// being sent, and deleting either, without anything left hanging.

import { EventEmitter } from 'node:events';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { expect, it } from 'vitest';
import type { Engine } from '../src/main/engine';
import { Host } from '../src/main/host';
import { Library } from '../src/main/library';
import type { Reading } from '../src/shared/flow';
import type { ServiceRequest, ServiceResponse } from '../src/shared/service';

const json = (status: number, value: unknown): ServiceResponse => ({ status, type: 'application/json', body: new TextEncoder().encode(JSON.stringify(value)).buffer as ArrayBuffer });

class FakeEngine extends EventEmitter {
  state = { state: 'ready' as const };
  calls: string[] = [];
  /** The upload answers when this is called. */
  release: (() => void) | null = null;
  cancelled = false;
  async request(r: ServiceRequest): Promise<ServiceResponse> {
    this.calls.push(`${r.method} ${r.path}`);
    if (r.path === '/project/open') return json(200, {});
    if (r.path === '/project') return json(200, { pages: [] });
    if (r.path.startsWith('/pages?')) {
      await new Promise<void>((resolve) => { this.release = resolve; });
      return json(202, { job: { id: 'j1', state: 'running', progress: null }, pages: ['0001'] });
    }
    if (r.path === '/jobs/j1/cancel') {
      this.cancelled = true;
      return json(200, {});
    }
    if (r.path === '/jobs/j1') return json(200, { id: 'j1', state: this.cancelled ? 'cancelled' : 'running', progress: null });
    return json(404, { error: 'no' });
  }
}

it('stops a waiting document at once and one being sent as soon as its job exists; deleting waits for neither', async () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'scorista-host-'));
  const file = path.join(dir, 'a.png');
  writeFileSync(file, 'png');
  const engine = new FakeEngine();
  const readings = new Map<string, Reading>();
  const host = new Host(new Library(dir), engine as unknown as Engine, { documents: () => {}, reading: (r) => readings.set(r.document, r) });
  const { documents: [first] } = await host.open([file]);
  const { documents: [second] } = await host.open([path.join(dir, 'b.pdf')]);
  await new Promise((r) => setTimeout(r, 50));
  expect(readings.get(first.id)!.state).toBe('reading');
  expect(readings.get(second.id)!.state).toBe('waiting');

  await host.stop(second.id);
  expect(readings.get(second.id)!.state).toBe('stopped');
  await host.remove(second.id);

  // Stopped while the file is still on its way: the job is cancelled the moment it exists.
  await host.stop(first.id);
  expect(readings.get(first.id)!.state).toBe('stopping');
  engine.release!();
  const end = Date.now() + 5000;
  while (readings.get(first.id)!.state === 'stopping' && Date.now() < end) await new Promise((r) => setTimeout(r, 20));
  expect(engine.cancelled).toBe(true);
  expect(readings.get(first.id)!.state).toBe('stopped');
  expect(engine.calls.filter((c) => c.startsWith('POST /pages'))).toHaveLength(1);
  await host.remove(first.id);
  expect(await new Library(dir).list()).toEqual([]);
});

it('refuses editor calls outside the allowlist before opening a project', async () => {
  const engine = new FakeEngine();
  const host = new Host(new Library(mkdtempSync(path.join(tmpdir(), 'scorista-editor-'))), engine as unknown as Engine,
    { documents() {}, reading() {} });
  for (const [method, route] of [['GET', '/project'], ['POST', '/project/open'], ['GET', '/editor/commands'],
    ['PUT', '/editor/undo'], ['GET', '/editor/document?x=1'], ['DELETE', '/editor/document']]) {
    await expect(host.editor('d123456', method, route)).rejects.toThrow('Not a route of the editor');
  }
  expect(engine.calls).toEqual([]);
});

it('finishes an editor write before a preview can open another document', async () => {
  const library = new Library(mkdtempSync(path.join(tmpdir(), 'scorista-queue-')));
  const a = await library.create('Winds', []), b = await library.create('Strings', []);
  const engine = new FakeEngine();
  const seen: ServiceRequest[] = [];
  let started!: () => void, finish!: () => void;
  const writing = new Promise<void>((resolve) => { started = resolve; });
  const held = new Promise<void>((resolve) => { finish = resolve; });
  engine.request = async (r) => {
    seen.push(r);
    if (r.path === '/editor/commands') { started(); await held; }
    return json(200, {});
  };
  const host = new Host(library, engine as unknown as Engine, { documents() {}, reading() {} });
  const body = { request: 'write-1', base_revision: 3, ops: [] };
  const edit = host.editor(a.id, 'POST', '/editor/commands', body);
  await writing;
  const preview = host.get(b.id, '/musicxml');
  await new Promise((resolve) => setImmediate(resolve));
  expect(seen).toHaveLength(2);
  finish();
  await Promise.all([edit, preview]);
  expect(seen.map((r) => r.path)).toEqual(['/project/open', '/editor/commands', '/project/open', '/musicxml']);
  expect(seen[1]).toEqual({ method: 'POST', path: '/editor/commands', type: 'application/json', body: JSON.stringify(body) });
  expect([seen[0], seen[2]].map((r) => JSON.parse(r.body as string).folder)).toEqual([a.id, b.id]);
});
