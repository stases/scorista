import { expect, it, vi } from 'vitest';
import { makeEditorClient } from '../src/renderer/editor/client';
import { questionTitle, unsureStaves } from '../src/renderer/editor/structure/Questions';
import { EditorError, isEditorRoute } from '../src/shared/editor';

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

it('shows only the differing staves when two fits carry the whole system', () => {
  const q = { id:'pair',kind:'two_fits' as const,page:'p',system:'s',text:'',sub:'',systems:[],staves:['a','b','c','d'],
    options:[['Flute','Horn 1','Horn 2','Bass'],['Flute','Trumpet 1','Trumpet 2','Bass']] };
  expect(unsureStaves(q)).toEqual(['b','c']);
  expect(questionTitle(q)).toBe('Which instruments are these 2 staves?');
});
