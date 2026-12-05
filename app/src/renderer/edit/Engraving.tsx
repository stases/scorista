// One bar engraved small by Verovio (LGPL-3.0, loaded only when the editor first shows a bar): the bar's notes and
// rests as the note panel lists them, in the clef the staff's last clef mark names, with every alteration printed as
// an accidental (the bar is engraved without its key signature).

import { useEffect, useState } from 'react';
import { anchor, cellXRange } from '../../shared/geometry';
import { divisionsFor, measureXml, scoreXml, type Clef } from '../../shared/notes';
import type { Event } from '../../shared/stage';
import type { PageIndex } from './hit';

type Toolkit = { setOptions(o: object): void; loadData(data: string): boolean; renderToSVG(page: number): string };

let toolkit: Promise<Toolkit> | null = null;

function load(): Promise<Toolkit> {
  toolkit ??= Promise.all([import('verovio/wasm'), import('verovio/esm')]).then(async ([wasm, esm]) => {
    const tk = new esm.VerovioToolkit(await wasm.default()) as unknown as Toolkit;
    tk.setOptions({
      scale: 34, adjustPageHeight: true, adjustPageWidth: true, breaks: 'none', header: 'none', footer: 'none',
      pageMarginTop: 30, pageMarginBottom: 30, pageMarginLeft: 30, pageMarginRight: 30, svgViewBox: true,
    });
    return tk;
  });
  return toolkit;
}

/** The clef in force for a cell: the last clef mark on its staff that starts before the cell ends; G2 if there is none. */
export function clefOf(p: PageIndex, cellId: string): Clef {
  const cell = p.layout.cell.get(cellId)!;
  const [, right] = cellXRange(p.layout, cell);
  let best: { x: number; cls: string; position: number | null } | null = null;
  for (const m of p.doc.symbols.marks) {
    if (m.staff !== cell.staff || !m.cls.startsWith('clef.') || anchor(m)[0] >= right) continue;
    if (!best || m.box[0] > best.x) best = { x: m.box[0], cls: m.cls, position: m.position };
  }
  if (!best) return { sign: 'G', line: 2, octave: 0 };
  const [, shape, variant] = best.cls.split('.');
  const sign = shape === 'f' ? 'F' : shape === 'c' ? 'C' : 'G';
  const line = best.position !== null ? best.position / 2 + 3 : sign === 'F' ? 4 : sign === 'C' ? 3 : 2;
  return { sign, line, octave: variant === '8vb' ? -1 : variant === '8va' ? 1 : 0 };
}

export function barXml(clef: Clef, events: Event[]): string {
  return scoreXml([{ id: 'P1', name: '', measures: [measureXml('1', { clef }, events, divisionsFor(events), true)] }]);
}

export function Engraving({ xml }: { xml: string | null }) {
  const [svg, setSvg] = useState<string | null>(null);
  useEffect(() => {
    let current = true;
    if (xml === null) {
      setSvg(null);
      return;
    }
    load().then((tk) => {
      if (!current) return;
      setSvg(tk.loadData(xml) ? tk.renderToSVG(1) : null);
    }, (e: unknown) => {
      console.error('Verovio', e);
      if (current) setSvg(null);
    });
    return () => {
      current = false;
    };
  }, [xml]);
  // Verovio's own drawing of data the app wrote; no text from elsewhere reaches it.
  return <div className="engraving" aria-hidden={svg === null} dangerouslySetInnerHTML={svg ? { __html: svg } : undefined} />;
}
