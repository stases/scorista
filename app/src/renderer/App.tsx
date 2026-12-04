import { useCallback, useEffect, useMemo, useState } from 'react';
import type { Command, ScoristaApi } from '../shared/api';
import type { Bundle, LoadResult } from '../shared/bundle';
import { Inspector, StatusCounts } from './Inspector';
import type { Layers } from './Marks';
import {
  cellOf, display, firstCell, modelOf, neighbour, startShow, startThreshold, statusCounts, viewOf, type Direction,
  type Selection, type Show,
} from './model';
import { PageView } from './PageView';
import { Toolbar } from './Toolbar';

/** Page widths in CSS pixels that the zoom buttons and Cmd +/- step through; 900 is where a page opens. */
const ZOOM_STEPS = [560, 720, 900, 1200, 1600, 2200, 3000, 4000, 5500, 8000];
const DEFAULT_WIDTH = 900;
const THEME_KEY = 'scorista.theme';
const ARROWS: Record<string, Direction> = { ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'up', ArrowDown: 'down' };

const message = (error: unknown) => (error instanceof Error ? error.message : 'The bundle cannot be opened.');

export function App({ api }: { api: ScoristaApi }) {
  const [bundle, setBundle] = useState<Bundle | null>(null);
  // Before the first bundle: still loading (undefined), nothing to show (null), or why it failed.
  const [error, setError] = useState<string | null | undefined>(undefined);
  const [pageIndex, setPageIndex] = useState(0);
  const [selection, setSelection] = useState<Selection>(null);
  const [reveal, setReveal] = useState({});
  const [layers, setLayers] = useState<Layers>(
    { systems: false, staves: false, bars: true, barlines: false, text: false, symbols: true, positions: false },
  );
  const [width, setWidth] = useState(DEFAULT_WIDTH);
  const [dark, setDark] = useState(() => localStorage.getItem(THEME_KEY) === 'dark');
  // While Space is held, the page shows ink only.
  const [peek, setPeek] = useState(false);
  const [switches, setSwitches] = useState<Show>({ truth: true, prediction: false, compare: false });
  const [threshold, setThreshold] = useState(0.25);
  const [reference, setReference] = useState(false);

  const show = useCallback((result: LoadResult | null) => {
    if (result === null) {
      setError((e) => (e === undefined ? null : e));
      return;
    }
    if (!result.ok) {
      setError(`${result.folder}: ${result.error}`);
      return;
    }
    setBundle(result.bundle);
    setError(null);
    setPageIndex(0);
    setSwitches(startShow(result.bundle.layers));
    setThreshold(startThreshold(result.bundle.models?.scoreMin ?? 0));
    setReference(false);
    setSelection(firstCell(modelOf(result.bundle.pages[0])));
    document.title = result.bundle.title || 'Scorista';
  }, []);

  useEffect(() => {
    let current = true;
    api.initial().then(
      (result) => current && show(result),
      (e: unknown) => current && setError(message(e)),
    );
    const unsubscribe = api.onBundle(show);
    return () => {
      current = false;
      unsubscribe();
    };
  }, [api, show]);

  const page = bundle?.pages[pageIndex];
  const model = page && modelOf(page);
  const view = bundle ? viewOf(switches, bundle.layers) : 'none';
  const shown = useMemo(() => model && display(model, view, threshold), [model, view, threshold]);

  // A symbol that the view no longer shows gives way to its cell.
  useEffect(() => {
    if (!model || !shown || selection?.kind !== 'symbol' || shown.symbols.some((s) => s.id === selection.id)) return;
    const owner = model.symbol.get(selection.id)?.cell;
    setSelection(owner ? { kind: 'cell', id: owner } : null);
  }, [model, shown, selection]);

  const goToPage = (index: number) => {
    if (!bundle || index < 0 || index >= bundle.pages.length) return;
    setPageIndex(index);
    setSelection(firstCell(modelOf(bundle.pages[index])));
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
    else if (page) setWidth(page.width);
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
      const from = model && cellOf(model, selection);
      if (!direction || !model || !from) return;
      e.preventDefault();
      const next = neighbour(model, from.id, direction);
      if (next !== null) {
        setSelection({ kind: 'cell', id: next });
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
  }, [model, selection]);

  // A folder dropped on the window opens like File > Open Bundle.
  useEffect(() => {
    const over = (e: DragEvent) => e.preventDefault();
    const drop = (e: DragEvent) => {
      e.preventDefault();
      const file = e.dataTransfer?.files[0];
      if (file) api.openDroppedFolder(file);
    };
    window.addEventListener('dragover', over);
    window.addEventListener('drop', drop);
    return () => {
      window.removeEventListener('dragover', over);
      window.removeEventListener('drop', drop);
    };
  }, [api]);

  const inset = api.platform === 'darwin';
  const classes = ['sv', dark ? 't-dark' : 't-light', peek ? 'peek' : ''].join(' ');
  if (!bundle || !page || !model || !shown) {
    return (
      <div className={classes}>
        <div className={inset ? 'toolbar inset' : 'toolbar'} />
        {error !== undefined && (
          <div className="empty">
            {error && <div className="message">{error}</div>}
            {api.openBundle && <button className="tb open" onClick={api.openBundle}>Open Bundle…</button>}
          </div>
        )}
      </div>
    );
  }
  return (
    <div className={classes}>
      <Toolbar
        title={bundle.title}
        source={bundle.source}
        inset={inset}
        page={pageIndex}
        pages={bundle.pages.length}
        onPage={goToPage}
        layers={layers}
        onLayer={(key) => setLayers((l) => ({ ...l, [key]: !l[key] }))}
        zoomLabel={`${Math.round((100 * width) / page.width)}%`}
        onZoom={zoomStep}
        dark={dark}
        onTheme={() => setDark((d) => !d)}
        bundleLayers={bundle.layers}
        show={switches}
        onShow={(key) => setSwitches((v) => ({ ...v, [key]: !v[key] }))}
        threshold={bundle.models && { value: threshold, min: bundle.models.scoreMin }}
        onThreshold={setThreshold}
        hasReference={page.reference !== null}
        reference={reference}
        onReference={setReference}
      />
      <div className="body">
        <PageView model={model} layers={layers} shown={shown} reference={reference} width={width} onZoom={setWidth} selection={selection}
          onSelect={setSelection} reveal={reveal} />
        <Inspector model={model} layers={layers} shown={shown} selection={selection} onSelect={setSelection} />
      </div>
      <div className="status">
        <span>{page.width} × {page.height} px</span>
        <span>staff space {page.staffSpace.toFixed(1)} px</span>
        {view === 'compare'
          ? <StatusCounts counts={statusCounts(model, shown.symbols, threshold)} all />
          : <span>{shown.symbols.length} {view === 'prediction' ? 'predicted' : 'labels'}</span>}
        <span>{page.cells.length} cells</span>
        {bundle.models && switches.prediction && (
          <span>{[bundle.models.layout, bundle.models.reader].filter(Boolean).join(' · ')}</span>
        )}
        {bundle.version === 0 && <span>{bundle.layers[0] === 'truth' ? 'ground truth' : 'prediction'}</span>}
      </div>
    </div>
  );
}
