// A stand-in for the local service, for the app's development and tests: the calls of docs/editor/service.md
// (branch m2/service) with their requests and answers, over HTTP, on the fixture page tests/data/fixtures/trio. Its
// ground truth is served as if a model had read it, with two errors put in on purpose (one notehead a step too high
// with a low score, one augmentation dot missing), so that flags and their fixes can be seen and tested. Edits and
// undo are kept in memory; calls that would run a model are jobs, polled through GET /jobs/{id}, as in the service.
//
// What it does not do: read anything. Re-reading a staff (asked for, or after its geometry changed) restores the
// stand-in's model marks of that staff, moved with the staff, and keeps every mark a person added or changed. A
// stroke or curve sent without geometry gets a straight or arched one from its box. Assembly and checks are stand-ins
// too: each note of the fixture follows its notehead (its cell, and its pitch moved by the steps the notehead moved),
// a dot next to a note dots it, and a notehead or rest a person adds becomes a note or rest of its own; onsets are
// counted again only in cells whose notes changed. Adding pages copies the fixture page. The real service runs the
// real stages.

import { readFileSync } from 'node:fs';
import { createServer, type IncomingMessage, type Server, type ServerResponse } from 'node:http';
import path from 'node:path';
import {
  anchor, cellAt, derivedBox, indexLayout, lineY, measuredPosition, round2, sortMarks, staffXRange,
} from '../src/shared/geometry.ts';
import {
  add, divisionsFor, formatFraction, fraction, measureXml, mul, parseFraction, same, scoreXml,
  type Clef, type Fraction, type MeasureAttributes,
} from '../src/shared/notes.ts';
import type {
  Box, EditResult, Event, Events, Flag, Geometry, Job, Layout, Mark, Note, PageState, PageSummary, Point, Project, Staff,
  Symbols, TextFile,
} from '../src/shared/stage.ts';

export interface StandinOptions {
  /** The fixture's score folder. */
  fixture: string;
  /** How long a model run (reading pages or staves) takes, in milliseconds. */
  readDelay?: number;
  /** Pads the page with copies of its marks, shifted a little, up to this many marks: the page for the speed test. */
  marks?: number;
  /** Pages at the start (1; 0 for a new project). */
  pages?: number;
  /** For tests: what to do with a request that changes something, by its call ("PUT /pages/0001/symbols"): answer
   * with this status, drop the connection, or (null) carry it out. */
  fault?: (call: string) => number | 'drop' | null;
  /** For tests: an image other than the fixture's for a page, and a delay before a page's image is sent. */
  images?: Record<string, string>;
  imageDelay?: (page: string) => number;
}

interface Snapshot {
  layout: Layout;
  symbols: Symbols;
  events: Events;
  state: PageState;
  /** Model marks the person deleted, which a re-read does not bring back. */
  deleted: string[];
  stale_staves: string[];
  right: string[];
}

interface PageRecord extends Snapshot {
  id: string;
  text: TextFile;
}

export interface Fixture {
  image: string;
  width: number;
  height: number;
  /** The model's output: the fixture as a prediction, with the two errors. */
  layout: Layout;
  symbols: Symbols;
  /** Fixture events, and for each note the notehead that draws it, its true position and its event. */
  events: Events;
  text: TextFile;
  headOf: Map<string, string>;
  truePosition: Map<string, number>;
  dotted: Set<string>;
  restOf: Map<string, string>;
  parts: { id: string; name: string }[];
  measures: { part: string; bar: number; changes: { onset: string; kind: string; value: Record<string, number | string> }[] }[];
  barLength: Fraction;
  fifths: number;
}

const read = (file: string) => JSON.parse(readFileSync(file, 'utf8'));
const STEPS = 'CDEFGAB';
const diatonic = (n: Pick<Note, 'step' | 'octave'>) => n.octave! * 7 + STEPS.indexOf(n.step!);
const fromDiatonic = (d: number): Pick<Note, 'step' | 'octave'> =>
  ({ step: STEPS[((d % 7) + 7) % 7] as Note['step'], octave: Math.floor(d / 7) });
/** The alteration a key signature gives a step. */
const keyAlter = (step: string, fifths: number) =>
  fifths > 0 ? ('FCGDAEB'.indexOf(step) < fifths ? 1 : 0) : fifths < 0 ? ('BEADGCF'.indexOf(step) < -fifths ? -1 : 0) : 0;

/** The error put in on purpose: the note and the dot. */
const WRONG_NOTE = 'n2';
const MISSING_DOT_NOTE = 'n35';

export function loadFixture(folder: string): Fixture {
  const pageDir = path.join(folder, 'pages', '0001');
  const page = read(path.join(pageDir, 'page.json'));
  const layout: Layout = read(path.join(pageDir, 'layout.json'));
  const symbols: Symbols = read(path.join(pageDir, 'symbols.json'));
  const events: Events = read(path.join(pageDir, 'events.json'));
  const text: TextFile = read(path.join(pageDir, 'text.json'));
  const truth = read(path.join(pageDir, 'truth.json'));
  const score = read(path.join(folder, 'score.json'));
  const model = { kind: 'model' as const, name: 'standin', version: 'trio fixture' };
  const asModel = <T extends { by: string; score: number | null }>(o: T, score = 0.99): T => ({ ...o, by: 'model', score });
  const marks = new Map(symbols.marks.map((m) => [m.id, m]));
  const headOf = new Map<string, string>();
  const dotted = new Set<string>();
  const restOf = new Map<string, string>();
  for (const [id, row] of Object.entries(truth.marks) as [string, { events: string[] }][]) {
    const cls = marks.get(id)!.cls;
    if (cls.startsWith('notehead.')) headOf.set(row.events[0], id);
    if (cls === 'dot') row.events.forEach((e) => dotted.add(e));
    if (cls.startsWith('rest.')) restOf.set(row.events[0], id);
  }
  const truePosition = new Map(symbols.marks.filter((m) => m.position !== null).map((m) => [m.id, m.position!]));
  const wrongHead = headOf.get(WRONG_NOTE)!;
  const missingDot = Object.entries(truth.marks as Record<string, { events: string[] }>)
    .find(([id, row]) => marks.get(id)!.cls === 'dot' && row.events.includes(MISSING_DOT_NOTE))![0];
  const staffOf = new Map<string, Staff>(layout.systems.flatMap((sy) => sy.staves.map((st) => [st.id, st] as const)));
  const predicted = symbols.marks.filter((m) => m.id !== missingDot).map((m) => {
    if (m.id !== wrongHead) return asModel(m, 0.97);
    const half = staffOf.get(m.staff!)!.staff_space / 2;
    return { ...m, box: [m.box[0], round2(m.box[1] - half), m.box[2], round2(m.box[3] - half)] as Mark['box'], position: m.position! + 1, by: 'model' as const, score: 0.41 };
  });
  const change = (kind: string) => score.measures[0].changes.find((c: { kind: string }) => c.kind === kind).value;
  const time = change('time');
  return {
    image: path.join(pageDir, 'page.png'),
    width: page.width,
    height: page.height,
    layout: {
      ...layout, kind: 'prediction', producer: model, edited_by: [],
      systems: layout.systems.map((sy) => asModel({
        ...sy,
        staves: sy.staves.map((st) => asModel(st)),
        barlines: sy.barlines.map((b) => asModel(b)),
        groups: sy.groups.map((g) => asModel(g)),
      })),
      text_blocks: layout.text_blocks.map((t) => asModel(t)),
    },
    symbols: { ...symbols, kind: 'prediction', producer: model, edited_by: [], marks: sortMarks(predicted) },
    events,
    text: { ...text, kind: 'prediction', producer: model, edited_by: [], blocks: text.blocks.map((b) => asModel(b)) },
    headOf, truePosition, dotted, restOf,
    parts: score.parts,
    measures: score.measures,
    barLength: fraction(time.beats, time.beat_type),
    fifths: change('key').fifths,
  };
}

// ---- stand-in assembly

const NOTEHEAD_VALUES: Record<string, string> = { 'notehead.half': '1/2', 'notehead.whole': '1', 'notehead.doublewhole': '2' };
const REST_VALUES: Record<string, string> = {
  'rest.doublewhole': '2', 'rest.whole': '1', 'rest.half': '1/2', 'rest.quarter': '1/4', 'rest.8th': '1/8', 'rest.16th': '1/16',
  'rest.32nd': '1/32',
};

interface Placed {
  event: Event;
  cell: string;
  x: number;
}

function assemble(fx: Fixture, layout: Layout, symbols: Symbols): Events {
  const index = indexLayout(layout);
  const marks = new Map(symbols.marks.map((m) => [m.id, m]));
  const staffOf = (m: Mark) => index.staff.get(m.staff ?? '');
  const dots = symbols.marks.filter((m) => m.cls === 'dot');
  // A dot right of a notehead or rest, on its line or space, within two and a half staff spaces.
  const dotNear = (m: Mark) => {
    const ss = staffOf(m)?.staff_space ?? 20;
    const cy = (m.box[1] + m.box[3]) / 2;
    return dots.some((d) => d.staff === m.staff && d.box[0] >= m.box[2] - 0.2 * ss && d.box[0] <= m.box[2] + 2.5 * ss
      && Math.abs((d.box[1] + d.box[3]) / 2 - cy) <= ss);
  };
  const placed: Placed[] = [];
  const used = new Set<string>();
  let counter = 0;
  const freshId = (prefix: string) => {
    const taken = new Set([...fx.events.cells.flatMap((c) => c.events.flatMap((e) => [e.id, ...e.notes.map((n) => n.id)]))]);
    while (taken.has(`${prefix}${++counter}`));
    return `${prefix}${counter}`;
  };
  // A staff's reference: a fixture note and the true position of its notehead.
  const reference = new Map<string, { position: number; note: Note }>();
  for (const c of fx.events.cells) for (const e of c.events) for (const n of e.notes) {
    const head = fx.symbols.marks.find((m) => m.id === fx.headOf.get(n.id));
    if (head?.staff && !reference.has(head.staff)) reference.set(head.staff, { position: fx.truePosition.get(head.id)!, note: n });
  }
  const pitchAt = (staff: string, position: number): Note | null => {
    const ref = reference.get(staff);
    if (!ref) return null;
    const pitch = fromDiatonic(diatonic(ref.note) + position - ref.position);
    return { id: '', ...pitch, alter: keyAlter(pitch.step!, fx.fifths), tie: false };
  };

  for (const c of fx.events.cells) {
    for (const e of c.events) {
      const heads = e.notes.map((n) => [n, marks.get(fx.headOf.get(n.id) ?? '')] as const).filter(([, m]) => m && m.cell);
      const rest = e.kind === 'rest' ? marks.get(fx.restOf.get(e.id) ?? '') : undefined;
      const drawn = e.kind === 'rest' ? (rest?.cell ? [rest] : []) : heads.map(([, m]) => m!);
      if (drawn.length === 0) continue;
      drawn.forEach((m) => used.add(m.id));
      const notes = heads.map(([n, m]) => {
        const shift = (m!.position ?? 0) - (fx.truePosition.get(m!.id) ?? m!.position ?? 0);
        if (shift === 0) return n;
        const pitch = fromDiatonic(diatonic(n) + shift);
        return { ...n, ...pitch, alter: keyAlter(pitch.step!, fx.fifths) };
      }).sort((a, b) => diatonic(a) - diatonic(b) || a.alter! - b.alter!);
      const wasDotted = e.notes.some((n) => fx.dotted.has(n.id)) || fx.dotted.has(e.id);
      const base = wasDotted ? mul(parseFraction(e.duration), fraction(2, 3)) : parseFraction(e.duration);
      const duration = drawn.some(dotNear) ? mul(base, fraction(3, 2)) : base;
      placed.push({ event: { ...e, notes, duration: formatFraction(duration) }, cell: drawn[0].cell!, x: Math.min(...drawn.map((m) => m.box[0])) });
    }
  }
  // Noteheads and rests that no fixture note accounts for: a person added them.
  const added = symbols.marks.filter((m) => !used.has(m.id) && m.cell && m.staff
    && (m.cls.startsWith('notehead.') || REST_VALUES[m.cls]) && !fx.symbols.marks.some((f) => f.id === m.id));
  const chords: Mark[][] = [];
  for (const m of added) {
    const ss = staffOf(m)?.staff_space ?? 20;
    const chord = m.cls.startsWith('notehead.') && chords.find((g) => g[0].cls.startsWith('notehead.') && g[0].cell === m.cell
      && Math.abs(g[0].box[0] - m.box[0]) < ss / 2);
    if (chord) chord.push(m);
    else chords.push([m]);
  }
  for (const group of chords) {
    const m = group[0];
    const rest = REST_VALUES[m.cls];
    const base = parseFraction(rest ?? NOTEHEAD_VALUES[m.cls.replace(/^(notehead\.\w+).*$/, '$1')] ?? '1/4');
    const notes = rest ? [] : group.map((h) => pitchAt(h.staff!, h.position ?? 0)).filter((n): n is Note => n !== null)
      .map((n) => ({ ...n, id: freshId('n') })).sort((a, b) => diatonic(a) - diatonic(b));
    placed.push({
      event: {
        id: freshId('e'), kind: rest ? 'rest' : 'note', onset: '0', duration: formatFraction(group.some(dotNear) ? mul(base, fraction(3, 2)) : base),
        voice: 1, grace: false, visible: true, notes, articulations: [],
      },
      cell: m.cell!, x: m.box[0],
    });
  }

  const original = new Map(fx.events.cells.map((c) => [c.cell, c.events]));
  const cells = layout.cells.map((cell) => {
    const here = placed.filter((p) => p.cell === cell.id);
    const voices = [...new Set(here.map((p) => p.event.voice))].sort();
    const events: Event[] = [];
    for (const v of voices) {
      const line = here.filter((p) => p.event.voice === v).sort((a, b) => a.x - b.x).map((p) => p.event);
      const before = (original.get(cell.id) ?? []).filter((e) => e.voice === v);
      const unchanged = line.length === before.length && line.every((e, i) => e.id === before[i].id && e.duration === before[i].duration);
      let at = fraction(0);
      for (const e of line) {
        events.push(unchanged ? e : { ...e, onset: formatFraction(at) });
        at = add(at, parseFraction(e.duration));
      }
    }
    events.sort((a, b) => {
      const p = parseFraction(a.onset), q = parseFraction(b.onset);
      return p.n * q.d - q.n * p.d || a.voice - b.voice;
    });
    return { cell: cell.id, events };
  }).filter((c) => c.events.length > 0);
  return {
    format: 'scorista-events', version: 1, page: layout.page, kind: 'prediction',
    producer: { kind: 'rule', name: 'standin assembly', version: '0' }, edited_by: [], cells,
  };
}

// ---- stand-in checks

/** Flags as scorista.checks.flags gives them: {cell, kind, marks, text}. */
/** The flags of a page; as in the service, a cell marked right keeps its flags, which the editor then hides. */
function flags(fx: Fixture, page: Snapshot): Flag[] {
  const out: Flag[] = [];
  const events = new Map(page.events.cells.map((c) => [c.cell, c.events]));
  // The trio fixture is in 3/4.
  const beats = (v: Fraction) => formatFraction(mul(v, fraction(4)));
  for (const cell of page.layout.cells) {
    const list = events.get(cell.id) ?? [];
    if (list.length === 0) {
      out.push({ cell: cell.id, kind: 'empty', marks: [], text: 'No notes or rests were found in this bar.' });
      continue;
    }
    const ends = [...new Set(list.map((e) => e.voice))].map((v) =>
      list.filter((e) => e.voice === v && !e.grace).reduce((s, e) => add(s, parseFraction(e.duration)), fraction(0)));
    const end = ends.reduce((a, b) => (a.n * b.d >= b.n * a.d ? a : b));
    if (!same(end, fx.barLength)) out.push({ cell: cell.id, kind: 'bar_duration', marks: [], text: `This bar lasts ${beats(end)} beats. Expected ${beats(fx.barLength)} beats.` });
  }
  for (const m of page.symbols.marks) {
    if (m.by !== 'model' || m.score === null || m.score >= 0.6) continue;
    out.push({ cell: m.cell, kind: 'low_score', marks: [m.id], score: m.score, text: `Check this ${m.cls.split('.')[0]} against the scan.` });
  }
  const order = new Map(page.layout.cells.map((c, i) => [c.id, i]));
  return out.sort((a, b) => (order.get(a.cell ?? '') ?? -1) - (order.get(b.cell ?? '') ?? -1));
}

// ---- re-reading

/** The stand-in's model marks of a staff, moved with the staff, in place of its model marks now. */
function reread(fx: Fixture, page: Snapshot, staves: string[]): Symbols {
  const index = indexLayout(page.layout);
  const base = indexLayout(fx.layout);
  const kept = page.symbols.marks.filter((m) => !(m.staff && staves.includes(m.staff) && m.by === 'model'));
  const present = new Set(kept.map((m) => m.id));
  const deleted = new Set(page.deleted);
  const restored: Mark[] = [];
  for (const id of staves) {
    const now = index.staff.get(id), then = base.staff.get(id);
    if (!now || !then) continue;
    const [a0, a1] = staffXRange(then), [b0, b1] = staffXRange(now);
    const dx = Math.abs(b0 - a0 - (b1 - a1)) < 1 ? b0 - a0 : 0;
    const dy = (lineY(now.lines[2], b0) - lineY(then.lines[2], a0));
    for (const m of fx.symbols.marks) {
      if (m.staff !== id || present.has(m.id) || deleted.has(m.id)) continue;
      const move = (p: [number, number]): [number, number] => [round2(p[0] + dx), round2(p[1] + dy)];
      const g = m.geometry;
      const moved: Mark = {
        ...m,
        box: [round2(m.box[0] + dx), round2(m.box[1] + dy), round2(m.box[2] + dx), round2(m.box[3] + dy)],
        geometry: g === null ? null : g.kind === 'segments'
          ? { ...g, segments: g.segments.map(([p, q]) => [move(p), move(q)]) }
          : { ...g, points: g.points.map(move) as typeof g.points },
      };
      restored.push({ ...moved, cell: cellAt(index, id, anchor(moved)[0]) });
    }
  }
  return { ...page.symbols, marks: sortMarks([...kept, ...restored]) };
}

/** The geometry the service would derive for a stroke or curve sent with a box only: straight, or an arch. */
function geometryFromBox(cls: string, box: Box): Geometry | null {
  const [x0, y0, x1, y1] = box;
  const f = cls.split('.')[0];
  const cx = round2((x0 + x1) / 2), cy = round2((y0 + y1) / 2);
  const half = (v: number) => round2(Math.max(0.5, v / 2));
  if (f === 'stem') return { kind: 'segments', segments: [[[cx, y0], [cx, y1]]], offset: [half(x1 - x0), 0] };
  if (f === 'beam' || f === 'ledger') return { kind: 'segments', segments: [[[x0, cy], [x1, cy]]], offset: [0, half(y1 - y0)] };
  if (f === 'hairpin') {
    const tip: Point = cls === 'hairpin.dim' ? [x1, cy] : [x0, cy];
    const ends: Point[] = cls === 'hairpin.dim' ? [[x0, y0 + 1], [x0, y1 - 1]] : [[x1, y0 + 1], [x1, y1 - 1]];
    return { kind: 'segments', segments: ends.map((e) => (tip[0] < e[0] ? [tip, e] : [e, tip]) as [Point, Point]), offset: [0, 1] };
  }
  if (f === 'curve') {
    const w = round2(Math.max(1, Math.min(4, (y1 - y0) / 4))), h = w / 2;
    const pts = [[x0 + h, y1 - h], [x0 + (x1 - x0) / 3, y0 + h], [x1 - (x1 - x0) / 3, y0 + h], [x1 - h, y1 - h]];
    return { kind: 'curve', points: pts.map(([x, y]) => [round2(x), round2(y)]) as [Point, Point, Point, Point], width: w };
  }
  return null;
}

/** Marks as the service stores them: new ones get an id, strokes and curves without geometry get one, a notehead
 * without a position is measured, every mark's cell is derived. */
function applySymbols(layout: Layout, sent: Symbols, taken: Set<string>): Symbols {
  const index = indexLayout(layout);
  let n = 0;
  const used = new Set([...taken, ...sent.marks.map((m) => m.id).filter(Boolean)]);
  const marks = sent.marks.map((m) => {
    let { id, geometry, box, position } = m as Omit<Mark, 'id'> & { id: string | null };
    while (id === null) {
      const next = `s${(++n).toString(16).padStart(8, '0')}`;
      if (!used.has(next)) id = next;
    }
    used.add(id);
    if (geometry === null && (geometry = geometryFromBox(m.cls, box))) box = derivedBox(geometry);
    const staff = m.staff ? index.staff.get(m.staff) : undefined;
    if (position === null && staff && m.cls.startsWith('notehead.')) position = measuredPosition(staff, box);
    const mark = { ...m, id, geometry, box, position };
    return { ...mark, cell: staff ? cellAt(index, staff.id, anchor(mark)[0]) : null };
  });
  return { ...sent, marks: sortMarks(marks) };
}

/** Marks whose staff is gone are dropped; the others take the cell their anchor lies in. */
function rederive(layout: Layout, symbols: Symbols): Symbols {
  const index = indexLayout(layout);
  const marks = symbols.marks.filter((m) => m.staff === null || index.staff.has(m.staff))
    .map((m) => (m.staff === null ? m : { ...m, cell: cellAt(index, m.staff, anchor(m)[0]) }));
  return { ...symbols, marks };
}


// ---- MusicXML of the document

const CLEF_SIGNS: Record<string, Clef['sign']> = { G: 'G', F: 'F', C: 'C', percussion: 'percussion' };

function musicxml(fx: Fixture, pages: PageRecord[]): string {
  const measures = new Map<string, Map<number, { number: string; events: Event[] }>>();
  for (const page of pages) {
    const index = indexLayout(page.layout);
    const events = new Map(page.events.cells.map((c) => [c.cell, c.events]));
    for (const cell of page.layout.cells) {
      const part = index.staff.get(cell.staff)?.part;
      if (!part || cell.bar.index === null) continue;
      if (!measures.has(part)) measures.set(part, new Map());
      measures.get(part)!.set(cell.bar.index, { number: cell.bar.number ?? String(cell.bar.index + 1), events: events.get(cell.id) ?? [] });
    }
  }
  const bars = [...new Set([...measures.values()].flatMap((m) => [...m.keys()]))].sort((a, b) => a - b);
  return scoreXml(fx.parts.map((p) => ({
    id: p.id,
    name: p.name,
    measures: bars.map((bar) => {
      const m = measures.get(p.id)?.get(bar);
      const attributes: MeasureAttributes = {};
      for (const c of fx.measures.find((x) => x.part === p.id && x.bar === bar)?.changes ?? []) {
        if (c.kind === 'clef') attributes.clef = { sign: CLEF_SIGNS[c.value.sign as string], line: c.value.line as number, octave: c.value.octave as number };
        if (c.kind === 'key') attributes.key = c.value.fifths as number;
        if (c.kind === 'time') attributes.time = { beats: c.value.beats as number, beatType: c.value.beat_type as number };
      }
      const events = m?.events ?? [];
      return measureXml(m?.number ?? String(bar + 1), attributes, events, divisionsFor(events));
    }),
  })));
}

// ---- the service

/** Every object with an id of a page's layout and marks, by file and id. */
function objects(page: Snapshot): Map<string, { file: string; json: string }> {
  const out = new Map<string, { file: string; json: string }>();
  const put = (file: string, o: { id: string }) => out.set(o.id, { file, json: JSON.stringify(o) });
  for (const sy of page.layout.systems) {
    put('layout.json', { ...sy, staves: sy.staves.map((x) => x.id), barlines: sy.barlines.map((x) => x.id), groups: sy.groups.map((x) => x.id) } as never);
    [...sy.staves, ...sy.barlines, ...sy.groups].forEach((o) => put('layout.json', o));
  }
  [...page.layout.cells, ...page.layout.text_blocks].forEach((o) => put('layout.json', o));
  page.symbols.marks.forEach((o) => put('symbols.json', o));
  return out;
}

function changes(before: Snapshot, after: Snapshot): EditResult['changes'] {
  const a = objects(before), b = objects(after);
  const out: EditResult['changes'] = [];
  for (const [id, o] of b) {
    const old = a.get(id);
    if (!old) out.push({ file: o.file, id, op: 'add' });
    else if (old.json !== o.json) out.push({ file: o.file, id, op: 'change' });
  }
  for (const [id, o] of a) if (!b.has(id)) out.push({ file: o.file, id, op: 'delete' });
  return out;
}

class Failure extends Error {
  status: number;
  job: Job | null;
  constructor(status: number, message: string, job: Job | null = null) {
    super(message);
    this.status = status;
    this.job = job;
  }
}

export function createStandin(options: StandinOptions): Server {
  const fx = loadFixture(options.fixture);
  const root = path.join(options.fixture, '..', '..', '..', '..');
  const classes = [...new Set((read(path.join(root, 'src', 'scorista', 'reader', 'classes_v2.json')).classes as { name: string }[])
    .map((c) => c.name.replace(/_(p[+-]\d+|above|below)$/, '')))].sort();
  const original = fx.symbols.marks;
  for (let i = 0; fx.symbols.marks.length < (options.marks ?? 0); i++) {
    const m = original[i % original.length];
    const d = 0.5 * (1 + Math.floor(i / original.length));
    fx.symbols.marks.push({ ...m, id: `pad${i}`, box: [m.box[0] + d, m.box[1], m.box[2] + d, m.box[3]], geometry: null, cls: m.geometry ? 'dot' : m.cls });
  }
  fx.symbols.marks = sortMarks(fx.symbols.marks);
  const pages: PageRecord[] = [];
  type Entry = { id: string; page: string; call: string; files: string[]; before: Snapshot; after?: Snapshot };
  const log: Entry[] = [];
  let undone: Entry[] = [];
  const jobs = new Map<string, Job>();
  let edits = 0;
  let running: Job | null = null;

  const snapshot = (p: PageRecord): Snapshot => ({
    layout: p.layout, symbols: p.symbols, events: p.events, state: p.state, deleted: p.deleted, stale_staves: p.stale_staves, right: p.right,
  });
  const newPage = (): PageRecord => {
    const id = String(pages.length + 1).padStart(4, '0');
    const page: PageRecord = {
      id, layout: fx.layout, symbols: fx.symbols, text: fx.text, events: assemble(fx, fx.layout, fx.symbols), state: 'read', deleted: [],
      stale_staves: [], right: [],
    };
    pages.push(page);
    return page;
  };
  for (let i = 0; i < (options.pages ?? 1); i++) newPage();

  const summary = (p: PageRecord): PageSummary => ({
    id: p.id, page: p.layout.page, width: fx.width, height: fx.height, state: p.state, stale: [], stale_staves: p.stale_staves,
    right: p.right, flags: flags(fx, p).length || null,
  });

  /** Records the page as it was, applies a change, assembles again; the answer of an edit. */
  const commit = (p: PageRecord, call: string, next: Partial<Snapshot>, extra: Partial<EditResult> = {}): EditResult => {
    const before = snapshot(p);
    Object.assign(p, next, { state: next.state ?? 'edited' });
    if (next.layout || next.symbols) p.events = assemble(fx, p.layout, p.symbols);
    const files = [next.layout && 'layout.json', next.symbols && 'symbols.json', (next.layout || next.symbols || next.events) && 'events.json',
      (next.layout || next.symbols || next.right) && 'flags.json'].filter((f): f is string => !!f);
    const id = `e${++edits}`;
    log.push({ id, page: p.id, call, files, before });
    undone = [];
    return { edit: id, files, changes: changes(before, snapshot(p)), assembled: true, note: null, ...extra };
  };

  /** A model run: answered at once with the job; it finishes after the read delay. */
  const submit = (what: string, page: string[], work: () => unknown): Job => {
    if (running) throw new Failure(409, `a model job is running (${running.id})`, running);
    const job: Job = {
      id: `j${jobs.size + 1}`, what, pages: page, state: 'running', progress: { stage: 'reading staves', done: 0, total: 1 },
      result: null, error: null,
    };
    jobs.set(job.id, job);
    running = job;
    setTimeout(() => {
      try {
        job.result = work();
        job.state = 'done';
        job.progress = { stage: 'reading staves', done: 1, total: 1 };
      } catch (e) {
        job.state = 'failed';
        job.error = { type: 'Error', message: e instanceof Error ? e.message : String(e), problems: [] };
      }
      running = null;
    }, options.readDelay ?? 800);
    return job;
  };

  const pageOf = (id: string | undefined) => {
    const p = pages.find((x) => x.id === id);
    if (!p) throw new Failure(404, `no page ${id}`);
    if (running?.pages.includes(p.id)) throw new Failure(409, `page ${p.id} is being read (job ${running.id}); try again when it has finished`, running);
    return p;
  };

  return createServer(async (req, res) => {
    try {
      const call = `${req.method} ${new URL(req.url ?? '/', 'http://standin').pathname}`;
      const fault = req.method !== 'GET' && req.method !== 'OPTIONS' ? options.fault?.(call) ?? null : null;
      if (fault === 'drop') {
        await bodyOf(req);
        req.socket.destroy();
        return;
      }
      if (fault !== null) throw new Failure(fault, `refused for the test: ${call}`);
      await route(req, res);
    } catch (error) {
      const status = error instanceof Failure ? error.status : 500;
      send(res, status, { error: error instanceof Error ? error.message : String(error), problems: [], ...(error instanceof Failure && error.job ? { job: error.job } : {}) });
    }
  });

  async function route(req: IncomingMessage, res: ServerResponse) {
    const url = new URL(req.url ?? '/', 'http://standin');
    const parts = url.pathname.split('/').filter(Boolean);
    const json = async () => JSON.parse((await bodyOf(req)).toString('utf8') || '{}');
    if (req.method === 'OPTIONS') return send(res, 204, null);
    if (req.method === 'GET' && url.pathname === '/project') {
      const project: Project = {
        title: 'Trio fixture', fake: true, edits: log.length, undo: log.at(-1)?.id ?? null, redo: undone.at(-1)?.id ?? null,
        job: running, classes, pages: pages.map(summary),
      };
      return send(res, 200, project);
    }
    if (req.method === 'GET' && parts[0] === 'jobs' && parts.length === 2) {
      const job = jobs.get(parts[1]);
      if (!job) throw new Failure(404, `no job ${parts[1]}`);
      return send(res, 200, job);
    }
    if (req.method === 'GET' && url.pathname === '/musicxml') {
      return send(res, 200, musicxml(fx, pages), 'application/vnd.recordare.musicxml+xml; charset=utf-8');
    }
    if (req.method === 'GET' && url.pathname === '/history') {
      return send(res, 200, { format: 'scorista-edits', version: 1, edits: log.map(({ before: _b, after: _a, ...e }) => e) });
    }
    if (req.method === 'POST' && (url.pathname === '/undo' || url.pathname === '/redo')) {
      const redoing = url.pathname === '/redo';
      const entry = (redoing ? undone : log).at(-1);
      const asked = (await json()).edit;
      if (!entry) throw new Failure(409, `nothing to ${redoing ? 'redo' : 'undo'}`);
      if (asked !== undefined && asked !== entry.id) throw new Failure(409, `the next edit to ${redoing ? 'redo' : 'undo'} is ${entry.id}, not ${asked}`);
      const page = pageOf(entry.page);
      if (redoing) {
        undone.pop();
        Object.assign(page, entry.after);
        log.push(entry);
      } else {
        log.pop();
        entry.after = snapshot(page);
        Object.assign(page, entry.before);
        undone.push(entry);
      }
      return send(res, 200, { [redoing ? 'redone' : 'undone']: entry.id, page: entry.page, call: entry.call, files: entry.files });
    }
    if (req.method === 'POST' && url.pathname === '/pages') {
      if ((await bodyOf(req)).length === 0) throw new Failure(400, 'send the image or PDF as the request body');
      const id = String(pages.length + 1).padStart(4, '0');
      const job = submit(`read 1 page(s) from ${url.searchParams.get('name') ?? 'upload'}`, [id], () => ({ pages: [newPage().id], assembled: true, note: null }));
      return send(res, 202, { job, pages: [id] });
    }
    if (parts[0] !== 'pages' || parts.length !== 3) throw new Failure(404, `no route ${req.method} ${url.pathname}`);
    const what = parts[2];
    if (req.method === 'GET') {
      const page = pages.find((p) => p.id === parts[1]);
      if (!page) throw new Failure(404, `no page ${parts[1]}`);
      if (what === 'image') {
        await new Promise((r) => setTimeout(r, options.imageDelay?.(page.id) ?? 0));
        return send(res, 200, readFileSync(options.images?.[page.id] ?? fx.image), 'image/png');
      }
      if (what === 'layout') return send(res, 200, page.layout);
      if (what === 'symbols') return send(res, 200, page.symbols);
      if (what === 'events') return send(res, 200, page.events);
      if (what === 'text') return send(res, 200, page.text);
      if (what === 'flags') return send(res, 200, { page: page.layout.page, flags: flags(fx, page) });
      throw new Failure(404, `no route GET ${url.pathname}`);
    }
    const page = pageOf(parts[1]);
    const call = `${req.method} ${url.pathname}`;
    if (req.method === 'PUT' && what === 'layout') {
      const layout: Layout = await json();
      const before = new Map(page.layout.systems.flatMap((sy) => sy.staves.map((st) => [st.id, JSON.stringify(st.lines)] as const)));
      const moved = layout.systems.flatMap((sy) => sy.staves).filter((st) => before.get(st.id) !== JSON.stringify(st.lines)).map((st) => st.id);
      const symbols = rederive(layout, page.symbols);
      const kept = new Set(layout.cells.map((c) => c.id));
      const right = page.right.filter((c) => kept.has(c));
      const all = new Set(layout.systems.flatMap((sy) => sy.staves.map((st) => st.id)));
      if (moved.length === 0 || url.searchParams.get('reread') === 'false') {
        const stale = [...new Set([...page.stale_staves, ...moved])].filter((id) => all.has(id));
        return send(res, 200, commit(page, call, { layout, symbols, right, stale_staves: stale }, { reread: [], stale_staves: stale }));
      }
      const job = submit(`read ${moved.length} staves again`, [page.id], () => commit(page, call, {
        layout, right, symbols: reread(fx, { ...snapshot(page), layout, symbols }, moved),
        stale_staves: page.stale_staves.filter((id) => all.has(id) && !moved.includes(id)),
      }, { reread: moved, stale_staves: [] }));
      return send(res, 202, { job });
    }
    if (req.method === 'PUT' && what === 'symbols') {
      const taken = new Set([...objects(snapshot(page)).keys()]);
      const symbols = applySymbols(page.layout, await json(), taken);
      const ids = new Set(symbols.marks.map((m) => m.id));
      const deleted = [...new Set([...page.deleted, ...page.symbols.marks.filter((m) => !ids.has(m.id)).map((m) => m.id)])];
      return send(res, 200, commit(page, call, { symbols, deleted }));
    }
    if (req.method === 'PUT' && what === 'events') return send(res, 200, commit(page, call, { events: await json() }));
    if (req.method === 'POST' && what === 'reread') {
      const body = await json();
      const all = page.layout.systems.flatMap((sy) => sy.staves.map((st) => st.id));
      const staves: string[] = body.staves ?? all;
      const unknown = staves.filter((s) => !all.includes(s));
      if (unknown.length || !staves.length) throw new Failure(400, `no such staves on page ${page.id}: ${unknown.join(', ') || 'none given'}`);
      const start = body.replace_person_marks
        ? { ...snapshot(page), symbols: { ...page.symbols, marks: page.symbols.marks.filter((m) => !(m.by === 'person' && staves.includes(m.staff ?? ''))) } }
        : snapshot(page);
      const job = submit(`read ${staves.length} staves again`, [page.id], () => commit(page, call, {
        symbols: reread(fx, start, staves), stale_staves: page.stale_staves.filter((id) => !staves.includes(id)),
      }, { reread: staves }));
      return send(res, 202, { job });
    }
    if (req.method === 'POST' && what === 'accept') return send(res, 200, { ...commit(page, call, { state: 'accepted' }), state: 'accepted' });
    if (req.method === 'POST' && what === 'right') {
      const { cell, right = true } = await json();
      if (!page.layout.cells.some((c) => c.id === cell)) throw new Failure(400, `no cell ${cell} on page ${page.id}`);
      const list = right ? [...new Set([...page.right, cell])] : page.right.filter((c) => c !== cell);
      return send(res, 200, commit(page, call, { right: list, state: page.state }));
    }
    throw new Failure(404, `no route ${call}`);
  }
}

async function bodyOf(req: IncomingMessage): Promise<Buffer> {
  const chunks: Buffer[] = [];
  for await (const chunk of req) chunks.push(chunk as Buffer);
  return Buffer.concat(chunks);
}

function send(res: ServerResponse, status: number, body: unknown, type = 'application/json') {
  res.writeHead(status, {
    'content-type': type,
    'access-control-allow-origin': '*',
    'access-control-allow-methods': 'GET, PUT, POST, OPTIONS',
    'access-control-allow-headers': 'content-type',
  });
  if (body === null) res.end();
  else res.end(Buffer.isBuffer(body) || typeof body === 'string' ? body : JSON.stringify(body));
}
