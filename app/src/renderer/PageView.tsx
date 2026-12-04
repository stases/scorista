// The page: its image, the labels over it, clicking to select, pinch or Ctrl-scroll to zoom around the pointer.

import { useEffect, useLayoutEffect, useRef, useState, type MouseEvent } from 'react';
import type { Page } from '../shared/bundle';
import { Marks, positionSize, Selection, type Layers } from './Marks';
import { cellAt, cellRect, symbolAt, type PageModel } from './model';

export const ZOOM_MIN = 300;
export const ZOOM_MAX = 8000;

interface Props {
  page: Page;
  model: PageModel;
  layers: Layers;
  /** Displayed page width in CSS pixels. */
  width: number;
  onZoom(update: (width: number) => number): void;
  cell: string | null;
  symbol: string | null;
  onSelect(cell: string, symbol: string | null): void;
  /** Changes when the selected cell must be scrolled into view. */
  reveal: object;
}

interface Geometry {
  width: number;
  pageLeft: number;
  pageTop: number;
  scrollLeft: number;
  scrollTop: number;
}

export function PageView({ page, model, layers, width, onZoom, cell, symbol, onSelect, reveal }: Props) {
  const desk = useRef<HTMLDivElement>(null);
  const sheet = useRef<HTMLDivElement>(null);
  const geometry = useRef<Geometry>({ width, pageLeft: 0, pageTop: 0, scrollLeft: 0, scrollTop: 0 });
  // Point of the desk, in CSS pixels from its top left, that stays put while the zoom changes.
  const anchor = useRef<{ x: number; y: number } | null>(null);
  const [overCell, setOverCell] = useState(false);

  const record = () => {
    const d = desk.current!;
    const p = sheet.current!;
    geometry.current = { width, pageLeft: p.offsetLeft, pageTop: p.offsetTop, scrollLeft: d.scrollLeft, scrollTop: d.scrollTop };
  };

  useLayoutEffect(() => {
    const d = desk.current!;
    const p = sheet.current!;
    const old = geometry.current;
    if (old.width !== width) {
      const a = anchor.current ?? { x: d.clientWidth / 2, y: d.clientHeight / 2 };
      const fx = (old.scrollLeft + a.x - old.pageLeft) / old.width;
      const fy = (old.scrollTop + a.y - old.pageTop) / old.width;
      d.scrollLeft = p.offsetLeft + fx * width - a.x;
      d.scrollTop = p.offsetTop + fy * width - a.y;
      anchor.current = null;
    }
    record();
  }, [width]);

  useLayoutEffect(() => {
    desk.current!.scrollTo(0, 0);
    record();
  }, [page]);

  // Pinch on a trackpad arrives as a wheel event with ctrlKey; React's wheel listener is passive, so it cannot stop
  // the browser's own zoom.
  useEffect(() => {
    const d = desk.current!;
    const wheel = (e: WheelEvent) => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      const rect = d.getBoundingClientRect();
      anchor.current = { x: e.clientX - rect.left, y: e.clientY - rect.top };
      const factor = Math.exp(-e.deltaY * (e.deltaMode === 1 ? 0.05 : 0.01));
      onZoom((w) => Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, w * factor)));
    };
    d.addEventListener('wheel', wheel, { passive: false });
    return () => d.removeEventListener('wheel', wheel);
  }, [onZoom]);

  useEffect(() => {
    const c = cell === null ? undefined : model.cell.get(cell);
    if (!c) return;
    const d = desk.current!;
    const p = sheet.current!;
    const k = width / page.width;
    const r = cellRect(c, page.staffSpace);
    const margin = 24;
    const left = p.offsetLeft + r.x * k, right = left + r.width * k;
    const top = p.offsetTop + r.y * k, bottom = top + r.height * k;
    let x = d.scrollLeft, y = d.scrollTop;
    if (right > x + d.clientWidth - margin) x = right - d.clientWidth + margin;
    if (left < x + margin) x = left - margin;
    if (bottom > y + d.clientHeight - margin) y = bottom - d.clientHeight + margin;
    if (top < y + margin) y = top - margin;
    d.scrollTo({ left: x, top: y });
    // Only when asked: a click selects a cell that is already in view.
  }, [reveal]);

  const toPage = (e: MouseEvent) => {
    const rect = sheet.current!.getBoundingClientRect();
    return { x: ((e.clientX - rect.left) * page.width) / rect.width, y: ((e.clientY - rect.top) * page.height) / rect.height };
  };

  const click = (e: MouseEvent) => {
    const { x, y } = toPage(e);
    const id = cellAt(model, x, y);
    if (id !== null) onSelect(id, symbolAt(model, id, x, y, 0.15 * page.staffSpace));
  };

  const move = (e: MouseEvent) => {
    const { x, y } = toPage(e);
    const over = cellAt(model, x, y) !== null;
    if (over !== overCell) setOverCell(over);
  };

  return (
    <div className="desk" ref={desk} onScroll={record}>
      <div className="desk-inner">
        <div className={overCell ? 'page on-cell' : 'page'} ref={sheet} style={{ width }} onClick={click} onMouseMove={move}>
          <img src={page.image} alt="Page" draggable={false} width={page.width} height={page.height} />
          <svg viewBox={`0 0 ${page.width} ${page.height}`} aria-hidden="true">
            <Marks page={page} layers={layers} symbols={page.symbols} fontSize={positionSize(width / page.width)} />
            <Selection page={page} cell={cell} symbol={symbol} />
          </svg>
        </div>
      </div>
    </div>
  );
}
