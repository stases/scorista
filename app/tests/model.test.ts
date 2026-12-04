import { fileURLToPath } from 'node:url';
import { beforeAll, describe, expect, it } from 'vitest';
import { loadFolder } from '../src/main/folder';
import type { Box, Cell, LayoutBox, Page, Sym } from '../src/shared/bundle';
import {
  agreement, cellAt, cellOf, className, comparison, display, firstCell, formatPosition, hit, isFlagged, modelOf,
  layoutLayer, neighbour, positionLabel, shown, startShow, startThreshold, statusAt, statusCounts, symbolAt, symbolRect,
  viewOf, type PageModel,
} from '../src/renderer/model';

const SAMPLE = fileURLToPath(new URL('../sample/haydn-op64-6', import.meta.url));
let pages: Page[];
let first: PageModel;

beforeAll(async () => {
  const { result } = await loadFolder(SAMPLE, String);
  if (!result.ok) throw new Error(result.error);
  pages = result.bundle.pages;
  first = modelOf(pages[0]);
});

/** The id of the cell of a part (1 = Violin 1) and bar on the first sample page. */
const at = (part: number, bar: string) => pages[0].cells.find((c) => c.part === part && c.bar === bar)!.id;
const where = (id: string | null) => {
  const c = first.cell.get(id!)!;
  return [c.part, c.bar];
};

const cell = (id: string, part: number, system: number, box: Box): Cell =>
  ({ id, part, partName: `Part ${part}`, bar: id, system, box, lineYs: [box[1], 0, 0, 0, box[3]] });
const sym = (id: string, box: Box, over: Partial<Sym> = {}): Sym => ({
  id, cls: 'stem', box, cell: null, position: null, positionFromPitch: null, layer: 'truth', score: null, match: null,
  status: null, ...over,
});
const fixture = (cells: Cell[], symbols: Sym[] = [], height = 400, layout: LayoutBox[] = []): Page =>
  ({ image: '', reference: null, width: 500, height, staffSpace: 10, systems: [], cells, symbols, layout });

describe('cell neighbours', () => {
  it('orders systems and staves of sample page 1 top to bottom', () => {
    expect(first.staves).toHaveLength(3);
    expect(first.staves[0].map((row) => first.cell.get(row[0])!.part)).toEqual([1, 2, 3, 4]);
    expect(first.staves[0][0].map((id) => first.cell.get(id)!.bar)).toEqual(['1', '2', '3', '4', '5']);
  });

  it('moves along the staff and into the next and previous system', () => {
    expect(where(neighbour(first, at(1, '4'), 'right'))).toEqual([1, '5']);
    expect(where(neighbour(first, at(1, '4'), 'left'))).toEqual([1, '3']);
    expect(where(neighbour(first, at(3, '5'), 'right'))).toEqual([3, '6']);
    expect(where(neighbour(first, at(3, '6'), 'left'))).toEqual([3, '5']);
  });

  it('stops at the edges of the page', () => {
    expect(neighbour(first, at(1, '1'), 'left')).toBeNull();
    expect(neighbour(first, at(1, '1'), 'up')).toBeNull();
    expect(neighbour(first, at(4, '14'), 'right')).toBeNull();
    expect(neighbour(first, at(4, '14'), 'down')).toBeNull();
    expect(neighbour(first, at(4, '5'), 'down')).toBeNull();
  });

  it('moves between parts in the same bar', () => {
    expect(where(neighbour(first, at(1, '4'), 'down'))).toEqual([2, '4']);
    expect(where(neighbour(first, at(3, '8'), 'up'))).toEqual([2, '8']);
  });

  it('picks the most overlapping cell when bars do not line up', () => {
    const m = modelOf(fixture([
      cell('a', 1, 0, [0, 0, 200, 40]), cell('b', 1, 0, [200, 0, 400, 40]),
      cell('x', 2, 0, [0, 100, 120, 140]), cell('y', 2, 0, [120, 100, 400, 140]),
    ]));
    expect(neighbour(m, 'b', 'down')).toBe('y');
    expect(neighbour(m, 'a', 'down')).toBe('x');
    expect(neighbour(m, 'y', 'up')).toBe('b');
  });

  it('skips a system that leaves the part out', () => {
    const m = modelOf(fixture([
      cell('a1', 1, 0, [0, 0, 200, 40]), cell('b1', 2, 0, [0, 60, 200, 100]),
      cell('b2', 2, 1, [0, 160, 200, 200]),
      cell('a3', 1, 2, [0, 260, 200, 300]), cell('b3', 2, 2, [0, 320, 200, 360]),
    ]));
    expect(neighbour(m, 'a1', 'right')).toBe('a3');
    expect(neighbour(m, 'a3', 'left')).toBe('a1');
    expect(neighbour(m, 'b1', 'right')).toBe('b2');
  });
});

describe('geometry', () => {
  it('draws a cell with 1.75 staff spaces above and below the staff lines', () => {
    const c = first.cell.get(at(1, '4'))!;
    const r = first.rect.get(c.id)!;
    const ss = pages[0].staffSpace;
    expect(r.x).toBe(c.box[0]);
    expect(r.width).toBeCloseTo(c.box[2] - c.box[0]);
    expect(r.y).toBeCloseTo(c.box[1] - 1.75 * ss);
    expect(r.height).toBeCloseTo(c.box[3] - c.box[1] + 3.5 * ss);
  });

  it('cuts the drawn area of cells at the page edges', () => {
    const m = modelOf(fixture([cell('top', 1, 0, [0, 5, 500, 45]), cell('bottom', 1, 1, [0, 360, 500, 395])]));
    expect(m.rect.get('top')).toEqual({ x: 0, y: 0, width: 500, height: 45 + 17.5 });
    expect(m.rect.get('bottom')).toEqual({ x: 0, y: 360 - 17.5, width: 500, height: 400 - 342.5 });
    expect(cellAt(m, 10, 1)).toBe('top');
  });

  it('keeps the top cell of real page 2 inside the page', () => {
    const m = modelOf(pages[1]);
    const top = m.cell.get(m.staves[0][0][0])!;
    const r = m.rect.get(top.id)!;
    expect(r.y).toBeGreaterThanOrEqual(0);
    expect(r.y).toBeCloseTo(top.box[1] - 1.75 * pages[1].staffSpace);
  });

  it('crops a symbol without a cell with a margin, within the page', () => {
    const m = modelOf(fixture([], [sym('slur', [2, 3, 100, 20])]));
    expect(symbolRect(m, m.symbol.get('slur')!)).toEqual({ x: 0, y: 0, width: 110, height: 30 });
  });

  it('builds the model once per page', () => {
    expect(modelOf(pages[0])).toBe(first);
  });
});

describe('selection', () => {
  it('starts on the first cell, or on nothing on a page without cells', () => {
    expect(firstCell(first)).toEqual({ kind: 'cell', id: at(1, '1') });
    const empty = modelOf(fixture([], [sym('t', [10, 10, 50, 30], { cls: 'other:pgHead' })]));
    expect(firstCell(empty)).toBeNull();
    expect(hit(empty, 20, 20, empty.page.symbols)).toEqual({ kind: 'symbol', id: 't' });
    expect(hit(empty, 200, 200, empty.page.symbols)).toBeNull();
    expect(cellOf(empty, { kind: 'symbol', id: 't' })).toBeUndefined();
  });

  it('selects a symbol without a cell by a click in page coordinates', () => {
    const m = modelOf(fixture(
      [cell('c', 1, 0, [0, 100, 500, 140])],
      [sym('slur', [50, 60, 300, 95]), sym('head', [60, 80, 75, 92], { cls: 'notehead', cell: 'c', position: 5, positionFromPitch: 5 })],
    ));
    expect(hit(m, 200, 70, m.page.symbols)).toEqual({ kind: 'symbol', id: 'slur' });
    expect(hit(m, 65, 85, m.page.symbols)).toEqual({ kind: 'symbol', id: 'head' });
    expect(cellOf(m, { kind: 'symbol', id: 'head' })?.id).toBe('c');
    expect(cellOf(m, { kind: 'symbol', id: 'slur' })).toBeUndefined();
    // Without the Symbols layer, the click goes to the cell.
    expect(hit(m, 65, 85, null)).toEqual({ kind: 'cell', id: 'c' });
    // Only shown symbols are hit.
    expect(hit(m, 200, 70, [m.symbol.get('head')!])).toBeNull();
  });

  it('selects a slur of sample page 1, which has no cell', () => {
    const unattached = pages[0].symbols.filter((s) => s.cell === null);
    expect(unattached.length).toBeGreaterThan(50);
    const slur = unattached.find((s) => s.cls === 'slur')!;
    // Somewhere on the slur's box, a click selects it.
    let found = false;
    for (let x = slur.box[0]; x <= slur.box[2] && !found; x += 2) {
      for (let y = slur.box[1]; y <= slur.box[3] && !found; y += 2) found = symbolAt(first, x, y) === slur.id;
    }
    expect(found).toBe(true);
  });

  it('prefers a notehead to the ledger line through it', () => {
    const c = first.cell.get(at(2, '3'))!;
    const head = first.symbolsOf.get(c.id)!.find((s) => s.cls === 'notehead')!;
    expect(symbolAt(first, (head.box[0] + head.box[2]) / 2, (head.box[1] + head.box[3]) / 2)).toBe(head.id);
  });

  it('lists a cell\'s symbols left to right, and only its own', () => {
    for (const [id, list] of first.symbolsOf) {
      expect(list.every((s) => s.cell === id)).toBe(true);
      expect(list.map((s) => s.box[0])).toEqual([...list.map((s) => s.box[0])].sort((a, b) => a - b));
    }
    expect([...first.symbolsOf.values()].some((list) => list.length > 5)).toBe(true);
  });
});

describe('position agreement', () => {
  const head = (id: string, position: number | null, positionFromPitch: number | null) =>
    sym(id, [0, 0, 1, 1], { cls: 'notehead', position, positionFromPitch });

  it('finds every notehead of the sample in agreement', () => {
    for (const page of pages) {
      const heads = page.symbols.filter((s) => s.cls === 'notehead');
      expect(heads.length).toBeGreaterThan(100);
      expect(agreement(page.symbols)).toEqual({ comparable: heads.length, agree: heads.length });
    }
  });

  it('tells agreeing, differing and unknown positions apart', () => {
    const symbols = [head('a', 2, 2), head('b', -3, -2), head('c', 0, null), head('d', null, 1), head('e', null, null), sym('f', [0, 0, 1, 1])];
    expect(symbols.map(comparison)).toEqual(['agree', 'differ', 'unknown', 'unknown', 'unknown', null]);
    expect(symbols.map(isFlagged)).toEqual([false, true, false, false, false, false]);
    expect(agreement(symbols)).toEqual({ comparable: 2, agree: 1 });
    expect(symbols.map((s) => positionLabel(s))).toEqual(['+2', '−3 ≠ −2', '—', '—', '—', '']);
  });
});

describe('labels', () => {
  it('writes positions with a real minus sign', () => {
    expect([formatPosition(3), formatPosition(0), formatPosition(-7)]).toEqual(['+3', '0', '−7']);
  });

  it('names classes, including names an object inherits', () => {
    expect(className('keySig')).toBe('key signature');
    expect(className('notehead')).toBe('notehead');
    expect(className('other:someThing')).toBe('some thing');
    expect(className('__proto__')).toBe('__proto__');
    expect(className('constructor')).toBe('constructor');
    expect(className('other:')).toBe('other:');
  });
});

describe('truth, prediction and compare', () => {
  // A true notehead read one step too high, a stem the reader missed, a slur it scored low, a brace it cannot read;
  // a staff found, a barline the truth does not cover.
  const page = () => fixture([cell('c', 1, 0, [0, 100, 500, 140])], [
    sym('t1', [10, 110, 20, 118], { cls: 'noteheadBlack', cell: 'c', position: 2, match: 'p1', status: 'wrong-position' }),
    sym('t2', [30, 90, 31, 130], { cell: 'c', status: 'missed' }),
    sym('t3', [100, 110, 110, 118], { cls: 'noteheadBlack', cell: 'c', position: 0, match: 'p3', status: 'correct' }),
    sym('t4', [0, 100, 5, 140], { cls: 'brace', status: 'not-comparable' }),
    sym('p1', [10, 110, 20, 118], { cls: 'noteheadBlack', cell: 'c', position: 3, layer: 'prediction', score: 0.9, match: 't1', status: 'wrong-position' }),
    sym('p2', [50, 60, 200, 90], { cls: 'slur', layer: 'prediction', score: 0.15, status: 'extra' }),
    sym('p3', [100, 110, 110, 118], { cls: 'noteheadBlack', cell: 'c', position: 0, layer: 'prediction', score: 0.2, match: 't3', status: 'correct' }),
  ], 400, [
    { id: 'T1', cls: 'staff', box: [0, 100, 500, 140], layer: 'truth', score: null, match: 'L1', status: 'correct' },
    { id: 'L1', cls: 'staff', box: [0, 101, 500, 140], layer: 'prediction', score: 0.2, match: 'T1', status: 'correct' },
    { id: 'L2', cls: 'barline', box: [249, 100, 251, 140], layer: 'prediction', score: 0.9, match: null, status: 'not-comparable' },
  ]);

  it('turns the switches into a view', () => {
    const both: ('truth' | 'prediction')[] = ['truth', 'prediction'];
    expect(startShow(both)).toEqual({ truth: true, prediction: true, compare: true });
    expect(startShow(['prediction'])).toEqual({ truth: false, prediction: true, compare: false });
    expect(viewOf({ truth: true, prediction: true, compare: true }, both)).toBe('compare');
    expect(viewOf({ truth: true, prediction: true, compare: false }, both)).toBe('both');
    expect(viewOf({ truth: false, prediction: true, compare: true }, both)).toBe('prediction');
    expect(viewOf({ truth: true, prediction: false, compare: true }, both)).toBe('truth');
    expect(viewOf({ truth: true, prediction: true, compare: true }, ['prediction'])).toBe('prediction');
    expect(viewOf({ truth: false, prediction: false, compare: false }, both)).toBe('none');
    expect([startThreshold(0.1), startThreshold(0.4)]).toEqual([0.25, 0.4]);
    expect(['system', 'brace', 'staff', 'bar', 'barline', 'text_tempo'].map(layoutLayer))
      .toEqual(['systems', 'systems', 'staves', 'bars', 'barlines', 'text']);
  });

  it('shows each layer, predictions above the threshold', () => {
    const m = modelOf(page());
    const ids = (view: 'truth' | 'prediction' | 'both' | 'compare' | 'none', t: number) => {
      const s = shown(m, view, t);
      return [...s.symbols, ...s.layout].map((x) => x.id);
    };
    expect(ids('truth', 0.5)).toEqual(['t1', 't2', 't3', 't4', 'T1']);
    expect(ids('prediction', 0.1)).toEqual(['p1', 'p2', 'p3', 'L1', 'L2']);
    expect(ids('prediction', 0.25)).toEqual(['p1', 'L2']);
    expect(ids('both', 0.25)).toEqual(['t1', 't2', 't3', 't4', 'p1', 'T1', 'L2']);
    // Compare: every prediction above the threshold, and the true items without one.
    expect(ids('compare', 0.1)).toEqual(['t2', 't4', 'p1', 'p2', 'p3', 'L1', 'L2']);
    expect(ids('compare', 0.25)).toEqual(['t2', 't3', 't4', 'p1', 'T1', 'L2']);
    expect(ids('none', 0.1)).toEqual([]);
    expect(shown(m, 'compare', 0.25)).toBe(shown(m, 'compare', 0.25));
  });

  it('turns a true item whose prediction falls below the threshold into a miss', () => {
    const m = modelOf(page());
    const t3 = m.symbol.get('t3')!;
    expect([statusAt(m, t3, 0.1), statusAt(m, t3, 0.25)]).toEqual(['correct', 'missed']);
    expect(statusAt(m, m.box.get('T1')!, 0.25)).toBe('missed');
    expect(statusCounts(m, shown(m, 'compare', 0.1).symbols, 0.1)).toEqual(
      { correct: 1, missed: 1, extra: 1, 'wrong-class': 0, 'wrong-position': 1, 'not-comparable': 1 },
    );
    expect(statusCounts(m, shown(m, 'compare', 0.25).symbols, 0.25)).toEqual(
      { correct: 0, missed: 2, extra: 0, 'wrong-class': 0, 'wrong-position': 1, 'not-comparable': 1 },
    );
    expect(display(m, 'compare', 0.25).statusOf!(t3)).toBe('missed');
    expect(display(m, 'both', 0.25).statusOf).toBeNull();
  });

  it('writes predicted positions, and both where Compare finds them different', () => {
    const m = modelOf(page());
    const p1 = m.symbol.get('p1')!;
    expect(positionLabel(p1, m, 'prediction')).toBe('+3');
    expect(positionLabel(p1, m, 'compare')).toBe('+3 ≠ +2');
    expect(isFlagged(p1)).toBe(false);
    expect(comparison(m.symbol.get('t1')!)).toBe('unknown');
  });

  it('counts the statuses of the DeepScoresV2 sample like the writer', async () => {
    const { result } = await loadFolder(fileURLToPath(new URL('../sample/deepscores-val', import.meta.url)), String);
    if (!result.ok) throw new Error(result.error);
    const m = modelOf(result.bundle.pages[0]);
    const lowest = statusCounts(m, shown(m, 'compare', 0).symbols, 0);
    const preds = m.page.symbols.filter((s) => s.layer === 'prediction');
    expect(lowest.correct + lowest.extra + lowest['wrong-class'] + lowest['wrong-position']).toBe(
      preds.filter((s) => s.status !== 'not-comparable').length,
    );
    const strict = statusCounts(m, shown(m, 'compare', 0.9).symbols, 0.9);
    expect(strict.missed).toBeGreaterThan(lowest.missed);
    expect(m.page.layout.some((b) => b.layer === 'prediction' && b.cls === 'staff')).toBe(true);
  });

  it('reads a version 0 bundle\'s systems and cells as true layout boxes', () => {
    expect(first.page.layout.filter((b) => b.cls === 'bar')).toHaveLength(first.page.cells.length);
    const c = first.page.cells[0];
    const bar = first.page.layout.find((b) => b.id === `${c.id}#bar`)!;
    const r = first.rect.get(c.id)!;
    expect(bar.box).toEqual([r.x, r.y, r.x + r.width, r.y + r.height]);
  });
});
