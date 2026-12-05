// The document's MusicXML engraved by Verovio, one page of the score for one page of the scan. Verovio keeps the
// score's own page and system breaks (the scan's), so its page k holds the bars of the k-th scan page with bars, and
// its systems are the scan's systems; bars are matched system by system where the counts agree (shared/flow.ts).

import { useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent } from 'react';
import { matchBars, type Column } from '../../shared/flow';
import { toolkit, type Toolkit } from '../verovio';

export const SCORE_OPTIONS = {
  breaks: 'encoded', pageWidth: 2100, pageHeight: 60000, adjustPageHeight: true, scale: 50, svgViewBox: true,
  header: 'none', footer: 'none', pageMarginTop: 40, pageMarginBottom: 40, pageMarginLeft: 40, pageMarginRight: 40,
  spacingSystem: 14, mnumInterval: 0,
};

export type Engraving = { tk: Toolkit; pages: number } | { error: string } | null;

/** The engraving of a document's MusicXML: its toolkit and page count, an error, or null while it is made. */
export function useEngraving(xml: string | null): Engraving {
  const [engraving, setEngraving] = useState<Engraving>(null);
  useEffect(() => {
    let current = true;
    let made: Toolkit | null = null;
    setEngraving(null);
    if (xml === null) return;
    toolkit(SCORE_OPTIONS).then((tk) => {
      made = tk;
      if (!current) return tk.destroy();
      setEngraving(tk.loadData(xml) ? { tk, pages: tk.getPageCount() } : { error: 'Verovio cannot read the MusicXML.' });
    }, (e: unknown) => current && setEngraving({ error: `Verovio did not load: ${e instanceof Error ? e.message : String(e)}` }));
    return () => {
      current = false;
      made?.destroy();
    };
  }, [xml]);
  return engraving;
}

export interface CheckPlace {
  /** "system:column" */
  column: string;
  staff: number;
}

interface Props {
  tk: Toolkit;
  /** Page of the engraving (from 1). */
  page: number;
  columns: Column[][];
  /** Width and height of the scan beside it, in CSS pixels, and its scale (CSS pixels per page pixel). */
  display: number;
  height: number;
  k: number;
  /** Cells to check: a bar's column and the staff's place (from the top) in its system. */
  checks: CheckPlace[];
  /** The scan's bar under the pointer, as [system, column]. */
  hover: [number, number] | null;
  onHover(column: [number, number] | null): void;
}

/** Top of the first staff line and bottom of the last of an engraved system, in screen pixels. */
function staffExtent(system: Element): [number, number] | null {
  const lines = [...system.querySelectorAll('g.staff')].map((st) => [...st.querySelectorAll(':scope > path')]).filter((l) => l.length);
  if (!lines.length) return null;
  return [lines[0][0].getBoundingClientRect().top, lines[lines.length - 1][lines[lines.length - 1].length - 1].getBoundingClientRect().bottom];
}

const SVG = 'http://www.w3.org/2000/svg';

/**
 * One engraved page beside its scan. Each system is moved to the height of the same system on the scan, and the page
 * is made narrower where an engraved system would be taller than the scan's, so that the two sides read across; the
 * page is as tall as the scan, so the two panes scroll together. Bars to check get the scan's tint.
 */
export function Score({ tk, page, columns, display, height, k, checks, hover, onHover }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const svg = useMemo(() => tk.renderToSVG(page), [tk, page]);
  const [measures, setMeasures] = useState<number[]>([]);
  const [width, setWidth] = useState(display);

  useLayoutEffect(() => setWidth(display), [display, svg]);

  useLayoutEffect(() => {
    const systems = [...box.current!.querySelectorAll('g.system')];
    setMeasures(systems.map((s) => s.querySelectorAll('g.measure').length));
  }, [svg]);

  const match = useMemo(() => matchBars(columns, measures), [columns, measures]);

  // Systems at the scan's heights, the page narrower where needed.
  useLayoutEffect(() => {
    const root = box.current!;
    const systems = [...root.querySelectorAll('g.system')];
    systems.forEach((s) => s.removeAttribute('transform'));
    if (!systems.length || systems.length !== columns.length) return;
    const scan = columns.map((sys) => [Math.min(...sys.map((c) => c.box[1])) * k, Math.max(...sys.map((c) => c.box[3])) * k]);
    const extents = systems.map(staffExtent);
    if (extents.some((e) => e === null)) return;
    const ratio = Math.min(1, ...extents.map((e, i) => (scan[i][1] - scan[i][0]) / (e![1] - e![0])));
    const target = Math.min(display, Math.floor(width * ratio));
    if (Math.abs(target - width) > 1 && target < width) {
      setWidth(target);
      return;
    }
    const top = root.getBoundingClientRect().top;
    systems.forEach((s, i) => {
      const scale = (s as SVGGraphicsElement).getScreenCTM()?.d ?? 1;
      s.setAttribute('transform', `translate(0 ${(scan[i][0] - (extents[i]![0] - top)) / scale})`);
    });
  }, [svg, columns, k, width, display]);

  // The cells to check, tinted behind their notes: the same staff of the same bar, from a little above its top line to a
  // little below its bottom line.
  useLayoutEffect(() => {
    const all = [...box.current!.querySelectorAll('g.measure')];
    box.current!.querySelectorAll('rect.check').forEach((r) => r.remove());
    for (const { column, staff } of checks) {
      for (const i of match.toMeasures.get(column) ?? []) {
        const st = all[i]?.querySelectorAll(':scope > g.staff')[staff];
        const lines = st ? [...st.querySelectorAll(':scope > path')] as SVGGraphicsElement[] : [];
        if (lines.length < 2) continue;
        const top = lines[0].getBBox(), bottom = lines[lines.length - 1].getBBox();
        const pad = ((bottom.y - top.y) / (lines.length - 1)) * 0.75;
        const rect = document.createElementNS(SVG, 'rect');
        rect.setAttribute('class', 'check');
        for (const [a, v] of [['x', top.x], ['y', top.y - pad], ['width', top.width], ['height', bottom.y + bottom.height - top.y + 2 * pad]] as const) {
          rect.setAttribute(a, String(v));
        }
        st!.insertBefore(rect, st!.firstChild);
      }
    }
  }, [checks, match, svg]);

  useEffect(() => {
    const all = [...box.current!.querySelectorAll('g.measure')];
    all.forEach((m) => m.classList.remove('hover'));
    const list = hover ? match.toMeasures.get(`${hover[0]}:${hover[1]}`) : undefined;
    list?.forEach((i) => all[i]?.classList.add('hover'));
  }, [hover, match, svg]);

  const over = (e: PointerEvent) => {
    const m = (e.target as Element).closest('g.measure');
    if (!m) return onHover(null);
    const i = [...box.current!.querySelectorAll('g.measure')].indexOf(m);
    onHover(match.toColumn[i] ?? null);
  };

  // Verovio's own drawing of the engine's MusicXML; no other text reaches it.
  return (
    <div className="page score" style={{ width: display, minHeight: height }}>
      <div ref={box} style={{ width, margin: '0 auto' }} onPointerMove={over} onPointerLeave={() => onHover(null)}
        dangerouslySetInnerHTML={{ __html: svg }} />
    </div>
  );
}
