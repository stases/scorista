// The scrolling desk a page lies on, shared by the viewer and the editor: pinch or Ctrl-scroll zooms around the
// pointer, a zoom step keeps the centre of the view in place, and a new page starts at the top left.

import { useEffect, useLayoutEffect, useRef } from 'react';

export const ZOOM_MIN = 300;
export const ZOOM_MAX = 8000;
/** Page widths in CSS pixels that the zoom buttons and Cmd +/- step through; 900 is where a page opens. */
const ZOOM_STEPS = [560, 720, 900, 1200, 1600, 2200, 3000, 4000, 5500, 8000];
export const DEFAULT_WIDTH = 900;

/** The zoom step after `width` in one direction, or `width` at the end. */
export const nextZoom = (w: number, step: 1 | -1) =>
  (step > 0 ? ZOOM_STEPS.find((z) => z > w * 1.01) : [...ZOOM_STEPS].reverse().find((z) => z < w * 0.99)) ?? w;

interface Geometry {
  width: number;
  pageLeft: number;
  pageTop: number;
  scrollLeft: number;
  scrollTop: number;
}

/**
 * Refs for the desk (the scroll container) and the sheet (the page in it), and `record`, which the desk's scroll
 * handler calls. `width` is the page's displayed width in CSS pixels; `page` changes when another page is shown.
 */
export function useDesk(width: number, onZoom: (width: number) => void, page: unknown) {
  const desk = useRef<HTMLDivElement>(null);
  const sheet = useRef<HTMLDivElement>(null);
  const geometry = useRef<Geometry>({ width, pageLeft: 0, pageTop: 0, scrollLeft: 0, scrollTop: 0 });
  // Point of the desk, in CSS pixels from its top left, that stays put while the zoom changes.
  const anchor = useRef<{ x: number; y: number } | null>(null);
  // Width asked for by pinch events that React has not rendered yet.
  const asked = useRef<number | null>(null);

  const record = () => {
    const d = desk.current;
    const p = sheet.current;
    // A resize observed while the page goes away.
    if (!d || !p) return;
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

  return { desk, sheet, record };
}

/** Scrolls the desk as little as needed to show a rectangle of the page (x, y, width, height in page pixels). */
export function reveal(desk: HTMLDivElement, sheet: HTMLDivElement, k: number, r: { x: number; y: number; width: number; height: number }) {
  const margin = 24;
  const left = sheet.offsetLeft + r.x * k, right = left + r.width * k;
  const top = sheet.offsetTop + r.y * k, bottom = top + r.height * k;
  let x = desk.scrollLeft, y = desk.scrollTop;
  if (right > x + desk.clientWidth - margin) x = right - desk.clientWidth + margin;
  if (left < x + margin) x = left - margin;
  if (bottom > y + desk.clientHeight - margin) y = bottom - desk.clientHeight + margin;
  if (top < y + margin) y = top - margin;
  desk.scrollTo({ left: x, top: y });
}
