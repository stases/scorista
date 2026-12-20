// A document: its pages in a strip (they appear as they are read), and for the selected page the scan next to what was
// read: the notes engraved, or the scan with the models' boxes. The staves of bars whose rhythm does not add up are tinted
// on the scan and
// counted in the strip. Export writes MusicXML (the engine's), or MIDI and a PDF from the engraving.

import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import type { Command, FlowApi, ScoristaApi } from '../../shared/api';
import { active, cellsToCheck, duration, engravedPages, hasReading, partsToCheck, plainError, scanColumns, type Column, type DocumentInfo, type EngineState, type ExportFormat, type Reading } from '../../shared/flow';
import type { ServiceResponse } from '../../shared/service';
import type { Box, Flag, Layout, Project, ScoreFlag, Symbols } from '../../shared/stage';
import { icon, PageStepper, ThemeButton } from '../Toolbar';
import { cellBox, indexLayout } from '../../shared/geometry';
import { ScanView } from './ScanView';
import { Score, useEngraving, type CheckPlace } from './Score';
import { Editor } from '../editor/Editor';
import { makeEditorClient } from '../editor/client';
import { InstrumentSettings } from '../editor/Settings';
import type { DocumentModel } from '../../shared/editor';
import { EditorExport, exportScore } from '../editor/Export';
import { shownNotices } from '../editor/names';
import { ExportSheet } from './Sheets';

interface PageData {
  layout: Layout;
  columns: Column[][];
  /** Cells (one staff in one bar) to check: those whose rhythm the checks find wrong (CHECK_KINDS). */
  checks: Map<string, string>;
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

/** The layout of a page that has none: no systems, cells or text. */
const emptyLayout = (page: string): Layout => ({
  format: 'scorista-layout', version: 1, page, kind: 'prediction', producer: { kind: 'model', name: '', version: '' }, edited_by: [],
  systems: [], cells: [], text_blocks: [],
});

const ZOOMS = [0.6, 0.8, 1, 1.25, 1.6, 2, 2.5, 3];

interface PreviewPosition { page: number; view: 'notes' | 'boxes'; zoom: number }

export function DocumentView(p: Props) {
  const position = useRef<PreviewPosition>({ page: 0, view: 'notes', zoom: 1 });
  const [review, setReview] = useState<{ pages:Project['pages']; instruments:boolean } | null>(null);
  const client = useMemo(() => makeEditorClient(p.flow,p.doc.id),[p.flow,p.doc.id]);
  const [settings,setSettings] = useState(false);
  const [version,setVersion] = useState(0);
  const [skipped,setSkipped] = useState(() => sessionStorage.getItem('instrument-skip/'+p.doc.id) === 'yes');
  const skip = (value: boolean) => {
    setSkipped(value);
    if (value) sessionStorage.setItem('instrument-skip/'+p.doc.id,'yes');
    else sessionStorage.removeItem('instrument-skip/'+p.doc.id);
  };
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === ',' && p.flow.editor && !active(p.reading) &&
        !document.querySelector('[role=dialog]')) { e.preventDefault(); setSettings(true); }
    };
    window.addEventListener('keydown',key); return () => window.removeEventListener('keydown',key);
  },[p.flow,p.reading]);
  return <><div className="document-content" inert={settings}>
    {review && !active(p.reading) ? <Editor api={p.api} flow={p.flow} document={p.doc.id} title={p.doc.name} pages={review.pages} instruments={review.instruments}
      dark={p.dark} onTheme={p.onTheme} onBack={() => setReview(null)} skipped={skipped} onSkip={() => skip(true)} settingsVersion={version} /> :
      <Preview {...p} initial={position.current} skippedInstruments={skipped} onSkip={() => skip(true)} settingsVersion={version}
        onReview={(pages,at,answer) => { if (answer) skip(false); position.current = at; setReview({ pages, instruments:!!answer }); }} />}
    </div>{settings && <InstrumentSettings client={client} onChange={() => { skip(false); setVersion((v) => v+1); }} onClose={() => setSettings(false)} />}</>;
}

function Preview(p: Props & { initial: PreviewPosition; skippedInstruments: boolean; onSkip(): void; settingsVersion: number;
  onReview(pages: Project['pages'], at: PreviewPosition, answer?: boolean): void }) {
  const { flow, doc } = p;
  const [project, setProject] = useState<Project | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [pages, setPages] = useState<Map<string, PageData>>(new Map());
  const [images, setImages] = useState<Map<string, string>>(new Map());
  const [symbols, setSymbols] = useState<{ page: string; symbols: Symbols } | null>(null);
  const [selected, setSelected] = useState(p.initial.page);
  const [view, setView] = useState(p.initial.view);
  const [zoom, setZoom] = useState(p.initial.zoom);
  const [xml, setXml] = useState<{ text: string | null; error: string | null }>({ text: null, error: null });
  const [scoreFlags, setScoreFlags] = useState<ScoreFlag[] | null>(null);
  const [hover, setHover] = useState<[number, number] | null>(null);
  const [exporting, setExporting] = useState<{ busy: boolean; error: string | null } | null>(null);
  const reading = active(p.reading) ? p.reading : null;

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
      // A page without music or not read has no flags, and may have no layout.
      const read = hasReading(s);
      Promise.all([
        read ? json<Layout>(`/pages/${s.id}/layout`) : json<Layout>(`/pages/${s.id}/layout`).catch(() => emptyLayout(s.page)),
        read ? json<{ flags: Flag[] }>(`/pages/${s.id}/flags`).catch(() => ({ flags: [] })) : { flags: [] },
      ])
        .then(([layout, flags]) => {
          if (!current) return;
          const columns = read ? scanColumns(layout) : [];
          setPages((old) => new Map(old).set(s.id, { layout, columns, checks: cellsToCheck(flags.flags) }));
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
    // The stitcher's doubts about the whole score come with the MusicXML just made.
    get('/musicxml').then((r) => {
      if (!current) return;
      setXml({ text: text(r), error: null });
      json<Project>('/project').then((next) => current && setScoreFlags(next.score_flags ?? null), () => undefined);
    }, (e: unknown) => current && setXml({ text: null, error: message(e) }));
    return () => {
      current = false;
    };
  }, [get, json, count]);

  const engraving = useEngraving(xml.text);
  const summaries = project?.pages ?? [];
  const hasScore = !reading && summaries.some(hasReading);
  const editorClient = useMemo(() => makeEditorClient(flow,doc.id),[flow,doc.id]);
  const [editorDoc,setEditorDoc] = useState<DocumentModel | null>(null);
  useEffect(() => {
    let current = true;
    setEditorDoc(null);
    if (flow.editor && hasScore) editorClient.document().then((model) => current && setEditorDoc(model), () => {});
    return () => { current = false; };
  },[flow,editorClient,hasScore,p.settingsVersion,count,p.engine.state,p.othersReading]);
  // Warnings about the whole score (a transposition, the parts): once for the document, not on every bar.
  const notices = useMemo(() => shownNotices(editorDoc?.notices), [editorDoc]);
  const pageId = summaries[Math.min(selected, summaries.length - 1)]?.id;
  const summary = summaries.find((s) => s.id === pageId);
  const data = pageId ? pages.get(pageId) : undefined;

  const urls = useRef<string[]>([]);
  /** A page's image once it has come (a failed one is not asked for again). */
  const imageOf = (id: string) => (images.get(id)?.startsWith('blob:') ? images.get(id)! : null);
  const loadImage = useCallback((id: string) => {
    if (images.has(id)) return;
    setImages((old) => new Map(old).set(id, ''));
    get(`/pages/${id}/image`).then((r) => {
      const url = URL.createObjectURL(new Blob([r.body], { type: r.type || 'image/png' }));
      urls.current.push(url);
      setImages((old) => new Map(old).set(id, url));
    }, () => setImages((old) => new Map(old).set(id, 'failed')));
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

  // The cells to check: boxes on the scan a little above and below the staff, and their place on the engraving (the
  // bar's column and the staff's place in its system).
  const { checkBoxes, checkPlaces } = useMemo(() => {
    if (!data) return { checkBoxes: [] as Box[], checkPlaces: [] as CheckPlace[] };
    const index = indexLayout(data.layout);
    const column = new Map<string, [number, number]>();
    data.columns.forEach((sys, s) => sys.forEach((c, j) => c.cells.forEach((id) => column.set(id, [s, j]))));
    const boxes: Box[] = [], places: CheckPlace[] = [];
    for (const id of data.checks.keys()) {
      const cell = index.cell.get(id);
      if (!cell) continue;
      const staff = index.staff.get(cell.staff)!;
      const b = cellBox(index, cell), pad = staff.staff_space * 0.75;
      boxes.push([b[0], b[1] - pad, b[2], b[3] + pad]);
      const at = column.get(id);
      const system = index.systemOfStaff.get(cell.staff)!;
      if (at) places.push({ column: `${at[0]}:${at[1]}`, staff: system.staves.findIndex((st) => st.id === cell.staff) });
    }
    return { checkBoxes: boxes, checkPlaces: places };
  }, [data]);
  const ready = summaries.every((s) => pages.has(s.id));
  const engravedPage = useMemo(() => {
    if (!ready || !engraving || 'error' in engraving) return null;
    const bars = summaries.map((s) => (hasReading(s) ? pages.get(s.id)!.columns.flat().reduce((n, c) => n + c.count, 0) : 0));
    return engravedPages(bars, engraving.pages)[Math.min(selected, summaries.length - 1)];
  }, [ready, engraving, summaries, pages, selected]);

  // While reading, the counter counts the pages there will be; the arrows step through those read.
  const totalPages = reading ? Math.max(summaries.length, reading.before + reading.total) : summaries.length;
  const goTo = useCallback((i: number) => {
    setSelected(Math.max(0, Math.min(i, summaries.length - 1)));
    setHover(null);
  }, [summaries.length]);

  const doExport = useCallback(async (format: ExportFormat) => {
    setExporting({ busy: true, error: null });
    try {
      const r = await exportScore(flow, doc.id, format, engraving);
      if (r.error) setExporting({ busy: false, error: r.error });
      else if (r.ok) setExporting(null);
      else setExporting({ busy: false, error: null });
    } catch (e) {
      setExporting({ busy: false, error: message(e) });
    }
  }, [engraving, flow, doc.id]);

  useEffect(() => p.api.onCommand((command: Command) => {
    if (command === 'export' && exportable.current) setExporting({ busy: false, error: null });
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

  const exportable = useRef(false);
  exportable.current = count > 0 && !reading;
  const panes = usePanes();
  const display = Math.max(200, Math.round(panes.width * zoom));
  const k = summary ? display / summary.width : 1;
  const noStaves = data && data.layout.systems.length === 0;
  const skipped = summaries.filter((s) => !hasReading(s)).length;
  const parts = useMemo(() => partsToCheck(scoreFlags, xml.text), [scoreFlags, xml.text]);
  const [hoverCell, setHoverCell] = useState<string | null>(null);
  const onScanHover = (cell: string | null) => {
    setHoverCell(cell);
    setHover(cell ? columnOfCell.get(cell) ?? null : null);
  };
  const hoverTitle = hoverCell ? data?.checks.get(hoverCell) : undefined;

  let reader: ReactNode;
  if (!summary || !data) reader = null;
  else if (summary.state === 'no_music') reader = <Note>No music on this page</Note>;
  else if (summary.state === 'not_read') reader = <Note title={summary.reason ?? undefined}>This page could not be read</Note>;
  else if (noStaves) reader = <Note>No music on this page</Note>;
  else if (view === 'boxes') {
    reader = (
      <ScanView image={imageOf(summary.id)} width={summary.width} height={summary.height} display={display} layout={data.layout}
        symbols={symbols?.page === summary.id ? symbols.symbols : null} checks={checkBoxes} hover={hoverPad} dark={p.dark}
        title={hoverTitle} onHover={onScanHover} />
    );
  } else if (xml.error) reader = <Note>The notes cannot be shown</Note>;
  else if (engraving && 'error' in engraving) reader = <Note>The notes cannot be shown</Note>;
  else if (!engraving || !ready) reader = <Note muted>Preparing notes</Note>;
  else if (engravedPage === null) reader = <Note>The engraved pages do not line up with the scan</Note>;
  else {
    reader = (
      <Score tk={engraving.tk} page={engravedPage} columns={data.columns} display={display} height={summary.height * k} k={k}
        checks={checkPlaces} hover={hover} onHover={setHover} />
    );
  }

  const errors = p.reading?.errors ?? [];
  if (!summaries.length && !reading && errors.length) {
    // Nothing was read: what went wrong, and a way on.
    return (
      <>
        <div className={p.inset ? 'toolbar inset' : 'toolbar'}>
          <BackButton onBack={p.onBack} />
          <div className="title"><span className="name" title={doc.name}>{doc.name}</span></div>
          <div className="spacer" />
          <ThemeButton dark={p.dark} onTheme={p.onTheme} />
        </div>
        {p.banner}
        <div className="empty">
          <div className="file-errors">
            {errors.map((e, i) => <Note key={i} detail={plainError(e.message)}>{e.file} cannot be read</Note>)}
            <button className="tb text primary another" onClick={() => flow.open()}>Open another…</button>
          </div>
        </div>
      </>
    );
  }
  return (
    <>
      <div className={p.inset ? 'toolbar inset' : 'toolbar'}>
        <BackButton onBack={p.onBack} />
        <div className="title"><span className="name" title={doc.name}>{doc.name}</span></div>
        {summaries.length > 0 && (
          <PageStepper page={Math.min(selected, summaries.length - 1)} pages={totalPages} last={summaries.length - 1} onPage={goTo} />
        )}
        <div className="spacer" />
        <div className="segmented" role="group" aria-label="Reading">
          <button className="seg" aria-pressed={view === 'notes'} onClick={() => setView('notes')}>Notes</button>
          <button className="seg" aria-pressed={view === 'boxes'} onClick={() => setView('boxes')}>Boxes</button>
        </div>
        {flow.editor && !reading && summaries.some(hasReading) &&
          <button className="tb text" onClick={() => p.onReview(summaries, { page: selected, view, zoom })}>Review notes</button>}
        <button className="tb text" disabled={!count || !!reading} onClick={() => setExporting({ busy: false, error: null })}>Export…</button>
        <ThemeButton dark={p.dark} onTheme={p.onTheme} />
      </div>
      {editorDoc && editorDoc.questions > 0 && editorDoc.settings.instrument_rows === 'ask' && hasScore &&
        <div className="instrument-banner"><span>{p.skippedInstruments ? 'Instruments not checked' :
          `${editorDoc.questions} ${editorDoc.questions === 1 ? 'question' : 'questions'} about the instruments`}</span>
          <button className="tb text outlined" onClick={() => p.onReview(summaries,{ page:selected, view, zoom },true)}>{p.skippedInstruments ? 'Check' : 'Answer'}</button>
          {!p.skippedInstruments && <button className="quiet" onClick={p.onSkip}>Skip</button>}
        </div>}
      {hasScore && notices.length > 0 &&
        <div className="instrument-banner score-notices" role="note" aria-label="About the whole score">
          <div>{notices.map((n, i) => <p key={i}>{n.text}</p>)}</div>
          <button className="tb text outlined" onClick={() => p.onReview(summaries,{ page:selected, view, zoom },true)}>Instruments</button>
        </div>}
      {p.banner}
      <div className="body doc">
        <aside className="strip">
          {reading && <Progress reading={reading} onStop={() => void flow.stop(doc.id)} />}
          {summaries.map((s, i) => {
            const d = pages.get(s.id);
            return (
              <Thumb key={s.id} index={i} selected={i === selected} image={imageOf(s.id)} onVisible={() => loadImage(s.id)}
                ratio={s.height / s.width} checks={reading ? 0 : d?.checks.size ?? 0} state={s.state} reason={s.reason ?? null}
                onClick={() => goTo(i)} />
            );
          })}
          {reading && Array.from({ length: Math.max(0, reading.before + reading.total - summaries.length) }, (_, i) => (
            <div key={`waiting-${i}`} className="thumb waiting">
              <div className="paper" style={{ aspectRatio: '1 / 1.414' }} />
              <span className="number">{summaries.length + i + 1}</span>
            </div>
          ))}
          {skipped > 0 && !reading && <div className="skipped">{skipped === 1 ? '1 page skipped' : `${skipped} pages skipped`}</div>}
          {parts && !reading && (
            <div className="parts-check" title={'Scorista could not tell for sure which instrument each staff is on some systems'
              + (parts.bars.length ? `: check the parts in bars ${parts.bars.join(', ')}` : '')}>Check the parts</div>
          )}
          {summaries.length > 0 && errors.map((e, i) => (
            <div key={i} className="file-error"><span>{e.file} cannot be read</span><span className="muted">{plainError(e.message)}</span></div>
          ))}
        </aside>
        {summary ? (
          <div className="panes">
            <Pane sync={panes.sync} side={0}>
              {data && (
                <ScanView image={imageOf(summary.id)} width={summary.width} height={summary.height} display={display} layout={data.layout}
                  symbols={null} checks={checkBoxes} hover={hoverPad} dark={p.dark} title={hoverTitle}
                  onHover={onScanHover} />
              )}
            </Pane>
            <Pane sync={panes.sync} side={1}>{reader}</Pane>
          </div>
        ) : (
          <div className="empty">
            {reading ? <div className="message">{reading.state === 'waiting' ? 'Waiting for the reading before it' : 'Reading the first page'}</div>
              : loadError ? <div className="message">{loadError}</div>
              : p.reading?.state === 'stopped' ? <div className="message">Stopped before the first page was read</div>
              : <div className="message">No pages</div>}
          </div>
        )}
      </div>
      {exporting && (editorDoc && p.skippedInstruments ? <EditorExport client={editorClient} flow={flow} document={doc.id} skipped={p.skippedInstruments} onClose={() => setExporting(null)}
        onInstruments={() => { setExporting(null); p.onReview(summaries,{ page:selected, view, zoom },true); }} /> :
        <ExportSheet busy={exporting.busy} error={exporting.error} engraved={!!engraving && !('error' in engraving)}
          onExport={(f) => void doExport(f)} onClose={() => setExporting(null)} />
      )}
    </>
  );
}

function Note({ children, detail, muted, title }: { children: ReactNode; detail?: string; muted?: boolean; title?: string }) {
  return (
    <div className={muted ? 'pane-note muted' : 'pane-note'} title={title}>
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
        <span>{reading.state === 'stopping' ? 'Stopping' : reading.state === 'waiting' ? 'Waiting' : `Page ${page} of ${reading.total}`}</span>
        {reading.secondsLeft !== null && reading.secondsLeft > 0 && <span className="muted">{duration(reading.secondsLeft)} left</span>}
      </div>
      <div className="bar"><div style={{ width: `${Math.round(share * 100)}%` }} /></div>
      <button className="tb text small" disabled={reading.state === 'stopping'} onClick={onStop}>Stop</button>
    </div>
  );
}

function BackButton({ onBack }: { onBack(): void }) {
  return (
    <button className="tb back" aria-label="Documents" title="Documents" onClick={onBack}>
      <svg {...icon} width="14" height="14" viewBox="0 0 14 14" strokeWidth="1.6"><path d="M9 2.5 4.5 7 9 11.5" /></svg>
    </button>
  );
}

function Thumb(p: {
  index: number; selected: boolean; image: string | null; ratio: number; checks: number; state: string; reason: string | null;
  onVisible(): void; onClick(): void;
}) {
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
      <span className="number" title={p.state === 'not_read' ? p.reason ?? undefined : undefined}>
        {p.state === 'no_music' ? `${p.index + 1} · no music` : p.state === 'not_read' ? `${p.index + 1} · not read`
          : p.checks ? `${p.index + 1} · ${p.checks} to check` : p.index + 1}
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
      // The two pages are equally tall: the same place on both.
      following.current = true;
      to.scrollTop = from.scrollTop;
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
