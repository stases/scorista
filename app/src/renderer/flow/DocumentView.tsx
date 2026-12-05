// A document: its pages in a strip (they appear as they are read), and for the selected page the scan next to what was
// read: the notes engraved, or the scan with the models' boxes. Bars the checks flag are tinted on the scan and
// counted in the strip. Export writes MusicXML (the engine's), or MIDI and a PDF from the engraving.

import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import type { Command, FlowApi, ScoristaApi } from '../../shared/api';
import { duration, engravedPages, scanColumns, type Column, type DocumentInfo, type EngineState, type ExportFormat, type Reading } from '../../shared/flow';
import type { ServiceResponse } from '../../shared/service';
import type { Box, Flag, Layout, Project, Symbols } from '../../shared/stage';
import { icon, PageStepper, ThemeButton } from '../Toolbar';
import { ScanView } from './ScanView';
import { Score, useEngraving } from './Score';
import { ExportSheet } from './Sheets';

interface PageData {
  layout: Layout;
  flags: Flag[];
  columns: Column[][];
}

interface Props {
  api: ScoristaApi;
  flow: FlowApi;
  doc: DocumentInfo;
  reading: Reading | null;
  engine: EngineState;
  /** Another document is being read: the engine opens this one when that ends. */
  othersReading: boolean;
  inset: boolean;
  dark: boolean;
  onTheme(): void;
  onBack(): void;
  banner: ReactNode;
}

const text = (r: ServiceResponse) => new TextDecoder().decode(r.body);
const message = (e: unknown) => (e instanceof Error ? e.message : String(e)).replace(/^Error invoking remote method '[^']+': (Error: )?/, '');

/** The engine's message of a refused request. */
function refusal(r: ServiceResponse): string {
  try {
    return JSON.parse(text(r)).error ?? `The engine answered ${r.status}.`;
  } catch {
    return `The engine answered ${r.status}.`;
  }
}

const ZOOMS = [0.6, 0.8, 1, 1.25, 1.6, 2, 2.5, 3];

export function DocumentView(p: Props) {
  const { flow, doc } = p;
  const [project, setProject] = useState<Project | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [pages, setPages] = useState<Map<string, PageData>>(new Map());
  const [images, setImages] = useState<Map<string, string>>(new Map());
  const [symbols, setSymbols] = useState<{ page: string; symbols: Symbols } | null>(null);
  const [selected, setSelected] = useState(0);
  const [view, setView] = useState<'notes' | 'boxes'>('notes');
  const [zoom, setZoom] = useState(1);
  const [xml, setXml] = useState<{ text: string | null; error: string | null }>({ text: null, error: null });
  const [hover, setHover] = useState<[number, number] | null>(null);
  const [exporting, setExporting] = useState<{ busy: boolean; error: string | null } | null>(null);
  const reading = p.reading && (p.reading.state === 'reading' || p.reading.state === 'stopping') ? p.reading : null;

  const get = useCallback(async (route: string) => {
    const r = await flow.get(doc.id, route);
    if (r.status !== 200) throw new Error(refusal(r));
    return r;
  }, [flow, doc.id]);
  const json = useCallback(async <T,>(route: string) => JSON.parse(text(await get(route))) as T, [get]);

  // The project, again whenever the reading has added pages or ended.
  const pagesRead = p.reading?.done ?? 0;
  const readingState = p.reading?.state;
  useEffect(() => {
    let current = true;
    json<Project>('/project').then((next) => {
      if (!current) return;
      setProject(next);
      setLoadError(null);
    }, (e: unknown) => current && setLoadError(message(e)));
    return () => {
      current = false;
    };
  }, [json, pagesRead, readingState, doc.pages, p.engine.state, p.othersReading]);

  // Layout and flags of every page, once.
  useEffect(() => {
    let current = true;
    for (const s of project?.pages ?? []) {
      if (pages.has(s.id)) continue;
      Promise.all([json<Layout>(`/pages/${s.id}/layout`), json<{ flags: Flag[] }>(`/pages/${s.id}/flags`).catch(() => ({ flags: [] }))])
        .then(([layout, flags]) => {
          if (current) setPages((old) => new Map(old).set(s.id, { layout, flags: flags.flags, columns: scanColumns(layout) }));
        }, (e: unknown) => current && setLoadError(message(e)));
    }
    return () => {
      current = false;
    };
  }, [project, json]);

  // The document's MusicXML, once the pages it is made of are known; again when pages are added.
  const count = project?.pages.length ?? 0;
  useEffect(() => {
    let current = true;
    if (!count) {
      setXml({ text: null, error: null });
      return;
    }
    get('/musicxml').then((r) => current && setXml({ text: text(r), error: null }),
      (e: unknown) => current && setXml({ text: null, error: message(e) }));
    return () => {
      current = false;
    };
  }, [get, count]);

  const engraving = useEngraving(xml.text);
  const summaries = project?.pages ?? [];
  const pageId = summaries[Math.min(selected, summaries.length - 1)]?.id;
  const summary = summaries.find((s) => s.id === pageId);
  const data = pageId ? pages.get(pageId) : undefined;

  const urls = useRef<string[]>([]);
  const loadImage = useCallback((id: string) => {
    if (images.has(id)) return;
    setImages((old) => new Map(old).set(id, ''));
    get(`/pages/${id}/image`).then((r) => {
      const url = URL.createObjectURL(new Blob([r.body], { type: r.type || 'image/png' }));
      urls.current.push(url);
      setImages((old) => new Map(old).set(id, url));
    }, () => setImages((old) => {
      const next = new Map(old);
      next.delete(id);
      return next;
    }));
  }, [get, images]);
  useEffect(() => () => urls.current.forEach((url) => URL.revokeObjectURL(url)), []);
  useEffect(() => {
    if (pageId) loadImage(pageId);
  }, [pageId, loadImage]);

  // The marks of the page shown, for the Boxes view.
  useEffect(() => {
    let current = true;
    if (view !== 'boxes' || !pageId || symbols?.page === pageId) return;
    json<Symbols>(`/pages/${pageId}/symbols`).then((s) => current && setSymbols({ page: pageId, symbols: s }), () => {});
    return () => {
      current = false;
    };
  }, [view, pageId, symbols, json]);

  const flagged = useMemo(() => new Set((data?.flags ?? []).flatMap((f) => (f.cell ? [f.cell] : []))), [data]);
  const ready = summaries.every((s) => pages.has(s.id));
  const engravedPage = useMemo(() => {
    if (!ready || !engraving || 'error' in engraving) return null;
    const bars = summaries.map((s) => pages.get(s.id)!.columns.flat().reduce((n, c) => n + c.count, 0));
    return engravedPages(bars, engraving.pages)[Math.min(selected, summaries.length - 1)];
  }, [ready, engraving, summaries, pages, selected]);

  const goTo = useCallback((i: number) => {
    setSelected(Math.max(0, Math.min(i, summaries.length - 1)));
    setHover(null);
  }, [summaries.length]);

  const doExport = useCallback(async (format: ExportFormat) => {
    setExporting({ busy: true, error: null });
    try {
      let payload: string | string[] | undefined;
      if (format === 'midi' || format === 'pdf') {
        if (!engraving || 'error' in engraving) throw new Error('The notes are not engraved.');
        payload = format === 'midi' ? engraving.tk.renderToMIDI()
          : Array.from({ length: engraving.pages }, (_, i) => engraving.tk.renderToSVG(i + 1));
      }
      const r = await flow.export(doc.id, format, payload);
      if (r.error) setExporting({ busy: false, error: r.error });
      else if (r.ok) setExporting(null);
      else setExporting({ busy: false, error: null });
    } catch (e) {
      setExporting({ busy: false, error: message(e) });
    }
  }, [engraving, flow, doc.id]);

  useEffect(() => p.api.onCommand((command: Command) => {
    if (command === 'export') setExporting({ busy: false, error: null });
    else if (command === 'show-notes') setView('notes');
    else if (command === 'show-boxes') setView('boxes');
    else if (command === 'zoom-in') setZoom((z) => ZOOMS.find((x) => x > z + 0.01) ?? z);
    else if (command === 'zoom-out') setZoom((z) => [...ZOOMS].reverse().find((x) => x < z - 0.01) ?? z);
    else if (command === 'zoom-actual') setZoom(1);
  }), [p.api]);

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey || (e.target as HTMLElement).closest?.('input, textarea, [role=dialog]')) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowRight' || e.key === 'PageDown') goTo(selected + 1);
      else if (e.key === 'ArrowUp' || e.key === 'ArrowLeft' || e.key === 'PageUp') goTo(selected - 1);
      else return;
      e.preventDefault();
    };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, [goTo, selected]);

  // The bar under the pointer, as a box on the scan.
  const hoverBox: Box | null = hover && data ? data.columns[hover[0]]?.[hover[1]]?.box ?? null : null;
  const hoverPad = useMemo(() => {
    if (!hoverBox || !data) return null;
    const st = data.layout.systems.flatMap((s) => s.staves)[0];
    const pad = (st?.staff_space ?? 10) * 1.2;
    return [hoverBox[0], hoverBox[1] - pad, hoverBox[2], hoverBox[3] + pad] as Box;
  }, [hoverBox, data]);
  const columnOfCell = useMemo(() => {
    const out = new Map<string, [number, number]>();
    data?.columns.forEach((sys, s) => sys.forEach((c, j) => c.cells.forEach((id) => out.set(id, [s, j]))));
    return out;
  }, [data]);

  const panes = usePanes();
  const display = Math.max(200, Math.round(panes.width * zoom));
  const noStaves = data && data.layout.systems.length === 0;

  let reader: ReactNode;
  if (!summary || !data) reader = null;
  else if (noStaves) reader = <Note>No staves found on this page</Note>;
  else if (view === 'boxes') {
    reader = (
      <ScanView image={images.get(summary.id) || null} width={summary.width} height={summary.height} display={display} layout={data.layout}
        symbols={symbols?.page === summary.id ? symbols.symbols : null} flaggedCells={flagged} hover={hoverPad} dark={p.dark}
        onHover={(cell) => setHover(cell ? columnOfCell.get(cell) ?? null : null)} />
    );
  } else if (xml.error) reader = <Note detail={xml.error}>The notes cannot be shown</Note>;
  else if (engraving && 'error' in engraving) reader = <Note detail={engraving.error}>The notes cannot be shown</Note>;
  else if (!engraving || !ready) reader = <Note muted>Engraving</Note>;
  else if (engravedPage === null) reader = <Note>The engraved pages do not line up with the scan</Note>;
  else {
    reader = <Score tk={engraving.tk} page={engravedPage} columns={data.columns} display={display} hover={hover} onHover={setHover} />;
  }

  const errors = p.reading?.errors ?? [];
  return (
    <>
      <div className={p.inset ? 'toolbar inset' : 'toolbar'}>
        <button className="tb back" aria-label="Documents" title="Documents" onClick={p.onBack}>
          <svg {...icon} width="14" height="14" viewBox="0 0 14 14" strokeWidth="1.6"><path d="M9 2.5 4.5 7 9 11.5" /></svg>
        </button>
        <div className="title"><span className="name" title={doc.name}>{doc.name}</span></div>
        {summaries.length > 0 && <PageStepper page={Math.min(selected, summaries.length - 1)} pages={summaries.length} onPage={goTo} />}
        <div className="spacer" />
        <div className="segmented" role="group" aria-label="Reading">
          <button className="seg" aria-pressed={view === 'notes'} onClick={() => setView('notes')}>Notes</button>
          <button className="seg" aria-pressed={view === 'boxes'} onClick={() => setView('boxes')}>Boxes</button>
        </div>
        <button className="tb text" disabled={!count} onClick={() => setExporting({ busy: false, error: null })}>Export…</button>
        <ThemeButton dark={p.dark} onTheme={p.onTheme} />
      </div>
      {p.banner}
      <div className="body doc">
        <aside className="strip">
          {reading && <Progress reading={reading} onStop={() => void flow.stop(doc.id)} />}
          {summaries.map((s, i) => {
            const d = pages.get(s.id);
            const bars = d ? new Set(d.flags.flatMap((f) => (f.cell ? [f.cell] : []))).size : 0;
            return (
              <Thumb key={s.id} index={i} selected={i === selected} image={images.get(s.id) || null} onVisible={() => loadImage(s.id)}
                ratio={s.height / s.width} flagged={bars} empty={!!d && d.layout.systems.length === 0} onClick={() => goTo(i)} />
            );
          })}
          {reading && Array.from({ length: Math.max(0, reading.before + reading.total - summaries.length) }, (_, i) => (
            <div key={`waiting-${i}`} className="thumb waiting">
              <div className="paper" style={{ aspectRatio: '1 / 1.414' }} />
              <span className="number">{summaries.length + i + 1}</span>
            </div>
          ))}
          {summaries.length > 0 && errors.map((e, i) => (
            <div key={i} className="file-error"><span className="flagged">{e.file} cannot be read</span><span className="muted">{e.message}</span></div>
          ))}
        </aside>
        {summary ? (
          <div className="panes">
            <Pane sync={panes.sync} side={0}>
              {data && (
                <ScanView image={images.get(summary.id) || null} width={summary.width} height={summary.height} display={display} layout={data.layout}
                  symbols={null} flaggedCells={flagged} hover={hoverPad} dark={p.dark}
                  onHover={(cell) => setHover(cell ? columnOfCell.get(cell) ?? null : null)} />
              )}
            </Pane>
            <Pane sync={panes.sync} side={1}>{reader}</Pane>
          </div>
        ) : (
          <div className="empty">
            {reading ? <div className="message">Reading</div>
              : errors.length ? (
                <div className="file-errors">
                  {errors.map((e, i) => (
                    <Note key={i} detail={e.message}>{e.file} cannot be read</Note>
                  ))}
                </div>
              )
              : loadError ? <div className="message flagged">{loadError}</div>
              : <div className="message">No pages</div>}
          </div>
        )}
      </div>
      {exporting && (
        <ExportSheet busy={exporting.busy} error={exporting.error} engraved={!!engraving && !('error' in engraving)}
          onExport={(f) => void doExport(f)} onClose={() => setExporting(null)} />
      )}
    </>
  );
}

function Note({ children, detail, muted }: { children: ReactNode; detail?: string; muted?: boolean }) {
  return (
    <div className={muted ? 'pane-note muted' : 'pane-note'}>
      <div>{children}</div>
      {detail && <div className="muted detail">{detail}</div>}
    </div>
  );
}

function Progress({ reading, onStop }: { reading: Reading; onStop(): void }) {
  const page = Math.min(reading.done + 1, Math.max(reading.total, 1));
  const share = reading.total ? reading.done / reading.total : 0;
  return (
    <div className="progress" role="status">
      <div className="progress-text">
        <span>{reading.state === 'stopping' ? 'Stopping' : `Page ${page} of ${reading.total}`}</span>
        {reading.secondsLeft !== null && reading.secondsLeft > 0 && <span className="muted">{duration(reading.secondsLeft)} left</span>}
      </div>
      <div className="bar"><div style={{ width: `${Math.round(share * 100)}%` }} /></div>
      <button className="tb text small" disabled={reading.state === 'stopping'} onClick={onStop}>Stop</button>
    </div>
  );
}

function Thumb(p: { index: number; selected: boolean; image: string | null; ratio: number; flagged: number; empty: boolean; onVisible(): void; onClick(): void }) {
  const ref = useRef<HTMLButtonElement>(null);
  const { onVisible } = p;
  useEffect(() => {
    const observer = new IntersectionObserver((entries) => entries.some((e) => e.isIntersecting) && onVisible());
    observer.observe(ref.current!);
    return () => observer.disconnect();
  }, [onVisible]);
  return (
    <button ref={ref} className="thumb" aria-pressed={p.selected} aria-label={`Page ${p.index + 1}`} onClick={p.onClick}>
      <div className="paper" style={{ aspectRatio: `1 / ${p.ratio}` }}>
        {p.image && <img src={p.image} alt="" draggable={false} />}
      </div>
      <span className="number">
        <span>{p.empty ? `${p.index + 1} · No staves` : p.index + 1}</span>
        {p.flagged > 0 && (
          <span className="flags" title={`${p.flagged} flagged ${p.flagged === 1 ? 'bar' : 'bars'}`}>
            <span className="tint" aria-hidden="true" />{p.flagged}
          </span>
        )}
      </span>
    </button>
  );
}

/** The two panes: their common page width (the first pane's inner width, without its scroll bar and margins), and
 * scrolling kept in step. */
function usePanes() {
  const [width, setWidth] = useState(600);
  const panes = useRef<(HTMLDivElement | null)[]>([null, null]);
  const observer = useRef<ResizeObserver | null>(null);
  const following = useRef(false);
  const sync = useMemo(() => ({
    register: (side: number, el: HTMLDivElement | null) => {
      panes.current[side] = el;
      if (side !== 0) return;
      observer.current?.disconnect();
      if (!el) return;
      observer.current = new ResizeObserver(() => setWidth(el.clientWidth - 2 * 24));
      observer.current.observe(el);
    },
    scrolled: (side: number) => {
      if (following.current) {
        following.current = false;
        return;
      }
      const from = panes.current[side], to = panes.current[1 - side];
      if (!from || !to) return;
      const share = from.scrollTop / Math.max(1, from.scrollHeight - from.clientHeight);
      following.current = true;
      to.scrollTop = share * Math.max(0, to.scrollHeight - to.clientHeight);
    },
  }), []);
  return { width, sync };
}

function Pane({ sync, side, children }: { sync: ReturnType<typeof usePanes>['sync']; side: number; children: ReactNode }) {
  return (
    <div className="pane" ref={useCallback((el: HTMLDivElement | null) => sync.register(side, el), [sync, side])} onScroll={() => sync.scrolled(side)}>
      <div className="pane-inner">{children}</div>
    </div>
  );
}
