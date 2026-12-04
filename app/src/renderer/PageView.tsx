// The page: its image, the labels over it, clicking to select, pinch or Ctrl-scroll to zoom around the pointer.

import { useEffect, useLayoutEffect, useMemo, useRef, useState, type MouseEvent } from 'react';
import { Marks, noteheads, positionSize, SelectionMarks, type Layers } from './Marks';
import { cellAt, cellOf, hit, symbolAt, type Display, type PageModel, type Selection } from './model';

export const ZOOM_MIN = 300;
export const ZOOM_MAX = 8000;

interface Props {
  model: PageModel;
  layers: Layers;
  /** The view, the threshold and the symbols they show; keeps its identity while they stay the same. */
  shown: Display;
  /** Show the page's reference picture instead of the page, without labels. */
  reference: boolean;
  /** Displayed page width in CSS pixels. */
  width: number;
  onZoom(width: number): void;
  selection: Selection;
  onSelect(selection: Selection): void;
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

export function PageView({ model, layers, shown, reference, width, onZoom, selection, onSelect, reveal }: Props) {
  const page = model.page;
  const desk = useRef<HTMLDivElement>(null);
  const sheet = useRef<HTMLDivElement>(null);
  const geometry = useRef<Geometry>({ width, pageLeft: 0, pageTop: 0, scrollLeft: 0, scrollTop: 0 });
  // Point of the desk, in CSS pixels from its top left, that stays put while the zoom changes.
  const anchor = useRef<{ x: number; y: number } | null>(null);
  // Width asked for by pinch events that React has not rendered yet.
  const asked = useRef<number | null>(null);
  const [pointer, setPointer] = useState(false);
  const heads = useMemo(() => noteheads(shown.symbols), [shown]);

  const record = () => {
    const d = desk.current!;
    const p = sheet.current!;
    geometry.current = { width, pageLeft: p.offsetLeft, pageTop: p.offsetTop, scrollLeft: d.scrollLeft, scrollTop: d.scrollTop };
  };
  const recordRef = useRef(record);
  recordRef.current = record;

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
    }
    anchor.current = null;
    asked.current = null;
    record();
  }, [width]);

  useLayoutEffect(() => {
    desk.current!.scrollTo(0, 0);
    record();
  }, [page]);

  // A resized window moves the centred page; the next zoom must start from where it is now.
  useEffect(() => {
    const observer = new ResizeObserver(() => recordRef.current());
    observer.observe(desk.current!);
    return () => observer.disconnect();
  }, []);

  // Pinch on a trackpad arrives as a wheel event with ctrlKey; React's wheel listener is passive, so it cannot stop
  // the browser's own zoom.
  useEffect(() => {
    const d = desk.current!;
    const wheel = (e: WheelEvent) => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      const from = asked.current ?? geometry.current.width;
      const next = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, from * Math.exp(-e.deltaY * (e.deltaMode === 1 ? 0.05 : 0.01))));
      if (next === from) return;
      const rect = d.getBoundingClientRect();
      anchor.current = { x: e.clientX - rect.left, y: e.clientY - rect.top };
      asked.current = next;
      onZoom(next);
    };
    d.addEventListener('wheel', wheel, { passive: false });
    return () => d.removeEventListener('wheel', wheel);
  }, [onZoom]);

  useEffect(() => {
    const c = cellOf(model, selection);
    if (!c) return;
    const d = desk.current!;
    const p = sheet.current!;
    const k = width / page.width;
    const r = model.rect.get(c.id)!;
    const margin = 24;
    const left = p.offsetLeft + r.x * k, right = left + r.width * k;
    const top = p.offsetTop + r.y * k, bottom = top + r.height * k;
    let x = d.scrollLeft, y = d.scrollTop;
    if (right > x + d.clientWidth - margin) x = right - d.clientWidth + margin;
    if (left < x + margin) x = left - margin;
    if (bottom > y + d.clientHeight - margin) y = bottom - d.clientHeight + margin;
    if (top < y + margin) y = top - margin;
    d.scrollTo({ left: x, top: y });
    // Only when asked: a click selects what is already in view.
  }, [reveal]);

  const toPage = (e: MouseEvent) => {
    const rect = sheet.current!.getBoundingClientRect();
    return { x: ((e.clientX - rect.left) * page.width) / rect.width, y: ((e.clientY - rect.top) * page.height) / rect.height };
  };

  const click = (e: MouseEvent) => {
    if (reference) return;
    const { x, y } = toPage(e);
    const target = hit(model, x, y, layers.symbols ? shown.symbols : null);
    if (target !== null) onSelect(target);
  };

  const move = (e: MouseEvent) => {
    if (reference) return;
    const { x, y } = toPage(e);
    const over = (layers.symbols && symbolAt(model, x, y, shown.symbols) !== null) || cellAt(model, x, y) !== null;
    if (over !== pointer) setPointer(over);
  };

  return (
    <div className="desk" ref={desk} onScroll={record}>
      <div className="desk-inner">
        <div className={pointer ? 'page on-mark' : 'page'} ref={sheet} style={{ width }} onClick={click} onMouseMove={move}>
          {reference && page.reference ? (
            <img src={page.reference} alt="Reference" draggable={false} />
          ) : (
            <>
              <img src={page.image} alt="Page" draggable={false} width={page.width} height={page.height} />
              <svg viewBox={`0 0 ${page.width} ${page.height}`} aria-hidden="true">
                <Marks model={model} layers={layers} shown={shown} symbols={shown.symbols} heads={heads} layout
                  fontSize={positionSize(width / page.width)} />
                <SelectionMarks model={model} selection={selection} cell />
              </svg>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
