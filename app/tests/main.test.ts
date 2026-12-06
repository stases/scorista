// The main process's parts that need no Electron: the documents on disk, compressed MusicXML, and the engine's
// lifecycle (against a small engine written for the test: it says its port, wants the token, and starts a child of its
// own, so that stopping it must stop its whole process group).

import { execFileSync, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { inflateRawSync } from 'node:zlib';
import { afterEach, describe, expect, it } from 'vitest';
import { Engine, engineCommand } from '../src/main/engine';
import { cleanName, Library } from '../src/main/library';
import { mxl } from '../src/main/mxl';

const temp = () => mkdtempSync(path.join(tmpdir(), 'scorista-test-'));
const alive = (pid: number) => {
  try {
    process.kill(pid, 0);
    return true;
  } catch {
    return false;
  }
};
const until = async (test: () => boolean, ms = 5000) => {
  const end = Date.now() + ms;
  while (!test()) {
    if (Date.now() > end) throw new Error('timed out');
    await new Promise((r) => setTimeout(r, 25));
  }
};

describe('documents on disk', () => {
  it('makes, lists newest first, renames and removes documents with their project folders', async () => {
    const root = temp();
    const library = new Library(root);
    const a = await library.create('  Quartet\n  in D ', ['q.pdf'], new Date('2026-12-04T10:00:00Z'));
    const b = await library.create('', ['p1.png', 'p2.png'], new Date('2026-12-05T10:00:00Z'));
    expect(a.name).toBe('Quartet in D');
    expect(b.name).toBe('Untitled');
    expect((await library.list()).map((d) => d.id)).toEqual([b.id, a.id]);
    mkdirSync(library.folder(a.id), { recursive: true });
    writeFileSync(path.join(library.folder(a.id), 'project.json'), '{}');
    await library.update(a.id, { name: 'Renamed', pages: 3 });
    expect(await library.get(a.id)).toMatchObject({ name: 'Renamed', pages: 3, sources: ['q.pdf'] });
    await library.remove(a.id);
    expect(existsSync(library.folder(a.id))).toBe(false);
    expect((await library.list()).map((d) => d.id)).toEqual([b.id]);
    // A file that is not a document's is not listed; an id that is not one is refused.
    writeFileSync(path.join(root, 'documents', 'notes.json'), '{}');
    expect(await library.list()).toHaveLength(1);
    expect(() => library.folder('../x')).toThrow();
    expect(cleanName('a'.repeat(200))).toHaveLength(120);
  });
});

describe('compressed MusicXML', () => {
  /** The entries of a ZIP archive, from its central directory. */
  function unzip(zip: Buffer): { name: string; data: Buffer; method: number }[] {
    const end = zip.lastIndexOf(Buffer.from([0x50, 0x4b, 0x05, 0x06]));
    const count = zip.readUInt16LE(end + 10);
    let at = zip.readUInt32LE(end + 16);
    const out = [];
    for (let i = 0; i < count; i++) {
      const method = zip.readUInt16LE(at + 10), size = zip.readUInt32LE(at + 20), nameLength = zip.readUInt16LE(at + 28);
      const local = zip.readUInt32LE(at + 42);
      const name = zip.toString('utf8', at + 46, at + 46 + nameLength);
      const start = local + 30 + zip.readUInt16LE(local + 26) + zip.readUInt16LE(local + 28);
      const raw = zip.subarray(start, start + size);
      out.push({ name, method, data: method === 8 ? inflateRawSync(raw) : raw });
      at += 46 + nameLength + zip.readUInt16LE(at + 30) + zip.readUInt16LE(at + 32);
    }
    return out;
  }

  it('holds the mimetype first and stored, the container, and the score', () => {
    const xml = '<?xml version="1.0"?>\n<score-partwise version="4.0"><work><work-title>Trio é</work-title></work></score-partwise>\n';
    const entries = unzip(mxl(xml));
    expect(entries.map((e) => e.name)).toEqual(['mimetype', 'META-INF/container.xml', 'score.musicxml']);
    expect(entries[0]).toMatchObject({ method: 0 });
    expect(entries[0].data.toString()).toBe('application/vnd.recordare.musicxml');
    expect(entries[1].data.toString()).toContain('full-path="score.musicxml"');
    expect(entries[2].data.toString('utf8')).toBe(xml);
  });

  it('is read by Python\'s zipfile with its checksums', () => {
    const python = process.env.SCORISTA_PYTHON ?? 'python3';
    if (spawnSync(python, ['--version']).status !== 0) return;
    const file = path.join(temp(), 'a.mxl');
    writeFileSync(file, mxl('<score-partwise/>'));
    const out = execFileSync(python, ['-c', `import zipfile,sys; z=zipfile.ZipFile(sys.argv[1]); assert z.testzip() is None; print(z.read("score.musicxml").decode())`, file]);
    expect(out.toString().trim()).toBe('<score-partwise/>');
  });
});

describe('the engine process', () => {
  // The test engine: says its port, wants the token, starts a child that stays (as uv starts Python), and exits
  // when told to by a file (to die "on its own").
  const script = `
    const http = require('node:http');
    const { spawn } = require('node:child_process');
    const token = process.env.SCORISTA_TOKEN;
    const [dieFile, pidFile] = process.argv.slice(2);
    const child = spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)'], { stdio: 'ignore' });
    require('node:fs').writeFileSync(pidFile, String(child.pid));
    const server = http.createServer((req, res) => {
      res.writeHead(req.headers['x-scorista-token'] === token ? 200 : 401, { 'content-type': 'text/plain' });
      res.end(req.method + ' ' + req.url);
    });
    server.listen(0, '127.0.0.1', () => console.log(JSON.stringify({ port: server.address().port })));
    setInterval(() => { if (require('node:fs').existsSync(dieFile)) { require('node:fs').rmSync(dieFile); process.exit(3); } }, 50);
  `;
  let engine: Engine | null = null;
  afterEach(async () => {
    await engine?.stop();
    engine = null;
  });

  function make(dir: string) {
    const file = path.join(dir, 'engine.cjs');
    writeFileSync(file, script);
    const die = path.join(dir, 'die'), pids = path.join(dir, 'child.pid');
    engine = new Engine((token) => ({ command: process.execPath, args: [file, die, pids], env: { ...process.env, SCORISTA_TOKEN: token } }),
      path.join(dir, 'logs', 'engine.log'));
    return { engine, die, child: () => Number(readFileSync(pids, 'utf8')) };
  }

  it('starts, sends the token, starts again once when it dies, then says it stopped', async () => {
    const dir = temp();
    const { engine: e, die } = make(dir);
    const states: string[] = [];
    e.on('state', (s) => states.push(s.state));
    await e.start();
    const r = await e.request({ method: 'GET', path: '/project' });
    expect(r.status).toBe(200);
    expect(new TextDecoder().decode(r.body)).toBe('GET /project');
    const first = e.pid!;
    writeFileSync(die, '');
    await until(() => e.pid !== undefined && e.pid !== first && e.state.state === 'ready');
    expect((await e.request({ method: 'GET', path: '/project' })).status).toBe(200);
    writeFileSync(die, '');
    await until(() => e.state.state === 'failed');
    expect(e.state).toEqual({ state: 'failed', message: 'Reading stopped. Pages already read are kept.' });
    await expect(e.request({ method: 'GET', path: '/project' })).rejects.toThrow();
    expect(states).toEqual(['starting', 'ready', 'starting', 'ready', 'failed']);
    // Started again on request, with a fresh count.
    await e.restart();
    expect(e.state.state).toBe('ready');
  }, 20000);

  it('stops its whole process group, and never sends the token to the log', async () => {
    const dir = temp();
    const { engine: e, child } = make(dir);
    await e.start();
    const pid = e.pid!, grandchild = child();
    expect(alive(pid) && alive(grandchild)).toBe(true);
    await e.stop();
    await until(() => !alive(pid) && !alive(grandchild));
    const log = readFileSync(path.join(dir, 'logs', 'engine.log'), 'utf8');
    expect(log).toContain('engine.cjs');
    expect(log).not.toMatch(/[0-9a-f]{48}/);
  }, 20000);

  it('says plainly when the engine is missing', async () => {
    const dir = temp();
    engine = new Engine(() => ({ command: path.join(dir, 'bin', 'scorista-engine'), args: [] }), path.join(dir, 'engine.log'));
    await expect(engine.start()).rejects.toThrow('Reading could not start.');
    expect(engine.state.state).toBe('failed');
  });

  it('runs the bundle in the built app and the repository otherwise, with the contract\'s arguments', () => {
    const paths = { projects: '/data/projects', models: '/res/models' };
    const built = engineCommand({ packaged: true, resources: '/res', repo: '/repo', env: {} }, paths, 'tok', 42);
    expect(built).toEqual({
      command: '/res/engine/bin/scorista-engine',
      args: ['--project-root', '/data/projects', '--models', '/res/models', '--port', '0', '--parent-pid', '42'],
      env: { SCORISTA_TOKEN: 'tok' },
    });
    const dev = engineCommand({ packaged: false, resources: '', repo: '/repo', env: { SCORISTA_MODELS: '/m' } }, paths, 'tok', 42);
    expect(dev.command).toBe('/repo/.venv/bin/python');
    expect(dev.args.slice(0, 2)).toEqual(['-m', 'scorista.service']);
    const standin = engineCommand({ packaged: false, resources: '', repo: '/repo', env: {} }, paths, 'tok', 42);
    expect(standin.args[0]).toBe('/repo/app/standin/engine.py');
  });
});

describe('the engine process, at its edges', () => {
  it('starts one engine when asked to restart twice at once, and leaves none after stop', async () => {
    const dir = temp();
    const file = path.join(dir, 'engine.cjs');
    writeFileSync(file, `const s = require('node:http').createServer((q, r) => r.end()); s.listen(0, '127.0.0.1', () => console.log(JSON.stringify({ port: s.address().port })));`);
    const pids: number[] = [];
    const e = new Engine(() => ({ command: process.execPath, args: [file] }), path.join(dir, 'engine.log'));
    e.on('state', (s) => s.state === 'ready' && e.pid && pids.push(e.pid));
    await e.start();
    await Promise.all([e.restart(), e.restart()]);
    await e.stop();
    await until(() => pids.every((p) => !alive(p)));
  }, 20000);

  it('says Scorista is already open when another engine holds the projects, after waiting once', async () => {
    const dir = temp();
    const file = path.join(dir, 'engine.cjs');
    const count = path.join(dir, 'starts');
    writeFileSync(file, `require('node:fs').appendFileSync(${JSON.stringify(count)}, 'x'); console.log(JSON.stringify({ error: 'x is in use by another Scorista engine', reason: 'in use' })); process.exit(3);`);
    const e = new Engine(() => ({ command: process.execPath, args: [file] }), path.join(dir, 'engine.log'));
    await expect(e.start()).rejects.toThrow('Scorista is already open.');
    expect(readFileSync(count, 'utf8')).toBe('xx');
    expect(e.state).toEqual({ state: 'failed', message: 'Scorista is already open.' });
  }, 20000);

  it('refuses a port line out of range and gives up when no port comes', async () => {
    const dir = temp();
    const file = path.join(dir, 'engine.cjs');
    writeFileSync(file, `console.log(JSON.stringify({ port: 65536 })); process.exit(0);`);
    const e = new Engine(() => ({ command: process.execPath, args: [file] }), path.join(dir, 'engine.log'));
    await expect(e.start()).rejects.toThrow('Reading could not start.');
    expect(e.state.state).toBe('failed');
  });
});
