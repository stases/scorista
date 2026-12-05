// Drawing of a page's layout and marks on one canvas the size of the visible part of the desk. Panning and zooming
// draw the canvas again; nothing per mark lives in the DOM, so a page with thousands of marks stays responsive. Only
// what intersects the view is drawn. Lines are one or two screen pixels wide at every zoom, as in the viewer.

import { crossingX, lineY, staffBox } from '../../shared/geometry';
import type { Box } from '../../shared/stage';
import { boxOf, cellArea, handles, type EditLayers, type PageIndex } from './hit';
import type { Ref } from './ops';

/** The colours of the theme, read from the CSS variables of styles.css. */
export interface Palette {
  accent: string;
  staves: string;
  barlines: string;
  text: string;
  symbols: string;
  flag: string;
  paper: string;
}

export function palette(element: Element): Palette {
  const css = getComputedStyle(element);
  const v = (name: string) => css.getPropertyValue(name).trim();
  return {
    accent: v('--accent'), staves: v('--staves'), barlines: v('--barlines'), text: v('--text'), symbols: v('--symbols'),
    flag: v('--flag'), paper: v('--paper'),
  };
}

/** Page to canvas: canvas x = ox + k · page x, in CSS pixels. */
export interface View {
  k: number;
  ox: number;
  oy: number;
  width: number;
  height: number;
}

export interface Scene {
  p: PageIndex;
  layers: EditLayers;
  /** Cells with flags, and marks that flags name. */
  flaggedCells: Set<string>;
  flaggedMarks: Set<string>;
  /** The bar shown in the note panel. */
  focus: string | null;
  selection: Ref[];
  /** A rectangle being dragged out: to select, or to draw a new object. */
  band: Box | null;
  /** Staff lines are drawn one by one once a staff space is this many screen pixels or more. */
  linesFrom: number;
}

export const LINES_FROM = 12;

export function draw(ctx: CanvasRenderingContext2D, view: View, scene: Scene, c: Palette) {
  const { k, ox, oy } = view;
  const { p, layers } = scene;
  const X = (x: number) => ox + x * k, Y = (y: number) => oy + y * k;
  // The page area in view, with a margin, to skip what is outside.
  const v: Box = [-ox / k - 50, -oy / k - 50, (view.width - ox) / k + 50, (view.height - oy) / k + 50];
  const visible = (b: Box) => b[2] >= v[0] && b[0] <= v[2] && b[3] >= v[1] && b[1] <= v[3];
  const rect = (b: Box) => ctx.rect(Math.round(X(b[0])) + 0.5, Math.round(Y(b[1])) + 0.5, Math.round((b[2] - b[0]) * k), Math.round((b[3] - b[1]) * k));
  const stroke = (colour: string, width = 1, alpha = 1, dash: number[] = []) => {
    ctx.globalAlpha = alpha;
    ctx.strokeStyle = colour;
    ctx.lineWidth = width;
    ctx.setLineDash(dash);
    ctx.stroke();
    ctx.globalAlpha = 1;
  };
  const fill = (colour: string, alpha: number) => {
    ctx.globalAlpha = alpha;
    ctx.fillStyle = colour;
    ctx.fill();
    ctx.globalAlpha = 1;
  };
  ctx.clearRect(0, 0, view.width, view.height);

  // Flagged cells, tinted.
  for (const id of scene.flaggedCells) {
    if (!p.layout.cell.has(id)) continue;
    const b = cellArea(p, id);
    if (!visible(b)) continue;
    ctx.beginPath();
    rect(b);
    fill(c.flag, 0.08);
    stroke(c.flag, 1, 0.55);
  }

  if (layers.bars) {
    ctx.beginPath();
    for (const cell of p.doc.layout.cells) {
      const b = cellArea(p, cell.id);
      if (visible(b)) rect(b);
    }
    stroke(c.accent, 1, 0.45);
  }

  if (layers.staves) {
    const lines = p.doc.layout.systems[0]?.staves[0] && p.doc.layout.systems[0].staves[0].staff_space * k >= scene.linesFrom;
    ctx.beginPath();
    for (const st of p.layout.staff.values()) {
      const b = staffBox(st);
      if (!visible(b)) continue;
      if (lines) {
        for (const line of st.lines) {
          line.forEach(([x, y], i) => (i === 0 ? ctx.moveTo(X(x), Y(y)) : ctx.lineTo(X(x), Y(y))));
        }
      } else rect(b);
    }
    stroke(c.staves, 1, lines ? 0.7 : 1);
  }

  if (layers.barlines) {
    ctx.beginPath();
    for (const sy of p.doc.layout.systems) {
      for (const b of sy.barlines) {
        for (const cr of b.crossings) {
          const st = p.layout.staff.get(cr.staff)!;
          const top = lineY(st.lines[0], cr.x), bottom = lineY(st.lines[4], cr.x);
          if (!visible([cr.x, top, cr.x, bottom])) continue;
          ctx.moveTo(Math.round(X(cr.x)) + 0.5, Y(top));
          ctx.lineTo(Math.round(X(cr.x)) + 0.5, Y(bottom));
        }
      }
    }
    stroke(c.barlines, 2);
  }

  if (layers.text) {
    ctx.beginPath();
    for (const t of p.doc.layout.text_blocks) if (visible(t.box)) rect(t.box);
    stroke(c.text, 1);
  }

  if (layers.symbols) {
    // Model marks in one path, marks a person made or changed lightly filled, so that edits can be told apart.
    const person = new Path2D();
    ctx.beginPath();
    for (const m of p.doc.symbols.marks) {
      if (!visible(m.box) || scene.flaggedMarks.has(m.id)) continue;
      rect(m.box);
      if (m.by === 'person') {
        const b = m.box;
        person.rect(Math.round(X(b[0])) + 0.5, Math.round(Y(b[1])) + 0.5, Math.round((b[2] - b[0]) * k), Math.round((b[3] - b[1]) * k));
      }
    }
    stroke(c.symbols, 1);
    ctx.globalAlpha = 0.18;
    ctx.fillStyle = c.symbols;
    ctx.fill(person);
    ctx.globalAlpha = 1;
    ctx.beginPath();
    for (const id of scene.flaggedMarks) {
      const m = p.mark.get(id);
      if (m && visible(m.box)) rect(m.box);
    }
    stroke(c.flag, 2);
  }

  if (scene.focus && p.layout.cell.has(scene.focus)) {
    ctx.beginPath();
    rect(cellArea(p, scene.focus));
    fill(c.accent, 0.08);
    stroke(c.accent, 2);
  }

  for (const ref of scene.selection) {
    const b = boxOf(p, ref);
    if (!b) continue;
    ctx.beginPath();
    if (ref.kind === 'barline') {
      const bl = p.layout.barline.get(ref.id)!;
      for (const cr of bl.crossings) {
        const st = p.layout.staff.get(cr.staff)!;
        const x = Math.round(X(crossingX(bl, cr.staff)!)) + 0.5;
        ctx.moveTo(x, Y(lineY(st.lines[0], cr.x)) - 4);
        ctx.lineTo(x, Y(lineY(st.lines[4], cr.x)) + 4);
      }
      stroke(c.accent, 3);
      continue;
    }
    const pad = ref.kind === 'mark' ? 2 / k : 0;
    rect([b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad]);
    fill(c.accent, ref.kind === 'staff' ? 0.05 : 0.14);
    stroke(c.accent, ref.kind === 'staff' ? 1 : 2);
    if (ref.kind === 'staff') {
      const st = p.layout.staff.get(ref.id)!;
      ctx.beginPath();
      for (const line of st.lines) line.forEach(([x, y], i) => (i === 0 ? ctx.moveTo(X(x), Y(y)) : ctx.lineTo(X(x), Y(y))));
      stroke(c.accent, 1.5);
    }
  }

  if (scene.selection.length === 1) {
    for (const h of handles(p, scene.selection[0], 5 / k)) {
      ctx.beginPath();
      if (h.handle === 'tilt') ctx.arc(X(h.x), Y(h.y), 4.5, 0, 2 * Math.PI);
      else ctx.rect(Math.round(X(h.x)) - 3.5, Math.round(Y(h.y)) - 3.5, 7, 7);
      fill(c.paper, 1);
      stroke(c.accent, 1.5);
    }
  }

  if (scene.band) {
    ctx.beginPath();
    rect(scene.band);
    fill(c.accent, 0.06);
    stroke(c.accent, 1, 1, [4, 3]);
  }
}
