// The stand-in service over HTTP: the calls the editor makes, flags that come and go with their causes, undo, and a
// re-read that keeps what a person made.

import type { Server } from 'node:http';
import type { AddressInfo } from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { Service } from '../src/shared/service';
import { addMark, moveStaff, stepPosition, type Doc } from '../src/renderer/edit/ops';
import { createStandin } from '../standin/standin';

const ROOT = fileURLToPath(new URL('../..', import.meta.url));
let server: Server;
let service: Service;

beforeEach(async () => {
  server = createStandin({
    fixture: path.join(ROOT, 'tests', 'data', 'fixtures', 'trio'),
    classes: path.join(ROOT, 'src', 'scorista', 'reader', 'classes_v2.json'),
    readDelay: 0,
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  service = new Service(`http://127.0.0.1:${(server.address() as AddressInfo).port}`);
});

afterEach(() => new Promise((resolve) => server.close(resolve)));

const doc = async (): Promise<Doc> => {
  const f = await service.page('0001');
  return { layout: f.layout, symbols: f.symbols };
};

describe('stand-in service', () => {
  it('serves the project, the page and the class names', async () => {
    const p = await service.project();
    expect(p.pages).toEqual([{ id: '0001', number: 1, state: 'read', flags: 2, width: 2480, height: 3507, stale: [] }]);
    expect(p.classes).toContain('notehead.black');
    expect(p.classes.some((c) => /_p[+-]\d/.test(c))).toBe(false);
    const f = await service.page('0001');
    expect(f.events.cells).toHaveLength(18);
    expect(f.flags.map((x) => x.code)).toEqual(['score', 'duration']);
  });

  it('assembles again after a symbol edit, and the flag of the fixed cause goes', async () => {
    const d = await doc();
    const wrong = (await service.page('0001')).flags[0].marks[0];
    await service.putSymbols('0001', stepPosition(d, wrong, -1).symbols);
    const f = await service.page('0001');
    expect(f.flags.map((x) => x.code)).toEqual(['duration']);
    expect(f.events.cells[0].events[1].notes[0]).toMatchObject({ step: 'G', octave: 5 });
    expect((await service.project()).pages[0].state).toBe('edited');
  });

  it('undoes the last entry of the log', async () => {
    const d = await doc();
    await service.putSymbols('0001', stepPosition(d, (await service.page('0001')).flags[0].marks[0], -1).symbols);
    await service.undo();
    expect((await service.page('0001')).flags).toHaveLength(2);
    expect((await service.project()).history).toBe(0);
    await expect(service.undo()).rejects.toThrow('Nothing to undo.');
  });

  it('marks a moved staff to be read again, and a re-read keeps the marks a person added', async () => {
    const added = addMark(await doc(), 'notehead.black', [600, 240, 626, 262]);
    await service.putSymbols('0001', added.doc.symbols);
    const moved = moveStaff(await doc(), 'st1', 0, 3);
    expect(await service.putLayout('0001', moved.layout, false)).toEqual({ reread: [], stale: ['st1'] });
    await service.reread('0001', ['st1']);
    const after = await doc();
    expect(after.symbols.marks.some((m) => m.id === added.id)).toBe(true);
    const model = after.symbols.marks.filter((m) => m.staff === 'st1' && m.by === 'model');
    const before = added.doc.symbols.marks.filter((m) => m.staff === 'st1' && m.by === 'model');
    expect(model).toHaveLength(before.length);
    expect(model[0].box[1] - before.find((m) => m.id === model[0].id)!.box[1]).toBeCloseTo(3, 5);
    expect((await service.project()).pages[0].stale).toEqual([]);
  });

  it('reads a moved staff again at once when asked to', async () => {
    const moved = moveStaff(await doc(), 'st2', 0, 2);
    expect(await service.putLayout('0001', moved.layout, true)).toEqual({ reread: ['st2'], stale: [] });
  });

  it('says what it does not know', async () => {
    await expect(service.right('0001', 'nope')).rejects.toThrow('No cell nope.');
    await expect(service.page('0042')).rejects.toThrow('No such call: GET /pages/0042/layout');
  });
});
