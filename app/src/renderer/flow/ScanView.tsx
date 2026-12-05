// A scanned page at the width of its pane, with a canvas over it: the bars the checks flag, lightly tinted, the bar
// under the pointer, and in the Boxes view everything the models found (the editor's drawing, without selection).

import { useLayoutEffect, useRef, type PointerEvent } from 'react';
import { cellBox } from '../../shared/geometry';
import type { Box, Layout, Symbols } from '../../shared/stage';
import { draw, LINES_FROM, palette } from '../edit/draw';
import { cellUnder, pageIndex } from '../edit/hit';

interface Props {
  image: string | null;
  width: number;
  height: number;
  /** Displayed width in CSS pixels. */
  display: number;
  layout: Layout;
  /** The marks, for the Boxes view; null shows the scan alone. */
  symbols: Symbols | null;
  flaggedCells: Set<string>;
  /** The bar under the pointer, on either side. */
  hover: Box | null;
  onHover(cell: string | null): void;
  dark: boolean;
}

const ALL = { staves: true, bars: false, barlines: true, text: true, symbols: true };

export function ScanView(p: Props) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const k = p.display / p.width;
  const shownHeight = p.height * k;
  const doc = { layout: p.layout, symbols: p.symbols ?? { ...emptySymbols, page: p.layout.page }, size: [p.width, p.height] as [number, number] };
  const index = pageIndex(useStable(doc, [p.layout, p.symbols]));

  useLayoutEffect(() => {
    const c = canvas.current;
    if (!c) return;
    const dpr = window.devicePixelRatio || 1;
    c.width = Math.round(p.display * dpr);
    c.height = Math.round(shownHeight * dpr);
    const ctx = c.getContext('2d')!;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, p.display, shownHeight);
    const colours = palette(c);
    const rect = (b: Box) => ctx.rect(Math.round(b[0] * k) + 0.5, Math.round(b[1] * k) + 0.5, Math.round((b[2] - b[0]) * k), Math.round((b[3] - b[1]) * k));
    if (p.symbols) {
      draw(ctx, { k, ox: 0, oy: 0, width: p.display, height: shownHeight }, {
        p: index, layers: ALL, flaggedCells: p.flaggedCells, flaggedMarks: new Set(), focus: null, selection: [], band: null, linesFrom: LINES_FROM,
      }, colours);
    } else {
      ctx.beginPath();
      for (const id of p.flaggedCells) {
        if (index.layout.cell.has(id)) rect(cellBand(index, id));
      }
      ctx.globalAlpha = 0.1;
      ctx.fillStyle = colours.flag;
      ctx.fill();
      ctx.globalAlpha = 1;
    }
    if (p.hover) {
      ctx.beginPath();
      rect(p.hover);
      ctx.globalAlpha = 0.1;
      ctx.fillStyle = colours.accent;
      ctx.fill();
      ctx.globalAlpha = 1;
      ctx.strokeStyle = colours.accent;
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }
  }, [index, p.display, shownHeight, k, p.symbols, p.flaggedCells, p.hover, p.dark]);

  const move = (e: PointerEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    p.onHover(cellUnder(index, (e.clientX - r.left) / k, (e.clientY - r.top) / k));
  };

  return (
    <div className="page scan" style={{ width: p.display, height: shownHeight }} onPointerMove={move} onPointerLeave={() => p.onHover(null)}>
      {p.image && <img src={p.image} alt="" draggable={false} width={p.width} height={p.height} />}
      <canvas ref={canvas} className="overlay" style={{ width: p.display, height: shownHeight }} aria-hidden="true" />
    </div>
  );
}

const emptySymbols: Symbols = {
  format: 'scorista-symbols', version: 1, page: '', kind: 'prediction', producer: { kind: 'model', name: '', version: '' }, edited_by: [],
  vocabulary: '', marks: [],
};

/** The same object while its parts are the same, so that the page index is made once. */
function useStable<T>(value: T, parts: unknown[]): T {
  const ref = useRef<{ value: T; parts: unknown[] } | null>(null);
  if (!ref.current || ref.current.parts.some((x, i) => x !== parts[i])) ref.current = { value, parts };
  return ref.current.value;
}

/** A cell from its staff's top line to its bottom line, and a little above and below. */
function cellBand(index: ReturnType<typeof pageIndex>, id: string): Box {
  const c = index.layout.cell.get(id)!;
  const [x0, y0, x1, y1] = cellBox(index.layout, c);
  const pad = index.layout.staff.get(c.staff)!.staff_space * 0.75;
  return [x0, y0 - pad, x1, y1 + pad];
}
