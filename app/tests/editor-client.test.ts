import { expect, it, vi } from 'vitest';
import { makeEditorClient } from '../src/renderer/editor/client';
import { shownDocument, shownNotices, shownSummary } from '../src/renderer/editor/names';
import { questionTitle, unsureStaves } from '../src/renderer/editor/structure/Questions';
import { systemGaps } from '../src/renderer/editor/structure/instruments';
import { EditorError, isEditorRoute, type DocumentModel, type ExportSummary } from '../src/shared/editor';
import { breakSystems, sampleView } from './editor-standin';

const response = (status: number, data: unknown) =>
  ({ status, type: 'application/json', body: new TextEncoder().encode(JSON.stringify(data)).buffer });

it('keeps the engine message, status, and current revision on conflict', async () => {
  const client = makeEditorClient({ editor: async () => response(409, { error: 'The score changed.', revision: 17 }) }, 'd123456');
  const error = await client.undo(16).catch((e) => e);
  expect(error).toBeInstanceOf(EditorError);
  expect(error).toMatchObject({ message: 'The score changed.', revision: 17, status: 409 });
});

it('scopes every editor request to its document and sends distinct undo and redo requests', async () => {
  const editor = vi.fn(async (_id: string, _method: string, _path: string, _body?: unknown) => response(200, {}));
  const client = makeEditorClient({ editor }, 'd123456');
  await Promise.all([client.document(), client.structure(), client.bar('P1', 4, 1), client.play('all', 0, 4),
    client.match('0002', 't5'), client.command({ base_revision: 0, request: 'id', label: 'Set rows', ops: [] }),
    client.settings({ instrument_rows: 'auto' }, 1), client.cursor({ part: 'P1', bar: 0, order: 'part' }),
    client.undo(2), client.redo(3), client.exportSummary()]);
  expect(editor.mock.calls.every(([id, method, route]) => id === 'd123456' && isEditorRoute(method, route))).toBe(true);
  expect(editor.mock.calls[4][3]).toEqual({ page: '0002', block: 't5' });
  expect(editor.mock.calls[6][3]).toEqual({ settings: { instrument_rows: 'auto' }, base_revision: 1 });
  const requests = editor.mock.calls.slice(8, 10).map((args) => args[3] as { request: string; base_revision: number });
  expect(requests.map((r) => r.base_revision)).toEqual([2, 3]);
  expect(new Set(requests.map((r) => r.request)).size).toBe(2);
});

it('passes the requested original bar through the editor bridge', async () => {
  const editor = vi.fn(async () => response(200, {}));
  await makeEditorClient({ editor }, 'd123456').bar('P1', 4, 1, 1);
  expect(editor).toHaveBeenCalledWith('d123456', 'GET', '/editor/bar?part=P1&bar=4&context=1&original=1', undefined);
});

it('offers a split between the staves of a system and a join only between systems of the same page', () => {
  const page2 = sampleView.systems.filter((s) => s.page === '0002');
  const gaps = systemGaps(page2);
  expect(gaps.map((g) => [g.kind, g.label])).toEqual([
    ['split', 'Start a new system at staff 2 of system 1'], ['split', 'Start a new system at staff 3 of system 1'],
    ['join', 'Join system 2 with system 1'],
    ['split', 'Start a new system at staff 2 of system 2'], ['split', 'Start a new system at staff 3 of system 2'],
  ]);
  // Split before the lower staff; join at the first staff of the lower system.
  expect(gaps[0].op).toEqual({ op:'structure.break', target:{ page:'0002', staff:page2[0].staves[1].staff_id }, value:true });
  expect(gaps[2].op).toEqual({ op:'structure.break', target:{ page:'0002', staff:page2[1].staves[0].staff_id }, value:false });
  // Each gap lies between the boxes it separates, top to bottom.
  expect(gaps[2].y).toBeGreaterThan(page2[0].staves.at(-1)!.box[3]);
  expect(gaps[2].y).toBeLessThan(page2[1].staves[0].box[1]);
  expect(gaps.map((g) => g.y)).toEqual([...gaps.map((g) => g.y)].sort((a, b) => a - b));
  // Systems of different pages are never joined; a system without staves is passed over.
  const across = systemGaps([sampleView.systems[3], { ...page2[0], staves: [] }, page2[1]]);
  expect(across.filter((g) => g.kind === 'join')).toEqual([]);
  expect(systemGaps([{ ...page2[0], staves: page2[0].staves.slice(0, 1) }])).toEqual([]);
});

it('splits and joins the effective systems in the structure stand-in, and leaves an impossible join alone', () => {
  const page2 = sampleView.systems.filter((s) => s.page === '0002');
  const [split, , join] = systemGaps(page2);
  const parted = breakSystems(page2, split.op);
  expect(parted.map((s) => s.staves.length)).toEqual([1, 2, 3]);
  expect(breakSystems(page2, join.op).map((s) => s.staves.length)).toEqual([6]);
  expect(breakSystems(page2, { ...join.op, target:{ ...join.op.target, staff:page2[1].staves[1].staff_id } })).toBe(page2);
});

it('says each warning about the whole score once and keeps them through the window names', () => {
  const notices = [{ kind:'transposition', text:'Written pitch.', marks:[] }, { kind:'parts', text:'Written pitch. ', marks:['m1'] },
    { kind:'parts', text:' ', marks:[] }, { kind:'parts', text:'Check the horns.', marks:[] }];
  expect(shownNotices(notices).map((n) => n.text)).toEqual(['Written pitch.', 'Check the horns.']);
  expect(shownNotices(undefined)).toEqual([]);
  expect(shownNotices(null)).toEqual([]);
  expect(shownDocument({ parts: [], notices } as unknown as DocumentModel).notices).toBe(notices);
  expect(shownSummary({ parts: [], notices } as unknown as ExportSummary).notices).toBe(notices);
});

it('shows only the differing staves when two fits carry the whole system', () => {
  const q = { id:'pair',kind:'two_fits' as const,page:'p',system:'s',text:'',sub:'',systems:[],staves:['a','b','c','d'],
    options:[['Flute','Horn 1','Horn 2','Bass'],['Flute','Trumpet 1','Trumpet 2','Bass']] };
  expect(unsureStaves(q)).toEqual(['b','c']);
  expect(questionTitle(q)).toBe('Which instruments are these 2 staves?');
});
