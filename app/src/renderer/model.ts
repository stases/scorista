// Questions the interface asks of one page: what is under the pointer, which cell is next to which, what a cell's
// drawn area is, and whether its noteheads' two positions agree. Pure functions over the page data; everything is
// addressed by id so that a later editor can change the data underneath without touching the drawing.

import {
  isNoteheadClass, STATUSES, type Box, type Cell, type Layer, type LayoutBox, type Page, type Status, type Sym,
} from '../shared/bundle';

/** Margin above and below the staff lines of a cell, in staff spaces, when it is drawn or cropped. */
export const CELL_MARGIN = 1.75;
/** Margin around a symbol without a cell when the inspector crops it, in staff spaces. */
export const SYMBOL_MARGIN = 1;

export type Direction = 'left' | 'right' | 'up' | 'down';

export interface Rect {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** What is selected on a page: a cell or a symbol, by id. */
export type Selection = { kind: 'cell'; id: string } | { kind: 'symbol'; id: string } | null;

export interface PageModel {
  page: Page;
  cell: Map<string, Cell>;
  symbol: Map<string, Sym>;
  /** Layout boxes of both layers by id. */
  box: Map<string, LayoutBox>;
  /** Drawn area of each cell: the staff lines with the margin above and below, within the page. */
  rect: Map<string, Rect>;
  /** Symbols of each cell, left to right. */
  symbolsOf: Map<string, Sym[]>;
  /** Per system, its staves from top to bottom, each a list of cell ids from left to right. */
  staves: string[][][];
}

const middle = (b: Box) => (b[1] + b[3]) / 2;

/** A rectangle cut to the page. */
function withinPage(page: Page, x0: number, y0: number, x1: number, y1: number): Rect {
  const left = Math.max(0, x0), top = Math.max(0, y0);
  const right = Math.min(page.width, x1), bottom = Math.min(page.height, y1);
  return { x: left, y: top, width: Math.max(0, right - left), height: Math.max(0, bottom - top) };
}

function build(page: Page): PageModel {
  const cell = new Map(page.cells.map((c) => [c.id, c]));
  const symbol = new Map(page.symbols.map((s) => [s.id, s]));
  const pad = CELL_MARGIN * page.staffSpace;
  const rect = new Map(page.cells.map((c) => [c.id, withinPage(page, c.box[0], c.box[1] - pad, c.box[2], c.box[3] + pad)]));
  const symbolsOf = new Map<string, Sym[]>(page.cells.map((c) => [c.id, []]));
  for (const s of page.symbols) if (s.cell !== null) symbolsOf.get(s.cell)!.push(s);
  for (const list of symbolsOf.values()) list.sort((a, b) => a.box[0] - b.box[0] || a.box[1] - b.box[1]);

  const bySystem = new Map<number, Map<number, Cell[]>>();
  for (const c of page.cells) {
    let parts = bySystem.get(c.system);
    if (!parts) bySystem.set(c.system, (parts = new Map()));
    let row = parts.get(c.part);
    if (!row) parts.set(c.part, (row = []));
    row.push(c);
  }
  const staves = [...bySystem.keys()].sort((a, b) => a - b).map((system) =>
    [...bySystem.get(system)!.values()]
      .map((row) => row.sort((a, b) => a.box[0] - b.box[0]))
      .sort((a, b) => middle(a[0].box) - middle(b[0].box))
      .map((row) => row.map((c) => c.id)),
  );
  const box = new Map(page.layout.map((b) => [b.id, b]));
  return { page, cell, symbol, box, rect, symbolsOf, staves };
}

const models = new WeakMap<Page, PageModel>();

/** The model of a page, built once per page. */
export function modelOf(page: Page): PageModel {
  let model = models.get(page);
  if (!model) models.set(page, (model = build(page)));
  return model;
}

/** The first cell of the page in reading order, or null on a page without cells. */
export function firstCell(model: PageModel): Selection {
  const id = model.staves[0]?.[0]?.[0];
  return id === undefined ? null : { kind: 'cell', id };
}

/** The cell a selection belongs to: the cell itself, or the cell of a selected symbol. */
export function cellOf(model: PageModel, selection: Selection): Cell | undefined {
  if (selection === null) return undefined;
  if (selection.kind === 'cell') return model.cell.get(selection.id);
  const owner = model.symbol.get(selection.id)?.cell;
  return owner == null ? undefined : model.cell.get(owner);
}

/** The area the inspector crops for a symbol without a cell: its box with a margin, within the page. */
export function symbolRect(model: PageModel, s: Sym): Rect {
  const pad = SYMBOL_MARGIN * model.page.staffSpace;
  return withinPage(model.page, s.box[0] - pad, s.box[1] - pad, s.box[2] + pad, s.box[3] + pad);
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
 * The cell next to `id`. Left and right follow the staff, continuing into the same part in the previous or next
 * system of the page that has it. Up and down move to the staff above or below in the same system, to the cell that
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
    for (let system = at.system + step; system >= 0 && system < model.staves.length; system += step) {
      const other = model.staves[system].find((r) => model.cell.get(r[0])!.part === part);
      if (other) return step === 1 ? other[0] : other[other.length - 1];
    }
    return null;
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
    if (!inside(model.rect.get(c.id)!, x, y)) continue;
    const d = Math.abs(y - middle(c.box));
    if (d < distance) [best, distance] = [c.id, d];
  }
  return best;
}

/**
 * The symbol under a point of the page among `symbols` (those shown), whatever cell it belongs to, if any: a notehead
 * if there is one (a ledger line through a notehead has the smaller box), otherwise the smallest box.
 */
export function symbolAt(model: PageModel, x: number, y: number, symbols: Sym[] = model.page.symbols): string | null {
  let best: Sym | null = null;
  let rank = Infinity;
  for (const s of symbols) {
    const [x0, y0, x1, y1] = s.box;
    if (x < x0 || x > x1 || y < y0 || y > y1) continue;
    const r = (isNotehead(s) ? 0 : 1e12) + (x1 - x0) * (y1 - y0);
    if (r < rank) [best, rank] = [s, r];
  }
  return best?.id ?? null;
}

/** What a click selects: a symbol under the pointer among those shown (none: symbols hidden), else the cell under it. */
export function hit(model: PageModel, x: number, y: number, symbols: Sym[] | null): Selection {
  const symbol = symbols ? symbolAt(model, x, y, symbols) : null;
  if (symbol !== null) return { kind: 'symbol', id: symbol };
  const cell = cellAt(model, x, y);
  return cell === null ? null : { kind: 'cell', id: cell };
}

export const isNotehead = (s: Sym) => isNoteheadClass(s.cls);

/** How a true notehead's two positions compare; null for a symbol that is not a true notehead. */
export function comparison(s: Sym): 'agree' | 'differ' | 'unknown' | null {
  if (!isNotehead(s) || s.layer !== 'truth') return null;
  if (s.position === null || s.positionFromPitch === null) return 'unknown';
  return s.position === s.positionFromPitch ? 'agree' : 'differ';
}

export const isFlagged = (s: Sym) => comparison(s) === 'differ';

/** Of the noteheads with both positions known, how many there are and how many agree. */
export function agreement(symbols: Sym[]): { comparable: number; agree: number } {
  const known = symbols.map(comparison).filter((c) => c === 'agree' || c === 'differ');
  return { comparable: known.length, agree: known.filter((c) => c === 'agree').length };
}

/** A staff position as written in the interface: +2, 0, −3 (with a real minus sign). */
export function formatPosition(p: number): string {
  return p > 0 ? `+${p}` : p < 0 ? `−${-p}` : '0';
}

/**
 * A notehead's position as drawn and listed. A true notehead: the position, both where they differ (−3 ≠ −2), a dash
 * if unknown. A predicted one: the position, or the predicted and the true position where they differ (in Compare).
 */
export function positionLabel(s: Sym, model?: PageModel, view?: View): string {
  if (s.layer === 'prediction') {
    if (!isNotehead(s)) return '';
    const partner = view === 'compare' && s.status === 'wrong-position' && s.match ? model?.symbol.get(s.match) : undefined;
    if (s.position === null) return '—';
    return partner && partner.position !== null
      ? `${formatPosition(s.position)} ≠ ${formatPosition(partner.position)}`
      : formatPosition(s.position);
  }
  switch (comparison(s)) {
    case 'agree':
      return formatPosition(s.position!);
    case 'differ':
      return `${formatPosition(s.position!)} ≠ ${formatPosition(s.positionFromPitch!)}`;
    case 'unknown':
      return '—';
    default:
      return '';
  }
}

const NAMES = new Map([
  ['keySig', 'key signature'],
  ['keyAccidental', 'key accidental'],
  ['timeSig', 'time signature'],
  ['ledgerLine', 'ledger line'],
  ['other:dynam', 'dynamic'],
  ['other:artic', 'articulation'],
  ['other:turn', 'turn'],
  ['other:tempo', 'tempo'],
  ['other:dir', 'direction'],
  ['other:mNum', 'bar number'],
  ['other:label', 'staff label'],
  ['other:systemStartLine', 'system line'],
  ['other:grpSym', 'bracket'],
  ['other:tupletNum', 'tuplet number'],
  ['other:hairpin', 'hairpin'],
  ['other:pgHead', 'page heading'],
]);

/** The name of a symbol class as the inspector lists it. */
export function className(cls: string): string {
  return NAMES.get(cls) ?? (cls.replace(/^other:/, '').replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase() || cls);
}

// ---- layers, views and match status

/** Which layers the switches show; Compare colours by match status when both are shown. */
export interface Show {
  truth: boolean;
  prediction: boolean;
  compare: boolean;
}

/** How the page is drawn: one layer, both in their own styles, both compared, or neither. */
export type View = 'truth' | 'prediction' | 'both' | 'compare' | 'none';

/** The switches at the start: every layer shown, compared when there are two. */
export const startShow = (layers: Layer[]): Show =>
  ({ truth: layers.includes('truth'), prediction: layers.includes('prediction'), compare: layers.length === 2 });

export function viewOf(show: Show, layers: Layer[]): View {
  const truth = show.truth && layers.includes('truth');
  const prediction = show.prediction && layers.includes('prediction');
  if (truth && prediction) return show.compare ? 'compare' : 'both';
  return truth ? 'truth' : prediction ? 'prediction' : 'none';
}

/** The score threshold to start with: 0.25, or the bundle's lowest score when that is higher. */
export const startThreshold = (scoreMin: number) => Math.max(0.25, scoreMin);

/** A symbol or a layout box: what the layers, the threshold and the match status apply to alike. */
type Item = Sym | LayoutBox;

const passes = (s: Item, threshold: number) => s.score === null || s.score >= threshold;

/**
 * An item's match status at a score threshold. A prediction keeps its status; a true item whose prediction scores
 * below the threshold is missed. This equals matching again without those predictions, because the writer matches
 * predictions from the highest score down (docs/bundle-format.md).
 */
export function statusAt(model: PageModel, s: Item, threshold: number): Status | null {
  if (s.layer === 'truth' && s.match !== null) {
    const partner = model.symbol.get(s.match) ?? model.box.get(s.match);
    if (partner && !passes(partner, threshold)) return 'missed';
  }
  return s.status;
}

function pick<T extends Item>(model: PageModel, all: T[], view: View, threshold: number): T[] {
  switch (view) {
    case 'truth':
      return all.filter((s) => s.layer === 'truth');
    case 'prediction':
      return all.filter((s) => s.layer === 'prediction' && passes(s, threshold));
    case 'both':
      return all.filter((s) => s.layer === 'truth' || passes(s, threshold));
    case 'compare':
      return all.filter((s) => (s.layer === 'prediction'
        ? passes(s, threshold)
        : ['missed', 'not-comparable'].includes(statusAt(model, s, threshold) ?? '')));
    default:
      return [];
  }
}

const shownCache = new WeakMap<PageModel, Map<string, { symbols: Sym[]; layout: LayoutBox[] }>>();

/**
 * What a view shows: true items; predictions at or above the threshold; both; or in Compare those predictions plus the
 * true items without one (missed, or of a class the truth does not cover). The lists keep their identity for the same
 * model, view and threshold.
 */
export function shown(model: PageModel, view: View, threshold: number): { symbols: Sym[]; layout: LayoutBox[] } {
  let cache = shownCache.get(model);
  if (!cache) shownCache.set(model, (cache = new Map()));
  const key = `${view} ${threshold}`;
  let lists = cache.get(key);
  if (!lists) {
    lists = { symbols: pick(model, model.page.symbols, view, threshold), layout: pick(model, model.page.layout, view, threshold) };
    cache.set(key, lists);
  }
  return lists;
}

/** What the page shows in the current view: the symbols and layout boxes, and in Compare the status of each. */
export interface Display {
  view: View;
  threshold: number;
  symbols: Sym[];
  layout: LayoutBox[];
  statusOf: ((s: Item) => Status | null) | null;
}

export function display(model: PageModel, view: View, threshold: number): Display {
  return {
    view,
    threshold,
    ...shown(model, view, threshold),
    statusOf: view === 'compare' ? (s) => statusAt(model, s, threshold) : null,
  };
}

/** Items per match status among `items` as Compare shows them, where a pair is shown once, as its prediction. */
export function statusCounts(model: PageModel, items: Item[], threshold: number): Record<Status, number> {
  const counts = Object.fromEntries(STATUSES.map((s) => [s, 0])) as Record<Status, number>;
  for (const s of items) {
    const status = statusAt(model, s, threshold);
    if (status) counts[status] += 1;
  }
  return counts;
}

export const STATUS_NAMES: Record<Status, string> = {
  correct: 'correct',
  missed: 'missed',
  extra: 'extra',
  'wrong-class': 'wrong class',
  'wrong-position': 'wrong position',
  'not-comparable': 'not comparable',
};

/** The layer switch a layout class belongs to. */
export type LayoutLayer = 'systems' | 'staves' | 'bars' | 'barlines' | 'text';

export function layoutLayer(cls: string): LayoutLayer {
  if (cls === 'staff') return 'staves';
  if (cls === 'bar') return 'bars';
  if (cls === 'barline') return 'barlines';
  if (cls.startsWith('text_')) return 'text';
  return 'systems'; // systems, brackets and braces
}
