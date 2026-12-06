// The edit model: edits on the fixture page, snapping to the staff, hit testing, and, when a Python 3.10
// or later is at hand, the stage-file validator of the repository run on what the edits produce.

import { spawnSync } from 'node:child_process';
import { copyFileSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { beforeAll, describe, expect, it } from 'vitest';
import { anchor, cellAt, cellXRange, indexLayout, measuredPosition, rawPosition, staffBox, staffSpace } from '../src/shared/geometry';
import type { Mark } from '../src/shared/stage';
import { boxOf, dragHandle, handles, hitTest, inRect, neighbourCell, pageIndex, type EditLayers } from '../src/renderer/edit/hit';
import {
  addBarline, addMark, addStaff, addText, deleteRefs, marksEdited, moveBarline, moveMarks, moveRefs, moveStaff, outgoing,
  resizeMark, resizeStaff, setBarlineKind, setClass, setStaff, snapNotehead, stepPosition, tiltStaff, type Doc,
} from '../src/renderer/edit/ops';
import { loadFixture } from '../standin/standin';

const ROOT = fileURLToPath(new URL('../..', import.meta.url));
const FIXTURE = path.join(ROOT, 'tests', 'data', 'fixtures', 'trio');
const ALL: EditLayers = { staves: true, bars: true, barlines: true, text: true, symbols: true };

let doc: Doc;
beforeAll(() => {
  const fx = loadFixture(FIXTURE);
  doc = { layout: fx.layout, symbols: fx.symbols, size: [fx.width, fx.height] };
});

const mark = (d: Doc, id: string) => d.symbols.marks.find((m) => m.id === id)!;
const staffOf = (d: Doc, m: Mark) => indexLayout(d.layout).staff.get(m.staff!)!;
/** The noteheads of a cell, left to right. */
const heads = (d: Doc, cell: string) =>
  d.symbols.marks.filter((m) => m.cls.startsWith('notehead.') && m.cell === cell).sort((a, b) => a.box[0] - b.box[0]);
const centre = (m: Mark) => [(m.box[0] + m.box[2]) / 2, (m.box[1] + m.box[3]) / 2] as const;

describe('marks', () => {
  it('snaps a moved notehead to the nearest line or space and measures its position there', () => {
    const head = heads(doc, 'c1')[0];
    const ss = staffOf(doc, head).staff_space;
    const moved = mark(moveMarks(doc, [head.id], 3, -0.4 * ss), head.id);
    const st = staffOf(doc, moved);
    expect(moved.position).toBe(head.position! + 1);
    expect(rawPosition(st, ...centre(moved))).toBeCloseTo(head.position! + 1, 1);
    expect(measuredPosition(st, moved.box)).toBe(moved.position);
    expect(moved.box[0]).toBeCloseTo(head.box[0] + 3, 5);
    expect(moved.by).toBe('person');
    expect(moved.score).toBeNull();
  });

  it('steps a notehead one line or space with each step, keeping its x', () => {
    const head = heads(doc, 'c1')[0];
    const ss = staffOf(doc, head).staff_space;
    const up = mark(stepPosition(doc, head.id, 1), head.id);
    const down2 = mark(stepPosition(doc, head.id, -2), head.id);
    expect(up.position).toBe(head.position! + 1);
    expect(down2.position).toBe(head.position! - 2);
    expect(up.box[1] - head.box[1]).toBeCloseTo(-ss / 2, 1);
    expect(down2.box[1] - head.box[1]).toBeCloseTo(ss, 1);
    expect(up.box[0]).toBe(head.box[0]);
    expect(measuredPosition(staffOf(doc, up), up.box)).toBe(up.position);
  });

  it('moves a notehead onto another staff with the staff and cell where it lands', () => {
    const head = heads(doc, 'c1')[0];
    const st = indexLayout(doc.layout);
    const gap = st.staff.get('st2')!.lines[2][0][1] - st.staff.get('st1')!.lines[2][0][1];
    const moved = mark(moveMarks(doc, [head.id], 0, gap), head.id);
    expect(moved.staff).toBe('st2');
    expect(moved.cell).toBe('c4');
    expect(moved.position).toBe(head.position);
  });

  it('adds a notehead drawn as a box, snapped, on the staff and in the cell under it', () => {
    const st = indexLayout(doc.layout).staff.get('st1')!;
    const y = st.lines[2][0][1] + 3;
    const r = addMark(doc, 'notehead.black', [600, y - 10, 626, y + 10]);
    const m = mark(r.doc, r.id);
    expect(r.id).toMatch(/^u[0-9a-f]{8}$/);
    expect(m).toMatchObject({ staff: 'st1', cell: 'c1', position: 0, by: 'person', score: null, geometry: null });
    expect(r.doc.symbols.marks).toHaveLength(doc.symbols.marks.length + 1);
  });

  it('leaves the geometry of a stroke drawn as a box to the service', () => {
    const r = addMark(doc, 'stem', [700, 200, 702.5, 270]);
    const m = mark(r.doc, r.id);
    expect(m).toMatchObject({ geometry: null, box: [700, 200, 702.5, 270], position: null, staff: 'st1' });
  });

  it('changes a class; a mark that changes family loses its geometry and position', () => {
    const head = heads(doc, 'c1')[0];
    const half = mark(setClass(doc, [head.id], 'notehead.half'), head.id);
    expect(half.cls).toBe('notehead.half');
    expect(half.position).toBe(head.position);
    const stem = mark(setClass(doc, [head.id], 'stem'), head.id);
    expect(stem).toMatchObject({ geometry: null, position: null });
    const beam = doc.symbols.marks.find((m) => m.cls === 'beam')!;
    expect(mark(setClass(doc, [beam.id], 'beam'), beam.id).geometry).toEqual(beam.geometry);
  });

  it('resizes a curve to the dragged box and leaves its geometry to the service', () => {
    const curve = doc.symbols.marks.find((m) => m.cls === 'curve')!;
    const box: Mark['box'] = [curve.box[0], curve.box[1], curve.box[2] + 40, curve.box[3]];
    expect(mark(resizeMark(doc, curve.id, box), curve.id)).toMatchObject({ box, geometry: null, by: 'person' });
  });

  it('moves a stroke with its geometry', () => {
    const stem = doc.symbols.marks.find((m) => m.cls === 'stem')!;
    const moved = mark(moveMarks(doc, [stem.id], 5, 0), stem.id);
    const x = (m: Mark) => (m.geometry?.kind === 'segments' ? m.geometry.segments[0][0][0] : NaN);
    expect(x(moved)).toBeCloseTo(x(stem) + 5, 5);
  });

  it('deletes marks and tells a hand edit from derived changes', () => {
    const head = heads(doc, 'c1')[0];
    const next = deleteRefs(doc, [{ kind: 'mark', id: head.id }]);
    expect(next.symbols.marks.some((m) => m.id === head.id)).toBe(false);
    expect(next.symbols.edited_by).toContainEqual({ kind: 'person', name: 'owner' });
    expect(marksEdited(doc, next)).toBe(true);
    expect(marksEdited(doc, moveBarline(doc, 'b2', -200))).toBe(false);
  });

  it('keeps marks in canonical order', () => {
    const head = heads(doc, 'c1')[0];
    const moved = moveMarks(doc, [head.id], 900, 0).symbols.marks;
    const keys = moved.map((m) => m.box[0]);
    expect(keys).toEqual([...keys].sort((a, b) => a - b));
  });
});

describe('barlines and bars', () => {
  it('moves a barline along its staves, and the marks it passes change cell', () => {
    const last = heads(doc, 'c1').at(-1)!;
    const next = moveBarline(doc, 'b2', 990 - 1180.83);
    const index = indexLayout(next.layout);
    expect(index.barline.get('b2')!.crossings.map((c) => c.x)).toEqual([990, 990, 990]);
    expect(mark(next, last.id).cell).toBe('c2');
    expect(cellXRange(index, index.cell.get('c1')!)).toEqual([327.48, 990]);
  });

  it('keeps a moved barline between its neighbours', () => {
    const next = moveBarline(doc, 'b2', 5000);
    expect(indexLayout(next.layout).barline.get('b2')!.crossings[0].x).toBeCloseTo(1769.3 - 1, 5);
  });

  it('adds a barline that splits the bar on every staff and renumbers the bars after it', () => {
    const r = addBarline(doc, 'sy1', 900);
    expect(r.id).not.toBe('');
    const cells = r.doc.layout.cells;
    expect(cells).toHaveLength(doc.layout.cells.length + 3);
    const st1 = cells.filter((c) => c.staff === 'st1');
    expect(st1.map((c) => c.bar.number)).toEqual(['1', '2', '3', '4']);
    expect(st1[0]).toMatchObject({ id: 'c1', left: 'b1', right: r.id });
    expect(cells.find((c) => c.staff === 'st4')!.bar).toEqual({ number: '5', index: 4, count: 1 });
    expect(heads(r.doc, st1[1].id).length).toBeGreaterThan(0);
  });

  it('deletes a barline by merging the bars on either side, and adding and deleting gives the bars back', () => {
    const r = addBarline(doc, 'sy1', 900);
    const back = deleteRefs(r.doc, [{ kind: 'barline', id: r.id }]);
    expect(back.layout.cells.map((c) => [c.staff, c.left, c.right, c.bar])).toEqual(
      doc.layout.cells.map((c) => [c.staff, c.left, c.right, c.bar]));
  });

  it('keeps the last bar of a staff when its closing barline goes, as a bar that runs to the end of the lines', () => {
    const next = deleteRefs(doc, [{ kind: 'barline', id: 'b8' }]);
    const st4 = next.layout.cells.filter((c) => c.staff === 'st4');
    expect(st4.at(-1)).toMatchObject({ left: 'b7', right: null, bar: { number: '6', index: 5, count: 1 } });
  });

  it('changes a barline kind, with ink only when printed', () => {
    const invisible = indexLayout(setBarlineKind(doc, 'b3', 'invisible').layout).barline.get('b3')!;
    expect(invisible).toMatchObject({ ink: [], width: 0, by: 'person' });
    const back = indexLayout(setBarlineKind(setBarlineKind(doc, 'b3', 'invisible'), 'b3', 'double').layout).barline.get('b3')!;
    expect(back.ink).toHaveLength(3);
    expect(back.width).toBeGreaterThan(0);
  });
});

describe('staves', () => {
  it('shifts and tilts a staff, with its staff space and the barlines’ ink following', () => {
    const shifted = moveStaff(doc, 'st1', 0, 4);
    const st = indexLayout(shifted.layout).staff.get('st1')!;
    expect(st.lines[0][0][1]).toBeCloseTo(217.06 + 4, 5);
    const b2 = indexLayout(shifted.layout).barline.get('b2')!;
    expect(b2.ink[0]).toEqual([221.06, 306.09]);
    const tilted = indexLayout(tiltStaff(doc, 'st1', 10).layout).staff.get('st1')!;
    expect(tilted.lines[0][0][1]).toBeCloseTo(217.06, 5);
    expect(tilted.lines[0].at(-1)![1]).toBeCloseTo(227.06, 5);
    expect(tilted.staff_space).toBeCloseTo(staffSpace(tilted), 2);
  });

  it('resizes a staff: wider spacing, shorter lines', () => {
    const st = indexLayout(doc.layout).staff.get('st1')!;
    const next = indexLayout(resizeStaff(doc, 'st1', [400, 217.06, 2421.07, 312.09]).layout).staff.get('st1')!;
    expect(next.staff_space).toBeCloseTo(st.staff_space * (95.03 / 85.03), 1);
    expect(next.lines[0][0][0]).toBe(400);
  });

  it('adds a staff inside a system: the system’s barlines cross it and it gets its cells', () => {
    const r = addStaff(doc, [325.94, 485, 2421.07, 545]);
    const index = indexLayout(r.doc.layout);
    expect(index.systemOfStaff.get(r.id)!.id).toBe('sy1');
    expect(index.barline.get('b2')!.crossings.map((c) => c.staff)).toEqual(['st1', 'st2', r.id, 'st3']);
    expect(r.doc.layout.cells.filter((c) => c.staff === r.id).map((c) => c.bar.number)).toEqual(['1', '2', '3']);
  });

  it('adds a staff outside every system as a system of its own', () => {
    const r = addStaff(doc, [100, 1500, 2000, 1580]);
    expect(r.doc.layout.systems.map((sy) => sy.staves.length)).toEqual([3, 3, 1]);
    expect(r.doc.layout.cells.filter((c) => c.staff === r.id)).toHaveLength(1);
  });

  it('deletes a staff with its cells and marks', () => {
    const next = deleteRefs(doc, [{ kind: 'staff', id: 'st2' }]);
    expect(next.layout.cells.some((c) => c.staff === 'st2')).toBe(false);
    expect(next.symbols.marks.some((m) => m.staff === 'st2')).toBe(false);
    expect(indexLayout(next.layout).barline.get('b2')!.crossings.map((c) => c.staff)).toEqual(['st1', 'st3']);
    expect(next.layout.text_blocks.every((t) => t.owner === null || t.owner !== 'st2')).toBe(true);
  });
});

describe('text', () => {
  it('owns a dynamic drawn under a bar by that bar', () => {
    const r = addText(doc, 'dynamic', [1300, 310, 1330, 340]);
    expect(r.doc.layout.text_blocks.find((t) => t.id === r.id)!.owner).toBe('c2');
  });
});

/** The fixture with a repeat sign that opens bar 2... of the first system after an introductory stretch: the
 * repeat_start barline at x 500 is the left border of the first cells and the right border of none. */
function withOpeningRepeat(d: Doc): Doc {
  const rep: Doc = structuredClone(d);
  const sy = rep.layout.systems[0];
  const b = structuredClone(sy.barlines[1]);
  b.id = 'opening';
  b.kind = 'repeat_start';
  b.crossings.forEach((c) => (c.x = 500));
  sy.barlines.splice(1, 0, b);
  rep.layout.cells.forEach((c) => {
    if (c.left === 'b1') c.left = 'opening';
  });
  const index = indexLayout(rep.layout);
  rep.symbols.marks.forEach((m) => {
    if (m.staff) m.cell = cellAt(index, m.staff, anchor(m)[0]);
  });
  return rep;
}

describe('what the review found', () => {
  it('keeps a repeat sign that opens a bar after the clef when an unrelated barline changes', () => {
    const rep = withOpeningRepeat(doc);
    const next = setBarlineKind(rep, 'b7', 'double');
    expect(next.layout.cells.map((c) => [c.id, c.left, c.right])).toEqual(rep.layout.cells.map((c) => [c.id, c.left, c.right]));
    const added = addBarline(rep, 'sy1', 900);
    expect(added.doc.layout.cells.filter((c) => c.staff === 'st1').map((c) => c.left)).toEqual(['opening', added.id, 'b2', 'b3']);
  });

  it('keeps marks and text on the page', () => {
    const head = heads(doc, 'c1')[0];
    // As far as the page's edge, and no farther.
    expect(mark(moveMarks(doc, [head.id], -5000, 0), head.id).box[0]).toBe(0);
    const t = doc.layout.text_blocks[0];
    const text = moveRefs(doc, [{ kind: 'text', id: t.id }], 0, -5000).layout.text_blocks.find((b) => b.id === t.id)!;
    expect(text.box[1]).toBeGreaterThanOrEqual(0);
    const dot = doc.symbols.marks.find((m) => m.cls === 'dot')!;
    expect(mark(resizeMark(doc, dot.id, [-50, -50, 10, 10]), dot.id).box).toEqual([0, 0, 10, 10]);
    expect(mark(resizeMark(doc, head.id, [-50, -50, 10, 10]), head.id)).toEqual(head);
  });

  it('keeps a staff between its neighbours and at least four pixels high', () => {
    const next = indexLayout(moveStaff(doc, 'st1', 0, 300).layout);
    expect(staffBox(next.staff.get('st1')!)[3]).toBeLessThan(staffBox(next.staff.get('st2')!)[1]);
    expect(resizeStaff(doc, 'st1', [325.94, 260, 2421.07, 260])).toBe(doc);
    const tilted = indexLayout(tiltStaff(doc, 'st1', 500).layout).staff.get('st1')!;
    expect(tilted.lines[4].at(-1)![1]).toBeLessThan(staffBox(indexLayout(doc.layout).staff.get('st2')!)[1]);
  });

  it('drops the open sides of a curve made a glyph', () => {
    const open = doc.symbols.marks.find((m) => m.open.length)!;
    expect(mark(setClass(doc, [open.id], 'dot'), open.id)).toMatchObject({ open: [], geometry: null, position: null });
  });

  it('moves an accidental one step down when it is dragged one step down', () => {
    const acc = doc.symbols.marks.find((m) => m.cls === 'accidental.natural')!;
    const ss = staffOf(doc, acc).staff_space;
    expect(mark(moveMarks(doc, [acc.id], 0, ss / 2), acc.id).position).toBe(acc.position! - 1);
    expect(mark(stepPosition(doc, acc.id, -1), acc.id).position).toBe(acc.position! - 1);
  });

  it('leaves a mark far from every staff unassigned, and lets the person take a mark off its staff', () => {
    const head = heads(doc, 'c1')[0];
    expect(mark(moveMarks(doc, [head.id], -480, 3000), head.id)).toMatchObject({ staff: null, cell: null, position: null });
    expect(mark(setStaff(doc, [head.id], null), head.id)).toMatchObject({ staff: null, cell: null, position: null, by: 'person' });
    expect(mark(setStaff(doc, [head.id], 'st2'), head.id)).toMatchObject({ staff: 'st2', cell: 'c4' });
  });

  it('gives every new object of one edit its own id, even when the random numbers repeat', () => {
    const real = Math.random;
    let n = 0;
    const seq = [0.1, 0.1, 0.2, 0.3, 0.4];
    Math.random = () => seq[n++] ?? real();
    try {
      const r = addBarline(doc, 'sy1', 900);
      const ids = [...r.doc.layout.cells.map((c) => c.id), ...r.doc.layout.systems.flatMap((sy) => sy.barlines.map((b) => b.id))];
      expect(new Set(ids).size).toBe(ids.length);
    } finally {
      Math.random = real;
    }
  });

  it('sends a new mark without an id and a moved, resized or new stroke without geometry', () => {
    const stem = doc.symbols.marks.find((m) => m.cls === 'stem')!;
    const curve = doc.symbols.marks.find((m) => m.cls === 'curve')!;
    let next = moveMarks(doc, [stem.id], 4, 0);
    next = resizeMark(next, curve.id, [curve.box[0], curve.box[1], curve.box[2] + 10, curve.box[3]]);
    const r = addMark(next, 'beam', [600, 330, 650, 340]);
    const out = outgoing(r.doc.symbols, doc.symbols);
    const of = (id: string | null) => out.marks.find((m) => m.id === id);
    expect(of(stem.id)!.geometry).toBeNull();
    expect(of(curve.id)!.geometry).toBeNull();
    expect(out.marks.filter((m) => m.id === null)).toMatchObject([{ cls: 'beam', geometry: null }]);
    const untouched = doc.symbols.marks.find((m) => m.cls === 'beam')!;
    expect(of(untouched.id)!.geometry).toEqual(untouched.geometry);
  });
});

describe('hit testing', () => {
  it('finds a notehead before the stem and the bar it lies on', () => {
    const p = pageIndex(doc);
    const head = heads(doc, 'c1')[0];
    expect(hitTest(p, ...centre(head), 2, ALL, [])).toEqual({ kind: 'ref', ref: { kind: 'mark', id: head.id } });
  });

  it('finds a barline within the tolerance, a staff line, and else the cell', () => {
    const p = pageIndex(doc);
    expect(hitTest(p, 1182, 290, 3, ALL, [])).toEqual({ kind: 'ref', ref: { kind: 'barline', id: 'b2' } });
    expect(hitTest(p, 1500, 238.5, 2, { ...ALL, symbols: false }, [])).toEqual({ kind: 'ref', ref: { kind: 'staff', id: 'st1' } });
    expect(hitTest(p, 1500, 249, 2, { ...ALL, symbols: false }, [])).toEqual({ kind: 'cell', id: 'c2' });
    expect(hitTest(p, 1182, 290, 3, { ...ALL, barlines: false, symbols: false }, [])).toEqual({ kind: 'cell', id: 'c2' });
  });

  it('finds the handles of the one selected object first', () => {
    const p = pageIndex(doc);
    const ref = { kind: 'text' as const, id: doc.layout.text_blocks[0].id };
    const [x0, y0] = boxOf(p, ref)!;
    expect(hitTest(p, x0 + 1, y0 + 1, 3, ALL, [ref])).toEqual({ kind: 'handle', ref, handle: 'nw' });
    expect(handles(p, { kind: 'staff', id: 'st1' }, 3).map((h) => h.handle)).toContain('tilt');
  });

  it('drags handles and selects what a rectangle holds', () => {
    expect(dragHandle([0, 0, 10, 10], 'se', 5, -20)).toEqual([0, 0, 15, 1]);
    const p = pageIndex(doc);
    const found = inRect(p, [540, 150, 1060, 260], ALL);
    expect(found.filter((r) => r.kind === 'mark').length).toBeGreaterThanOrEqual(5);
  });

  it('steps to the next bar along the staff and on into the next system', () => {
    const p = pageIndex(doc);
    expect(neighbourCell(p, 'c1', 'right')).toBe('c2');
    expect(neighbourCell(p, 'c3', 'right')).toBe('c10');
    expect(neighbourCell(p, 'c1', 'down')).toBe('c4');
    expect(neighbourCell(p, 'c1', 'up')).toBeNull();
  });

  it('snaps a box to a staff position', () => {
    const st = indexLayout(doc.layout).staff.get('st1')!;
    const { box, position } = snapNotehead(st, [600, 240, 626, 262]);
    expect(position).toBe(1);
    expect(rawPosition(st, 613, (box[1] + box[3]) / 2)).toBeCloseTo(1, 2);
  });
});

// The stage-file validator of the repository (scorista.formats) on the files the edits write.
// Strokes and curves that the app sends without geometry (resized, drawn, or of a new family) are left out: the
// service derives their geometry before it validates.
const python = process.env.SCORISTA_PYTHON ?? 'python3';
const usable = spawnSync(python, ['-c', 'import sys; assert sys.version_info >= (3, 10)']).status === 0;

describe.runIf(usable)('the repository’s validator accepts what the edits write', () => {
  const validate = (d: Doc) => {
    const dir = mkdtempSync(path.join(tmpdir(), 'scorista-edit-'));
    try {
      const page = path.join(FIXTURE, 'pages', '0001');
      copyFileSync(path.join(page, 'page.png'), path.join(dir, 'page.png'));
      copyFileSync(path.join(page, 'page.json'), path.join(dir, 'page.json'));
      writeFileSync(path.join(dir, 'layout.json'), JSON.stringify(d.layout));
      writeFileSync(path.join(dir, 'symbols.json'), JSON.stringify(d.symbols));
      const r = spawnSync(python, ['-c', 'import sys; from scorista.formats import validate_page_set; print("\\n".join(validate_page_set(sys.argv[1])))', dir],
        { env: { ...process.env, PYTHONPATH: path.join(ROOT, 'src') }, encoding: 'utf8' });
      if (r.status !== 0) throw new Error(r.stderr);
      return r.stdout.trim();
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  };
  const head = () => heads(doc, 'c1')[0];

  it.each([
    ['the stand-in model output', (d: Doc) => d],
    ['a moved notehead', (d: Doc) => moveMarks(d, [head().id], 4, 9)],
    ['a stepped notehead', (d: Doc) => stepPosition(d, head().id, -3)],
    ['a deleted mark', (d: Doc) => deleteRefs(d, [{ kind: 'mark', id: head().id }])],
    ['an added notehead', (d: Doc) => addMark(d, 'notehead.black', [600, 240, 626, 262]).doc],
    ['a new class', (d: Doc) => setClass(d, [head().id], 'notehead.half')],
    ['a moved stroke', (d: Doc) => moveMarks(d, [d.symbols.marks.find((m) => m.cls === 'beam')!.id], 3, -2)],
    ['a moved barline', (d: Doc) => moveBarline(d, 'b2', -190)],
    ['an added barline', (d: Doc) => addBarline(d, 'sy1', 900).doc],
    ['a deleted barline', (d: Doc) => deleteRefs(d, [{ kind: 'barline', id: 'b3' }])],
    ['a deleted last barline', (d: Doc) => deleteRefs(d, [{ kind: 'barline', id: 'b8' }])],
    ['an invisible barline', (d: Doc) => setBarlineKind(d, 'b6', 'invisible')],
    ['a shifted staff', (d: Doc) => moveStaff(d, 'st2', 0, 6)],
    ['a tilted staff', (d: Doc) => tiltStaff(d, 'st5', 8)],
    ['a resized staff', (d: Doc) => resizeStaff(d, 'st1', [340, 215, 2400, 305])],
    ['an added staff in a system', (d: Doc) => addStaff(d, [325.94, 485, 2421.07, 545]).doc],
    ['an added staff between systems', (d: Doc) => addStaff(d, [325.94, 680, 2421.07, 765]).doc],
    ['an added staff below the systems', (d: Doc) => addStaff(d, [100, 1500, 2000, 1580]).doc],
    ['a deleted staff', (d: Doc) => deleteRefs(d, [{ kind: 'staff', id: 'st2' }])],
    ['an added dynamic', (d: Doc) => addText(d, 'dynamic', [1300, 310, 1330, 340]).doc],
    ['marks and text moved together', (d: Doc) => moveRefs(d, [{ kind: 'mark', id: head().id }, { kind: 'text', id: d.layout.text_blocks[1].id }], 5, 0)],
    ['a drag off the page', (d: Doc) => moveMarks(d, [head().id], -5000, 0)],
    ['a staff dragged through its neighbour', (d: Doc) => moveStaff(d, 'st1', 0, 300)],
    ['a curve with open sides made a glyph', (d: Doc) => setClass(d, [d.symbols.marks.find((m) => m.open.length)!.id], 'dot')],
    ['a note dragged into the margin', (d: Doc) => moveMarks(d, [head().id], -480, 3000)],
    ['an opening repeat with a barline kind changed elsewhere', (d: Doc) => setBarlineKind(withOpeningRepeat(d), 'b7', 'double')],
    ['an opening repeat with a barline added', (d: Doc) => addBarline(withOpeningRepeat(d), 'sy1', 900).doc],
  ])('%s', (_name, edit) => {
    expect(validate(edit(doc))).toBe('');
  });
});
