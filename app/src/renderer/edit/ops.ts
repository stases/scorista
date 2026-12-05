// The edits a person makes to a page: pure functions from one state of layout.json and symbols.json to the next.
// Every changed or added object gets `by: "person"` and `score: null`, the file names the person in `edited_by`, and
// what follows from the geometry is derived again as docs/formats.md defines it: the marks' staff, cell and position,
// the cells that tile each staff and their bar numbers, the barlines' ink, the owners of text blocks, and the
// canonical order of marks and text blocks. Edits keep boxes on the page and staves in their order top to bottom;
// one that cannot is not made. The service checks and keeps what is sent; it does not have to repair it.

import {
  anchor, cellAt, crossingX, indexLayout, lineY, measuredPosition, nearestStaff, positionY, rawPosition, round2,
  sortMarks, sortText, staffBox, staffDistance, staffSpace, staffXRange, type LayoutIndex,
} from '../../shared/geometry';
import type { OutgoingSymbols } from '../../shared/service';
import type {
  Agent, Barline, BarlineKind, Box, Cell, Geometry, Layout, Mark, Point, Staff, Symbols, System, TextBlock, TextRole,
} from '../../shared/stage';

/** The two files a person edits on a page, and the page's size in pixels. */
export interface Doc {
  layout: Layout;
  symbols: Symbols;
  size: [number, number];
}

export type RefKind = 'mark' | 'staff' | 'barline' | 'text';
export interface Ref {
  kind: RefKind;
  id: string;
}

export const PERSON: Agent = { kind: 'person', name: 'owner' };

export const family = (cls: string) => cls.split('.', 1)[0];
const POSITIONED = ['notehead', 'accidental', 'clef'];
/** Families whose marks are strokes or curves (docs/formats.md, section 7): they carry geometry and open sides. */
const DRAWN = ['stem', 'beam', 'ledger', 'hairpin', 'curve'];
export const isNotehead = (cls: string) => family(cls) === 'notehead';
export const hasPosition = (cls: string) => POSITIONED.includes(family(cls));
export const isDrawn = (cls: string) => DRAWN.includes(family(cls));

/** A mark farther than this many staff spaces from every staff belongs to none. */
export const UNASSIGNED_SPACES = 8;
/** The smallest staff height a person can give, in pixels (a staff space of one pixel). */
const MIN_STAFF_HEIGHT = 4;

const touch = <T extends { by: string; score: number | null }>(o: T): T => ({ ...o, by: 'person', score: null });

function editedBy(list: Agent[]): Agent[] {
  return list.some((a) => a.kind === PERSON.kind && a.name === PERSON.name) ? list : [...list, PERSON];
}

/** The ids an edit may give: one set for the whole edit, reserved as they are handed out. */
export class Ids {
  private readonly taken: Set<string>;
  constructor(doc: Doc) {
    this.taken = new Set<string>();
    for (const sy of doc.layout.systems) {
      this.taken.add(sy.id);
      for (const o of [...sy.staves, ...sy.barlines, ...sy.groups]) this.taken.add(o.id);
    }
    for (const o of [...doc.layout.cells, ...doc.layout.text_blocks, ...doc.symbols.marks]) this.taken.add(o.id);
  }

  next(): string {
    for (;;) {
      const id = `u${Math.floor(Math.random() * 0xffffffff).toString(16).padStart(8, '0')}`;
      if (!this.taken.has(id)) {
        this.taken.add(id);
        return id;
      }
    }
  }
}

// ---- bounds

const shiftBox = (b: Box, dx: number, dy: number): Box => [round2(b[0] + dx), round2(b[1] + dy), round2(b[2] + dx), round2(b[3] + dy)];
const onPage = (b: Box, [w, h]: [number, number]) => b[0] >= 0 && b[1] >= 0 && b[2] <= w && b[3] <= h;

/** A move of boxes cut short where the first of them would leave the page. */
function clampMove(boxes: Box[], dx: number, dy: number, [w, h]: [number, number]): [number, number] {
  if (!boxes.length) return [0, 0];
  const x0 = Math.min(...boxes.map((b) => b[0])), x1 = Math.max(...boxes.map((b) => b[2]));
  const y0 = Math.min(...boxes.map((b) => b[1])), y1 = Math.max(...boxes.map((b) => b[3]));
  return [Math.min(w - x1, Math.max(-x0, dx)), Math.min(h - y1, Math.max(-y0, dy))];
}

/** A box cut to the page, at least one pixel wide and high; null when nothing of it is on the page. */
function fitBox(b: Box, [w, h]: [number, number]): Box | null {
  const x0 = Math.max(0, b[0]), y0 = Math.max(0, b[1]), x1 = Math.min(w, b[2]), y1 = Math.min(h, b[3]);
  if (x1 - x0 < 1 || y1 - y0 < 1) return null;
  return [round2(x0), round2(y0), round2(x1), round2(y1)];
}

// ---- marks

const translate = (p: Point, dx: number, dy: number): Point => [round2(p[0] + dx), round2(p[1] + dy)];

function moveGeometry(g: Geometry | null, dx: number, dy: number): Geometry | null {
  if (g === null) return null;
  if (g.kind === 'segments') return { ...g, segments: g.segments.map(([p, q]) => [translate(p, dx, dy), translate(q, dx, dy)]) };
  return { ...g, points: g.points.map((p) => translate(p, dx, dy)) as [Point, Point, Point, Point] };
}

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
 * A mark placed again after its box or class changed: its staff (kept; the nearest when `restaff`, or none when every
 * staff is farther than UNASSIGNED_SPACES staff spaces), its cell by the anchor rule, and its position as its family
 * wants it. `dy` is how far the mark moved down: an accidental's or clef's position goes down with it.
 */
function place(index: LayoutIndex, m: Mark, restaff: boolean, dy = 0): Mark {
  const [ax, ay] = anchor(m);
  let staff = restaff || m.staff === null ? nearestStaff(index, ax, ay) : index.staff.get(m.staff) ?? null;
  if (staff && restaff && staffDistance(staff, ax, ay) > UNASSIGNED_SPACES * staff.staff_space) staff = null;
  if (staff === null) return { ...m, staff: null, cell: null, position: null };
  let { box, position } = m;
  const f = family(m.cls);
  const kept = position !== null && staff.id === m.staff;
  const steps = Math.round((2 * dy) / staff.staff_space);
  if (f === 'notehead') ({ box, position } = snapNotehead(staff, box));
  else if (f === 'clef') {
    position = CLEF_POSITION[m.cls.split('.')[1]] ?? (kept ? position! - steps : 2 * Math.round(measuredPosition(staff, box) / 2));
  } else if (f === 'accidental') position = kept ? position! - steps : measuredPosition(staff, box);
  else position = null;
  const placed = { ...m, box, staff: staff.id, position };
  return { ...placed, cell: cellAt(index, staff.id, anchor(placed)[0]) };
}

function withMarks(doc: Doc, marks: Mark[]): Doc {
  return { ...doc, symbols: { ...doc.symbols, edited_by: editedBy(doc.symbols.edited_by), marks: sortMarks(marks) } };
}

/** Moves marks by (dx, dy), no farther than the page's edge; noteheads snap to the staff's lines and spaces. */
export function moveMarks(doc: Doc, ids: string[], dx: number, dy: number): Doc {
  const index = indexLayout(doc.layout);
  const chosen = new Set(ids);
  [dx, dy] = clampMove(doc.symbols.marks.filter((m) => chosen.has(m.id)).map((m) => m.box), dx, dy, doc.size);
  return withMarks(doc, doc.symbols.marks.map((m) => {
    if (!chosen.has(m.id)) return m;
    const moved = place(index, touch({ ...m, box: shiftBox(m.box, dx, dy), geometry: moveGeometry(m.geometry, dx, dy) }), true, dy);
    // A notehead that its snap would put over the page's edge stays where it was.
    return onPage(moved.box, doc.size) ? moved : m;
  }));
}

/**
 * Gives a mark a new box, cut to the page. A stroke or curve loses its geometry: the service derives it from the box
 * and the ink (docs/editor/service.md, PUT symbols), as it does for the reader's boxes.
 */
export function resizeMark(doc: Doc, id: string, box: Box): Doc {
  const to = fitBox(box, doc.size);
  if (!to) return doc;
  const index = indexLayout(doc.layout);
  return withMarks(doc, doc.symbols.marks.map((m) => {
    if (m.id !== id) return m;
    const placed = place(index, touch({ ...m, geometry: null, box: to }), false);
    // A notehead that its snap would put over the page's edge keeps its box.
    return onPage(placed.box, doc.size) ? placed : m;
  }));
}

/**
 * Adds a mark of a class drawn as a box; returns the new state and the mark's id (empty when the box is off the page).
 * The id is the app's until the service gives the mark its own (a new mark is sent without one); a stroke's or curve's
 * geometry is the service's.
 */
export function addMark(doc: Doc, cls: string, box: Box): { doc: Doc; id: string } {
  const to = fitBox(box, doc.size);
  if (!to) return { doc, id: '' };
  const index = indexLayout(doc.layout);
  const id = new Ids(doc).next();
  const mark: Mark = { id, cls, box: to, geometry: null, open: [], staff: null, cell: null, position: null, by: 'person', score: null };
  return { doc: withMarks(doc, [...doc.symbols.marks, place(index, mark, true)]), id };
}

/**
 * Changes the class of marks. Within its family a mark keeps its geometry, open sides and position; a mark that
 * changes family drops what the new family does not carry (geometry, which the service derives again for a stroke or
 * curve; open sides on a glyph) and has its position measured where the new family has one.
 */
export function setClass(doc: Doc, ids: string[], cls: string): Doc {
  const index = indexLayout(doc.layout);
  const chosen = new Set(ids);
  return withMarks(doc, doc.symbols.marks.map((m) => {
    if (!chosen.has(m.id) || m.cls === cls) return m;
    const same = family(m.cls) === family(cls);
    const open = isDrawn(cls) ? m.open : [];
    return place(index, touch({ ...m, cls, geometry: same ? m.geometry : null, open, position: same ? m.position : null }), false);
  }));
}

/** Puts marks on a staff, or on none (a mark the reader saw that belongs to no staff). */
export function setStaff(doc: Doc, ids: string[], staff: string | null): Doc {
  const index = indexLayout(doc.layout);
  const chosen = new Set(ids);
  return withMarks(doc, doc.symbols.marks.map((m) => {
    if (!chosen.has(m.id) || m.staff === staff) return m;
    if (staff === null) return touch({ ...m, staff: null, cell: null, position: null });
    return place(index, touch({ ...m, staff, position: null }), false);
  }));
}

/** Moves a notehead (or accidental or clef) up or down by whole staff positions: one step is one line or space. */
export function stepPosition(doc: Doc, id: string, steps: number): Doc {
  const index = indexLayout(doc.layout);
  return withMarks(doc, doc.symbols.marks.map((m) => {
    if (m.id !== id || m.staff === null || !hasPosition(m.cls)) return m;
    const staff = index.staff.get(m.staff)!;
    const target = (m.position ?? measuredPosition(staff, m.box)) + steps;
    const box = isNotehead(m.cls) ? placeAtPosition(staff, m.box, target) : shiftBox(m.box, 0, (-steps * staff.staff_space) / 2);
    if (!onPage(box, doc.size)) return m;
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
 * Repeat signs that open a cell without closing one, per staff: a `repeat_start` barline that, in the cells before
 * the edit, is the left border of a cell of that staff and the right border of none (it is printed after a stretch
 * of clef, key or time signature that belongs to no cell; docs/formats.md, Cell). They keep that role.
 */
function openingRepeats(layout: Layout, systems: System[]): Map<string, Set<string>> {
  const kinds = new Map(systems.flatMap((sy) => sy.barlines.map((b) => [b.id, b.kind] as const)));
  const out = new Map<string, Set<string>>();
  for (const c of layout.cells) {
    if (c.left === null || kinds.get(c.left) !== 'repeat_start') continue;
    if (layout.cells.some((o) => o.staff === c.staff && o.right === c.left)) continue;
    if (!out.has(c.staff)) out.set(c.staff, new Set());
    out.get(c.staff)!.add(c.left);
  }
  return out;
}

/**
 * The cells of every staff, derived from the barlines that cross it (docs/formats.md, "Cell"): from the start barline
 * (or the start of the lines) to each following barline, and on to the end of the lines where the staff has a trailing
 * cell. A repeat sign that opened a cell without closing one before the edit still does (`openingRepeats`): the cell
 * before it ends at the border before it, and the stretch between is no cell's. Ids of cells with the same staff and
 * borders are kept, then those with the same staff and one same border. Bar indices count up along each staff and
 * from system to system; bar numbers follow the indices when the page's numbers did.
 */
function retile(old: Layout, systems: System[], trailing: Map<string, boolean>, ids: Ids): Cell[] {
  const oldOf = new Map<string, Cell[]>();
  for (const c of old.cells) {
    if (!oldOf.has(c.staff)) oldOf.set(c.staff, []);
    oldOf.get(c.staff)!.push(c);
  }
  const opening = openingRepeats(old, systems);
  const cells: Cell[] = [];
  const used = new Set<string>();
  const fresh: Cell[] = [];
  for (const sy of systems) {
    for (const st of sy.staves) {
      const crossing = sy.barlines.filter((b) => crossingX(b, st.id) !== undefined)
        .sort((a, b) => crossingX(a, st.id)! - crossingX(b, st.id)!);
      const start = crossing[0]?.kind === 'start' ? crossing[0] : null;
      const borders: [string | null, string | null][] = [];
      let left = start?.id ?? null;
      let rights = 0;
      for (const r of crossing.filter((b) => b !== start)) {
        if (opening.get(st.id)?.has(r.id)) {
          left = r.id;
          continue;
        }
        borders.push([left, r.id]);
        left = r.id;
        rights += 1;
      }
      if (trailing.get(st.id) || rights === 0) borders.push([left, null]);
      const previous = oldOf.get(st.id) ?? [];
      for (const [l, r] of borders) {
        const match = previous.find((c) => !used.has(c.id) && c.left === l && c.right === r)
          ?? previous.find((c) => !used.has(c.id) && (c.left === l || c.right === r));
        const cell: Cell = match
          ? { ...match, left: l, right: r }
          : { id: ids.next(), staff: st.id, left: l, right: r, bar: { number: null, index: null, count: 1 } };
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
function finishLayout(doc: Doc, systems: System[], ids: Ids, trailing = trailingOf(doc.layout)): Doc {
  const old = doc.layout;
  const before = indexLayout(old).staff;
  const after = new Map(systems.flatMap((sy) => sy.staves.map((st) => [st.id, st] as const)));
  const fitted = systems.map((sy) => ({
    ...sy,
    barlines: [...sy.barlines].sort((a, b) => barlineX(a) - barlineX(b)).map((b) => {
      const ink = fitInk(b, before, after);
      return JSON.stringify(ink) === JSON.stringify(b.ink) ? b : touch({ ...b, ink });
    }),
  }));
  const cells = retile(old, fitted, trailing, ids);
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
  return { ...doc, layout, symbols };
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
    : sy)), new Ids(doc));
}

/** Adds a barline at x across every staff of the system whose lines reach x; returns the new state and its id. */
export function addBarline(doc: Doc, systemId: string, x: number): { doc: Doc; id: string } {
  const ids = new Ids(doc);
  const sy = doc.layout.systems.find((s) => s.id === systemId)!;
  const staves = sy.staves.filter((st) => {
    const [x0, x1] = staffXRange(st);
    return x > x0 && x < x1 && !sy.barlines.some((b) => Math.abs((crossingX(b, st.id) ?? -1e9) - x) < 2);
  });
  if (staves.length === 0) return { doc, id: '' };
  const id = ids.next();
  const widths = sy.barlines.filter((b) => b.kind === 'single').map((b) => b.width);
  const barline: Barline = {
    id, kind: 'single',
    crossings: staves.map((st) => ({ staff: st.id, x: round2(x) })),
    ink: staves.map((st) => staffBand(st, x).map(round2) as [number, number]),
    width: widths.length ? widths[0] : round2(staves[0].staff_space / 6),
    by: 'person', score: null,
  };
  // A barline added in a staff's trailing cell splits it; the part after it stays a trailing cell.
  return { doc: finishLayout(doc, mapSystems(doc.layout, (s) => (s.id === systemId ? { ...s, barlines: [...s.barlines, barline] } : s)), ids), id };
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
  return finishLayout(doc, mapSystems(doc.layout, (sy) => ({ ...sy, barlines: sy.barlines.map((o) => (o.id === id ? changed : o)) })), new Ids(doc));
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
  })), new Ids(doc));
}

/**
 * Where a staff may lie: its top line below the staff above it (in page order) and its bottom line above the staff
 * below, on the page; its ends where its barlines still cross it.
 */
function room(doc: Doc, st: Staff): { top: number; bottom: number; left: number; right: number } {
  const order = doc.layout.systems.flatMap((sy) => sy.staves);
  const k = order.findIndex((s) => s.id === st.id);
  const above = order[k - 1], below = order[k + 1];
  const sy = doc.layout.systems.find((s) => s.staves.includes(st))!;
  const xs = sy.barlines.filter((b) => b.kind !== 'start').map((b) => crossingX(b, st.id)).filter((x): x is number => x !== undefined);
  return {
    top: above ? staffBox(above)[3] + 1 : 0,
    bottom: below ? staffBox(below)[1] - 1 : doc.size[1],
    left: xs.length ? Math.min(...xs) - 1 : doc.size[0],
    right: xs.length ? Math.max(...xs) + 1 : 0,
  };
}

/** Shifts a staff's five lines, no farther than its neighbours, the page's edges and its barlines allow. */
export function moveStaff(doc: Doc, id: string, dx: number, dy: number): Doc {
  const st = indexLayout(doc.layout).staff.get(id)!;
  const [x0, y0, x1, y1] = staffBox(st);
  const r = room(doc, st);
  dx = Math.min(Math.min(r.left, doc.size[0]) - x0, Math.max(Math.max(r.right, 0) - x1, dx));
  dx = Math.min(doc.size[0] - x1, Math.max(-x0, dx));
  dy = Math.min(r.bottom - y1, Math.max(r.top - y0, dy));
  if (dx === 0 && dy === 0) return doc;
  return withStaff(doc, id, (s) => reshape(s, ([x, y]) => [x + dx, y + dy]));
}

/** Tilts a staff about the start of its lines: its end moves by dy, no farther than its neighbours allow. */
export function tiltStaff(doc: Doc, id: string, dy: number): Doc {
  const st = indexLayout(doc.layout).staff.get(id)!;
  const [x0, x1] = staffXRange(st);
  const r = room(doc, st);
  const top = st.lines[0][st.lines[0].length - 1][1], bottom = st.lines[4][st.lines[4].length - 1][1];
  dy = Math.min(r.bottom - bottom, Math.max(r.top - top, dy));
  if (dy === 0) return doc;
  return withStaff(doc, id, (s) => reshape(s, ([x, y]) => [x, y + (dy * (x - x0)) / (x1 - x0 || 1)]));
}

/**
 * Gives a staff a new box, within its room and at least MIN_STAFF_HEIGHT high: the lines are stretched vertically from
 * the top line to the bottom line, and their ends move to the new left and right edges; samples between that fall
 * outside the new ends are dropped.
 */
export function resizeStaff(doc: Doc, id: string, box: Box): Doc {
  const st = indexLayout(doc.layout).staff.get(id)!;
  const r = room(doc, st);
  const top = Math.max(r.top, box[1]), bottom = Math.min(r.bottom, box[3]);
  const left = Math.max(0, Math.min(box[0], r.left)), right = Math.min(doc.size[0], Math.max(box[2], r.right));
  if (bottom - top < MIN_STAFF_HEIGHT || right - left < 2) return doc;
  return withStaff(doc, id, (s) => {
    const [, y0, , y1] = staffBox(s);
    const scale = y1 > y0 ? (bottom - top) / (y1 - y0) : 1;
    const inner = s.lines[0].slice(1, -1).map((p) => p[0]).filter((x) => x > left + 1 && x < right - 1);
    const xs = [left, ...inner, right];
    return withLines(s, s.lines.map((line) => xs.map((x) => [round2(x), round2(top + (lineY(line, x) - y0) * scale)] as Point)));
  });
}

/**
 * Adds a staff drawn as a box: five evenly spaced straight lines. It joins the system whose staves it overlaps or
 * lies between, and that system's barlines over its x range cross it; otherwise it is a system of its own. A box
 * that overlaps a staff, is off the page or is too low adds nothing (the id is empty).
 */
export function addStaff(doc: Doc, box: Box): { doc: Doc; id: string } {
  const fitted = fitBox(box, doc.size);
  if (!fitted || fitted[3] - fitted[1] < MIN_STAFF_HEIGHT) return { doc, id: '' };
  const [x0, y0, x1, y1] = fitted;
  const staves = doc.layout.systems.flatMap((sy) => sy.staves);
  if (staves.some((st) => {
    const b = staffBox(st);
    return b[1] <= y1 && b[3] >= y0 && b[0] <= x1 && b[2] >= x0;
  })) return { doc, id: '' };
  const ids = new Ids(doc);
  const id = ids.next();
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
    const inSystem = [...home.staves, staff].sort((a, b) => staffBox(a)[1] - staffBox(b)[1]);
    const at = inSystem.indexOf(staff);
    const barlines = home.barlines.map((b) => {
      const x = b.crossings[0].x;
      if (x <= x0 || x >= x1) return b;
      const crossings = [...b.crossings, { staff: id, x }]
        .sort((p, q) => inSystem.findIndex((s) => s.id === p.staff) - inSystem.findIndex((s) => s.id === q.staff));
      return touch({ ...b, crossings });
    });
    // A group that spans the place where the staff goes takes it in, so that its staves stay consecutive.
    const groups = home.groups.map((g) => {
      const ks = g.staves.map((s) => inSystem.findIndex((t) => t.id === s));
      return Math.min(...ks) < at && Math.max(...ks) > at
        ? touch({ ...g, staves: inSystem.slice(Math.min(...ks), Math.max(...ks) + 1).map((s) => s.id) })
        : g;
    });
    if (home.staves.some((st) => trailing.get(st.id))) trailing.set(id, true);
    systems = doc.layout.systems.map((sy) => (sy === home ? touch({ ...sy, staves: inSystem, barlines, groups }) : sy));
  } else {
    const system: System = { id: ids.next(), staves: [staff], barlines: [], groups: [], by: 'person', score: null };
    systems = [...doc.layout.systems, system].sort((a, b) => extent(a)[0] - extent(b)[0]);
  }
  return { doc: finishLayout(doc, systems, ids, trailing), id };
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
  return finishLayout(next, systems, new Ids(doc));
}

// ---- text blocks

export function moveText(doc: Doc, ids: string[], dx: number, dy: number): Doc {
  const chosen = new Set(ids);
  [dx, dy] = clampMove(doc.layout.text_blocks.filter((t) => chosen.has(t.id)).map((t) => t.box), dx, dy, doc.size);
  return withText(doc, doc.layout.text_blocks.map((t) => (chosen.has(t.id) ? touch({ ...t, box: shiftBox(t.box, dx, dy) }) : t)));
}

export function resizeText(doc: Doc, id: string, box: Box): Doc {
  const to = fitBox(box, doc.size);
  return to ? withText(doc, doc.layout.text_blocks.map((t) => (t.id === id ? touch({ ...t, box: to }) : t))) : doc;
}

export function addText(doc: Doc, role: TextRole, box: Box): { doc: Doc; id: string } {
  const to = fitBox(box, doc.size);
  if (!to) return { doc, id: '' };
  const id = new Ids(doc).next();
  const block: TextBlock = { id, box: to, role, owner: null, by: 'person', score: null };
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
    }), new Ids(next), trailing);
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

/**
 * symbols.json as it goes to the service (docs/editor/service.md, PUT symbols): a mark the service has not stored
 * goes without an id, and a stroke or curve whose box differs from the stored one (moved, resized or new) goes
 * without geometry, which the service derives from the box and the ink.
 */
export function outgoing(symbols: Symbols, stored: Symbols): OutgoingSymbols {
  const known = new Map(stored.marks.map((m) => [m.id, m]));
  return {
    ...symbols,
    marks: symbols.marks.map((m) => {
      const old = known.get(m.id);
      const geometry = isDrawn(m.cls) && (!old || old.box.some((v, i) => v !== m.box[i])) ? null : m.geometry;
      return { ...m, id: old ? m.id : null, geometry };
    }),
  };
}
