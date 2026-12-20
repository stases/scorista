import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { positionY } from '../src/shared/geometry';
import type { BarSuggestion, BarView, CellInfo, EventView, Op } from '../src/shared/editor';
import {
  anchors,
  beatCount,
  cellId,
  insertValue,
  insertion,
  ledgers,
  linesOf,
  nextDoubt,
  noteOp,
  offersInstruments,
  ordered,
  Pace,
  pitchHere,
  placeAt,
  reflow,
  staffPosition,
  step,
  xmlKeys,
} from '../src/renderer/review/music';
import { failedChange, historyAction, sameSuggestion, suggestionsFor } from '../src/renderer/review/useReview';
import { nextForPair } from '../src/renderer/review/EventSigns';
import { schedule } from '../src/renderer/review/play';
import { StandinEditor, type Fixture } from '../standin/editor/client';

const fixture = (name: string): Fixture =>
  JSON.parse(readFileSync(new URL('../standin/editor/fixtures/' + name + '/reading.json', import.meta.url), 'utf8'));
const trio = fixture('trio'),
  doc = trio.doc,
  bar = trio.bars[0],
  cell = doc.cells[0],
  voice = bar.voices[0],
  e = voice.events[0],
  n = e.notes[0];
it('prints exact beat counts in simple and compound meters', () => {
  expect(beatCount('7/8', 4, false)).toBe('3½');
  expect(beatCount('9/16', 4, false)).toBe('2¼');
  expect(beatCount('1/8', 8, true)).toBe('⅓');
  expect(beatCount('3/10', 4, false)).toBe('1 1/5');
});
it('names the failed change and its original note', () => {
  const name = pitchHere(bar.clef[0], bar.key.fifths, n.position);
  for (const [key, label, what] of [
    ['.', 'Change augmentation dot', 'dot on'],
    ['4', 'Set value to sixteenth', 'value of'],
    ['s', 'Change staccato', 'staccato on'],
    ['ArrowUp', 'Raise pitch', 'pitch of'],
    ['t', 'Change tie', 'tie on'],
  ]) {
    const op = noteOp(key, cell.page, e, n)!;
    expect(failedChange({ request: 'retry', base_revision: 0, label, ops: [op] }, bar))
      .toBe('Change: ' + what + ' ' + name + '.');
  }
});
describe('Review order', () => {
  it('steps one part through a system break and stops at both ends', () => {
    const cells = ordered(doc, 'P1', 'part');
    expect(cells.map((c) => c.bar)).toEqual([0, 1, 2, 3, 4, 5]);
    expect(step(cells, cells[2], 1)?.system_id).not.toBe(cells[2].system_id);
    expect(step(cells, cells[0], -1)).toBeUndefined();
    expect(step(cells, cells[5], 1)).toBeUndefined();
  });
  it('checks one staff at a time in each system column and skips checked cells', () => {
    const cells = ordered(doc, 'P1', 'system').map((c) => ({ ...c }));
    cells[1].checked = true;
    expect(cells.slice(0, 4).map((c) => [c.part, c.bar])).toEqual([
      ['P1', 0],
      ['P2', 0],
      ['P3', 0],
      ['P1', 1],
    ]);
    expect(step(cells, cells[0], 1, true)).toBe(cells[2]);
    expect(step(cells, cells[2], -1)).toBe(cells[1]);
  });
  it('visits each open cell once by reason then score order', () => {
    const reason = (kind: string) => [{ kind, text: 'Review this bar.', marks: [] }];
    const cells: CellInfo[] = ordered(doc, 'P1', 'system')
      .slice(0, 5)
      .map((c, i) => ({
        ...c,
        checked: i === 4,
        reasons: reason(['weak_beam', 'empty', 'parts', 'empty', 'structure'][i]),
      }));
    const visited = new Set<string>(),
      order: string[] = [];
    for (let i = 0; i < 6; i++) {
      const c = nextDoubt({ ...doc, cells }, visited);
      if (c) {
        visited.add(cellId(c));
        order.push(c.cell);
      }
    }
    expect(order).toEqual([cells[2].cell, cells[1].cell, cells[3].cell, cells[0].cell]);
    expect(nextDoubt({ ...doc, cells }, visited)).toBeUndefined();
  });
  it('skips hidden staves and visits a multi-bar rest once', () => {
    const hidden = { ...doc, cells: doc.cells.filter((c) => c.part !== 'P2' || c.bar > 2) };
    expect(ordered(hidden, 'P2', 'part').map((c) => c.bar)).toEqual([3, 4, 5]);
    expect(
      ordered(hidden, 'P1', 'system')
        .slice(0, 4)
        .map((c) => c.part),
    ).toEqual(['P1', 'P3', 'P1', 'P3']);
    const rest = { ...cell, bars: 4 };
    expect(step([rest, { ...cell, cell: 'next', bar: 4 }], rest, 1)?.bar).toBe(4);
  });
});
describe('Pointing at a pitch', () => {
  for (const name of ['trio', 'beethoven21-p1'])
    it('snaps fitted lines and eight ledger lines on both sides of ' + name, () => {
      const data = fixture(name);
      for (const c of data.doc.cells) {
        const lines = data.pages[c.page].staves[c.staff_id];
        for (const f of [0.05, 0.5, 0.95])
          for (const pos of [-20, -19, -8, -1, 0, 1, 8, 19, 20]) {
            const x = c.box[0] + f * (c.box[2] - c.box[0]);
            expect(staffPosition(lines, x, positionY({ lines }, x, pos))).toBe(pos);
          }
      }
      expect(ledgers(-20)).toEqual([-6, -8, -10, -12, -14, -16, -18, -20]);
      expect(ledgers(20)).toHaveLength(8);
      expect(ledgers(5)).toEqual([]);
      expect(ledgers(8)).toEqual([6, 8]);
    });
  it('interpolates a bowed, uneven staff and clamps notes beyond the ladder', () => {
    const lines = linesOf([0, 0, 100, 40], undefined).map((line, i) => [
      line[0],
      [50, 15 + i * 12] as [number, number],
      line[1],
    ]);
    expect(staffPosition(lines, 25, positionY({ lines }, 25, 3))).toBe(3);
    expect(staffPosition(lines, 50, -1000)).toBe(20);
    expect(staffPosition(lines, 50, 1000)).toBe(-20);
  });
  it('names pitches under the clef and signature in force', () => {
    expect(pitchHere({ sign: 'G', line: 2, octave: 0 }, -1, 0)).toBe('B♭4');
    expect(pitchHere({ sign: 'G', line: 2, octave: 0 }, 0, 8)).toBe('C6');
    expect(pitchHere({ sign: 'F', line: 4, octave: 0 }, -1, -2)).toBe('B♭2');
    expect(pitchHere({ sign: 'C', line: 3, octave: 0 }, 1, 3)).toBe('F♯4');
  });
  it('joins notes in the selected voice inside the tolerance, inserts in a gap or beside a rest', () => {
    const rest = { ...e, key: 'r:x', notes: [], kind: 'rest' } as EventView,
      es = [e, rest];
    const chord = placeAt(es, [20, 60], 27.5, 20, 10);
    expect(chord.chord).toBe(e.key);
    const gap = placeAt(es, [20, 60], 27.51, 20, 10);
    expect(gap.chord).toBeNull();
    expect(gap.before).toBe(rest.key);
    expect(placeAt(es, [20, 60], 60, 20, 10).chord).toBeNull();
    expect(placeAt(es, [20, 60], 20, 0, 10, true).chord).toBeNull();
    expect(insertion(cell, 1, chord, 'note', { type: 'eighth', dots: 0 }).op).toBe('note.add');
    expect(insertion(cell, 1, gap, 'note', { type: 'eighth', dots: 0 })).toMatchObject({
      op: 'event.insert',
      value: { before: rest.key, notes: [{ position: 20 }] },
    });
    const xs = anchors(
      [
        { ...e, box: null, notes: [] },
        { ...e, box: null, notes: [] },
      ],
      [0, 0, 90, 30],
    );
    expect(xs).toEqual([30, 60]);
  });
  it('chooses a plain or dotted missing value, then a neighbour, then a quarter', () => {
    expect(insertValue({ ...bar, expected: '3/4' }, { ...voice, total: '9/16' }, null)).toEqual({
      type: 'eighth',
      dots: 1,
    });
    expect(insertValue({ ...bar, expected: null }, undefined, null)).toEqual({ type: 'quarter', dots: 0 });
    expect(insertValue(bar, voice, { x: 0, position: 0, before: e.key, chord: null }).type).toBe(e.type);
  });
});
describe('Editing a voice', () => {
  it('maps every note-edit key to its operation', () => {
    const value = ['whole', 'half', 'quarter', 'eighth', '16th', '32nd'];
    value.forEach((type, i) =>
      expect(noteOp(String(i), cell.page, e, n)).toMatchObject({
        op: 'event.duration',
        target: e.key,
        value: { type },
      }),
    );
    for (const [key, op] of [
      ['.', 'event.duration'],
      ['s', 'event.articulation'],
      ['t', 'note.tie'],
      ['ArrowUp', 'note.position'],
      ['ArrowDown', 'note.position'],
      ['Delete', 'note.delete'],
      ['Backspace', 'note.delete'],
    ]) {
      expect(noteOp(key, cell.page, e, n)?.op).toBe(op);
    }
    expect(noteOp('ArrowUp', cell.page, e, n, true)).toMatchObject({ value: n.position + 7 });
    expect(noteOp('Delete', cell.page, e)).toMatchObject({ op: 'event.delete', target: e.key });
    expect(noteOp('ArrowDown', cell.page, e)).toBeUndefined();
  });
  it('previews later onsets in that voice only and preserves grace and tuplet time', () => {
    const events = [
      { ...e, onset: '0', duration: '1/4' },
      { ...e, key: 'r:b', onset: '1/4' },
      { ...e, key: 'r:c', onset: '1/2' },
    ];
    expect(reflow(events, events[0], { type: 'eighth', dots: 0 })).toEqual([0, 1 / 8, 3 / 8]);
    expect(reflow(events, { ...events[0], grace: true }, { type: 'whole', dots: 0 })).toEqual([0, 1 / 4, 1 / 2]);
    expect(reflow(events, { ...events[0], tuplet: { actual: 3, normal: 2 } }, { type: 'eighth', dots: 1 })[1]).toBe(
      1 / 8,
    );
  });
  it('names the other end of a tremolo and previews both durations from either note', () => {
    const a: EventView = { ...e, key: 'h:a', onset: '0', duration: '1/4', kind: 'note', type: 'half',
      tremolo: { type: 'start', strokes: 2, partner: 'h:b' } };
    const b: EventView = { ...a, key: 'h:b', onset: '1/4', tremolo: { type: 'stop', strokes: 2, partner: 'h:a' } };
    const c: EventView = { ...e, key: 'h:c', onset: '1/2', duration: '1/2' };
    for (const target of [a, b]) {
      expect(reflow([a, b, c], target, { type: 'quarter', dots: 0 })).toEqual([0, 1 / 8, 1 / 4]);
      expect(noteOp('2', cell.page, target)).toEqual({ op: 'event.duration', page: cell.page, target: target.key,
        value: { type: 'quarter', dots: 0, partner: target.tremolo!.partner } });
    }
    const first = { ...a, tremolo: null }, second = { ...b, tremolo: null };
    expect(nextForPair(first, [first, second])).toBe(second.key);
    for (const invalid of [b, c, { ...second, grace: true }, { ...second, kind: 'rest' as const }, { ...second, onset: '1/2' }])
      expect(nextForPair(first, [first, invalid])).toBeNull();
  });
  it('maps chords per head, rests and both voices by the XML index', () => {
    const bar = {
      voices: [
        {
          events: [
            { key: 'r:rest', notes: [], xml_index: 6 },
            { key: 'u:hidden', notes: [], xml_index: -1 },
          ],
        },
        { events: [{ key: 'h:top', notes: [{ key: 'h:top' }, { key: 'h:bottom' }], xml_index: 3 }] },
      ],
    } as BarView;
    expect([...xmlKeys(bar)]).toEqual([
      [6, 'r:rest'],
      [3, 'h:top'],
      [4, 'h:bottom'],
    ]);
  });
  it('checks, inserts, undoes, redoes and refuses a stale revision', async () => {
    const client = new StandinEditor(trio);
    const check: Op = {
      op: 'review.set',
      target: { page: cell.page, cell: cell.cell },
      value: { layer: 'notes', checked: true },
    };
    const req = { base_revision: 0, request: 'a', label: 'Check violin', ops: [check] };
    const result = await client.command(req);
    expect(await client.command(req)).toEqual(result);
    expect(client.sent).toHaveLength(1);
    await expect(client.command({ ...req, label: 'Another command' })).rejects.toMatchObject({ status: 409 });
    await expect(client.command({ ...req, request: 'b' })).rejects.toMatchObject({ status: 409 });
    const op = insertion(cell, 1, { x: 0, position: -20, before: e.key, chord: null }, 'note', {
      type: 'eighth',
      dots: 0,
    });
    await client.command({ base_revision: 1, request: 'c', label: 'Insert note', ops: [op] });
    expect((await client.document()).cells[0].expired).toBe(true);
    const edited = await client.bar(cell.part, cell.bar, 0);
    expect(edited.voices[0].events[0].notes[0].position).toBe(-20);
    await client.undo(2);
    expect((await client.bar(cell.part, cell.bar, 0)).musicxml).toBe(bar.musicxml);
    await client.redo(3);
    expect((await client.bar(cell.part, cell.bar, 0)).musicxml).toBe(edited.musicxml);
  });
});
it('learns pace after five checks, ignores idle time after a minute, and retains twenty checks', () => {
  const pace = new Pace(0);
  for (let i = 1; i <= 4; i++) pace.check(i * 30000);
  expect(pace.minutes(10)).toBeNull();
  pace.check(150000);
  expect(pace.minutes(10)).toBe(5);
  pace.input(750000);
  pace.check(750000);
  expect(pace.minutes(10)).toBe(6);
  for (let i = 1; i <= 20; i++) pace.check(750000 + i * 6000);
  expect(pace.minutes(10)).toBe(1);
});
it('schedules whole-note fractions at the returned quarter tempo and preserves simultaneous pitches', () => {
  const clip = schedule({
    tempo: 120,
    tempo_source: 'printed',
    length: '3/4',
    notes: [60, 69].map((midi) => ({ part: 'P1', key: 'h:' + midi, midi, start: '1/4', duration: '3/8' })),
  });
  expect(clip.length).toBe(1.5);
  expect(clip.notes.map((n) => [n.start, n.duration])).toEqual([
    [0.5, 0.75],
    [0.5, 0.75],
  ]);
  expect(clip.notes[1].hz).toBe(440);
});
it('a bar-line drag moves each crossing by the same amount, or just the chosen staff with Option', async () => {
  const { moveLine } = await import('../src/renderer/review/BarLines');
  const edge = trio.pages[cell.page].edges.b2,
    old = edge.crossings[0].x;
  expect(moveLine(edge, cell, old + 5, false)).toMatchObject({
    op: 'barline.move',
    target: edge.id,
    value: { crossings: edge.crossings.map((c) => ({ ...c, x: c.x + 5 })) },
  });
  expect(moveLine(edge, cell, old - 2, true)).toMatchObject({
    value: { crossings: [{ staff: cell.staff_id, x: old - 2 }] },
  });
});

it('uses the clef and key at the insertion beat on the selected staff', async () => {
  const { insertionSigns } = await import('../src/renderer/review/signs');
  const bass = { sign: 'F' as const, line: 4, octave: 0 },
    at = { x: 1, position: 0, chord: null, before: e.key };
  const changes = [
    { onset: 0.25, staff: 1, clef: bass },
    { onset: 0.25, staff: null, key: { fifths: -2 } },
    { onset: 0.25, staff: 2, key: { fifths: 3 } },
  ];
  expect(insertionSigns(bar, voice, 1, at, changes).clef).toEqual(bar.clef[0]);
  expect(insertionSigns(bar, voice, 1, { ...at, before: null }, changes)).toEqual({ clef: bass, key: { fifths: -2 } });
});

it('restores several note corrections together and keeps the original available after undo and redo', async () => {
  const client = new StandinEditor(trio);
  const apply = async (ops: Op[]) =>
    client.command({
      request: crypto.randomUUID(),
      base_revision: (await client.document()).revision,
      label: 'Edit bar',
      ops,
    });
  const base = await client.bar(cell.part, cell.bar, 0);
  expect(base.changed).toBe(false);
  expect(base.cells[0].lines).toHaveLength(5);
  expect(base.cells[0].edges.right?.crossings.length).toBeGreaterThan(0);
  await apply([noteOp('ArrowUp', cell.page, e, n)!]);
  await apply([noteOp('4', cell.page, e, n)!]);
  const changed = await client.bar(cell.part, cell.bar, 0);
  expect(changed.changed).toBe(true);
  expect((await client.bar(cell.part, cell.bar, 0, 1)).musicxml).toBe(base.musicxml);
  await apply([{ op: 'cell.restore', page: cell.page, target: cell.cell }]);
  expect((await client.bar(cell.part, cell.bar, 0)).musicxml).toBe(base.musicxml);
  await client.undo(3);
  expect((await client.bar(cell.part, cell.bar, 0)).musicxml).toBe(changed.musicxml);
  await client.redo(4);
  expect((await client.bar(cell.part, cell.bar, 0)).changed).toBe(false);
});

describe('Suggested fixes', () => {
  const fix: BarSuggestion = {
    label: 'Make the first note an eighth',
    reason: 'The bar is an eighth too long.',
    ops: [
      // Both steps change the fixture bar whatever it holds now.
      { op: 'event.duration', page: cell.page, target: e.key, value: { type: e.type === 'eighth' ? 'quarter' : 'eighth', dots: 0 } },
      { op: 'event.articulation', page: cell.page, target: e.key, value: { name: 'staccato', on: !e.articulations.includes('staccato') } },
    ],
  };
  const offered = (revision = 4): BarView => ({ ...bar, revision, suggestions: [fix] });
  it('offers fixes only for the current reading at the document revision', () => {
    expect(suggestionsFor(offered(), 4)).toEqual([fix]);
    expect(suggestionsFor(offered(), 4, true)).toEqual([]);
    expect(suggestionsFor(offered(3), 4)).toEqual([]);
    expect(suggestionsFor({ ...bar, revision: 4 }, 4)).toEqual([]);
    expect(suggestionsFor(null, 4)).toEqual([]);
    const broken = { ...offered(), suggestions: [fix, { label: '', reason: 'x', ops: fix.ops }, { label: 'No ops', reason: '', ops: [] }] };
    expect(suggestionsFor(broken, 4)).toEqual([fix]);
  });
  it('applies only a fix that the newest reading still offers unchanged', () => {
    expect(sameSuggestion(offered(), 4, structuredClone(fix))).toEqual(fix);
    expect(sameSuggestion(offered(5), 4, fix)).toBeUndefined();
    expect(sameSuggestion({ ...offered(), suggestions: [{ ...fix, ops: [fix.ops[0]] }] }, 4, fix)).toBeUndefined();
    expect(sameSuggestion({ ...offered(), suggestions: [{ ...fix, label: 'Another fix' }] }, 4, fix)).toBeUndefined();
  });
  it('names a failed fix as a whole, and undo by its own name', () => {
    expect(failedChange({ request: 'r', base_revision: 0, label: fix.label, ops: fix.ops }, bar)).toBe(
      'Change: make the first note an eighth.',
    );
    expect(historyAction(fix.label)).toBe(fix.label);
    expect(historyAction('Split system')).toBe('system split');
    expect(historyAction('Join systems')).toBe('systems joined');
  });
  it('applies all steps of a fix as one transaction that one undo takes back', async () => {
    const client = new StandinEditor(trio);
    const base = await client.bar(cell.part, cell.bar, 0);
    await client.command({ request: 'fix', base_revision: 0, label: fix.label, ops: fix.ops });
    const fixed = await client.bar(cell.part, cell.bar, 0);
    expect(fixed.musicxml).not.toBe(base.musicxml);
    expect((await client.document()).undo).toEqual({ label: fix.label });
    await client.undo(1);
    expect((await client.bar(cell.part, cell.bar, 0)).musicxml).toBe(base.musicxml);
    expect((await client.document()).undo).toBeNull();
    await client.redo(2);
    expect((await client.bar(cell.part, cell.bar, 0)).musicxml).toBe(fixed.musicxml);
  });
});

it('offers Instruments for any score of more than one staff or part, even below five staves', () => {
  const one = doc.cells[0];
  const solo = { cells: [one, { ...one, cell: 'b', bar: 1 }], parts: [doc.parts[0]], questions: 0 };
  expect(offersInstruments(solo)).toBe(false);
  // Two staves the app reads as one system: the user must be able to split them.
  expect(offersInstruments({ ...solo, cells: [one, { ...one, cell: 'c', staff_id: 'other' }] })).toBe(true);
  // Two single-staff systems on the same page can also be a mistaken split.
  const second = { ...one, cell: 'c', staff_id: 'other', system_id: 'other' };
  expect(offersInstruments({ ...solo, cells: [one, second] })).toBe(true);
  expect(offersInstruments({ ...solo, cells: [one, { ...second, page: 'other' }] })).toBe(false);
  expect(offersInstruments({ ...solo, questions: 1 })).toBe(true);
  expect(offersInstruments({ ...solo, notices: [{ kind: 'transposition', text: 'Written pitch.', marks: [] }] })).toBe(true);
  expect(doc.parts.length).toBeLessThan(5);
  expect(offersInstruments(doc)).toBe(true);
});

it('fills an irregular meter with a whole-bar rest and retains the selected cursor staff', async () => {
  const data = structuredClone(trio);
  Object.assign(data.bars[0], { voices: [], expected: '5/8', time: { beats: 5, beat_type: 8 } });
  const client = new StandinEditor(data);
  await client.command({
    request: 'five-eighths',
    base_revision: 0,
    label: 'Add whole-bar rest',
    ops: [
      {
        op: 'event.insert',
        page: cell.page,
        value: {
          id: 'uabc00001',
          cell: cell.cell,
          voice: 1,
          before: null,
          kind: 'rest',
          type: 'whole',
          dots: 0,
          notes: [],
          whole_bar: true,
        },
      },
    ],
  });
  expect((await client.bar(cell.part, cell.bar, 0)).voices[0].events[0]).toMatchObject({
    kind: 'rest',
    duration: '5/8',
    type: null,
  });
  const cursor = { part: cell.part, bar: cell.bar, staff: 2, order: 'system' } as const;
  await client.cursor(cursor);
  expect((await client.document()).cursor).toEqual(cursor);
});
