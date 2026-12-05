// The geometric rules of the stage files (docs/formats.md, sections 5 and 7; scorista.formats.geometry): staff lines,
// staff positions, derived boxes of strokes and curves, anchors, and the cells of a staff. Pure functions, shared by
// the editor and the stand-in service.

import type { Barline, Box, Cell, Geometry, Layout, Mark, Point, Polyline, Staff, System, TextBlock } from './stage';

/** Writers round coordinates to 0.01 px. */
export const round2 = (v: number) => Math.round(v * 100) / 100;

/** y of a staff line at x: linear between samples, extended along the end segments. */
export function lineY(line: Polyline, x: number): number {
  let a: Point, b: Point;
  if (x <= line[0][0]) [a, b] = [line[0], line[1]];
  else if (x >= line[line.length - 1][0]) [a, b] = [line[line.length - 2], line[line.length - 1]];
  else {
    const i = line.findIndex((p) => p[0] >= x);
    [a, b] = [line[i - 1], line[i]];
  }
  return b[0] === a[0] ? a[1] : a[1] + ((b[1] - a[1]) * (x - a[0])) / (b[0] - a[0]);
}

/** Mean over the samples of (y of line 5 − y of line 1) / 4. */
export function staffSpace(staff: Pick<Staff, 'lines'>): number {
  const top = staff.lines[0], bottom = staff.lines[4];
  return top.reduce((sum, p, i) => sum + (bottom[i][1] - p[1]) / 4, 0) / top.length;
}

export const staffXRange = (staff: Pick<Staff, 'lines'>): [number, number] =>
  [staff.lines[0][0][0], staff.lines[0][staff.lines[0].length - 1][0]];

/** The box of a staff's five lines: from where they start to where they end, top line to bottom line. */
export function staffBox(staff: Pick<Staff, 'lines'>): Box {
  const [x0, x1] = staffXRange(staff);
  const ys = [...staff.lines[0], ...staff.lines[4]].map((p) => p[1]);
  return [x0, Math.min(...ys), x1, Math.max(...ys)];
}

/** Staff position of a point, unrounded: interpolated between two lines, extrapolated with the outer gap beyond them. */
export function rawPosition(staff: Pick<Staff, 'lines'>, x: number, y: number): number {
  const ys = staff.lines.map((l) => lineY(l, x));
  let k = 0;
  if (y >= ys[4]) k = 3;
  else if (y >= ys[0]) k = [0, 1, 2, 3].find((i) => ys[i] <= y && y < ys[i + 1])!;
  return 4 - 2 * k - (2 * (y - ys[k])) / (ys[k + 1] - ys[k]);
}

/** Python's round(): half to even. */
const roundHalfEven = (v: number) => {
  const r = Math.round(v);
  return (Math.abs(v % 1) === 0.5 && r % 2 !== 0 ? r - 1 : r) || 0;
};

/** Staff position at the centre of a box, rounded half to even. */
export const measuredPosition = (staff: Pick<Staff, 'lines'>, box: Box) =>
  roundHalfEven(rawPosition(staff, (box[0] + box[2]) / 2, (box[1] + box[3]) / 2));

/** y of a staff position at x: the inverse of rawPosition. */
export function positionY(staff: Pick<Staff, 'lines'>, x: number, position: number): number {
  const ys = staff.lines.map((l) => lineY(l, x));
  const k = Math.min(3, Math.max(0, Math.floor((4 - position) / 2)));
  return ys[k] + ((4 - 2 * k - position) / 2) * (ys[k + 1] - ys[k]);
}

export function strokeOutline(p: Point, q: Point, o: Point): Point[] {
  return [[p[0] + o[0], p[1] + o[1]], [q[0] + o[0], q[1] + o[1]], [q[0] - o[0], q[1] - o[1]], [p[0] - o[0], p[1] - o[1]]];
}

function bezierPoint(ps: Point[], t: number): Point {
  const u = 1 - t;
  const w = [u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t];
  return [w.reduce((s, k, i) => s + k * ps[i][0], 0), w.reduce((s, k, i) => s + k * ps[i][1], 0)];
}

/** Parameters in (0, 1) where one coordinate of a cubic Bézier has a turning point. */
function bezierExtrema(p0: number, p1: number, p2: number, p3: number): number[] {
  const a = -p0 + 3 * p1 - 3 * p2 + p3, b = 2 * (p0 - 2 * p1 + p2), c = p1 - p0;
  const roots: number[] = [];
  if (Math.abs(a) < 1e-12) {
    if (Math.abs(b) > 1e-12) roots.push(-c / b);
  } else {
    const d = b * b - 4 * a * c;
    if (d >= 0) roots.push((-b + Math.sqrt(d)) / (2 * a), (-b - Math.sqrt(d)) / (2 * a));
  }
  return roots.filter((t) => t > 0 && t < 1);
}

/** The box a geometry implies, rounded to 0.01 px. */
export function derivedBox(g: Geometry): Box {
  let pts: Point[];
  if (g.kind === 'segments') {
    pts = g.segments.flatMap(([p, q]) => strokeOutline(p, q, g.offset));
  } else {
    const h = g.width / 2;
    const ts = [0, 1, ...bezierExtrema(...(g.points.map((p) => p[0]) as [number, number, number, number])),
      ...bezierExtrema(...(g.points.map((p) => p[1]) as [number, number, number, number]))];
    pts = ts.map((t) => bezierPoint(g.points, t)).flatMap(([x, y]) => [[x - h, y - h], [x + h, y + h]] as Point[]);
  }
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  return [round2(Math.min(...xs)), round2(Math.min(...ys)), round2(Math.max(...xs)), round2(Math.max(...ys))];
}

/** The point that decides a mark's cell: the centre of its box, or the leftmost (then topmost) end of its geometry. */
export function anchor(mark: Pick<Mark, 'box' | 'geometry'>): Point {
  const g = mark.geometry;
  if (g === null) return [(mark.box[0] + mark.box[2]) / 2, (mark.box[1] + mark.box[3]) / 2];
  const pts = g.kind === 'segments' ? g.segments.flat() : [g.points[0], g.points[3]];
  return pts.reduce((best, p) => (p[0] < best[0] || (p[0] === best[0] && p[1] < best[1]) ? p : best));
}

/** Lookups over a layout: objects by id, the system of each staff and barline, the cells of each staff. */
export interface LayoutIndex {
  layout: Layout;
  staff: Map<string, Staff>;
  system: Map<string, System>;
  systemOfStaff: Map<string, System>;
  barline: Map<string, Barline>;
  systemOfBarline: Map<string, System>;
  cell: Map<string, Cell>;
  /** Cell ids of each staff, left to right. */
  cellsOf: Map<string, string[]>;
}

export function indexLayout(layout: Layout): LayoutIndex {
  const index: LayoutIndex = {
    layout, staff: new Map(), system: new Map(), systemOfStaff: new Map(), barline: new Map(), systemOfBarline: new Map(),
    cell: new Map(), cellsOf: new Map(),
  };
  for (const sy of layout.systems) {
    index.system.set(sy.id, sy);
    for (const st of sy.staves) {
      index.staff.set(st.id, st);
      index.systemOfStaff.set(st.id, sy);
      index.cellsOf.set(st.id, []);
    }
    for (const b of sy.barlines) {
      index.barline.set(b.id, b);
      index.systemOfBarline.set(b.id, sy);
    }
  }
  for (const c of layout.cells) {
    index.cell.set(c.id, c);
    index.cellsOf.get(c.staff)?.push(c.id);
  }
  return index;
}

/** x where a barline crosses a staff, or undefined when it does not cross it. */
export const crossingX = (b: Barline, staff: string) => b.crossings.find((c) => c.staff === staff)?.x;

/** A cell's x range on its staff: from its left border to its right border. */
export function cellXRange(index: LayoutIndex, cell: Cell): [number, number] {
  const [first, last] = staffXRange(index.staff.get(cell.staff)!);
  const left = cell.left === null ? first : crossingX(index.barline.get(cell.left)!, cell.staff)!;
  const right = cell.right === null ? last : crossingX(index.barline.get(cell.right)!, cell.staff)!;
  return [left, right];
}

/** The cell of a staff whose x range [left, right) holds x, or null in the leading or trailing region. */
export function cellAt(index: LayoutIndex, staff: string, x: number): string | null {
  for (const id of index.cellsOf.get(staff) ?? []) {
    const [left, right] = cellXRange(index, index.cell.get(id)!);
    if (x >= left && x < right) return id;
  }
  return null;
}

/** The area of a cell on the page: its x range, from the top line to the bottom line over that range. */
export function cellBox(index: LayoutIndex, cell: Cell): Box {
  const staff = index.staff.get(cell.staff)!;
  const [x0, x1] = cellXRange(index, cell);
  const ys = [x0, x1].flatMap((x) => [lineY(staff.lines[0], x), lineY(staff.lines[4], x)]);
  return [x0, Math.min(...ys), x1, Math.max(...ys)];
}

/** Distance from a point to the band between a staff's top and bottom lines (0 inside it). */
export function staffDistance(st: Pick<Staff, 'lines'>, x: number, y: number): number {
  const [x0, x1] = staffXRange(st);
  return Math.max(lineY(st.lines[0], x) - y, y - lineY(st.lines[4], x), 0) + Math.max(x0 - x, x - x1, 0);
}

/** The staff nearest to a point, by distance from the point to the band between the staff's top and bottom lines. */
export function nearestStaff(index: LayoutIndex, x: number, y: number): Staff | null {
  let best: Staff | null = null;
  let distance = Infinity;
  for (const st of index.staff.values()) {
    const d = staffDistance(st, x, y);
    if (d < distance) [best, distance] = [st, d];
  }
  return best;
}

// ---- canonical order (scorista.formats.geometry.mark_order_key, text_order_key)

/** JSON with sorted keys, as the tie-break of the canonical order of marks. */
function sortedJson(v: unknown): string {
  if (Array.isArray(v)) return `[${v.map(sortedJson).join(', ')}]`;
  if (v !== null && typeof v === 'object') {
    return `{${Object.keys(v).sort().map((k) => `${JSON.stringify(k)}: ${sortedJson((v as Record<string, unknown>)[k])}`).join(', ')}}`;
  }
  return JSON.stringify(v);
}

const compare = (a: (number | string)[], b: (number | string)[]) => {
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] < b[i] ? -1 : 1;
  return 0;
};

function markKey(m: Mark): (number | string)[] {
  const { id: _id, ...rest } = m;
  return [...m.box, m.cls, sortedJson(rest)];
}

export const sortMarks = (marks: Mark[]) => [...marks].sort((a, b) => compare(markKey(a), markKey(b)));
export const sortText = (blocks: TextBlock[]) =>
  [...blocks].sort((a, b) => compare([a.box[1], a.box[0], a.box[3], a.box[2]], [b.box[1], b.box[0], b.box[3], b.box[2]]));
