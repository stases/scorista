import { useCallback, useEffect, useMemo, useState } from 'react';
import type { Command, Mode, ScoristaApi } from '../shared/api';
import type { Bundle, LoadResult } from '../shared/bundle';
import { Inspector, StatusCounts } from './Inspector';
import type { Layers } from './Marks';
import {
  cellOf, display, firstCell, modelOf, neighbour, startShow, startThreshold, statusCounts, viewOf, type Direction,
  type Selection, type Show,
} from './model';
import { PageView } from './PageView';
import { EditApp } from './edit/EditApp';
import { Flow } from './flow/Flow';
import { DEFAULT_SERVICE } from '../shared/service';
import { Toolbar } from './Toolbar';
import { DEFAULT_WIDTH, nextZoom } from './useDesk';


const THEME_KEY = 'scorista.theme';
const ARROWS: Record<string, Direction> = { ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'up', ArrowDown: 'down' };

const message = (error: unknown) => (error instanceof Error ? error.message : 'The bundle cannot be opened.');

const SERVICE_KEY = 'scorista.service';

/**
 * The simple flow (files in, preview, export) by default; the viewer of bundles and the editor of a project of the
 * service from the menu. All in the same theme.
 */
export function App({ api }: { api: ScoristaApi }) {
  const query = new URLSearchParams(location.search);
  const [mode, setMode] = useState<Mode>(() => (query.has('service') ? 'edit' : api.flow ? 'flow' : 'view'));
  const [service, setService] = useState(() => query.get('service') ?? localStorage.getItem(SERVICE_KEY) ?? DEFAULT_SERVICE);
  const [dark, setDark] = useState(() => localStorage.getItem(THEME_KEY) === 'dark');
  // Every request to connect counts, also one to the same address.
  const [attempt, setAttempt] = useState(0);
  // Check for Updates was chosen; its sheet is part of the flow.
  const [updates, setUpdates] = useState(false);

  useEffect(() => {
    localStorage.setItem(THEME_KEY, dark ? 'dark' : 'light');
  }, [dark]);
  useEffect(() => api.setMode?.(mode), [api, mode]);
  useEffect(() => api.onCommand((command) => {
    if (command === 'edit-mode') setMode('edit');
    else if (command === 'bundle-viewer') setMode('view');
    else if (command === 'documents' && api.flow) setMode('flow');
    else if (command === 'updates' && api.flow) {
      setMode('flow');
      setUpdates(true);
    }
  }), [api]);
  const theme = { dark, onTheme: () => setDark((d) => !d) };
  if (mode === 'flow' && api.flow) return <Flow api={api} flow={api.flow} {...theme} updates={updates} onUpdatesClose={() => setUpdates(false)} />;
  if (mode === 'edit') {
    return (
      <EditApp api={api} {...theme} onView={() => setMode('view')} service={service} attempt={attempt} onService={(address) => {
        localStorage.setItem(SERVICE_KEY, address);
        setService(address);
        setAttempt((n) => n + 1);
      }} />
    );
  }
  return <Viewer api={api} {...theme} />;
}

function Viewer({ api, dark, onTheme }: { api: ScoristaApi; dark: boolean; onTheme(): void }) {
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

  const zoomStep = useCallback((step: 1 | -1) => setWidth((w) => nextZoom(w, step)), []);

  useEffect(() => api.onCommand((command: Command) => {
    if (command === 'zoom-in') zoomStep(1);
    else if (command === 'zoom-out') zoomStep(-1);
    else if (command === 'zoom-actual' && page) setWidth(page.width);
  }), [api, zoomStep, page]);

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
        onTheme={onTheme}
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
