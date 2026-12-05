// What is under the pointer on a page in edit mode, the boxes and handles of what is selected, and what a drag
// rectangle takes in. Pure functions over the layout and the marks, in page pixels; `tol` is a few screen pixels
// expressed in page pixels, so that thin things stay easy to hit at every zoom.

import { cellAt, cellBox, indexLayout, lineY, nearestStaff, staffBox, type LayoutIndex } from '../../shared/geometry';
import type { Box, Mark } from '../../shared/stage';
import { isNotehead, type Doc, type Ref } from './ops';

export interface EditLayers {
  staves: boolean;
  bars: boolean;
  barlines: boolean;
  text: boolean;
  symbols: boolean;
}

export type Handle = 'nw' | 'n' | 'ne' | 'e' | 'se' | 's' | 'sw' | 'w' | 'tilt';

export type Hit =
  | { kind: 'handle'; ref: Ref; handle: Handle }
  | { kind: 'ref'; ref: Ref }
  | { kind: 'cell'; id: string }
  | null;

/** Margin above and below a cell's lines that still counts as the cell, in staff spaces (as in the viewer). */
export const CELL_MARGIN = 1.75;

export interface PageIndex {
  doc: Doc;
  layout: LayoutIndex;
  mark: Map<string, Mark>;
}

const cache = new WeakMap<Doc, PageIndex>();

export function pageIndex(doc: Doc): PageIndex {
  let p = cache.get(doc);
  if (!p) cache.set(doc, (p = { doc, layout: indexLayout(doc.layout), mark: new Map(doc.symbols.marks.map((m) => [m.id, m])) }));
  return p;
}

/** The box of a selected object: a mark's or text block's box, a staff's lines, a barline's ink at its x. */
export function boxOf(p: PageIndex, ref: Ref): Box | null {
  switch (ref.kind) {
    case 'mark':
      return p.mark.get(ref.id)?.box ?? null;
    case 'text':
      return p.doc.layout.text_blocks.find((t) => t.id === ref.id)?.box ?? null;
    case 'staff': {
      const st = p.layout.staff.get(ref.id);
      return st ? staffBox(st) : null;
    }
    case 'barline': {
      const b = p.layout.barline.get(ref.id);
      if (!b) return null;
      const xs = b.crossings.map((c) => c.x);
      const ys = b.crossings.flatMap((c) => {
        const st = p.layout.staff.get(c.staff)!;
        return [lineY(st.lines[0], c.x), lineY(st.lines[4], c.x)];
      });
      const half = Math.max(b.width / 2, 1);
      return [Math.min(...xs) - half, Math.min(...ys), Math.max(...xs) + half, Math.max(...ys)];
    }
  }
}

/** Where the handles of a box sit; a staff also has a tilt handle past the end of its middle line. */
export function handles(p: PageIndex, ref: Ref, tol: number): { handle: Handle; x: number; y: number }[] {
  const box = boxOf(p, ref);
  if (!box || ref.kind === 'barline') return [];
  const [x0, y0, x1, y1] = box;
  // A box too small on screen for handles is resized after zooming in; it still moves.
  if (ref.kind !== 'staff' && (x1 - x0 < 4 * tol || y1 - y0 < 4 * tol)) return [];
  const mx = (x0 + x1) / 2, my = (y0 + y1) / 2;
  const list: { handle: Handle; x: number; y: number }[] = [
    { handle: 'nw', x: x0, y: y0 }, { handle: 'n', x: mx, y: y0 }, { handle: 'ne', x: x1, y: y0 }, { handle: 'e', x: x1, y: my },
    { handle: 'se', x: x1, y: y1 }, { handle: 's', x: mx, y: y1 }, { handle: 'sw', x: x0, y: y1 }, { handle: 'w', x: x0, y: my },
  ];
  if (ref.kind === 'staff') {
    const st = p.layout.staff.get(ref.id)!;
    list.push({ handle: 'tilt', x: x1 + 6 * tol, y: lineY(st.lines[2], x1) });
  }
  return list;
}

/** A box with one handle dragged by (dx, dy), kept at least one pixel wide and high. */
export function dragHandle(box: Box, handle: Handle, dx: number, dy: number): Box {
  let [x0, y0, x1, y1] = box;
  if (handle.includes('w')) x0 = Math.min(x0 + dx, x1 - 1);
  if (handle.includes('e')) x1 = Math.max(x1 + dx, x0 + 1);
  if (handle.includes('n')) y0 = Math.min(y0 + dy, y1 - 1);
  if (handle.includes('s')) y1 = Math.max(y1 + dy, y0 + 1);
  return [x0, y0, x1, y1];
}

const inside = (b: Box, x: number, y: number, pad = 0) => x >= b[0] - pad && x <= b[2] + pad && y >= b[1] - pad && y <= b[3] + pad;

/** The mark under a point: a notehead if there is one, otherwise the smallest box; thin strokes get `tol` around. */
export function markAt(marks: Mark[], x: number, y: number, tol: number): Mark | null {
  let best: Mark | null = null;
  let rank = Infinity;
  for (const m of marks) {
    if (!inside(m.box, x, y, tol)) continue;
    const r = (isNotehead(m.cls) ? 0 : 1e12) + (m.box[2] - m.box[0] + tol) * (m.box[3] - m.box[1] + tol);
    if (r < rank) [best, rank] = [m, r];
  }
  return best;
}

/** The barline whose line passes within `tol` of a point on a staff it crosses (or between two it joins). */
export function barlineAt(p: PageIndex, x: number, y: number, tol: number): string | null {
  for (const sy of p.doc.layout.systems) {
    for (const b of sy.barlines) {
      for (const c of b.crossings) {
        const st = p.layout.staff.get(c.staff)!;
        const top = lineY(st.lines[0], c.x), bottom = lineY(st.lines[4], c.x);
        if (Math.abs(x - c.x) <= tol + b.width / 2 && y >= top - tol && y <= bottom + tol) return b.id;
      }
    }
  }
  return null;
}

/** The staff one of whose lines passes within `tol` of a point. */
export function staffLineAt(p: PageIndex, x: number, y: number, tol: number): string | null {
  for (const st of p.layout.staff.values()) {
    const [x0, , x1] = staffBox(st);
    if (x < x0 - tol || x > x1 + tol) continue;
    if (st.lines.some((line) => Math.abs(lineY(line, x) - y) <= tol)) return st.id;
  }
  return null;
}

/** The cell under a point: on the nearest staff, within the cell margin above and below its lines. */
export function cellUnder(p: PageIndex, x: number, y: number): string | null {
  const st = nearestStaff(p.layout, x, y);
  if (!st) return null;
  const top = lineY(st.lines[0], x), bottom = lineY(st.lines[4], x);
  const pad = CELL_MARGIN * st.staff_space;
  return y >= top - pad && y <= bottom + pad ? cellAt(p.layout, st.id, x) : null;
}

/**
 * What a press at a point takes: a handle of the one selected object, then a mark, a barline, a text block, a staff
 * line (or the inside of a selected staff), and else the cell. Layers that are off are not hit.
 */
export function hitTest(p: PageIndex, x: number, y: number, tol: number, layers: EditLayers, selection: Ref[]): Hit {
  if (selection.length === 1) {
    for (const h of handles(p, selection[0], tol)) {
      if (Math.abs(h.x - x) <= tol * 1.5 && Math.abs(h.y - y) <= tol * 1.5) return { kind: 'handle', ref: selection[0], handle: h.handle };
    }
  }
  if (layers.symbols) {
    const m = markAt(p.doc.symbols.marks, x, y, tol / 2);
    if (m) return { kind: 'ref', ref: { kind: 'mark', id: m.id } };
  }
  if (layers.barlines) {
    const b = barlineAt(p, x, y, tol);
    if (b) return { kind: 'ref', ref: { kind: 'barline', id: b } };
  }
  if (layers.text) {
    const t = p.doc.layout.text_blocks.find((b) => inside(b.box, x, y));
    if (t) return { kind: 'ref', ref: { kind: 'text', id: t.id } };
  }
  if (layers.staves) {
    const selected = selection.find((r) => r.kind === 'staff');
    const box = selected && boxOf(p, selected);
    if (selected && box && inside(box, x, y)) return { kind: 'ref', ref: selected };
    const st = staffLineAt(p, x, y, tol);
    if (st) return { kind: 'ref', ref: { kind: 'staff', id: st } };
  }
  const cell = cellUnder(p, x, y);
  return cell ? { kind: 'cell', id: cell } : null;
}

/**
 * What a drag rectangle takes in: the marks wholly inside it, or where there are none the text blocks, of the layers
 * that are on. One kind at a time, so that every edit of a selection is one call to the service and one undo.
 */
export function inRect(p: PageIndex, rect: Box, layers: EditLayers): Ref[] {
  const within = (b: Box) => b[0] >= rect[0] && b[1] >= rect[1] && b[2] <= rect[2] && b[3] <= rect[3];
  const marks = layers.symbols ? p.doc.symbols.marks.filter((m) => within(m.box)).map((m) => ({ kind: 'mark' as const, id: m.id })) : [];
  if (marks.length) return marks;
  return layers.text ? p.doc.layout.text_blocks.filter((t) => within(t.box)).map((t) => ({ kind: 'text' as const, id: t.id })) : [];
}

/** The cell a selection belongs to, for the note panel: the cell of a mark or text block, or of a barline's left. */
export function cellOfRef(p: PageIndex, ref: Ref | undefined): string | null {
  if (!ref) return null;
  if (ref.kind === 'mark') return p.mark.get(ref.id)?.cell ?? null;
  if (ref.kind === 'text') {
    const owner = p.doc.layout.text_blocks.find((t) => t.id === ref.id)?.owner;
    return owner && p.layout.cell.has(owner) ? owner : null;
  }
  if (ref.kind === 'barline') return p.doc.layout.cells.find((c) => c.right === ref.id)?.id ?? null;
  return p.layout.cellsOf.get(ref.id)?.[0] ?? null;
}

/** The drawn area of a cell: its staff lines with the margin above and below. */
export function cellArea(p: PageIndex, id: string): Box {
  const c = p.layout.cell.get(id)!;
  const [x0, y0, x1, y1] = cellBox(p.layout, c);
  const pad = CELL_MARGIN * p.layout.staff.get(c.staff)!.staff_space;
  return [x0, y0 - pad, x1, y1 + pad];
}

export type Direction = 'left' | 'right' | 'up' | 'down';

/**
 * The cell next to a cell: left and right along the staff, on into the staff of the same part in the system before or
 * after; up and down to the staff above or below in the same system, to the cell that overlaps most.
 */
export function neighbourCell(p: PageIndex, id: string, direction: Direction): string | null {
  const cell = p.layout.cell.get(id);
  if (!cell) return null;
  const system = p.layout.systemOfStaff.get(cell.staff)!;
  const systems = p.doc.layout.systems;
  const row = p.layout.cellsOf.get(cell.staff)!;
  const at = row.indexOf(id);
  if (direction === 'left' || direction === 'right') {
    const step = direction === 'right' ? 1 : -1;
    if (row[at + step] !== undefined) return row[at + step];
    const part = p.layout.staff.get(cell.staff)!.part;
    for (let k = systems.indexOf(system) + step; k >= 0 && k < systems.length; k += step) {
      const st = systems[k].staves.find((s) => s.part !== null && s.part === part) ?? systems[k].staves[system.staves.findIndex((s) => s.id === cell.staff)];
      const cells = st && p.layout.cellsOf.get(st.id);
      if (cells?.length) return step === 1 ? cells[0] : cells[cells.length - 1];
    }
    return null;
  }
  const k = system.staves.findIndex((s) => s.id === cell.staff) + (direction === 'down' ? 1 : -1);
  const target = system.staves[k];
  if (!target) return null;
  const [x0, , x1] = cellArea(p, id);
  let best: string | null = null;
  let score = -Infinity;
  for (const other of p.layout.cellsOf.get(target.id)!) {
    const [a0, , a1] = cellArea(p, other);
    const s = Math.min(x1, a1) - Math.max(x0, a0);
    if (s > score) [best, score] = [other, s];
  }
  return best;
}
