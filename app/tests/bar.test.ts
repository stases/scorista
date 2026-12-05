// The bar the note panel shows: pitches from staff positions under the clef and key in force (with a clef change
// inside the bar), accidentals only where a reader needs them, and ties that end in the bar.

import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { beforeAll, describe, expect, it } from 'vitest';
import { eventText } from '../src/shared/notes';
import type { Event, EventCell, Note } from '../src/shared/stage';
import { barView, barXml, pitchAt } from '../src/renderer/edit/bar';
import { pageIndex, type PageIndex } from '../src/renderer/edit/hit';
import { loadFixture } from '../standin/standin';

const FIXTURE = path.join(fileURLToPath(new URL('../..', import.meta.url)), 'tests', 'data', 'fixtures', 'trio');
let p: PageIndex;
beforeAll(() => {
  const fx = loadFixture(FIXTURE);
  p = pageIndex({ layout: fx.layout, symbols: fx.symbols, size: [fx.width, fx.height] });
});

const note = (id: string, position: number, over: Partial<Note> = {}): Note =>
  ({ id, step: null, alter: null, octave: null, tie: false, position, accidental: null, head: null, ...over });
const ev = (id: string, onset: string, notes: Note[], over: Partial<Event> = {}): Event => ({
  id, kind: 'note', onset, duration: '1/4', voice: 1, grace: false, visible: true, notes, articulations: [], type: 'quarter', dots: 0,
  tuplet: null, ...over,
});

describe('pitches from staff positions', () => {
  it('reads positions under treble, bass, alto and tenor clefs', () => {
    expect(pitchAt({ sign: 'G', line: 2, octave: 0 }, -2)).toEqual({ step: 'G', octave: 4 });
    expect(pitchAt({ sign: 'F', line: 4, octave: 0 }, 0)).toEqual({ step: 'D', octave: 3 });
    expect(pitchAt({ sign: 'C', line: 3, octave: 0 }, 0)).toEqual({ step: 'C', octave: 4 });
    expect(pitchAt({ sign: 'C', line: 4, octave: 0 }, 0)).toEqual({ step: 'A', octave: 3 });
    expect(pitchAt({ sign: 'G', line: 2, octave: -1 }, -2)).toEqual({ step: 'G', octave: 3 });
  });

  it('follows a clef change inside the bar, the key, the bar’s accidentals and a tie from the bar before', () => {
    // The cello's bar 1 (c7) states F clef and one sharp; its bar 2 (c8) changes to tenor clef after the first beat.
    const cells = new Map<string, EventCell>([
      ['c7', { cell: 'c7', events: [ev('a', '0', [note('a1', -4, { tie: true })])], signs: [
        { kind: 'clef', onset: '0', value: { sign: 'F', line: 4, octave: 0 }, marks: [] },
        { kind: 'key', onset: '0', value: { fifths: 1 }, marks: [] },
        { kind: 'time', onset: '0', value: { beats: 3, beat_type: 4 }, marks: [] },
      ] }],
      ['c8', { cell: 'c8', events: [
        ev('b', '0', [note('b1', -4)]),
        ev('c', '1/4', [note('c1', 2, { accidental: 'natural' })]),
        ev('d', '1/2', [note('d1', 2)], { type: 'eighth', duration: '1/8' }),
      ], signs: [{ kind: 'clef', onset: '1/4', value: { sign: 'C', line: 4, octave: 0 }, marks: [] }] }],
    ]);
    const bar = barView(p, cells, 'c8');
    expect(bar.events.map(eventText)).toEqual(['G2 quarter', 'C4 quarter', 'C4 eighth']);
    expect(bar.key).toBe(1);
    expect(bar.tieStops).toEqual(new Set(['b1']));
    const xml = barXml(bar);
    expect(xml.match(/<clef>/g)).toHaveLength(2);
    expect(xml).toContain('<key><fifths>1</fifths></key>');
    expect(xml.match(/<accidental>/g)).toHaveLength(1);
    expect(xml).toContain('<tie type="stop"/>');
  });

  it('keeps the pitches of ground truth and prints the accidentals its bar needs', () => {
    const cells = new Map<string, EventCell>([['c1', { cell: 'c1', events: [
      ev('a', '0', [{ id: 'a1', step: 'F', alter: 1, octave: 5, tie: false }]),
      ev('b', '1/4', [{ id: 'b1', step: 'F', alter: 1, octave: 5, tie: false }]),
    ] }]]);
    const bar = barView(p, cells, 'c1');
    expect(bar.events.map((e) => e.notes[0].accidental)).toEqual(['sharp', null]);
  });
});
