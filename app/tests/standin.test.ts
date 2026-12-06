// The stand-in service over HTTP, through the app's client: the calls of docs/editor/service.md, jobs, flags that
// come and go with their causes, undo of the last edit, and a re-read that keeps what a person made.

import { spawn } from 'node:child_process';
import type { Server } from 'node:http';
import type { AddressInfo } from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { Service, webTransport } from '../src/shared/service';
import type { Job } from '../src/shared/stage';
import { addMark, moveStaff, resizeMark, stepPosition, type Doc } from '../src/renderer/edit/ops';
import { createStandin } from '../standin/standin';

const ROOT = fileURLToPath(new URL('../..', import.meta.url));
let server: Server;
let service: Service;

beforeEach(async () => {
  server = createStandin({ fixture: path.join(ROOT, 'tests', 'data', 'fixtures', 'trio'), readDelay: 10 });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  service = new Service(base, webTransport(base));
});

afterEach(() => new Promise((resolve) => server.close(resolve)));

const doc = async (): Promise<Doc> => {
  const f = await service.page('0001');
  return { layout: f.layout, symbols: f.symbols, size: [2480, 3507] };
};
const wrongHead = async () => (await service.page('0001')).flags!.find((f) => f.kind === 'low_score')!.marks[0];

describe('stand-in service', () => {
  it('serves the project and the page', async () => {
    const p = await service.project();
    expect(p).toMatchObject({ title: 'Trio fixture', edits: 0, undo: null, redo: null, job: null });
    expect(p.classes).toContain('notehead.black');
    expect(p.pages).toEqual([{
      id: '0001', page: 'fixture_trio/0001', width: 2480, height: 3507, state: 'read', stale: [], stale_staves: [], right: [], flags: 2,
    }]);
    const f = await service.page('0001');
    expect(f.events!.cells).toHaveLength(18);
    expect(f.flags!.map((x) => x.kind)).toEqual(['low_score', 'bar_duration']);
    expect(f.text!.blocks.find((b) => b.string === 'Violin')).toBeTruthy();
  });

  it('assembles again after a symbol edit, and the flag of the fixed cause goes', async () => {
    const r = await service.putSymbols('0001', stepPosition(await doc(), await wrongHead(), -1).symbols);
    expect(r).toMatchObject({ edit: 'e1', assembled: true });
    expect(r.changes).toContainEqual({ file: 'symbols.json', id: expect.any(String), op: 'change' });
    const f = await service.page('0001');
    expect(f.flags!.map((x) => x.kind)).toEqual(['bar_duration']);
    expect(f.events!.cells[0].events[1].notes[0]).toMatchObject({ step: 'G', octave: 5 });
    expect((await service.project()).pages[0].state).toBe('edited');
  });

  it('gives a new mark an id and a stroke sent without geometry one from its box', async () => {
    const d = await doc();
    const added = addMark(d, 'stem', [700, 200, 702.5, 270]);
    const marks = added.doc.symbols.marks.map((m) => (m.id === added.id ? { ...m, id: null } : m));
    const r = await service.putSymbols('0001', { ...added.doc.symbols, marks });
    const id = r.changes.find((c) => c.op === 'add')!.id;
    const stem = (await doc()).symbols.marks.find((m) => m.id === id)!;
    expect(stem.geometry?.kind).toBe('segments');
    const curve = d.symbols.marks.find((m) => m.cls === 'curve')!;
    await service.putSymbols('0001', resizeMark(d, curve.id, [curve.box[0], curve.box[1], curve.box[2] + 40, curve.box[3]]).symbols);
    expect((await doc()).symbols.marks.find((m) => m.id === curve.id)!.geometry?.kind).toBe('curve');
  });

  it('undoes and redoes the edit it is asked for, and refuses another', async () => {
    await service.putSymbols('0001', stepPosition(await doc(), await wrongHead(), -1).symbols);
    await service.accept('0001');
    await expect(service.undo('e1')).rejects.toThrow('the next edit to undo is e2, not e1');
    expect(await service.undo('e2')).toMatchObject({ undone: 'e2', page: '0001', call: 'POST /pages/0001/accept' });
    expect((await service.project()).pages[0].state).toBe('edited');
    await service.undo('e1');
    expect((await service.page('0001')).flags).toHaveLength(2);
    expect(await service.project()).toMatchObject({ undo: null, redo: 'e1' });
    await service.redo('e1');
    expect((await service.page('0001')).flags).toHaveLength(1);
    await expect(service.redo('e2')).resolves.toMatchObject({ redone: 'e2' });
    await expect(service.redo('e3')).rejects.toThrow('nothing to redo');
  });

  it('marks a cell as right, and takes that back; the flags stay for the editor to hide', async () => {
    await service.right('0001', 'c11', true);
    expect((await service.project()).pages[0].right).toEqual(['c11']);
    expect((await service.page('0001')).flags).toHaveLength(2);
    await service.right('0001', 'c11', false);
    expect((await service.project()).pages[0].right).toEqual([]);
  });

  it('puts off reading a moved staff when asked, and lists it until it is read', async () => {
    const r = await service.putLayout('0001', moveStaff(await doc(), 'st1', 0, 3).layout, false);
    expect(r).toMatchObject({ reread: [], stale_staves: ['st1'] });
    expect((await service.project()).pages[0].stale_staves).toEqual(['st1']);
    await service.reread('0001', ['st1']);
    expect((await service.project()).pages[0].stale_staves).toEqual([]);
  });

  it('reads a staff again as a job when its lines moved, keeping the marks a person added', async () => {
    const added = addMark(await doc(), 'notehead.black', [600, 240, 626, 262]);
    const r0 = await service.putSymbols('0001', { ...added.doc.symbols, marks: added.doc.symbols.marks.map((m) => (m.id === added.id ? { ...m, id: null } : m)) });
    const person = r0.changes.find((c) => c.op === 'add')!.id;
    const seen: Job[] = [];
    const before = await doc();
    const r = await service.putLayout('0001', moveStaff(before, 'st1', 0, 3).layout, true, { progress: (job) => seen.push(job) });
    expect(r.reread).toEqual(['st1']);
    expect(seen.map((j) => j.state)).toContain('running');
    const after = await doc();
    expect(after.symbols.marks.some((m) => m.id === person)).toBe(true);
    const model = after.symbols.marks.filter((m) => m.staff === 'st1' && m.by === 'model');
    expect(model).toHaveLength(before.symbols.marks.filter((m) => m.staff === 'st1' && m.by === 'model').length);
    expect(model[0].box[1] - before.symbols.marks.find((m) => m.id === model[0].id)!.box[1]).toBeCloseTo(3, 5);
  });

  it('reads staves again on request', async () => {
    expect(await service.reread('0001', ['st2'])).toMatchObject({ reread: ['st2'], edit: 'e1' });
  });

  it('says what it does not know', async () => {
    await expect(service.reread('0001', ['nope'])).rejects.toThrow('no such staves on page 0001: nope');
    await expect(service.page('0042')).rejects.toThrow('no page 0042');
  });

  it('starts from the command line as npm run standin does (Node strips the types itself)', async () => {
    const child = spawn(process.execPath, ['--experimental-strip-types', '--no-warnings', 'standin/main.ts', '0'],
      { cwd: fileURLToPath(new URL('..', import.meta.url)) });
    const output = await new Promise<string>((resolve) => {
      let text = '';
      const done = () => resolve(text);
      child.stdout.on('data', (d) => (text += d) && text.includes('\n') && done());
      child.stderr.on('data', (d) => (text += d));
      child.on('exit', done);
    });
    child.kill();
    expect(output).toMatch(/^stand-in service on http:\/\/127\.0\.0\.1:\d+\n/);
  });
});
