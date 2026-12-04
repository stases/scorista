import { fileURLToPath } from 'node:url';
import { beforeAll, describe, expect, it } from 'vitest';
import { loadFolder } from '../src/main/folder';
import type { Cell, Page, Sym } from '../src/shared/bundle';
import {
  agreement, buildModel, cellAt, cellRect, className, formatPosition, isFlagged, neighbour, positionLabel, sourceFile,
  symbolAt, type PageModel,
} from '../src/renderer/model';

const SAMPLE = fileURLToPath(new URL('../sample/haydn-op64-6', import.meta.url));
let pages: Page[];
let first: PageModel;

beforeAll(async () => {
  const { result } = await loadFolder(SAMPLE, String);
  if (!result.ok) throw new Error(result.error);
  pages = result.bundle.pages;
  first = buildModel(pages[0]);
});

/** The id of the cell of a part (1 = Violin 1) and bar on the first sample page. */
const at = (part: number, bar: string) => pages[0].cells.find((c) => c.part === part && c.bar === bar)!.id;
const where = (id: string | null) => {
  const c = first.cell.get(id!)!;
  return [c.part, c.bar];
};

describe('cell neighbours on sample page 1', () => {
  it('orders systems and staves top to bottom', () => {
    expect(first.staves).toHaveLength(3);
    expect(first.staves[0].map((row) => first.cell.get(row[0])!.part)).toEqual([1, 2, 3, 4]);
    expect(first.staves[0][0].map((id) => first.cell.get(id)!.bar)).toEqual(['1', '2', '3', '4', '5']);
  });

  it('moves along the staff', () => {
    expect(where(neighbour(first, at(1, '4'), 'right'))).toEqual([1, '5']);
    expect(where(neighbour(first, at(1, '4'), 'left'))).toEqual([1, '3']);
  });

  it('continues into the next and previous system of the same part', () => {
    expect(where(neighbour(first, at(3, '5'), 'right'))).toEqual([3, '6']);
    expect(where(neighbour(first, at(3, '6'), 'left'))).toEqual([3, '5']);
  });

  it('stops at the edges of the page', () => {
    expect(neighbour(first, at(1, '1'), 'left')).toBeNull();
    expect(neighbour(first, at(1, '1'), 'up')).toBeNull();
    expect(neighbour(first, at(4, '14'), 'right')).toBeNull();
    expect(neighbour(first, at(4, '14'), 'down')).toBeNull();
  });

  it('moves between parts in the same bar', () => {
    expect(where(neighbour(first, at(1, '4'), 'down'))).toEqual([2, '4']);
    expect(where(neighbour(first, at(3, '8'), 'up'))).toEqual([2, '8']);
    // Down from the lowest staff does not jump to the next system.
    expect(neighbour(first, at(4, '5'), 'down')).toBeNull();
  });

  it('picks the most overlapping cell when bars do not line up', () => {
    const cell = (id: string, part: number, x0: number, x1: number, y: number): Cell =>
      ({ id, part, partName: '', bar: id, system: 0, box: [x0, y, x1, y + 40], lineYs: [y, y + 10, y + 20, y + 30, y + 40] });
    const page: Page = {
      image: '', width: 500, height: 300, staffSpace: 10, systems: [], symbols: [],
      cells: [cell('a', 1, 0, 200, 0), cell('b', 1, 200, 400, 0), cell('x', 2, 0, 120, 100), cell('y', 2, 120, 400, 100)],
    };
    const m = buildModel(page);
    expect(neighbour(m, 'b', 'down')).toBe('y');
    expect(neighbour(m, 'a', 'down')).toBe('x');
    expect(neighbour(m, 'y', 'up')).toBe('b');
  });
});

describe('geometry', () => {
  it('crops a cell with 1.75 staff spaces above and below the staff lines', () => {
    const c = first.cell.get(at(1, '4'))!;
    const r = cellRect(c, pages[0].staffSpace);
    expect(r.x).toBe(c.box[0]);
    expect(r.width).toBeCloseTo(c.box[2] - c.box[0]);
    expect(r.y).toBeCloseTo(c.box[1] - 1.75 * pages[0].staffSpace);
    expect(r.height).toBeCloseTo(c.box[3] - c.box[1] + 3.5 * pages[0].staffSpace);
  });

  it('finds the cell and the symbol under a point', () => {
    const c = first.cell.get(at(2, '3'))!;
    const x = (c.box[0] + c.box[2]) / 2;
    expect(cellAt(first, x, (c.box[1] + c.box[3]) / 2)).toBe(c.id);
    expect(cellAt(first, x, c.box[1] - 1.5 * pages[0].staffSpace)).toBe(c.id);
    expect(cellAt(first, 5, 5)).toBeNull();
    const head = first.symbolsOf.get(c.id)!.find((s) => s.cls === 'notehead')!;
    const hx = (head.box[0] + head.box[2]) / 2;
    const hy = (head.box[1] + head.box[3]) / 2;
    expect(symbolAt(first, c.id, hx, hy)).toBe(head.id);
    const stem = first.symbolsOf.get(c.id)!.find((s) => s.cls === 'stem')!;
    expect(symbolAt(first, c.id, (stem.box[0] + stem.box[2]) / 2, stem.box[1] + 1)).toBe(stem.id);
  });

  it('lists a cell\'s symbols left to right, and only its own', () => {
    for (const [id, list] of first.symbolsOf) {
      expect(list.every((s) => s.cell === id)).toBe(true);
      expect(list.map((s) => s.box[0])).toEqual([...list.map((s) => s.box[0])].sort((a, b) => a - b));
    }
  });
});

describe('position agreement', () => {
  it('finds every notehead of the sample in agreement', () => {
    for (const page of pages) {
      const heads = page.symbols.filter((s) => s.cls === 'notehead');
      expect(agreement(page.symbols)).toEqual({ noteheads: heads.length, agree: heads.length });
    }
  });

  it('flags a notehead whose two positions differ', () => {
    const sym = (id: string, position: number | null, positionFromPitch: number | null, cls = 'notehead'): Sym =>
      ({ id, cls, box: [0, 0, 1, 1], cell: 'c', position, positionFromPitch });
    const symbols = [sym('a', 2, 2), sym('b', -3, -2), sym('c', 0, null), sym('d', null, null, 'stem')];
    expect(symbols.map(isFlagged)).toEqual([false, true, true, false]);
    expect(agreement(symbols)).toEqual({ noteheads: 3, agree: 1 });
    expect(positionLabel(symbols[1])).toBe('\u22123 \u2260 \u22122');
    expect(positionLabel(symbols[0])).toBe('+2');
  });
});

describe('labels', () => {
  it('writes positions with a real minus sign', () => {
    expect([formatPosition(3), formatPosition(0), formatPosition(-7), formatPosition(null)]).toEqual(['+3', '0', '\u22127', '']);
  });

  it('names classes and source files', () => {
    expect(className('keySig')).toBe('key signature');
    expect(className('notehead')).toBe('notehead');
    expect(className('other:someThing')).toBe('some thing');
    expect(sourceFile('OpenScore String Quartets sq7300376.mxl (CC0)')).toBe('sq7300376.mxl');
    expect(sourceFile('a scan')).toBe('a scan');
  });
});
