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

interface Props {
  tk: Toolkit;
  /** Page of the engraving (from 1). */
  page: number;
  columns: Column[][];
  display: number;
  /** The scan's bar under the pointer, as [system, column]. */
  hover: [number, number] | null;
  onHover(column: [number, number] | null): void;
}

export function Score({ tk, page, columns, display, hover, onHover }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const svg = useMemo(() => tk.renderToSVG(page), [tk, page]);
  const [measures, setMeasures] = useState<number[]>([]);

  useLayoutEffect(() => {
    const systems = [...box.current!.querySelectorAll('g.system')];
    setMeasures(systems.map((s) => s.querySelectorAll('g.measure').length));
  }, [svg]);

  const match = useMemo(() => matchBars(columns, measures), [columns, measures]);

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
    <div ref={box} className="page score" style={{ width: display }} onPointerMove={over} onPointerLeave={() => onHover(null)}
      dangerouslySetInnerHTML={{ __html: svg }} />
  );
}
