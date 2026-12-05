// One bar engraved small by Verovio (LGPL-3.0, loaded only when the editor first shows a bar), from the MusicXML of
// the bar as the note panel reads it (bar.ts).

import { useEffect, useState } from 'react';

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
