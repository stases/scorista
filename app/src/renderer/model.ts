// Questions the interface asks of one page: which cell is where, which cell is next to which, what a cell's crop
// is, and whether its noteheads' two positions agree. Pure functions over the page data; everything is addressed
// by id so that a later editor can change the data underneath without touching the drawing.

import type { Box, Cell, Page, Sym } from '../shared/bundle';

/** Margin above and below the staff lines of a cell, in staff spaces, when it is drawn or cropped. */
export const CELL_MARGIN = 1.75;

export type Direction = 'left' | 'right' | 'up' | 'down';

export interface Rect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface PageModel {
  page: Page;
  cell: Map<string, Cell>;
  symbol: Map<string, Sym>;
  /** Symbols of each cell, left to right. */
  symbolsOf: Map<string, Sym[]>;
  /** Per system, its staves from top to bottom, each a list of cell ids from left to right. */
  staves: string[][][];
}

const middle = (b: Box) => (b[1] + b[3]) / 2;

export function buildModel(page: Page): PageModel {
  const cell = new Map(page.cells.map((c) => [c.id, c]));
  const symbol = new Map(page.symbols.map((s) => [s.id, s]));
  const symbolsOf = new Map<string, Sym[]>(page.cells.map((c) => [c.id, []]));
  for (const s of page.symbols) if (s.cell !== null) symbolsOf.get(s.cell)!.push(s);
  for (const list of symbolsOf.values()) list.sort((a, b) => a.box[0] - b.box[0] || a.box[1] - b.box[1]);

  const bySystem = new Map<number, Map<number, Cell[]>>();
  for (const c of page.cells) {
    const parts = bySystem.get(c.system) ?? new Map<number, Cell[]>();
    bySystem.set(c.system, parts);
    parts.set(c.part, [...(parts.get(c.part) ?? []), c]);
  }
  const staves = [...bySystem.keys()].sort((a, b) => a - b).map((system) =>
    [...bySystem.get(system)!.values()]
      .map((row) => row.sort((a, b) => a.box[0] - b.box[0]))
      .sort((a, b) => middle(a[0].box) - middle(b[0].box))
      .map((row) => row.map((c) => c.id)),
  );
  return { page, cell, symbol, symbolsOf, staves };
}

/** The cell's staff lines with the drawing margin above and below, in page pixels. */
export function cellRect(cell: Cell, staffSpace: number): Rect {
  const pad = CELL_MARGIN * staffSpace;
  const [x0, y0, x1, y1] = cell.box;
  return { x: x0, y: y0 - pad, width: x1 - x0, height: y1 - y0 + 2 * pad };
}

function find(model: PageModel, id: string): { system: number; staff: number; index: number } | null {
  for (const [system, staves] of model.staves.entries()) {
    for (const [staff, row] of staves.entries()) {
      const index = row.indexOf(id);
      if (index >= 0) return { system, staff, index };
    }
  }
  return null;
}

const overlap = (a: Box, b: Box) => Math.min(a[2], b[2]) - Math.max(a[0], b[0]);

/**
 * The cell next to `id`. Left and right follow the staff, continuing into the same part's staff in the previous or
 * next system of the page. Up and down move to the staff above or below in the same system, to the cell that
 * shares most of the horizontal extent. Null at the edge of the page.
 */
export function neighbour(model: PageModel, id: string, direction: Direction): string | null {
  const at = find(model, id);
  if (!at) return null;
  const staves = model.staves[at.system];
  const row = staves[at.staff];
  if (direction === 'left' || direction === 'right') {
    const step = direction === 'right' ? 1 : -1;
    const next = row[at.index + step];
    if (next !== undefined) return next;
    const part = model.cell.get(id)!.part;
    const other = model.staves[at.system + step]?.find((r) => model.cell.get(r[0])!.part === part);
    if (!other) return null;
    return step === 1 ? other[0] : other[other.length - 1];
  }
  const target = staves[at.staff + (direction === 'down' ? 1 : -1)];
  if (!target) return null;
  const box = model.cell.get(id)!.box;
  const centre = (box[0] + box[2]) / 2;
  let best = target[0];
  let score = -Infinity;
  for (const other of target) {
    const b = model.cell.get(other)!.box;
    const s = overlap(box, b) - Math.abs((b[0] + b[2]) / 2 - centre) * 1e-6;
    if (s > score) [best, score] = [other, s];
  }
  return best;
}

const inside = (r: Rect, x: number, y: number) => x >= r.x && x <= r.x + r.width && y >= r.y && y <= r.y + r.height;

/** The cell under a point of the page: of the cells whose drawn area holds it, the one whose staff is nearest. */
export function cellAt(model: PageModel, x: number, y: number): string | null {
  let best: string | null = null;
  let distance = Infinity;
  for (const c of model.page.cells) {
    if (!inside(cellRect(c, model.page.staffSpace), x, y)) continue;
    const d = Math.abs(y - middle(c.box));
    if (d < distance) [best, distance] = [c.id, d];
  }
  return best;
}

/**
 * The symbol of a cell under a point, within `slack` page pixels: a notehead if there is one (a ledger line through
 * a notehead has the smaller box), otherwise the smallest box.
 */
export function symbolAt(model: PageModel, cellId: string, x: number, y: number, slack = 0): string | null {
  let best: Sym | null = null;
  let rank = Infinity;
  for (const s of model.symbolsOf.get(cellId) ?? []) {
    const [x0, y0, x1, y1] = s.box;
    if (x < x0 - slack || x > x1 + slack || y < y0 - slack || y > y1 + slack) continue;
    const r = (isNotehead(s) ? 0 : 1e12) + (x1 - x0) * (y1 - y0);
    if (r < rank) [best, rank] = [s, r];
  }
  return best?.id ?? null;
}

export const isNotehead = (s: Sym) => s.position !== null || s.positionFromPitch !== null;
export const isFlagged = (s: Sym) => isNotehead(s) && s.position !== s.positionFromPitch;

/** Noteheads among the symbols, and how many of them have the measured position equal to the one from pitch. */
export function agreement(symbols: Sym[]): { noteheads: number; agree: number } {
  const heads = symbols.filter(isNotehead);
  return { noteheads: heads.length, agree: heads.filter((s) => !isFlagged(s)).length };
}

/** A staff position as written in the interface: +2, 0, −3 (with a real minus sign). */
export function formatPosition(p: number | null): string {
  if (p === null) return '';
  return p > 0 ? `+${p}` : p < 0 ? `−${-p}` : '0';
}

/** A notehead's position as drawn and listed: the measured one, or both where they differ (−3 ≠ −2). */
export function positionLabel(s: Sym): string {
  const measured = formatPosition(s.position);
  return isFlagged(s) ? `${measured} \u2260 ${formatPosition(s.positionFromPitch)}` : measured;
}

const NAMES: Record<string, string> = {
  keySig: 'key signature',
  keyAccidental: 'key accidental',
  timeSig: 'time signature',
  ledgerLine: 'ledger line',
  'other:dynam': 'dynamic',
  'other:artic': 'articulation',
  'other:turn': 'turn',
  'other:tempo': 'tempo',
  'other:dir': 'direction',
  'other:mNum': 'bar number',
  'other:label': 'staff label',
  'other:systemStartLine': 'system line',
  'other:grpSym': 'bracket',
  'other:tupletNum': 'tuplet number',
  'other:hairpin': 'hairpin',
  'other:pgHead': 'page heading',
};

/** The name of a symbol class as the inspector lists it. */
export function className(cls: string): string {
  return NAMES[cls] ?? cls.replace(/^other:/, '').replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase();
}

/** The source's file name: the last word that looks like a file name, or the whole text. */
export function sourceFile(source: string): string {
  const names = source.match(/[\w.-]+\.[A-Za-z][A-Za-z0-9]{1,7}\b/g);
  return names ? names[names.length - 1] : source;
}
