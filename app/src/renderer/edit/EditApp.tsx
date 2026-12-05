// Edit mode: a project of the local service, one page at a time. The model's reading is the starting point; the
// person accepts it or fixes it, and exports MusicXML. Every change goes to the service at once (that is the autosave),
// which assembles again or reads again what depends on it; the window then shows the service's state. Undo and redo
// mirror the service's log of edits.

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { Command, ScoristaApi } from '../../shared/api';
import { Service, type Upload } from '../../shared/service';
import type { BarlineKind, Event, Flag, PageFiles, Project, TextRole } from '../../shared/stage';
import { DEFAULT_WIDTH, nextZoom } from '../useDesk';
import { LAYER_COLOUR } from '../Marks';
import { icon, LayerButtons, ModeSwitch, PageStepper, ThemeButton, ZoomGroup } from '../Toolbar';
import { EditCanvas, type Tool } from './EditCanvas';
import { emptyHistory, record, redo, undo, type History } from './history';
import { neighbourCell, pageIndex, type Direction, type EditLayers } from './hit';
import {
  deleteRefs, hasPosition, marksEdited, moveRefs, setBarlineKind, setClass, setTextRole, stepPosition, type Doc, type Ref,
} from './ops';
import { ClassPicker, Panel, roleName } from './Panel';
import { Sidebar } from './Sidebar';

type Action =
  | { kind: 'edit'; before: Doc; after: Doc }
  | { kind: 'reread'; staves: string[] }
  | { kind: 'accept' }
  | { kind: 'right'; cell: string };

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
  ['⌘Z  ⇧⌘Z', 'Undo, redo'],
  ['F  ⇧F', 'Next, previous flag'],
  ['R', 'Mark bar right'],
  ['⌘↩', 'Accept page'],
  ['⌘E', 'Export MusicXML'],
  ['V S B T N', 'Select, staff, barline, text, symbol'],
  ['Esc', 'Select tool, clear'],
  ['Space', 'Page without marks'],
];

const AUTO_KEY = 'scorista.reread';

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
  const [history, setHistory] = useState<History<Action>>(emptyHistory);
  const [pending, setPending] = useState(0);
  const [autoReread, setAutoReread] = useState(() => localStorage.getItem(AUTO_KEY) === 'true');
  const [upload, setUpload] = useState<Upload | null>(null);
  const [keysOpen, setKeysOpen] = useState(false);
  const [peek, setPeek] = useState(false);
  const queue = useRef(Promise.resolve());
  const waiting = useRef(0);
  const state = useRef({ doc, pageId, history, selection, focus, files, project });
  state.current = { doc, pageId, history, selection, focus, files, project };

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
    setHistory(emptyHistory());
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
        waiting.current -= 1;
        setPending((n) => n - 1);
      }
    });
  }, [refresh]);

  /** Sends what an action changes; returns the number of entries it wrote to the service's log. */
  const send = useCallback(async (page: string, action: Action): Promise<number> => {
    if (action.kind === 'reread') {
      await service.reread(page, action.staves);
      return 1;
    }
    if (action.kind === 'accept') {
      await service.accept(page);
      return 1;
    }
    if (action.kind === 'right') {
      await service.right(page, action.cell);
      return 1;
    }
    let entries = 0;
    if (marksEdited(action.before, action.after)) {
      await service.putSymbols(page, action.after.symbols);
      entries += 1;
    }
    if (action.before.layout !== action.after.layout) {
      await service.putLayout(page, action.after.layout, autoReread);
      entries += 1;
    }
    return entries;
  }, [service, autoReread]);

  const act = useCallback((action: Action, select?: Ref[]) => {
    const page = state.current.pageId;
    if (!page) return;
    if (action.kind === 'edit') {
      if (action.before === action.after) return;
      setDoc(action.after);
      if (select) setSelection(select);
    }
    run(async () => {
      const entries = await send(page, action);
      if (entries > 0) setHistory((h) => record(h, { page, action, entries }));
      await refresh(page);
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
    run(async () => {
      const u = undo(state.current.history);
      if (!u) {
        if ((state.current.project?.history ?? 0) === 0) return;
        const { page } = await service.undo();
        await refresh(page);
        return;
      }
      for (let i = 0; i < u.step.entries; i++) await service.undo();
      setHistory(u.history);
      await refresh(u.step.page);
    });
  }, [run, service, refresh]);

  const doRedo = useCallback(() => {
    run(async () => {
      const r = redo(state.current.history);
      if (!r) return;
      await send(r.step.page, r.step.action);
      setHistory(r.history);
      await refresh(r.step.page);
    });
  }, [run, send, refresh]);

  const p = doc && pageIndex(doc);
  const flags = files?.flags ?? [];
  const events = useMemo(() => new Map<string, Event[]>(files?.events.cells.map((c) => [c.cell, c.events]) ?? []), [files]);
  const flaggedCells = useMemo(() => new Set(flags.map((f) => f.cell)), [flags]);
  const flaggedMarks = useMemo(() => new Set(flags.flatMap((f) => f.marks)), [flags]);
  const summary = project?.pages.find((s) => s.id === pageId);
  const parts = project?.parts;
  const partName = useCallback((part: string | null, staff: string) => {
    const named = parts?.find((x) => x.id === part)?.name;
    if (named) return named;
    const sy = doc?.layout.systems.find((s) => s.staves.some((st) => st.id === staff));
    return `Staff ${(sy?.staves.findIndex((st) => st.id === staff) ?? 0) + 1}`;
  }, [parts, doc]);
  const where = useCallback((f: Flag) => {
    const c = p?.layout.cell.get(f.cell);
    const st = c && p!.layout.staff.get(c.staff);
    return [c?.bar.number !== null && c?.bar.number !== undefined && `Bar ${c.bar.number}`, st && partName(st.part, st.id)].filter(Boolean).join(' · ');
  }, [p, partName]);
  const currentFlag = flags.find((f) => f.cell === focus) ?? null;

  const showFlag = useCallback((f: Flag) => {
    setFocus(f.cell);
    setSelection(f.marks.map((id) => ({ kind: 'mark' as const, id })));
    setRevealKey({});
  }, []);

  const stepFlag = useCallback((step: 1 | -1) => {
    const list = state.current.files?.flags ?? [];
    if (!list.length) return;
    const cells = state.current.doc?.layout.cells.map((c) => c.id) ?? [];
    const at = cells.indexOf(state.current.focus ?? '');
    const order = (f: Flag) => cells.indexOf(f.cell);
    const next = step > 0
      ? list.find((f) => order(f) > at) ?? list[0]
      : [...list].reverse().find((f) => order(f) < at) ?? list[list.length - 1];
    showFlag(next);
  }, [showFlag]);

  const markRight = useCallback(() => {
    const cell = state.current.focus;
    if (cell && (state.current.files?.flags ?? []).some((f) => f.cell === cell)) act({ kind: 'right', cell });
  }, [act]);

  const exportXml = useCallback(() => {
    run(async () => {
      const xml = await service.musicxml();
      await api.saveFile(`${state.current.project?.name ?? 'score'}.musicxml`, xml);
    });
  }, [run, service, api]);

  const accept = useCallback(() => act({ kind: 'accept' }), [act]);

  const addPages = useCallback((file: File) => {
    run(async () => {
      try {
        const ids = await service.addPages(file, setUpload);
        await refresh(ids[0] ?? state.current.pageId);
      } finally {
        setUpload(null);
      }
    });
  }, [run, service, refresh]);

  useEffect(() => api.onCommand((command: Command) => {
    if (command === 'zoom-in') setWidth((w) => nextZoom(w, 1));
    else if (command === 'zoom-out') setWidth((w) => nextZoom(w, -1));
    else if (command === 'zoom-actual' && summary) setWidth(summary.width);
    else if (command === 'undo') doUndo();
    else if (command === 'redo') doRedo();
    else if (command === 'delete') edit((d) => deleteRefs(d, state.current.selection), []);
    else if (command === 'next-flag') stepFlag(1);
    else if (command === 'previous-flag') stepFlag(-1);
    else if (command === 'mark-right') markRight();
    else if (command === 'accept-page') accept();
    else if (command === 'export') exportXml();
    else if (command === 'keys') setKeysOpen((o) => !o);
  }), [api, doUndo, doRedo, edit, stepFlag, markRight, accept, exportXml, summary]);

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
      else if (key === 'r') markRight();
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
  }, [edit, stepFlag, markRight]);

  // A selection whose objects are gone (deleted, undone) gives way.
  useEffect(() => {
    if (!p) return;
    const exists = (r: Ref) => (r.kind === 'mark' ? p.mark.has(r.id) : r.kind === 'staff' ? p.layout.staff.has(r.id)
      : r.kind === 'barline' ? p.layout.barline.has(r.id) : p.doc.layout.text_blocks.some((t) => t.id === r.id));
    if (selection.some((r) => !exists(r))) setSelection(selection.filter(exists));
    if (focus && !p.layout.cell.has(focus)) setFocus(null);
  }, [p, selection, focus]);

  const inset = api.platform === 'darwin';
  const classes = ['sv', dark ? 't-dark' : 't-light', peek ? 'peek' : ''].join(' ');
  const pageIndexOf = project?.pages.findIndex((s) => s.id === pageId) ?? -1;
  const toolbar = (
    <div className={inset ? 'toolbar inset' : 'toolbar'}>
      <div className="title">
        <span className="name" title={project?.name}>{project?.name ?? 'Project'}</span>
      </div>
      {project && pageIndexOf >= 0 && (
        <PageStepper page={pageIndexOf} pages={project.pages.length} onPage={(i) => goTo(project.pages[i].id)} />
      )}
      <div className="spacer" />
      <ModeSwitch edit onMode={(e) => !e && onView()} />
      <div className="segmented" role="group" aria-label="Tool">
        {TOOLS.map((t) => (
          <button key={t.key} className="seg" aria-pressed={tool === t.key} onClick={() => setTool(t.key)}>{t.label}</button>
        ))}
      </div>
      {tool === 'symbol' && project && <div className="tool-class"><ClassPicker value={newClass} classes={project.classes} onPick={setNewClass} /></div>}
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
      <div className={classes}>
        {toolbar}
        <div className="empty">
          {error ? <div className="message">{error}</div> : <div className="message">{project ? '' : 'Connecting'}</div>}
          <AddressField address={address} onService={onService} />
        </div>
      </div>
    );
  }

  return (
    <div className={classes}>
      {toolbar}
      <div className="body edit">
        <Sidebar
          pages={project.pages} page={pageId} onPage={goTo} upload={upload} onAdd={addPages}
          flags={flags} current={currentFlag} where={where} onFlag={showFlag} onStep={stepFlag}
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
          stale={summary.stale} onReread={(staff) => act({ kind: 'reread', staves: [staff] })} revealKey={revealKey} dark={dark}
        />
        <Panel
          p={p} focus={focus} events={events} flags={flags} selection={selection} classes={project.classes} partName={partName}
          stale={summary.stale} autoReread={autoReread}
          onAutoReread={(on) => {
            localStorage.setItem(AUTO_KEY, String(on));
            setAutoReread(on);
          }}
          onClass={(ids, cls) => edit((d) => setClass(d, ids, cls))}
          onStep={(id, steps) => edit((d) => stepPosition(d, id, steps))}
          onKind={(id, kind: BarlineKind) => edit((d) => setBarlineKind(d, id, kind))}
          onRole={(id, role) => edit((d) => setTextRole(d, id, role))}
          onReread={(staff) => act({ kind: 'reread', staves: [staff] })}
          onRight={markRight} onFlag={showFlag}
        />
      </div>
      <div className="status">
        <span>staff space {(doc.layout.systems[0]?.staves[0]?.staff_space ?? 0).toFixed(1)} px</span>
        <span>{doc.symbols.marks.length} marks</span>
        <span>{doc.layout.cells.length} cells</span>
        {summary.stale.length > 0 && <span className="flagged">{summary.stale.length} to read again</span>}
        <span className="spacer" />
        {error ? <span className="flagged">{error}</span> : <span>{pending > 0 ? 'Saving' : 'Saved'}</span>}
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
