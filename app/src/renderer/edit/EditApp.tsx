// Edit mode: a project of the local service (docs/editor/service.md), one page at a time. The model's reading is
// the starting point; the person accepts it or fixes it, and exports MusicXML. Every change goes to the service at
// once (that is the autosave), which reads again and assembles again what depends on it; the window then shows the
// service's state. Undo is the service's: each undo takes back the last edit of its log. The service keeps no redo,
// so the app offers none.

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { Command, ScoristaApi } from '../../shared/api';
import { Service, type OutgoingSymbols } from '../../shared/service';
import type { BarlineKind, EditResult, Event, Flag, Job, PageFiles, Project, Symbols, TextRole } from '../../shared/stage';
import { LAYER_COLOUR } from '../Marks';
import { icon, LayerButtons, ModeSwitch, PageStepper, ThemeButton, ZoomGroup } from '../Toolbar';
import { DEFAULT_WIDTH, nextZoom } from '../useDesk';
import { EditCanvas, type Tool } from './EditCanvas';
import { neighbourCell, pageIndex, type Direction, type EditLayers } from './hit';
import {
  deleteRefs, hasPosition, marksEdited, moveRefs, setBarlineKind, setClass, setTextRole, stepPosition, type Doc, type Ref,
} from './ops';
import { ClassPicker, Panel, roleName } from './Panel';
import { Sidebar } from './Sidebar';

type Action = { kind: 'edit'; before: Doc; after: Doc } | { kind: 'reread'; staves: string[] } | { kind: 'accept' };

const LAYERS: { key: keyof EditLayers; label: string; colour: string }[] = [
  { key: 'staves', label: 'Staves', colour: LAYER_COLOUR.staves },
  { key: 'bars', label: 'Bars', colour: LAYER_COLOUR.bars },
  { key: 'barlines', label: 'Barlines', colour: LAYER_COLOUR.barlines },
  { key: 'text', label: 'Text', colour: LAYER_COLOUR.text },
  { key: 'symbols', label: 'Symbols', colour: LAYER_COLOUR.symbols },
];

const TOOLS: { key: Tool; label: string; letter: string }[] = [
  { key: 'select', label: 'Select', letter: 'v' },
  { key: 'staff', label: 'Staff', letter: 's' },
  { key: 'barline', label: 'Barline', letter: 'b' },
  { key: 'text', label: 'Text', letter: 't' },
  { key: 'symbol', label: 'Symbol', letter: 'n' },
];

/** The keys, as the list reachable from Help > Keyboard Shortcuts shows them. */
export const KEYS: [string, string][] = [
  ['Click, drag', 'Select, move'],
  ['Shift-click', 'Add to selection'],
  ['↑ ↓ on a note', 'One line or space'],
  ['Arrows', 'Nudge, or next bar'],
  ['Shift + arrows', 'Nudge by 10'],
  ['Delete', 'Delete'],
  ['⌘Z', 'Undo the last edit'],
  ['F  ⇧F', 'Next, previous flag'],
  ['⌘↩', 'Accept page'],
  ['⌘E', 'Export MusicXML'],
  ['V S B T N', 'Select, staff, barline, text, symbol'],
  ['Esc', 'Select tool, clear'],
  ['Space', 'Page without marks'],
];

/** symbols.json as sent: a mark the service has not seen yet goes without an id. */
function outgoing(symbols: Symbols, stored: Symbols): OutgoingSymbols {
  const known = new Set(stored.marks.map((m) => m.id));
  return { ...symbols, marks: symbols.marks.map((m) => (known.has(m.id) ? m : { ...m, id: null })) };
}

/** A model run in words: "reading staves 1 / 2". */
const jobText = (job: Job) => (job.progress
  ? `${job.progress.stage}${job.progress.total ? ` ${job.progress.done} / ${job.progress.total}` : ''}`
  : job.what);

interface Props {
  api: ScoristaApi;
  dark: boolean;
  onTheme(): void;
  onView(): void;
  service: string;
  onService(address: string): void;
}

export function EditApp({ api, dark, onTheme, onView, service: address, onService }: Props) {
  const service = useMemo(() => new Service(address, api.request), [address, api]);
  const [project, setProject] = useState<Project | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [pageId, setPageId] = useState<string | null>(null);
  const [files, setFiles] = useState<PageFiles | null>(null);
  const [doc, setDoc] = useState<Doc | null>(null);
  const [image, setImage] = useState<string | null>(null);
  const [selection, setSelection] = useState<Ref[]>([]);
  const [focus, setFocus] = useState<string | null>(null);
  const [revealKey, setRevealKey] = useState({});
  const [tool, setTool] = useState<Tool>('select');
  const [newClass, setNewClass] = useState('notehead.black');
  const [newRole, setNewRole] = useState<TextRole>('dynamic');
  const [layers, setLayers] = useState<EditLayers>({ staves: true, bars: true, barlines: true, text: false, symbols: true });
  // The page opens as wide as the desk between the two panels.
  const [width, setWidth] = useState(() => Math.min(DEFAULT_WIDTH, Math.max(560, window.innerWidth - 216 - 320 - 72)));
  const [pending, setPending] = useState(0);
  const [job, setJob] = useState<Job | null>(null);
  const [adding, setAdding] = useState(false);
  const [keysOpen, setKeysOpen] = useState(false);
  const [peek, setPeek] = useState(false);
  const queue = useRef(Promise.resolve());
  const waiting = useRef(0);
  const state = useRef({ doc, pageId, selection, focus, files, project });
  state.current = { doc, pageId, selection, focus, files, project };

  /** Loads the project and a page from the service. The page's files replace the shown ones unless edits wait. */
  const refresh = useCallback(async (id: string | null) => {
    const next = await service.project();
    setProject(next);
    const page = id && next.pages.some((s) => s.id === id) ? id : next.pages[0]?.id ?? null;
    if (page === null) return;
    const loaded = await service.page(page);
    if (waiting.current > 1) return;
    setFiles(loaded);
    setDoc({ layout: loaded.layout, symbols: loaded.symbols });
    if (page !== state.current.pageId) {
      setPageId(page);
      setImage((old) => {
        if (old) URL.revokeObjectURL(old);
        return null;
      });
      service.image(page).then(setImage, (e: unknown) => setError(String(e)));
      setSelection([]);
      setFocus(loaded.layout.cells[0]?.id ?? null);
    }
  }, [service]);

  // Another service: nothing of the last one stays.
  useEffect(() => {
    setError(null);
    setProject(null);
    setFiles(null);
    setDoc(null);
    setPageId(null);
    state.current.pageId = null;
    refresh(null).catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  }, [refresh]);

  /** Runs calls to the service one after another; a failure is shown and the service's state is loaded again. */
  const run = useCallback((task: () => Promise<void>) => {
    waiting.current += 1;
    setPending((n) => n + 1);
    queue.current = queue.current.then(async () => {
      try {
        await task();
        setError(null);
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
        waiting.current = 1;
        await refresh(state.current.pageId).catch(() => {});
      } finally {
        setJob(null);
        waiting.current -= 1;
        setPending((n) => n - 1);
      }
    });
  }, [refresh]);

  /** Sends what an action changes, one call per changed file; a selection holds one kind, so an edit is one call. */
  const send = useCallback(async (page: string, action: Action): Promise<EditResult[]> => {
    if (action.kind === 'reread') return [await service.reread(page, action.staves, setJob)];
    if (action.kind === 'accept') return [await service.accept(page)];
    const out: EditResult[] = [];
    if (marksEdited(action.before, action.after)) {
      out.push(await service.putSymbols(page, outgoing(action.after.symbols, state.current.files!.symbols)));
    }
    if (action.before.layout !== action.after.layout) out.push(await service.putLayout(page, action.after.layout, setJob));
    return out;
  }, [service]);

  const act = useCallback((action: Action, select?: Ref[]) => {
    const page = state.current.pageId;
    if (!page) return;
    if (action.kind === 'edit') {
      if (action.before === action.after) return;
      setDoc(action.after);
      if (select) setSelection(select);
    }
    run(async () => {
      const results = await send(page, action);
      const reread = results.flatMap((r) => r.reread ?? []);
      const notes = results.map((r) => r.note).filter((n): n is string => !!n);
      setNotice(reread.length ? `Read again: ${reread.length === 1 ? 'one staff' : `${reread.length} staves`}` : notes[0] ?? null);
      await refresh(page);
      // A new mark has the id the service gave it.
      const added = results.flatMap((r) => r.changes).filter((c) => c.op === 'add' && c.file === 'symbols.json').map((c) => c.id);
      if (select && added.length) {
        const known = new Set(state.current.files?.symbols.marks.map((m) => m.id));
        setSelection((sel) => sel.map((r) => (r.kind === 'mark' && !known.has(r.id) ? { kind: 'mark', id: added[0] } : r)));
      }
    });
  }, [run, send, refresh]);

  const edit = useCallback((change: (d: Doc) => Doc, select?: Ref[]) => {
    const before = state.current.doc;
    if (before) act({ kind: 'edit', before, after: change(before) }, select);
  }, [act]);

  const goTo = useCallback((page: string) => {
    if (page === state.current.pageId) return;
    run(() => refresh(page));
  }, [run, refresh]);

  const doUndo = useCallback(() => {
    if (!state.current.project?.edits) return;
    run(async () => {
      const { page } = await service.undo();
      setNotice(null);
      await refresh(page);
    });
  }, [run, service, refresh]);

  const p = doc && pageIndex(doc);
  const flags = files?.flags;
  const events = useMemo(() => new Map<string, Event[]>(files?.events?.cells.map((c) => [c.cell, c.events]) ?? []), [files]);
  const flaggedCells = useMemo(() => new Set((flags ?? []).flatMap((f) => (f.cell ? [f.cell] : []))), [flags]);
  const flaggedMarks = useMemo(() => new Set((flags ?? []).flatMap((f) => f.marks)), [flags]);
  const pageNumber = project?.pages.findIndex((s) => s.id === pageId) ?? -1;
  const summary = project?.pages[pageNumber];
  // Class names: those of the page's marks; the field also takes a class typed in full.
  const classes = useMemo(() => [...new Set(doc?.symbols.marks.map((m) => m.cls))].sort(), [doc]);
  // Instrument names from the page's text, by part.
  const names = useMemo(() => {
    const out = new Map<string, string>();
    const owner = new Map(files?.layout.text_blocks.filter((t) => t.role === 'instrument_name').map((t) => [t.id, t.owner]) ?? []);
    const partOf = new Map(files?.layout.systems.flatMap((sy) => sy.staves.map((st) => [st.id, st.part] as const)) ?? []);
    for (const b of files?.text?.blocks ?? []) {
      const part = partOf.get(owner.get(b.block) ?? '');
      if (part && !out.has(part)) out.set(part, b.string);
    }
    return out;
  }, [files]);
  const partName = useCallback((part: string | null, staff: string) => {
    const named = part && names.get(part);
    if (named) return named;
    const sy = doc?.layout.systems.find((s) => s.staves.some((st) => st.id === staff));
    return `Staff ${(sy?.staves.findIndex((st) => st.id === staff) ?? 0) + 1}`;
  }, [names, doc]);
  const where = useCallback((f: Flag) => {
    const c = f.cell ? p?.layout.cell.get(f.cell) : undefined;
    const st = c && p!.layout.staff.get(c.staff);
    return [c?.bar.number != null && `Bar ${c.bar.number}`, st && partName(st.part, st.id)].filter(Boolean).join(' · ') || 'Outside the bars';
  }, [p, partName]);
  const [currentFlag, setCurrentFlag] = useState<Flag | null>(null);

  const showFlag = useCallback((f: Flag) => {
    setCurrentFlag(f);
    if (f.cell) setFocus(f.cell);
    setSelection(f.marks.map((id) => ({ kind: 'mark' as const, id })));
    setRevealKey({});
  }, []);

  const stepFlag = useCallback((step: 1 | -1) => {
    const list = state.current.files?.flags ?? [];
    if (!list.length) return;
    const at = currentFlag ? list.findIndex((f) => f.cell === currentFlag.cell && f.text === currentFlag.text) : -1;
    showFlag(list[(at + step + list.length) % list.length] ?? list[0]);
  }, [showFlag, currentFlag]);

  const exportXml = useCallback(() => {
    run(async () => {
      const xml = await service.musicxml();
      await api.saveFile(`${state.current.project?.title ?? 'score'}.musicxml`, xml);
    });
  }, [run, service, api]);

  const accept = useCallback(() => act({ kind: 'accept' }), [act]);

  const addPages = useCallback((file: File) => {
    setAdding(true);
    run(async () => {
      try {
        const ids = await service.addPages(file, setJob);
        await refresh(ids[0] ?? state.current.pageId);
      } finally {
        setAdding(false);
      }
    });
  }, [run, service, refresh]);

  useEffect(() => api.onCommand((command: Command) => {
    if (command === 'zoom-in') setWidth((w) => nextZoom(w, 1));
    else if (command === 'zoom-out') setWidth((w) => nextZoom(w, -1));
    else if (command === 'zoom-actual' && summary) setWidth(summary.width);
    else if (command === 'undo') doUndo();
    else if (command === 'delete') edit((d) => deleteRefs(d, state.current.selection), []);
    else if (command === 'next-flag') stepFlag(1);
    else if (command === 'previous-flag') stepFlag(-1);
    else if (command === 'accept-page') accept();
    else if (command === 'export') exportXml();
    else if (command === 'keys') setKeysOpen((o) => !o);
  }), [api, doUndo, edit, stepFlag, accept, exportXml, summary]);

  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (target.closest('input, select, textarea') || e.metaKey || e.ctrlKey || e.altKey) return;
      const { selection: sel, focus: f, doc: d } = state.current;
      if (e.key === ' ') {
        e.preventDefault();
        setPeek(true);
        return;
      }
      if (e.key === 'Escape') {
        setTool('select');
        setSelection([]);
        setKeysOpen(false);
        return;
      }
      if (e.key === 'Delete' || e.key === 'Backspace') {
        e.preventDefault();
        if (sel.length) edit((x) => deleteRefs(x, sel), []);
        return;
      }
      const arrows: Record<string, Direction> = { ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'up', ArrowDown: 'down' };
      const dir = arrows[e.key];
      if (dir && d) {
        e.preventDefault();
        const one = sel.length === 1 && sel[0].kind === 'mark' ? pageIndex(d).mark.get(sel[0].id) : undefined;
        if (one && hasPosition(one.cls) && (dir === 'up' || dir === 'down')) {
          edit((x) => stepPosition(x, one.id, dir === 'up' ? 1 : -1));
        } else if (sel.length) {
          const n = e.shiftKey ? 10 : 1;
          const [dx, dy] = { left: [-n, 0], right: [n, 0], up: [0, -n], down: [0, n] }[dir];
          edit((x) => moveRefs(x, sel, dx, dy));
        } else if (f) {
          const next = neighbourCell(pageIndex(d), f, dir);
          if (next) {
            setFocus(next);
            setRevealKey({});
          }
        }
        return;
      }
      const key = e.key.toLowerCase();
      if (key === 'f') stepFlag(e.shiftKey ? -1 : 1);
      else if (key === '?') setKeysOpen((o) => !o);
      else {
        const t = TOOLS.find((x) => x.letter === key);
        if (t) setTool(t.key);
      }
    };
    const up = (e: KeyboardEvent) => {
      if (e.key === ' ') setPeek(false);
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
  }, [edit, stepFlag]);

  // A selection whose objects are gone (deleted, undone) gives way.
  useEffect(() => {
    if (!p) return;
    const exists = (r: Ref) => (r.kind === 'mark' ? p.mark.has(r.id) : r.kind === 'staff' ? p.layout.staff.has(r.id)
      : r.kind === 'barline' ? p.layout.barline.has(r.id) : p.doc.layout.text_blocks.some((t) => t.id === r.id));
    if (selection.some((r) => !exists(r))) setSelection(selection.filter(exists));
    if (focus && !p.layout.cell.has(focus)) setFocus(null);
  }, [p, selection, focus]);

  const inset = api.platform === 'darwin';
  const theme = ['sv', dark ? 't-dark' : 't-light', peek ? 'peek' : ''].join(' ');
  const toolbar = (
    <div className={inset ? 'toolbar inset' : 'toolbar'}>
      <div className="title">
        <span className="name" title={project?.title}>{project?.title ?? 'Project'}</span>
      </div>
      {project && pageNumber >= 0 && (
        <PageStepper page={pageNumber} pages={project.pages.length} onPage={(i) => goTo(project.pages[i].id)} />
      )}
      <div className="spacer" />
      <ModeSwitch edit onMode={(e) => !e && onView()} />
      <div className="segmented" role="group" aria-label="Tool">
        {TOOLS.map((t) => (
          <button key={t.key} className="seg" aria-pressed={tool === t.key} onClick={() => setTool(t.key)}>{t.label}</button>
        ))}
      </div>
      {tool === 'symbol' && <div className="tool-class"><ClassPicker value={newClass} classes={classes} onPick={setNewClass} /></div>}
      {tool === 'text' && (
        <select className="tool-role" value={newRole} onChange={(e) => setNewRole(e.target.value as TextRole)} aria-label="Role">
          {(['tempo', 'dynamic', 'direction', 'lyric', 'instrument_name', 'bar_number', 'title', 'composer', 'other'] as TextRole[])
            .map((r) => <option key={r} value={r}>{roleName(r)}</option>)}
        </select>
      )}
      <LayerButtons layers={LAYERS} on={layers} onLayer={(key) => setLayers((l) => ({ ...l, [key]: !l[key] }))} />
      <ZoomGroup label={summary ? `${Math.round((100 * width) / summary.width)}%` : ''} onZoom={(s) => setWidth((w) => nextZoom(w, s))} />
      <ThemeButton dark={dark} onTheme={onTheme} />
    </div>
  );

  if (!project || !doc || !p || !files || !summary || !pageId) {
    return (
      <div className={theme}>
        {toolbar}
        <div className="empty">
          <div className="message">{error ?? (project ? '' : 'Connecting')}</div>
          <AddressField address={address} onService={onService} />
        </div>
      </div>
    );
  }

  return (
    <div className={theme}>
      {toolbar}
      <div className="body edit">
        <Sidebar
          pages={project.pages} page={pageId} onPage={goTo} adding={adding ? job : null} busy={adding} onAdd={addPages}
          flags={flags ?? null} current={currentFlag} where={where} onFlag={showFlag} onStep={stepFlag}
          accepted={summary.state === 'accepted'} onAccept={accept} onExport={exportXml}
          service={address} onService={onService}
        />
        <EditCanvas
          doc={doc} image={image} pageWidth={summary.width} pageHeight={summary.height} width={width} onZoom={setWidth}
          layers={layers} flaggedCells={flaggedCells} flaggedMarks={flaggedMarks} focus={focus} selection={selection}
          onSelect={(s, f) => {
            setSelection(s);
            setFocus(f);
          }}
          tool={tool} newClass={newClass} newRole={newRole}
          onEdit={(next, select) => state.current.doc && act({ kind: 'edit', before: state.current.doc, after: next }, select)}
          revealKey={revealKey} dark={dark}
        />
        <Panel
          p={p} focus={focus} events={files.events ? events : null} outOfDate={summary.stale.includes('events')} flags={flags ?? []} selection={selection}
          classes={classes} partName={partName}
          onClass={(ids, cls) => edit((d) => setClass(d, ids, cls))}
          onStep={(id, steps) => edit((d) => stepPosition(d, id, steps))}
          onKind={(id, kind: BarlineKind) => edit((d) => setBarlineKind(d, id, kind))}
          onRole={(id, role) => edit((d) => setTextRole(d, id, role))}
          onReread={(staff) => act({ kind: 'reread', staves: [staff] })}
          onFlag={showFlag}
        />
      </div>
      <div className="status">
        <span>staff space {(doc.layout.systems[0]?.staves[0]?.staff_space ?? 0).toFixed(1)} px</span>
        <span>{doc.symbols.marks.length} marks</span>
        <span>{doc.layout.cells.length} cells</span>
        {summary.stale.length > 0 && <span className="flagged">{summary.stale.join(' and ')} out of date</span>}
        <span className="spacer" />
        {error ? <span className="flagged">{error}</span>
          : job ? <span>{jobText(job)}</span>
          : pending > 0 ? <span>Saving</span>
          : <span>{notice ? `${notice} · Saved` : 'Saved'}</span>}
      </div>
      {keysOpen && <Keys onClose={() => setKeysOpen(false)} />}
    </div>
  );
}

function AddressField({ address, onService }: { address: string; onService(address: string): void }) {
  return (
    <form className="connect" onSubmit={(e) => {
      e.preventDefault();
      onService(String(new FormData(e.currentTarget).get('address')).trim());
    }}>
      <input name="address" defaultValue={address} spellCheck={false} aria-label="Service address" />
      <button className="tb open" type="submit">Connect</button>
    </form>
  );
}

function Keys({ onClose }: { onClose(): void }) {
  return (
    <div className="keys" role="dialog" aria-label="Keyboard shortcuts" onClick={onClose}>
      <div className="sheet" onClick={(e) => e.stopPropagation()}>
        <div className="title-row">
          <span className="label">Keys</span>
          <button className="tb" aria-label="Close" onClick={onClose}>
            <svg {...icon} width="12" height="12" viewBox="0 0 12 12" strokeWidth="1.6"><path d="M2.5 2.5l7 7M9.5 2.5l-7 7" /></svg>
          </button>
        </div>
        {KEYS.map(([k, what]) => (
          <div key={k} className="key-row"><span className="key">{k}</span><span>{what}</span></div>
        ))}
      </div>
    </div>
  );
}
