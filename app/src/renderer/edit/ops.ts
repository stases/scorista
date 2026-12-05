// The edits a person makes to a page: pure functions from one state of layout.json and symbols.json to the next.
// Every changed or added object gets `by: "person"` and `score: null`, the file names the person in `edited_by`, and
// what follows from the geometry is derived again as docs/formats.md defines it: the marks' staff, cell and position,
// the cells that tile each staff and their bar numbers, the barlines' ink, the owners of text blocks, and the
// canonical order of marks and text blocks. The service checks and keeps what is sent; it does not have to repair it.

import {
  anchor, cellAt, crossingX, derivedBox, indexLayout, lineY, measuredPosition, nearestStaff, positionY, rawPosition,
  round2, sortMarks, sortText, staffBox, staffSpace, staffXRange, type LayoutIndex,
} from '../../shared/geometry';
import type {
  Agent, Barline, BarlineKind, Box, Cell, Geometry, Layout, Mark, Point, Staff, Symbols, System, TextBlock, TextRole,
} from '../../shared/stage';

/** The two files a person edits on a page. */
export interface Doc {
  layout: Layout;
  symbols: Symbols;
}

export type RefKind = 'mark' | 'staff' | 'barline' | 'text';
export interface Ref {
  kind: RefKind;
  id: string;
}

export const PERSON: Agent = { kind: 'person', name: 'owner' };

export const family = (cls: string) => cls.split('.', 1)[0];
const STROKES: Record<string, number> = { stem: 1, beam: 1, ledger: 1, hairpin: 2 };
const POSITIONED = ['notehead', 'accidental', 'clef'];
export const isNotehead = (cls: string) => family(cls) === 'notehead';
export const hasPosition = (cls: string) => POSITIONED.includes(family(cls));

const touch = <T extends { by: string; score: number | null }>(o: T): T => ({ ...o, by: 'person', score: null });

function editedBy(list: Agent[]): Agent[] {
  return list.some((a) => a.kind === PERSON.kind && a.name === PERSON.name) ? list : [...list, PERSON];
}

/** A fresh id that no object of the page uses. */
export function freshId(doc: Doc, taken: Set<string> = allIds(doc)): string {
  for (;;) {
    const id = `u${Math.floor(Math.random() * 0xffffffff).toString(16).padStart(8, '0')}`;
    if (!taken.has(id)) {
      taken.add(id);
      return id;
    }
  }
}

function allIds(doc: Doc): Set<string> {
  const ids = new Set<string>();
  for (const sy of doc.layout.systems) {
    ids.add(sy.id);
    for (const o of [...sy.staves, ...sy.barlines, ...sy.groups]) ids.add(o.id);
  }
  for (const o of [...doc.layout.cells, ...doc.layout.text_blocks, ...doc.symbols.marks]) ids.add(o.id);
  return ids;
}

// ---- marks

const translate = (p: Point, dx: number, dy: number): Point => [round2(p[0] + dx), round2(p[1] + dy)];

function moveGeometry(g: Geometry | null, dx: number, dy: number): Geometry | null {
  if (g === null) return null;
  if (g.kind === 'segments') return { ...g, segments: g.segments.map(([p, q]) => [translate(p, dx, dy), translate(q, dx, dy)]) };
  return { ...g, points: g.points.map((p) => translate(p, dx, dy)) as [Point, Point, Point, Point] };
}

/** The geometry a stroke or curve of a family gets when it is drawn as a box. */
export function geometryFor(cls: string, box: Box): Geometry | null {
  const [x0, y0, x1, y1] = box;
  const f = family(cls);
  const cx = round2((x0 + x1) / 2), cy = round2((y0 + y1) / 2);
  if (f === 'stem') return { kind: 'segments', segments: [[[cx, y0], [cx, y1]]], offset: [round2(Math.max(0.5, (x1 - x0) / 2)), 0] };
  if (f === 'beam' || f === 'ledger') {
    return { kind: 'segments', segments: [[[x0, cy], [x1, cy]]], offset: [0, round2(Math.max(0.5, (y1 - y0) / 2))] };
  }
  if (f === 'hairpin') {
    const open: [Point, Point][] = cls === 'hairpin.dim'
      ? [[[x0, y0 + 1], [x1, cy]], [[x0, y1 - 1], [x1, cy]]]
      : [[[x0, cy], [x1, y0 + 1]], [[x0, cy], [x1, y1 - 1]]];
    return { kind: 'segments', segments: open.map(([p, q]) => [[round2(p[0]), round2(p[1])], [round2(q[0]), round2(q[1])]]), offset: [0, 1] };
  }
  if (f === 'curve') {
    const w = round2(Math.max(1, Math.min(4, (y1 - y0) / 4)));
    const h = w / 2;
    return {
      kind: 'curve',
      points: [[x0 + h, y1 - h], [x0 + (x1 - x0) / 3, y0 + h], [x1 - (x1 - x0) / 3, y0 + h], [x1 - h, y1 - h]]
        .map(([x, y]) => [round2(x), round2(y)]) as [Point, Point, Point, Point],
      width: w,
    };
  }
  return null;
}

/** The geometry of a mark stretched from its box to another box. */
function fitGeometry(g: Geometry, from: Box, to: Box): Geometry {
  const sx = from[2] > from[0] ? (to[2] - to[0]) / (from[2] - from[0]) : 1;
  const sy = from[3] > from[1] ? (to[3] - to[1]) / (from[3] - from[1]) : 1;
  const map = (p: Point): Point => [round2(to[0] + (p[0] - from[0]) * sx), round2(to[1] + (p[1] - from[1]) * sy)];
  if (g.kind === 'segments') {
    const offset: Point = [round2(g.offset[0] * sx), round2(g.offset[1] * sy)];
    return { ...g, segments: g.segments.map(([p, q]) => [map(p), map(q)]), offset: offset[0] === 0 && offset[1] === 0 ? g.offset : offset };
  }
  return { ...g, points: g.points.map(map) as [Point, Point, Point, Point], width: round2(g.width * Math.min(sx, sy)) || g.width };
}

const shiftBox = (b: Box, dx: number, dy: number): Box => [round2(b[0] + dx), round2(b[1] + dy), round2(b[2] + dx), round2(b[3] + dy)];

/** A notehead box moved vertically so that its centre lies on the nearest line or space of its staff. */
export function snapNotehead(staff: Staff, box: Box): { box: Box; position: number } {
  const cx = (box[0] + box[2]) / 2, cy = (box[1] + box[3]) / 2;
  const position = Math.round(rawPosition(staff, cx, cy)) || 0;
  return { box: shiftBox(box, 0, positionY(staff, cx, position) - cy), position };
}

/** A notehead box placed at a staff position, keeping its x and size. */
export function placeAtPosition(staff: Staff, box: Box, position: number): Box {
  const cx = (box[0] + box[2]) / 2, cy = (box[1] + box[3]) / 2;
  return shiftBox(box, 0, positionY(staff, cx, position) - cy);
}

/** The clef line a clef class names, as a staff position, when it does not follow from where it is drawn. */
const CLEF_POSITION: Record<string, number> = { g: -2, f: 2 };

/**
 * A mark placed again after its geometry or class changed: its staff (kept, or the nearest when `restaff`), its cell
 * by the anchor rule, and its position as its family wants it.
 */
function place(index: LayoutIndex, m: Mark, restaff: boolean, dy = 0): Mark {
  const [ax, ay] = anchor(m);
  const staff = restaff || m.staff === null ? nearestStaff(index, ax, ay) : index.staff.get(m.staff) ?? null;
  let { box, position } = m;
  if (staff === null) return { ...m, staff: null, cell: null, position: null };
  const f = family(m.cls);
  if (f === 'notehead') ({ box, position } = snapNotehead(staff, box));
  else if (f === 'clef') {
    const fixed = CLEF_POSITION[m.cls.split('.')[1]];
    position = fixed ?? (position !== null && staff.id === m.staff
      ? position + Math.round((2 * dy) / staff.staff_space)
      : 2 * Math.round(measuredPosition(staff, box) / 2));
  } else if (f === 'accidental') {
    position = position !== null && staff.id === m.staff ? position + Math.round((2 * dy) / staff.staff_space) : measuredPosition(staff, box);
  } else position = null;
  const placed = { ...m, box, staff: staff.id, position };
  const [cx] = anchor(placed);
  return { ...placed, cell: cellAt(index, staff.id, cx) };
}

function withMarks(doc: Doc, marks: Mark[]): Doc {
  return { ...doc, symbols: { ...doc.symbols, edited_by: editedBy(doc.symbols.edited_by), marks: sortMarks(marks) } };
}

/** Moves marks by (dx, dy); noteheads snap to the staff's lines and spaces. */
export function moveMarks(doc: Doc, ids: string[], dx: number, dy: number): Doc {
  const index = indexLayout(doc.layout);
  const chosen = new Set(ids);
  return withMarks(doc, doc.symbols.marks.map((m) => (chosen.has(m.id)
    ? place(index, touch({ ...m, box: shiftBox(m.box, dx, dy), geometry: moveGeometry(m.geometry, dx, dy) }), true, dy)
    : m)));
}

/** Gives a mark a new box; a stroke or curve is stretched with it and keeps the box its geometry implies. */
export function resizeMark(doc: Doc, id: string, box: Box): Doc {
  const index = indexLayout(doc.layout);
  const to = box.map(round2) as Box;
  return withMarks(doc, doc.symbols.marks.map((m) => {
    if (m.id !== id) return m;
    const geometry = m.geometry && fitGeometry(m.geometry, m.box, to);
    return place(index, touch({ ...m, geometry, box: geometry ? derivedBox(geometry) : to }), false);
  }));
}

/** Adds a mark of a class drawn as a box; returns the new state and the mark's id. */
export function addMark(doc: Doc, cls: string, box: Box): { doc: Doc; id: string } {
  const index = indexLayout(doc.layout);
  const id = freshId(doc);
  const to = box.map(round2) as Box;
  const geometry = geometryFor(cls, to);
  const mark: Mark = {
    id, cls, box: geometry ? derivedBox(geometry) : to, geometry, open: [], staff: null, cell: null, position: null,
    by: 'person', score: null,
  };
  return { doc: withMarks(doc, [...doc.symbols.marks, place(index, mark, true)]), id };
}

/** Changes the class of marks; a mark whose family changes between box and stroke gets the geometry of its box. */
export function setClass(doc: Doc, ids: string[], cls: string): Doc {
  const index = indexLayout(doc.layout);
  const chosen = new Set(ids);
  return withMarks(doc, doc.symbols.marks.map((m) => {
    if (!chosen.has(m.id) || m.cls === cls) return m;
    const keep = m.geometry !== null && (STROKES[family(cls)] !== undefined || family(cls) === 'curve')
      && (m.geometry.kind === 'curve') === (family(cls) === 'curve');
    const geometry = keep ? m.geometry : geometryFor(cls, m.box);
    const position = family(m.cls) === family(cls) ? m.position : null;
    return place(index, touch({ ...m, cls, geometry, box: geometry ? derivedBox(geometry) : m.box, position }), false);
  }));
}

/** Moves a notehead (or accidental or clef) up or down by whole staff positions: one step is one line or space. */
export function stepPosition(doc: Doc, id: string, steps: number): Doc {
  const index = indexLayout(doc.layout);
  return withMarks(doc, doc.symbols.marks.map((m) => {
    if (m.id !== id || m.staff === null || !hasPosition(m.cls)) return m;
    const staff = index.staff.get(m.staff)!;
    const from = m.position ?? measuredPosition(staff, m.box);
    const target = from + steps;
    const box = isNotehead(m.cls)
      ? placeAtPosition(staff, m.box, target)
      : shiftBox(m.box, 0, (-steps * staff.staff_space) / 2);
    const moved = { ...m, box, position: target };
    return touch({ ...moved, cell: cellAt(index, staff.id, anchor(moved)[0]) });
  }));
}

// ---- layout: cells, bar numbers, ink

/** The top and bottom line of a staff at x. */
const staffBand = (st: Staff, x: number): [number, number] => [lineY(st.lines[0], x), lineY(st.lines[4], x)];

/** A barline's ink fitted to staves that moved: each piece keeps covering the staves it covered. */
function fitInk(b: Barline, before: Map<string, Staff>, after: Map<string, Staff>): [number, number][] {
  if (b.kind === 'invisible') return [];
  const pieces = b.ink.map(([y0, y1]) => {
    const covered = b.crossings.filter((c) => {
      const st = before.get(c.staff);
      if (!st) return false;
      const [top, bottom] = staffBand(st, c.x);
      return top >= y0 - 1 && bottom <= y1 + 1;
    }).filter((c) => after.has(c.staff));
    if (covered.length === 0) return null;
    const bands = covered.map((c) => staffBand(after.get(c.staff)!, c.x));
    return [round2(Math.min(...bands.map((t) => t[0]))), round2(Math.max(...bands.map((t) => t[1])))] as [number, number];
  });
  const kept = pieces.filter((p): p is [number, number] => p !== null);
  // A crossed staff that no piece covers (a new staff) gets a piece of its own.
  for (const c of b.crossings) {
    const st = after.get(c.staff);
    if (!st) continue;
    const [top, bottom] = staffBand(st, c.x);
    if (!kept.some(([y0, y1]) => y0 <= top + 1 && y1 >= bottom - 1)) kept.push([round2(top), round2(bottom)]);
  }
  kept.sort((p, q) => p[0] - q[0]);
  // Pieces that now overlap are one piece.
  const merged: [number, number][] = [];
  for (const p of kept) {
    const last = merged[merged.length - 1];
    if (last && p[0] <= last[1]) last[1] = Math.max(last[1], p[1]);
    else merged.push([...p]);
  }
  return merged;
}

/** Barlines of a system, left to right by their first crossing. */
const barlineX = (b: Barline) => b.crossings[0]?.x ?? 0;

/**
 * The cells of every staff, derived from the barlines that cross it (docs/formats.md, "Cell"): from the start barline
 * (or the start of the lines) to each following barline, and on to the end of the lines where the staff has a trailing
 * cell. Ids of cells with the same staff and borders are kept, then those with the same staff and one same border.
 * Bar indices count up along each staff and from system to system; bar numbers follow the indices when the page's
 * numbers did.
 */
function retile(old: Layout, systems: System[], trailing: Map<string, boolean>, taken: () => string): Cell[] {
  const oldOf = new Map<string, Cell[]>();
  for (const c of old.cells) {
    if (!oldOf.has(c.staff)) oldOf.set(c.staff, []);
    oldOf.get(c.staff)!.push(c);
  }
  const cells: Cell[] = [];
  const used = new Set<string>();
  const fresh: Cell[] = [];
  for (const sy of systems) {
    for (const st of sy.staves) {
      const crossing = sy.barlines.filter((b) => crossingX(b, st.id) !== undefined)
        .sort((a, b) => crossingX(a, st.id)! - crossingX(b, st.id)!);
      const start = crossing[0]?.kind === 'start' ? crossing[0] : null;
      const rights = crossing.filter((b) => b !== start);
      const borders: [string | null, string | null][] = [];
      let left = start?.id ?? null;
      for (const r of rights) {
        borders.push([left, r.id]);
        left = r.id;
      }
      if (trailing.get(st.id) || rights.length === 0) borders.push([left, null]);
      const previous = oldOf.get(st.id) ?? [];
      for (const [l, r] of borders) {
        const match = previous.find((c) => !used.has(c.id) && c.left === l && c.right === r)
          ?? previous.find((c) => !used.has(c.id) && (c.left === l || c.right === r));
        const cell: Cell = match
          ? { ...match, left: l, right: r }
          : { id: taken(), staff: st.id, left: l, right: r, bar: { number: null, index: null, count: 1 } };
        if (match) used.add(match.id);
        else fresh.push(cell);
        cells.push(cell);
      }
    }
  }
  // A cell kept by one border only is a split or merged bar: its number follows from the count below.
  const changed = new Set(fresh.map((c) => c.id));
  for (const c of cells) {
    const before = old.cells.find((o) => o.id === c.id);
    if (before && (before.left !== c.left || before.right !== c.right)) changed.add(c.id);
  }
  return numberBars(old, systems, cells, changed);
}

function numberBars(old: Layout, systems: System[], cells: Cell[], changed: Set<string>): Cell[] {
  const known = old.cells.length > 0 && old.cells.every((c) => c.bar.index !== null);
  if (!known) {
    return cells.map((c) => (changed.has(c.id) ? { ...c, bar: { number: null, index: null, count: c.bar.count } } : c));
  }
  // The numbers follow the indices with one offset when every numbered bar of the page did.
  const offsets = new Set(old.cells.filter((c) => c.bar.number !== null && /^\d+$/.test(c.bar.number))
    .map((c) => Number(c.bar.number) - c.bar.index!));
  const offset = offsets.size === 1 ? [...offsets][0] : null;
  const byStaff = new Map<string, Cell[]>();
  for (const c of cells) {
    if (!byStaff.has(c.staff)) byStaff.set(c.staff, []);
    byStaff.get(c.staff)!.push(c);
  }
  let next = Math.min(...old.cells.map((c) => c.bar.index!));
  const out = new Map<string, Cell>();
  for (const sy of systems) {
    let end = next;
    sy.staves.forEach((st, k) => {
      let index = next;
      for (const c of byStaff.get(st.id) ?? []) {
        const number = offset !== null ? String(index + offset) : changed.has(c.id) ? null : c.bar.number;
        out.set(c.id, { ...c, bar: { number, index, count: c.bar.count } });
        const last = c.right === null;
        if (k === 0) end = last ? index : index + c.bar.count;
        index += c.bar.count;
      }
    });
    next = end;
  }
  return cells.map((c) => out.get(c.id)!);
}

/** Staff ids that have a trailing cell (a last cell without a right barline). */
const trailingOf = (layout: Layout) => new Map(layout.cells.filter((c) => c.right === null).map((c) => [c.staff, true]));

/** Text owners derived again from the roles and boxes (docs/formats.md, "Text block"). */
function ownerFor(index: LayoutIndex, t: Pick<TextBlock, 'role' | 'box' | 'owner'>): string | null {
  const cx = (t.box[0] + t.box[2]) / 2, cy = (t.box[1] + t.box[3]) / 2;
  const near = () => nearestStaff(index, cx, cy);
  switch (t.role) {
    case 'title':
    case 'composer':
      return null;
    case 'instrument_name':
      return near()?.id ?? null;
    case 'bar_number': {
      const st = near();
      return st ? index.systemOfStaff.get(st.id)!.id : null;
    }
    case 'other':
      return t.owner !== null && (index.staff.has(t.owner) || index.cell.has(t.owner) || index.system.has(t.owner)) ? t.owner : null;
    default: {
      const own = t.owner && (index.staff.get(t.owner) ?? index.staff.get(index.cell.get(t.owner)?.staff ?? ''));
      const st = own || near();
      if (!st) return null;
      return cellAt(index, st.id, cx) ?? st.id;
    }
  }
}

/** A layout with derived parts made again: cells, staff spaces, ink, text owners and the marks' cells. */
function finishLayout(doc: Doc, systems: System[], trailing = trailingOf(doc.layout)): Doc {
  const old = doc.layout;
  const taken = allIds(doc);
  const before = indexLayout(old).staff;
  const after = new Map(systems.flatMap((sy) => sy.staves.map((st) => [st.id, st] as const)));
  const fitted = systems.map((sy) => ({
    ...sy,
    barlines: [...sy.barlines].sort((a, b) => barlineX(a) - barlineX(b)).map((b) => {
      const ink = fitInk(b, before, after);
      return JSON.stringify(ink) === JSON.stringify(b.ink) ? b : touch({ ...b, ink });
    }),
  }));
  const cells = retile(old, fitted, trailing, () => freshId(doc, taken));
  const draft: Layout = { ...old, edited_by: editedBy(old.edited_by), systems: fitted, cells };
  const index = indexLayout(draft);
  const text_blocks = sortText(old.text_blocks.map((t) => {
    const owner = ownerFor(index, t);
    return owner === t.owner ? t : touch({ ...t, owner });
  }));
  const layout = { ...draft, text_blocks };
  const done = indexLayout(layout);
  const marks = doc.symbols.marks.map((m) => {
    if (m.staff === null) return m;
    if (!done.staff.has(m.staff)) return null;
    const cell = cellAt(done, m.staff, anchor(m)[0]);
    return cell === m.cell ? m : { ...m, cell };
  }).filter((m): m is Mark => m !== null);
  const symbols = marks.length === doc.symbols.marks.length && marks.every((m, i) => m === doc.symbols.marks[i])
    ? doc.symbols
    : { ...doc.symbols, edited_by: editedBy(doc.symbols.edited_by), marks };
  return { layout, symbols };
}

const mapSystems = (layout: Layout, f: (sy: System) => System | null) =>
  layout.systems.map(f).filter((s): s is System => s !== null);

// ---- barlines

/** Moves a barline along the staves; it stays between its neighbours. */
export function moveBarline(doc: Doc, id: string, dx: number): Doc {
  const index = indexLayout(doc.layout);
  const system = index.systemOfBarline.get(id)!;
  const b = index.barline.get(id)!;
  // The room on each staff between the neighbouring barlines and the ends of the lines.
  let lo = -Infinity, hi = Infinity;
  for (const c of b.crossings) {
    const st = index.staff.get(c.staff)!;
    const [x0, x1] = staffXRange(st);
    const xs = system.barlines.filter((o) => o.id !== id).map((o) => crossingX(o, c.staff)).filter((x): x is number => x !== undefined);
    const left = Math.max(x0, ...xs.filter((x) => x < c.x));
    const right = Math.min(x1, ...xs.filter((x) => x > c.x));
    lo = Math.max(lo, left + 1 - c.x);
    hi = Math.min(hi, right - 1 - c.x);
  }
  const d = Math.min(hi, Math.max(lo, dx));
  const moved = touch({ ...b, crossings: b.crossings.map((c) => ({ ...c, x: round2(c.x + d) })) });
  return finishLayout(doc, mapSystems(doc.layout, (sy) => (sy.id === system.id
    ? { ...sy, barlines: sy.barlines.map((o) => (o.id === id ? moved : o)) }
    : sy)));
}

/** Adds a barline at x across every staff of the system whose lines reach x; returns the new state and its id. */
export function addBarline(doc: Doc, systemId: string, x: number): { doc: Doc; id: string } {
  const id = freshId(doc);
  const sy = doc.layout.systems.find((s) => s.id === systemId)!;
  const staves = sy.staves.filter((st) => {
    const [x0, x1] = staffXRange(st);
    return x > x0 && x < x1 && !sy.barlines.some((b) => Math.abs((crossingX(b, st.id) ?? -1e9) - x) < 2);
  });
  if (staves.length === 0) return { doc, id: '' };
  const widths = sy.barlines.filter((b) => b.kind === 'single').map((b) => b.width);
  const barline: Barline = {
    id, kind: 'single',
    crossings: staves.map((st) => ({ staff: st.id, x: round2(x) })),
    ink: staves.map((st) => staffBand(st, x).map(round2) as [number, number]),
    width: widths.length ? widths[0] : round2(staves[0].staff_space / 6),
    by: 'person', score: null,
  };
  // A barline added in a staff's trailing cell splits it; the part after it stays a trailing cell.
  return { doc: finishLayout(doc, mapSystems(doc.layout, (s) => (s.id === systemId ? { ...s, barlines: [...s.barlines, barline] } : s))), id };
}

export function setBarlineKind(doc: Doc, id: string, kind: BarlineKind): Doc {
  const index = indexLayout(doc.layout);
  const b = index.barline.get(id)!;
  if (b.kind === kind) return doc;
  let { ink, width } = b;
  if (kind === 'invisible') [ink, width] = [[], 0];
  else if (b.kind === 'invisible') {
    ink = b.crossings.map((c) => staffBand(index.staff.get(c.staff)!, c.x).map(round2) as [number, number]);
    width = round2(index.staff.get(b.crossings[0].staff)!.staff_space / 6);
  }
  const changed = touch({ ...b, kind, ink, width });
  return finishLayout(doc, mapSystems(doc.layout, (sy) => ({ ...sy, barlines: sy.barlines.map((o) => (o.id === id ? changed : o)) })));
}

// ---- staves

/** A staff with its five lines changed by a function of the points, its staff space derived again. */
function reshape(st: Staff, f: (p: Point) => Point): Staff {
  return withLines(st, st.lines.map((line) => line.map((p) => f(p).map(round2) as Point)));
}

const withLines = (st: Staff, lines: Point[][]): Staff => touch({ ...st, lines, staff_space: round2(staffSpace({ lines })) });

function withStaff(doc: Doc, staffId: string, change: (st: Staff) => Staff): Doc {
  return finishLayout(doc, mapSystems(doc.layout, (sy) => ({
    ...sy, staves: sy.staves.map((st) => (st.id === staffId ? change(st) : st)),
  })));
}

/** Shifts a staff's five lines. */
export const moveStaff = (doc: Doc, id: string, dx: number, dy: number) =>
  withStaff(doc, id, (st) => reshape(st, ([x, y]) => [x + dx, y + dy]));

/** Tilts a staff about the start of its lines: its end moves by dy. */
export const tiltStaff = (doc: Doc, id: string, dy: number) =>
  withStaff(doc, id, (st) => {
    const [x0, x1] = staffXRange(st);
    return reshape(st, ([x, y]) => [x, y + (dy * (x - x0)) / (x1 - x0 || 1)]);
  });

/**
 * Gives a staff a new box: the lines are stretched vertically from the top line to the bottom line, and their ends
 * move to the new left and right edges; samples between that fall outside the new ends are dropped.
 */
export function resizeStaff(doc: Doc, id: string, box: Box): Doc {
  return withStaff(doc, id, (st) => {
    const [, y0, , y1] = staffBox(st);
    const scale = y1 > y0 ? (box[3] - box[1]) / (y1 - y0) : 1;
    const inner = st.lines[0].slice(1, -1).map((p) => p[0]).filter((x) => x > box[0] + 1 && x < box[2] - 1);
    const xs = [box[0], ...inner, box[2]];
    return withLines(st, st.lines.map((line) => xs.map((x) => [round2(x), round2(box[1] + (lineY(line, x) - y0) * scale)] as Point)));
  });
}

/**
 * Adds a staff drawn as a box: five evenly spaced straight lines. It joins the system whose staves it overlaps or
 * lies between, and that system's barlines over its x range cross it; otherwise it is a system of its own.
 */
export function addStaff(doc: Doc, box: Box): { doc: Doc; id: string } {
  const taken = allIds(doc);
  const id = freshId(doc, taken);
  const [x0, y0, x1, y1] = box.map(round2) as Box;
  const gap = (y1 - y0) / 4;
  const staff: Staff = {
    id, part: null, lines: [0, 1, 2, 3, 4].map((k) => [[x0, round2(y0 + k * gap)], [x1, round2(y0 + k * gap)]]),
    staff_space: round2(gap), by: 'person', score: null,
  };
  const extent = (sy: System) => {
    const boxes = sy.staves.map(staffBox);
    return [Math.min(...boxes.map((b) => b[1])), Math.max(...boxes.map((b) => b[3]))];
  };
  const home = doc.layout.systems.find((sy) => {
    const [top, bottom] = extent(sy);
    return y1 > top && y0 < bottom;
  });
  let systems: System[];
  const trailing = trailingOf(doc.layout);
  if (home) {
    const staves = [...home.staves, staff].sort((a, b) => staffBox(a)[1] - staffBox(b)[1]);
    const at = staves.indexOf(staff);
    const barlines = home.barlines.map((b) => {
      const x = b.crossings[0].x;
      if (x <= x0 || x >= x1) return b;
      const crossings = [...b.crossings, { staff: id, x }]
        .sort((p, q) => staves.findIndex((s) => s.id === p.staff) - staves.findIndex((s) => s.id === q.staff));
      return touch({ ...b, crossings });
    });
    // A group that spans the place where the staff goes takes it in, so that its staves stay consecutive.
    const groups = home.groups.map((g) => {
      const ks = g.staves.map((s) => staves.findIndex((t) => t.id === s));
      return Math.min(...ks) < at && Math.max(...ks) > at
        ? touch({ ...g, staves: staves.slice(Math.min(...ks), Math.max(...ks) + 1).map((s) => s.id) })
        : g;
    });
    if (home.staves.some((st) => trailing.get(st.id))) trailing.set(id, true);
    systems = doc.layout.systems.map((sy) => (sy === home ? touch({ ...sy, staves, barlines, groups }) : sy));
  } else {
    const system: System = { id: freshId(doc, taken), staves: [staff], barlines: [], groups: [], by: 'person', score: null };
    systems = [...doc.layout.systems, system].sort((a, b) => extent(a)[0] - extent(b)[0]);
  }
  return { doc: finishLayout(doc, systems, trailing), id };
}

/**
 * Deletes staves with what hangs on them: their cells and marks, their crossings (a barline left without one goes
 * too), their place in groups, and a system left without staves.
 */
function deleteStaves(doc: Doc, ids: Set<string>): Doc {
  const systems = mapSystems(doc.layout, (sy) => {
    const staves = sy.staves.filter((st) => !ids.has(st.id));
    if (staves.length === 0) return null;
    if (staves.length === sy.staves.length) return sy;
    const barlines = sy.barlines.map((b) => {
      const crossings = b.crossings.filter((c) => !ids.has(c.staff));
      return crossings.length === b.crossings.length ? b : touch({ ...b, crossings });
    }).filter((b) => b.crossings.length > 0);
    const groups = sy.groups.map((g) => {
      const kept = g.staves.filter((s) => !ids.has(s));
      return kept.length === g.staves.length ? g : touch({ ...g, staves: kept });
    }).filter((g) => g.staves.length > 0);
    return touch({ ...sy, staves, barlines, groups });
  });
  const marks = doc.symbols.marks.filter((m) => m.staff === null || !ids.has(m.staff));
  const next = marks.length === doc.symbols.marks.length ? doc : withMarks(doc, marks);
  return finishLayout(next, systems);
}

// ---- text blocks

export function moveText(doc: Doc, ids: string[], dx: number, dy: number): Doc {
  const chosen = new Set(ids);
  return withText(doc, doc.layout.text_blocks.map((t) => (chosen.has(t.id) ? touch({ ...t, box: shiftBox(t.box, dx, dy) }) : t)));
}

export function resizeText(doc: Doc, id: string, box: Box): Doc {
  return withText(doc, doc.layout.text_blocks.map((t) => (t.id === id ? touch({ ...t, box: box.map(round2) as Box }) : t)));
}

export function addText(doc: Doc, role: TextRole, box: Box): { doc: Doc; id: string } {
  const id = freshId(doc);
  const block: TextBlock = { id, box: box.map(round2) as Box, role, owner: null, by: 'person', score: null };
  return { doc: withText(doc, [...doc.layout.text_blocks, block]), id };
}

export function setTextRole(doc: Doc, id: string, role: TextRole): Doc {
  return withText(doc, doc.layout.text_blocks.map((t) => (t.id === id && t.role !== role ? touch({ ...t, role }) : t)));
}

function withText(doc: Doc, blocks: TextBlock[]): Doc {
  const index = indexLayout(doc.layout);
  const text_blocks = sortText(blocks.map((t) => {
    const owner = ownerFor(index, t);
    return owner === t.owner ? t : touch({ ...t, owner });
  }));
  return { ...doc, layout: { ...doc.layout, edited_by: editedBy(doc.layout.edited_by), text_blocks } };
}

// ---- several kinds at once

/** Moves every selected mark and text block; one staff or barline moves alone (a barline only along the staff). */
export function moveRefs(doc: Doc, refs: Ref[], dx: number, dy: number): Doc {
  if (refs.length === 1 && refs[0].kind === 'staff') return moveStaff(doc, refs[0].id, dx, dy);
  if (refs.length === 1 && refs[0].kind === 'barline') return moveBarline(doc, refs[0].id, dx);
  let next = doc;
  const marks = refs.filter((r) => r.kind === 'mark').map((r) => r.id);
  const text = refs.filter((r) => r.kind === 'text').map((r) => r.id);
  if (marks.length) next = moveMarks(next, marks, dx, dy);
  if (text.length) next = moveText(next, text, dx, dy);
  return next;
}

/** Deletes what is selected. Deleting a staff deletes its marks; deleting a barline merges the bars on either side. */
export function deleteRefs(doc: Doc, refs: Ref[]): Doc {
  const of = (kind: RefKind) => new Set(refs.filter((r) => r.kind === kind).map((r) => r.id));
  const marks = of('mark'), text = of('text'), barlines = of('barline'), staves = of('staff');
  let next = doc;
  if (marks.size) next = withMarks(next, next.symbols.marks.filter((m) => !marks.has(m.id)));
  if (text.size) next = withText(next, next.layout.text_blocks.filter((t) => !text.has(t.id)));
  if (barlines.size) {
    // A staff whose last right border goes keeps its last bar as a cell that runs to the end of its lines.
    const trailing = trailingOf(next.layout);
    for (const c of next.layout.cells) if (c.right !== null && barlines.has(c.right) && !next.layout.cells.some((o) => o.left === c.right && o.staff === c.staff)) trailing.set(c.staff, true);
    next = finishLayout(next, mapSystems(next.layout, (sy) => {
      const kept = sy.barlines.filter((b) => !barlines.has(b.id));
      return kept.length === sy.barlines.length ? sy : { ...sy, barlines: kept };
    }), trailing);
  }
  if (staves.size) next = deleteStaves(next, staves);
  return next;
}

/**
 * Whether marks changed by a person's hand between two states, beyond what follows from the layout: a mark added,
 * changed in anything but its cell, or deleted while its staff stayed.
 */
export function marksEdited(before: Doc, after: Doc): boolean {
  if (before.symbols === after.symbols) return false;
  const old = new Map(before.symbols.marks.map((m) => [m.id, m]));
  const staves = indexLayout(after.layout).staff;
  const now = new Set(after.symbols.marks.map((m) => m.id));
  for (const m of after.symbols.marks) {
    const o = old.get(m.id);
    if (!o || JSON.stringify({ ...o, cell: null }) !== JSON.stringify({ ...m, cell: null })) return true;
  }
  return before.symbols.marks.some((m) => !now.has(m.id) && (m.staff === null || staves.has(m.staff)));
}
