// A stand-in for the local service (docs/editor/PLAN.md, "The service"), for the app's development and tests: the
// same calls, over HTTP, on the fixture page tests/data/fixtures/trio. Its ground truth is served as if a model had
// read it, with two errors put in on purpose (one notehead a step too high with a low score, one augmentation dot
// missing), so that flags and their fixes can be seen and tested. Edits and undo are kept in memory.
//
// What it does not do: read anything. Re-reading a staff restores the stand-in's model marks of that staff, moved
// with the staff, and keeps every mark a person added or changed. Assembly is a stand-in too: each note of the
// fixture follows its notehead (its cell, and its pitch moved by the steps the notehead moved), a dot next to a note
// dots it, and a notehead or rest a person adds becomes a note or rest of its own; onsets are counted again only in
// cells whose notes changed. The real service runs the real stages.

import { readFileSync } from 'node:fs';
import { createServer, type IncomingMessage, type Server, type ServerResponse } from 'node:http';
import path from 'node:path';
import { anchor, cellAt, indexLayout, lineY, round2, sortMarks, staffXRange } from '../src/shared/geometry.ts';
import {
  add, divisionsFor, formatFraction, fraction, measureXml, mul, parseFraction, same, scoreXml,
  type Clef, type Fraction, type MeasureAttributes,
} from '../src/shared/notes.ts';
import type {
  Event, Events, Flag, Layout, Mark, Note, PageState, PageSummary, Project, Staff, Symbols,
} from '../src/shared/stage.ts';

export interface StandinOptions {
  /** The fixture's score folder. */
  fixture: string;
  /** The reader's class list (src/scorista/reader/classes_v2.json). */
  classes: string;
  /** How long reading an added page takes, in milliseconds. */
  readDelay?: number;
  /** Pads the page with copies of its marks, shifted a little, up to this many marks: the page for the speed test. */
  marks?: number;
}

interface Snapshot {
  layout: Layout;
  symbols: Symbols;
  events: Events;
  state: PageState;
  stale: string[];
  right: string[];
  deleted: string[];
}

interface PageRecord extends Snapshot {
  id: string;
  number: number;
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
const diatonic = (n: Pick<Note, 'step' | 'octave'>) => n.octave * 7 + STEPS.indexOf(n.step);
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
    return { id: '', ...pitch, alter: keyAlter(pitch.step, fx.fifths), tie: false };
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
        return { ...n, ...pitch, alter: keyAlter(pitch.step, fx.fifths) };
      }).sort((a, b) => diatonic(a) - diatonic(b) || a.alter - b.alter);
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

function flags(fx: Fixture, page: Snapshot): Flag[] {
  const out: Flag[] = [];
  const right = new Set(page.right);
  const events = new Map(page.events.cells.map((c) => [c.cell, c.events]));
  for (const cell of page.layout.cells) {
    if (right.has(cell.id)) continue;
    const list = events.get(cell.id) ?? [];
    if (list.length === 0) {
      out.push({ id: `${cell.id}-empty`, cell: cell.id, code: 'empty', text: 'no notes', marks: [] });
      continue;
    }
    const voices = [...new Set(list.map((e) => e.voice))].sort();
    for (const v of voices) {
      const total = list.filter((e) => e.voice === v && !e.grace).reduce((s, e) => add(s, parseFraction(e.duration)), fraction(0));
      if (!same(total, fx.barLength)) {
        const what = `${formatFraction(total)} in a ${fx.barLength.n}/${fx.barLength.d} bar`;
        out.push({ id: `${cell.id}-duration-${v}`, cell: cell.id, code: 'duration', text: voices.length > 1 ? `voice ${v}: ${what}` : what, marks: [] });
      }
    }
  }
  for (const m of page.symbols.marks) {
    if (m.by !== 'model' || m.score === null || m.score >= 0.6 || !m.cell || right.has(m.cell)) continue;
    out.push({ id: `${m.cell}-score-${m.id}`, cell: m.cell, code: 'score', text: `unsure ${m.cls.split('.')[0]}, ${m.score.toFixed(2)}`, marks: [m.id] });
  }
  const order = new Map(page.layout.cells.map((c, i) => [c.id, i]));
  return out.sort((a, b) => order.get(a.cell)! - order.get(b.cell)!);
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

/** Marks whose staff is gone are dropped; the others take the cell their anchor lies in. */
function rederive(layout: Layout, symbols: Symbols): Symbols {
  const index = indexLayout(layout);
  const marks = symbols.marks.filter((m) => m.staff === null || index.staff.has(m.staff))
    .map((m) => (m.staff === null ? m : { ...m, cell: cellAt(index, m.staff, anchor(m)[0]) }));
  return { ...symbols, marks };
}

const geometryOf = (layout: Layout) => new Map(layout.systems.flatMap((sy) => sy.staves.map((st) => [st.id, JSON.stringify(st.lines)] as const)));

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

export function createStandin(options: StandinOptions): Server {
  const fx = loadFixture(options.fixture);
  const original = fx.symbols.marks;
  for (let i = 0; fx.symbols.marks.length < (options.marks ?? 0); i++) {
    const m = original[i % original.length];
    const d = 0.5 * (1 + Math.floor(i / original.length));
    fx.symbols.marks.push({ ...m, id: `pad${i}`, box: [m.box[0] + d, m.box[1], m.box[2] + d, m.box[3]], geometry: null, cls: m.geometry ? 'dot' : m.cls });
  }
  fx.symbols.marks = sortMarks(fx.symbols.marks);
  const classes = [...new Set((read(options.classes).classes as { name: string }[])
    .map((c) => c.name.replace(/_(p[+-]\d+|above|below)$/, '')))].sort();
  const pages: PageRecord[] = [];
  const log: { page: string; label: string; before: Snapshot }[] = [];

  const snapshot = (p: PageRecord): Snapshot => ({
    layout: p.layout, symbols: p.symbols, events: p.events, state: p.state, stale: p.stale, right: p.right, deleted: p.deleted,
  });
  const newPage = (): PageRecord => {
    const number = pages.length + 1;
    const id = String(number).padStart(4, '0');
    const layout = { ...fx.layout, page: `standin/${id}` };
    const symbols = { ...fx.symbols, page: layout.page };
    const page: PageRecord = {
      id, number, layout, symbols, events: assemble(fx, layout, symbols), state: 'read', stale: [], right: [], deleted: [],
    };
    pages.push(page);
    return page;
  };
  newPage();

  const summary = (p: PageRecord): PageSummary => ({
    id: p.id, number: p.number, state: p.state, flags: flags(fx, p).length, width: fx.width, height: fx.height, stale: p.stale,
  });
  /** Records the page as it was, applies a change, assembles again. */
  const change = (p: PageRecord, label: string, next: Partial<Snapshot>, state: PageState = 'edited') => {
    log.push({ page: p.id, label, before: snapshot(p) });
    Object.assign(p, next, { state });
    if (next.layout || next.symbols) p.events = assemble(fx, p.layout, p.symbols);
  };

  return createServer(async (req, res) => {
    try {
      await route(req, res);
    } catch (error) {
      send(res, 500, { error: error instanceof Error ? error.message : String(error) });
    }
  });

  async function route(req: IncomingMessage, res: ServerResponse) {
    const url = new URL(req.url ?? '/', 'http://standin');
    const parts = url.pathname.split('/').filter(Boolean);
    if (req.method === 'OPTIONS') return send(res, 204, null);
    if (req.method === 'GET' && url.pathname === '/project') {
      const project: Project = {
        name: 'Trio fixture', pages: pages.map(summary), classes, history: log.length, parts: fx.parts,
      };
      return send(res, 200, project);
    }
    if (req.method === 'GET' && url.pathname === '/musicxml') {
      return send(res, 200, musicxml(fx, pages), 'application/vnd.recordare.musicxml+xml');
    }
    if (req.method === 'GET' && url.pathname === '/history') {
      return send(res, 200, { edits: log.map(({ page, label }) => ({ page, label })) });
    }
    if (req.method === 'POST' && url.pathname === '/undo') {
      const last = log.pop();
      if (!last) return send(res, 409, { error: 'Nothing to undo.' });
      Object.assign(pages.find((p) => p.id === last.page)!, last.before);
      return send(res, 200, { page: last.page });
    }
    if (req.method === 'POST' && url.pathname === '/pages') {
      const body = await bodyOf(req);
      if (body.length === 0) return send(res, 400, { error: 'No file.' });
      await new Promise((r) => setTimeout(r, options.readDelay ?? 1200));
      return send(res, 200, { pages: [newPage().id] });
    }
    const page = parts[0] === 'pages' ? pages.find((p) => p.id === parts[1]) : undefined;
    if (!page) return send(res, 404, { error: `No such call: ${req.method} ${url.pathname}` });
    const what = parts[2];
    if (req.method === 'GET') {
      if (what === 'image') return send(res, 200, readFileSync(fx.image), 'image/png');
      if (what === 'layout') return send(res, 200, page.layout);
      if (what === 'symbols') return send(res, 200, page.symbols);
      if (what === 'events') return send(res, 200, page.events);
      if (what === 'flags') return send(res, 200, flags(fx, page));
    }
    if (req.method === 'PUT' && what === 'layout') {
      const layout: Layout = JSON.parse((await bodyOf(req)).toString('utf8'));
      const before = geometryOf(page.layout), after = geometryOf(layout);
      const moved = [...after.keys()].filter((id) => before.get(id) !== after.get(id));
      const symbols = rederive(layout, page.symbols);
      const stale = [...new Set([...page.stale.filter((id) => after.has(id)), ...moved])];
      const now = url.searchParams.get('reread') === 'true';
      change(page, 'layout', { layout, symbols, stale: now ? [] : stale });
      if (now && stale.length) {
        page.symbols = reread(fx, page, stale);
        page.events = assemble(fx, page.layout, page.symbols);
      }
      return send(res, 200, { reread: now ? stale : [], stale: page.stale });
    }
    if (req.method === 'PUT' && what === 'symbols') {
      const symbols: Symbols = JSON.parse((await bodyOf(req)).toString('utf8'));
      const ids = new Set(symbols.marks.map((m) => m.id));
      const deleted = [...new Set([...page.deleted, ...page.symbols.marks.filter((m) => !ids.has(m.id)).map((m) => m.id)])];
      change(page, 'symbols', { symbols, deleted });
      return send(res, 200, {});
    }
    if (req.method === 'PUT' && what === 'events') {
      change(page, 'events', { events: JSON.parse((await bodyOf(req)).toString('utf8')) });
      return send(res, 200, {});
    }
    if (req.method === 'POST' && what === 'reread') {
      const text = (await bodyOf(req)).toString('utf8');
      const asked: string[] | undefined = text ? JSON.parse(text).staves : undefined;
      const staves = asked ?? page.stale;
      change(page, 'reread', { symbols: reread(fx, page, staves), stale: page.stale.filter((id) => !staves.includes(id)) });
      return send(res, 200, { reread: staves });
    }
    if (req.method === 'POST' && what === 'accept') {
      change(page, 'accept', {}, 'accepted');
      return send(res, 200, {});
    }
    if (req.method === 'POST' && what === 'right') {
      const { cell } = JSON.parse((await bodyOf(req)).toString('utf8'));
      if (!page.layout.cells.some((c) => c.id === cell)) return send(res, 400, { error: `No cell ${cell}.` });
      change(page, 'right', { right: [...page.right, cell] });
      return send(res, 200, {});
    }
    return send(res, 404, { error: `No such call: ${req.method} ${url.pathname}` });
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
