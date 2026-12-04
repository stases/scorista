import { useCallback, useEffect, useMemo, useState } from 'react';
import type { Command, ScoristaApi } from '../shared/api';
import type { Bundle, LoadResult } from '../shared/bundle';
import { Inspector } from './Inspector';
import type { Layers } from './Marks';
import { buildModel, neighbour, sourceFile, type Direction } from './model';
import { PageView, ZOOM_MAX, ZOOM_MIN } from './PageView';
import { Toolbar } from './Toolbar';

/** Page widths in CSS pixels that the zoom buttons and Cmd +/- step through; 900 is where a page opens. */
const ZOOM_STEPS = [560, 720, 900, 1200, 1600, 2200, 3000, 4000, 5500, 8000];
const DEFAULT_WIDTH = 900;
const THEME_KEY = 'scorista.theme';
const ARROWS: Record<string, Direction> = { ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'up', ArrowDown: 'down' };

interface Selection {
  cell: string | null;
  symbol: string | null;
}

function firstCell(bundle: Bundle, index: number): Selection {
  const staves = buildModel(bundle.pages[index]).staves;
  return { cell: staves[0]?.[0]?.[0] ?? null, symbol: null };
}

export function App({ api }: { api: ScoristaApi }) {
  const [bundle, setBundle] = useState<Bundle | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pageIndex, setPageIndex] = useState(0);
  const [selection, setSelection] = useState<Selection>({ cell: null, symbol: null });
  const [reveal, setReveal] = useState({});
  const [layers, setLayers] = useState<Layers>({ systems: false, bars: true, symbols: true, positions: false });
  const [width, setWidth] = useState(DEFAULT_WIDTH);
  const [dark, setDark] = useState(() => localStorage.getItem(THEME_KEY) === 'dark');
  // While Space is held, the page shows ink only.
  const [peek, setPeek] = useState(false);

  const show = useCallback((result: LoadResult) => {
    if (!result.ok) {
      setError(`${result.folder}: ${result.error}`);
      return;
    }
    setBundle(result.bundle);
    setError(null);
    setPageIndex(0);
    setSelection(firstCell(result.bundle, 0));
    document.title = result.bundle.title || 'Scorista';
  }, []);

  useEffect(() => {
    void api.initial().then(show);
    return api.onBundle(show);
  }, [api, show]);

  const page = bundle?.pages[pageIndex];
  const model = useMemo(() => page && buildModel(page), [page]);

  const goToPage = (index: number) => {
    if (!bundle || index < 0 || index >= bundle.pages.length) return;
    setPageIndex(index);
    setSelection(firstCell(bundle, index));
  };

  const zoomStep = useCallback((step: 1 | -1) => {
    setWidth((w) => {
      const next = step > 0 ? ZOOM_STEPS.find((z) => z > w * 1.01) : [...ZOOM_STEPS].reverse().find((z) => z < w * 0.99);
      return next ?? w;
    });
  }, []);

  useEffect(() => api.onCommand((command: Command) => {
    if (command === 'zoom-in') zoomStep(1);
    else if (command === 'zoom-out') zoomStep(-1);
    else if (page) setWidth(Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, page.width)));
  }), [api, zoomStep, page]);

  useEffect(() => {
    localStorage.setItem(THEME_KEY, dark ? 'dark' : 'light');
  }, [dark]);

  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === ' ') {
        // Also keeps Space from pressing a focused button.
        e.preventDefault();
        setPeek(true);
        return;
      }
      const direction = ARROWS[e.key];
      if (!direction || !model || selection.cell === null) return;
      e.preventDefault();
      const next = neighbour(model, selection.cell, direction);
      if (next !== null) {
        setSelection({ cell: next, symbol: null });
        setReveal({});
      }
    };
    const up = (e: KeyboardEvent) => {
      if (e.key !== ' ') return;
      e.preventDefault();
      setPeek(false);
    };
    const blur = () => setPeek(false);
    window.addEventListener('keydown', down);
    window.addEventListener('keyup', up);
    window.addEventListener('blur', blur);
    return () => {
      window.removeEventListener('keydown', down);
      window.removeEventListener('keyup', up);
      window.removeEventListener('blur', blur);
    };
  }, [model, selection.cell]);

  // A folder dropped on the window opens like File > Open Bundle.
  useEffect(() => {
    const over = (e: DragEvent) => e.preventDefault();
    const drop = (e: DragEvent) => {
      e.preventDefault();
      const file = e.dataTransfer?.files[0];
      const path = file && api.pathForFile(file);
      if (path) api.openFolder(path);
    };
    window.addEventListener('dragover', over);
    window.addEventListener('drop', drop);
    return () => {
      window.removeEventListener('dragover', over);
      window.removeEventListener('drop', drop);
    };
  }, [api]);

  const classes = ['sv', dark ? 't-dark' : 't-light', peek ? 'peek' : ''].join(' ');
  if (!bundle || !page || !model) {
    return (
      <div className={classes}>
        <div className="message">{error}</div>
      </div>
    );
  }
  return (
    <div className={classes}>
      <Toolbar
        title={bundle.title}
        file={sourceFile(bundle.source)}
        inset={api.platform === 'darwin'}
        page={pageIndex}
        pages={bundle.pages.length}
        onPage={goToPage}
        layers={layers}
        onLayer={(key) => setLayers((l) => ({ ...l, [key]: !l[key] }))}
        zoomLabel={`${Math.round((100 * width) / page.width)}%`}
        onZoom={zoomStep}
        dark={dark}
        onTheme={() => setDark((d) => !d)}
      />
      <div className="body">
        <PageView
          page={page}
          model={model}
          layers={layers}
          width={width}
          onZoom={setWidth}
          cell={selection.cell}
          symbol={selection.symbol}
          onSelect={(cell, symbol) => setSelection({ cell, symbol })}
          reveal={reveal}
        />
        <Inspector
          page={page}
          model={model}
          layers={layers}
          cell={selection.cell}
          symbol={selection.symbol}
          onSelectSymbol={(symbol) => setSelection((s) => ({ ...s, symbol }))}
        />
      </div>
      <div className="status">
        <span>{page.width} × {page.height} px</span>
        <span>staff space {page.staffSpace.toFixed(1)} px</span>
        <span>{page.symbols.length} labels</span>
        <span>{page.cells.length} cells</span>
        {bundle.kind && <span>{bundle.kind.replace(/-/g, ' ')}</span>}
      </div>
    </div>
  );
}
