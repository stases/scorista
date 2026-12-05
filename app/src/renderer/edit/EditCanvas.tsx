// The page in edit mode: the page image in the scrolling desk, the layout and marks on a canvas over the visible part,
// and the pointer: click to select, shift-click to add to the selection, drag to move or to select by a rectangle,
// handles to resize (and, for a staff, to tilt), and drawing a box (or, for a barline, a click) to add an object.
// While a drag lasts the canvas shows the edit as it would be; the edit is made once, when the pointer is released.

import { useCallback, useEffect, useLayoutEffect, useRef, type PointerEvent } from 'react';
import { indexLayout, nearestStaff, staffBox } from '../../shared/geometry';
import type { Box, TextRole } from '../../shared/stage';
import { reveal, useDesk } from '../useDesk';
import { draw, LINES_FROM, palette, type Palette } from './draw';
import { boxOf, cellArea, cellOfRef, cellUnder, dragHandle, hitTest, inRect, pageIndex, type EditLayers, type Handle } from './hit';
import {
  addBarline, addMark, addStaff, addText, moveRefs, resizeMark, resizeStaff, resizeText, tiltStaff, type Doc, type Ref,
  type RefKind,
} from './ops';

export type Tool = 'select' | 'staff' | 'barline' | 'text' | 'symbol';

interface Props {
  doc: Doc;
  image: string | null;
  pageWidth: number;
  pageHeight: number;
  width: number;
  onZoom(width: number): void;
  layers: EditLayers;
  flaggedCells: Set<string>;
  flaggedMarks: Set<string>;
  focus: string | null;
  selection: Ref[];
  onSelect(selection: Ref[], focus: string | null): void;
  tool: Tool;
  /** Class of a symbol and role of a text block that drawing adds. */
  newClass: string;
  newRole: TextRole;
  /** An edit made with the pointer; `select` is what to select after it. */
  onEdit(next: Doc, select: Ref[]): void;
  /** Staves moved without being read again: each gets a Read again button. */
  stale: string[];
  onReread(staff: string): void;
  /** Changes when the focused cell must be scrolled into view. */
  revealKey: object;
  dark: boolean;
}

type Drag =
  | { kind: 'move'; refs: Ref[]; x: number; y: number; moved: boolean }
  | { kind: 'handle'; ref: Ref; handle: Handle; box: Box; x: number; y: number; moved: boolean }
  | { kind: 'band'; x: number; y: number; add: boolean; base: Ref[] }
  | { kind: 'draw'; x: number; y: number };

const CURSORS: Record<Handle, string> = {
  nw: 'nwse-resize', se: 'nwse-resize', ne: 'nesw-resize', sw: 'nesw-resize', n: 'ns-resize', s: 'ns-resize', e: 'ew-resize',
  w: 'ew-resize', tilt: 'ns-resize',
};

/** Screen pixels within which a line or handle is hit. */
const TOLERANCE = 5;
/** Screen pixels a press must travel to become a drag. */
const DRAG_FROM = 3;

const normal = (x0: number, y0: number, x1: number, y1: number): Box => [Math.min(x0, x1), Math.min(y0, y1), Math.max(x0, x1), Math.max(y0, y1)];

export function EditCanvas(props: Props) {
  const { width, pageWidth, pageHeight } = props;
  const { desk, sheet, record } = useDesk(width, props.onZoom, props.image);
  const canvas = useRef<HTMLCanvasElement>(null);
  const colours = useRef<Palette | null>(null);
  const drag = useRef<Drag | null>(null);
  const preview = useRef<Doc | null>(null);
  const band = useRef<Box | null>(null);
  const frame = useRef(0);
  const latest = useRef(props);
  latest.current = props;
  const k = width / pageWidth;

  const paint = useCallback(() => {
    cancelAnimationFrame(frame.current);
    frame.current = requestAnimationFrame(() => {
      const c = canvas.current, d = desk.current, s = sheet.current;
      if (!c || !d || !s) return;
      const q = latest.current;
      const dpr = window.devicePixelRatio || 1;
      const w = d.clientWidth, h = d.clientHeight;
      if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) {
        c.width = Math.round(w * dpr);
        c.height = Math.round(h * dpr);
        c.style.width = `${w}px`;
        c.style.height = `${h}px`;
      }
      const ctx = c.getContext('2d')!;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      colours.current ??= palette(c);
      const kk = q.width / q.pageWidth;
      draw(ctx, { k: kk, ox: s.offsetLeft - d.scrollLeft, oy: s.offsetTop - d.scrollTop, width: w, height: h }, {
        p: pageIndex(preview.current ?? q.doc), layers: q.layers, flaggedCells: q.flaggedCells, flaggedMarks: q.flaggedMarks,
        focus: q.focus, selection: q.selection, band: band.current, linesFrom: LINES_FROM,
      }, colours.current);
    });
  }, [desk, sheet]);

  useEffect(() => {
    colours.current = null;
    paint();
  }, [props.dark, paint]);
  useLayoutEffect(paint);
  useEffect(() => {
    const observer = new ResizeObserver(paint);
    observer.observe(desk.current!);
    return () => observer.disconnect();
  }, [desk, paint]);

  useEffect(() => {
    const q = latest.current;
    const p = pageIndex(q.doc);
    if (!q.focus || !p.layout.cell.has(q.focus)) return;
    const [x0, y0, x1, y1] = cellArea(p, q.focus);
    reveal(desk.current!, sheet.current!, k, { x: x0, y: y0, width: x1 - x0, height: y1 - y0 });
  }, [props.revealKey]);

  const toPage = (e: PointerEvent) => {
    const r = sheet.current!.getBoundingClientRect();
    return { x: ((e.clientX - r.left) * pageWidth) / r.width, y: ((e.clientY - r.top) * pageHeight) / r.height };
  };

  const down = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    const q = latest.current;
    const { x, y } = toPage(e);
    sheet.current!.setPointerCapture(e.pointerId);
    if (q.tool !== 'select') {
      drag.current = { kind: 'draw', x, y };
      return;
    }
    const p = pageIndex(q.doc);
    const hit = hitTest(p, x, y, TOLERANCE / k, q.layers, q.selection);
    const same = (a: Ref, b: Ref) => a.kind === b.kind && a.id === b.id;
    if (hit?.kind === 'handle') {
      drag.current = { kind: 'handle', ref: hit.ref, handle: hit.handle, box: boxOf(p, hit.ref)!, x, y, moved: false };
    } else if (hit?.kind === 'ref') {
      const chosen = q.selection.some((r) => same(r, hit.ref));
      if (e.shiftKey) {
        // A selection holds one kind of object, so that an edit of it is one call and one undo.
        const kept = q.selection.filter((r) => r.kind === hit.ref.kind);
        q.onSelect(chosen ? kept.filter((r) => !same(r, hit.ref)) : [...kept, hit.ref], q.focus);
        return;
      }
      const refs = chosen ? q.selection : [hit.ref];
      // The bar in focus: a mark's or text block's own cell, or for a staff or barline the cell under the pointer.
      const focus = hit.ref.kind === 'mark' || hit.ref.kind === 'text' ? cellOfRef(p, hit.ref) : cellUnder(p, x, y);
      if (!chosen) q.onSelect(refs, focus ?? q.focus);
      drag.current = { kind: 'move', refs, x, y, moved: false };
    } else {
      if (!e.shiftKey) q.onSelect([], hit?.kind === 'cell' ? hit.id : q.focus);
      drag.current = { kind: 'band', x, y, add: e.shiftKey, base: e.shiftKey ? q.selection : [] };
    }
  };

  const move = (e: PointerEvent<HTMLDivElement>) => {
    const q = latest.current;
    const { x, y } = toPage(e);
    const d = drag.current;
    if (!d) {
      hover(x, y);
      return;
    }
    const dx = x - d.x, dy = y - d.y;
    if ((d.kind === 'move' || d.kind === 'handle') && !d.moved) {
      if (Math.hypot(dx, dy) * k < DRAG_FROM) return;
      d.moved = true;
    }
    if (d.kind === 'move') preview.current = moveRefs(q.doc, d.refs, dx, dy);
    else if (d.kind === 'handle') preview.current = resized(q.doc, d, dx, dy);
    else band.current = normal(d.x, d.y, x, y);
    paint();
  };

  const up = (e: PointerEvent<HTMLDivElement>) => {
    const q = latest.current;
    const d = drag.current;
    drag.current = null;
    if (!d) return;
    const { x, y } = toPage(e);
    const next = preview.current;
    const rect = band.current;
    preview.current = null;
    band.current = null;
    if (d.kind === 'move' && next && d.moved) q.onEdit(next, d.refs);
    else if (d.kind === 'handle' && next && d.moved) q.onEdit(next, [d.ref]);
    else if (d.kind === 'band' && rect && (rect[2] - rect[0]) * k > DRAG_FROM) {
      const found = inRect(pageIndex(q.doc), rect, q.layers);
      const base = found.length ? d.base.filter((b) => b.kind === found[0].kind) : d.base;
      q.onSelect([...base, ...found.filter((f) => !base.some((b) => b.id === f.id))], q.focus);
    } else if (d.kind === 'draw') add(q, d.x, d.y, x, y);
    paint();
  };

  /** A cancelled pointer (the system took it) leaves everything as it was. */
  function cancel() {
    drag.current = null;
    preview.current = null;
    band.current = null;
    paint();
  }

  function resized(base: Doc, d: Extract<Drag, { kind: 'handle' }>, dx: number, dy: number): Doc {
    if (d.handle === 'tilt') return tiltStaff(base, d.ref.id, dy);
    const box = dragHandle(d.box, d.handle, dx, dy);
    if (d.ref.kind === 'mark') return resizeMark(base, d.ref.id, box);
    if (d.ref.kind === 'text') return resizeText(base, d.ref.id, box);
    if (d.ref.kind === 'staff') return resizeStaff(base, d.ref.id, box);
    return base;
  }

  function add(q: Props, x0: number, y0: number, x1: number, y1: number) {
    // A thin stroke may be drawn one pixel wide; a press without a drag adds nothing.
    const [a0, b0, a1, b1] = normal(x0, y0, x1, y1);
    const box: Box = [a0, b0, Math.max(a1, a0 + 1), Math.max(b1, b0 + 1)];
    const small = Math.max(a1 - a0, b1 - b0) * k < DRAG_FROM;
    if (q.tool === 'barline') {
      const st = nearestStaff(indexLayout(q.doc.layout), x1, y1);
      if (!st) return;
      const system = q.doc.layout.systems.find((sy) => sy.staves.includes(st))!;
      const r = addBarline(q.doc, system.id, x1);
      if (r.id) q.onEdit(r.doc, [{ kind: 'barline', id: r.id }]);
      return;
    }
    if (small) return;
    const kind: RefKind = q.tool === 'symbol' ? 'mark' : q.tool === 'text' ? 'text' : 'staff';
    const r = q.tool === 'symbol' ? addMark(q.doc, q.newClass, box) : q.tool === 'text' ? addText(q.doc, q.newRole, box) : addStaff(q.doc, box);
    if (r.id) q.onEdit(r.doc, [{ kind, id: r.id }]);
  }

  function hover(x: number, y: number) {
    const q = latest.current;
    const s = sheet.current!;
    if (q.tool !== 'select') {
      s.style.cursor = 'crosshair';
      return;
    }
    const hit = hitTest(pageIndex(q.doc), x, y, TOLERANCE / k, q.layers, q.selection);
    s.style.cursor = hit?.kind === 'handle' ? CURSORS[hit.handle]
      : hit?.kind === 'ref' && hit.ref.kind === 'barline' ? 'ew-resize'
      : hit?.kind === 'ref' ? 'pointer' : 'default';
  }

  return (
    <div className="desk-wrap">
      <div className="desk" ref={desk} onScroll={() => {
        record();
        paint();
      }}>
        <div className="desk-inner">
          <div className="page editing" ref={sheet} style={{ width }} onPointerDown={down} onPointerMove={move} onPointerUp={up}
            onPointerCancel={cancel}>
            {props.image && <img src={props.image} alt="Page" draggable={false} width={pageWidth} height={pageHeight} />}
            {props.stale.map((id) => {
              const st = pageIndex(props.doc).layout.staff.get(id);
              if (!st) return null;
              const [x0, y0] = staffBox(st);
              return (
                <button key={id} className="reread" style={{ left: `${(100 * x0) / pageWidth}%`, top: `${(100 * (y0 - st.staff_space)) / pageHeight}%` }}
                  onPointerDown={(e) => e.stopPropagation()} onClick={() => props.onReread(id)}>
                  Read again
                </button>
              );
            })}
          </div>
        </div>
      </div>
      <canvas ref={canvas} className="marks" aria-hidden="true" />
    </div>
  );
}
