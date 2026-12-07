// Edit mode: a project of the local service (docs/editor/service.md), one page at a time. The model's reading is
// the starting point; the person accepts it or fixes it, and exports MusicXML. Every change goes to the service at
// once (that is the autosave), which reads again and assembles again what depends on it; the window then shows the
// service's state. Undo and redo are the service's.
//
// A change the service refuses, or that does not arrive, is never shown as saved: the changes queued after it are
// dropped (they were made on top of it), the page is loaded again from the service, and the error stays until that
// load has succeeded. An answer is installed only while it still belongs to the service and the page shown.

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { Command, ScoristaApi } from '../../shared/api';
import { safeFileName, Service, ServiceError, webTransport, type Waiting } from '../../shared/service';
import type { BarlineKind, EditResult, EventCell, Flag, Job, PageFiles, Project, TextRole } from '../../shared/stage';
import { LAYER_COLOUR } from '../Marks';
import { icon, LayerButtons, ModeSwitch, PageStepper, ThemeButton, ZoomGroup } from '../Toolbar';
import { DEFAULT_WIDTH, nextZoom } from '../useDesk';
import { EditCanvas, type Tool } from './EditCanvas';
import { boxOf, neighbourCell, pageIndex, type Direction, type EditLayers } from './hit';
import {
  deleteRefs, hasPosition, marksEdited, moveRefs, outgoing, resizeMark, resizeText, setBarlineKind, setClass, setStaff,
  setTextRole, stepPosition, tiltStaff, type Doc, type Ref,
} from './ops';
import { ClassPicker, Panel, roleName } from './Panel';
import { editorFindings, nextFinding } from './flags';
import { Sidebar } from './Sidebar';

type Action =
  | { kind: 'edit'; before: Doc; after: Doc }
  | { kind: 'reread'; staves: string[] }
  | { kind: 'accept' }
  | { kind: 'right'; cell: string; right: boolean };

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
  ['Tab  ⇧Tab', 'Next, previous mark of the bar'],
  ['↑ ↓ on a note', 'One line or space'],
  ['Arrows', 'Nudge, or next bar'],
  ['Shift + arrows', 'Nudge by 10'],
  ['⌥ + arrows', 'Resize; tilt a staff'],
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

/** A model run in words: "reading staves 1 / 2". */
const jobText = (job: Job) => (job.progress
  ? `${job.progress.stage}${job.progress.total ? ` ${job.progress.done} / ${job.progress.total}` : ''}`
  : job.what);

/** Whether a text field has the keyboard: then the editor's keys and menu commands leave the keys to it. */
const typing = () => !!document.activeElement?.closest('input, select, textarea');

const message = (e: unknown) => (e instanceof Error ? e.message : String(e));

interface Props {
  api: ScoristaApi;
  dark: boolean;
  onTheme(): void;
  onView(): void;
  service: string;
  /** Changes with every request to connect, also to the same address. */
  attempt: number;
  onService(address: string): void;
}

export function EditApp({ api, dark, onTheme, onView, service: address, attempt, onService }: Props) {
  const service = useMemo(() => new Service(address, api.request ?? webTransport(address)), [address, api]);
  const [project, setProject] = useState<Project | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ text: string; detail: string } | null>(null);
  const [broken, setBroken] = useState(false);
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
  const [autoReread, setAutoReread] = useState(() => localStorage.getItem(AUTO_KEY) === 'true');
  const [keysOpen, setKeysOpen] = useState(false);
  const [peek, setPeek] = useState(false);
  const [currentFlag, setCurrentFlag] = useState<Flag | null>(null);
  const queue = useRef(Promise.resolve());
  const waiting = useRef(0);
  // Writes queued on top of a failed one are dropped: they carry the generation they were queued in.
  const sync = useRef({ generation: 0, broken: false });
  const stop = useRef<AbortController | null>(null);
  // The latest load; an older one's answer is not installed.
  const load = useRef({ token: 0, service });
  const state = useRef({ doc, pageId, selection, focus, files, project, service, autoReread });
  state.current = { doc, pageId, selection, focus, files, project, service, autoReread };

  /** Loads the project and a page from the service, and installs them if no later load or edit has started. */
  const refresh = useCallback(async (id: string | null, force = false) => {
    const token = ++load.current.token;
    const current = () => load.current.token === token && load.current.service === service;
    const next = await service.project();
    if (!current()) return;
    setProject(next);
    const page = id && next.pages.some((s) => s.id === id) ? id : next.pages[0]?.id ?? null;
    if (page === null) {
      setPageId(null);
      setFiles(null);
      setDoc(null);
      return;
    }
    const summary = next.pages.find((s) => s.id === page)!;
    const loaded = await service.page(page);
    if (!current() || (!force && waiting.current > 1)) return;
    setFiles(loaded);
    setDoc({ layout: loaded.layout, symbols: loaded.symbols, size: [summary.width, summary.height] });
    if (page !== state.current.pageId) {
      state.current.pageId = page;
      setPageId(page);
      setImage((old) => {
        if (old) URL.revokeObjectURL(old);
        return null;
      });
      setSelection([]);
      setFocus(loaded.layout.cells[0]?.id ?? null);
      setCurrentFlag(null);
      service.image(page).then((url) => {
        // A late image of another page or service is dropped.
        if (load.current.service === service && state.current.pageId === page) setImage(url);
        else URL.revokeObjectURL(url);
      }, (e: unknown) => current() && setError(message(e)));
    }
  }, [service]);

  /** Loads the service's state after a failure; until that succeeds the error stays and no edit is sent. */
  const reconcile = useCallback(async () => {
    try {
      await refresh(state.current.pageId, true);
      sync.current.broken = false;
      setBroken(false);
      return true;
    } catch (e) {
      setError(`${message(e)} · not saved`);
      return false;
    }
  }, [refresh]);

  // Another service, or another attempt to connect: nothing of the last one stays.
  useEffect(() => {
    load.current = { token: load.current.token + 1, service };
    sync.current = { generation: sync.current.generation + 1, broken: false };
    setError(null);
    setNotice(null);
    setBroken(false);
    setProject(null);
    setFiles(null);
    setDoc(null);
    setPageId(null);
    state.current.pageId = null;
    (api.useService ? api.useService(address) : Promise.resolve())
      .then(() => refresh(null))
      .catch((e: unknown) => load.current.service === service && setError(message(e)));
  }, [refresh, attempt]);

  /**
   * Runs calls to the service one after another. A write queued while an earlier one failed is dropped. A failure
   * waits for the job that holds the page (409), then loads the service's state again; its error stays visible.
   */
  const run = useCallback((task: (waiting: Waiting) => Promise<void>, write = true) => {
    const generation = sync.current.generation;
    waiting.current += 1;
    setPending((n) => n + 1);
    queue.current = queue.current.then(async () => {
      const controller = new AbortController();
      stop.current = controller;
      try {
        if (write && (sync.current.broken || generation !== sync.current.generation)) return;
        await task({ progress: setJob, signal: controller.signal });
        setError(null);
      } catch (e) {
        setJob(null);
        if (!write) {
          // A failed read (an export, a page to show) loses nothing; it is said and left.
          setError(message(e));
          return;
        }
        sync.current.generation += 1;
        sync.current.broken = true;
        setBroken(true);
        setError(`${message(e)} · not saved`);
        if (e instanceof ServiceError && e.job && e.job.state === 'running') {
          await service.wait(e.job, { progress: setJob, signal: controller.signal }).catch(() => {});
        }
        await reconcile();
      } finally {
        stop.current = null;
        setJob(null);
        waiting.current -= 1;
        setPending((n) => n - 1);
      }
    });
  }, [refresh, reconcile, service]);

  /** Sends what an action changes, one call per changed file; a selection holds one kind, so an edit is one call. */
  const send = useCallback(async (page: string, action: Action, w: Waiting): Promise<EditResult[]> => {
    if (action.kind === 'reread') return [await service.reread(page, action.staves, w)];
    if (action.kind === 'accept') return [await service.accept(page)];
    if (action.kind === 'right') return [await service.right(page, action.cell, action.right)];
    const out: EditResult[] = [];
    if (marksEdited(action.before, action.after)) {
      out.push(await service.putSymbols(page, outgoing(action.after.symbols, state.current.files!.symbols)));
    }
    if (action.before.layout !== action.after.layout) {
      out.push(await service.putLayout(page, action.after.layout, state.current.autoReread, w));
    }
    return out;
  }, [service]);

  const act = useCallback((action: Action, select?: Ref[]) => {
    const page = state.current.pageId;
    if (!page) return;
    if (sync.current.broken) {
      setError((e) => e ?? 'Not saved');
      return;
    }
    if (action.kind === 'edit') {
      if (action.before === action.after) return;
      setDoc(action.after);
      if (select) setSelection(select);
    }
    run(async (w) => {
      const results = await send(page, action, w);
      const reread = results.flatMap((r) => r.reread ?? []);
      const notes = results.map((r) => r.note).filter((n): n is string => !!n);
      const outOfDate = results.some((r) => r.assembled === false);
      setNotice(reread.length ? { text: `Read again: ${reread.length === 1 ? 'one staff' : `${reread.length} staves`}`, detail: notes.join(' ') }
        : outOfDate ? { text: 'Events out of date', detail: notes.join(' ') } : null);
      const known = new Set(state.current.files?.symbols.marks.map((m) => m.id));
      await refresh(page);
      // A new mark has the id the service gave it.
      const added = results.flatMap((r) => r.changes).filter((c) => c.op === 'add' && c.file === 'symbols.json').map((c) => c.id);
      if (select && added.length) {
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
    run(() => refresh(page), false);
  }, [run, refresh]);

  const history = useCallback((which: 'undo' | 'redo') => {
    const target = state.current.project?.[which];
    if (!target) return;
    run(async () => {
      const r = which === 'undo' ? await service.undo(target) : await service.redo(target);
      setNotice(null);
      await refresh(r.page);
    });
  }, [run, service, refresh]);

  const p = doc && pageIndex(doc);
  const pageNumber = project?.pages.findIndex((s) => s.id === pageId) ?? -1;
  const summary = project?.pages[pageNumber];
  // A bar the person marked right shows no flags.
  const flags = useMemo(() => files?.flags && editorFindings(files.flags.filter((f) => f.cell === null || !summary?.right.includes(f.cell))), [files, summary]);
  // Reloading after an edit creates new row objects. Keep the same finding selected if it survived.
  const selectedFlag = useMemo(() => {
    if (!currentFlag || !flags) return null;
    if (flags.includes(currentFlag)) return currentFlag;
    return flags.find((f) =>
      f.cell === currentFlag.cell && f.kind === currentFlag.kind && f.text === currentFlag.text &&
      f.marks.length === currentFlag.marks.length && f.marks.every((id, i) => id === currentFlag.marks[i])
    ) ?? null;
  }, [flags, currentFlag]);
  const cells = useMemo(() => new Map<string, EventCell>(files?.events?.cells.map((c) => [c.cell, c]) ?? []), [files]);
  const flaggedCells = useMemo(() => new Set((flags ?? []).flatMap((f) => (f.cell ? [f.cell] : []))), [flags]);
  const flaggedMarks = useMemo(() => new Set((flags ?? []).flatMap((f) => f.marks)), [flags]);
  const classes = useMemo(() => [...new Set([...(project?.classes ?? []), ...(doc?.symbols.marks.map((m) => m.cls) ?? [])])].sort(),
    [project, doc]);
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

  const showFlag = useCallback((f: Flag) => {
    setCurrentFlag(f);
    if (f.cell) setFocus(f.cell);
    setSelection(f.marks.map((id) => ({ kind: 'mark' as const, id })));
    setRevealKey({});
  }, []);

  const stepFlag = useCallback((step: 1 | -1) => {
    const next = nextFinding(flags ?? [], selectedFlag, step);
    if (next) showFlag(next);
  }, [flags, showFlag, selectedFlag]);

  const markRight = useCallback((cell: string | null = state.current.focus) => {
    const page = state.current.project?.pages.find((s) => s.id === state.current.pageId);
    if (!cell || !page) return;
    const right = page.right.includes(cell);
    if (!right && !(state.current.files?.flags ?? []).some((f) => f.cell === cell)) return;
    // (The files' flags still list a bar marked right; the lists hide them.)
    act({ kind: 'right', cell, right: !right });
  }, [act]);

  const exportXml = useCallback(() => {
    run(async () => {
      const xml = await service.musicxml();
      await api.saveFile(safeFileName(state.current.project?.title ?? 'score', 'musicxml'), xml);
    }, false);
  }, [run, service, api]);

  const accept = useCallback(() => act({ kind: 'accept' }), [act]);

  const addPages = useCallback((file: File) => {
    setAdding(true);
    run(async (w) => {
      try {
        const ids = await service.addPages(file, w);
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
    else if (command === 'keys') setKeysOpen((o) => !o);
    // A field keeps its own undo; the editor's other commands wait until it lets go of the keys.
    else if (typing()) {
      if (command === 'undo' || command === 'redo') document.execCommand(command);
    } else if (command === 'undo' || command === 'redo') history(command);
    else if (command === 'delete') edit((d) => deleteRefs(d, state.current.selection), []);
    else if (command === 'next-flag') stepFlag(1);
    else if (command === 'previous-flag') stepFlag(-1);
    else if (command === 'mark-right') markRight();
    else if (command === 'accept-page') accept();
    else if (command === 'export') exportXml();
  }), [api, history, edit, stepFlag, markRight, accept, exportXml, summary]);

  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (typing() || e.metaKey || e.ctrlKey) return;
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
      if (!d) return;
      const pi = pageIndex(d);
      if (e.key === 'Tab') {
        // The marks of the bar in focus, left to right, one after another.
        e.preventDefault();
        const marks = d.symbols.marks.filter((m) => (f ? m.cell === f : true)).sort((a, b) => a.box[0] - b.box[0] || a.box[1] - b.box[1]);
        if (!marks.length) return;
        const at = sel.length === 1 && sel[0].kind === 'mark' ? marks.findIndex((m) => m.id === sel[0].id) : -1;
        const next = marks[(at + (e.shiftKey ? -1 : 1) + marks.length) % marks.length];
        setSelection([{ kind: 'mark', id: next.id }]);
        return;
      }
      if (e.key === 'Delete' || e.key === 'Backspace') {
        e.preventDefault();
        if (sel.length) edit((x) => deleteRefs(x, sel), []);
        return;
      }
      const arrows: Record<string, Direction> = { ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'up', ArrowDown: 'down' };
      const dir = arrows[e.key];
      if (dir) {
        e.preventDefault();
        const n = e.shiftKey ? 10 : 1;
        const [dx, dy] = { left: [-n, 0], right: [n, 0], up: [0, -n], down: [0, n] }[dir];
        const one = sel.length === 1 ? sel[0] : undefined;
        if (e.altKey && one) {
          // Resize from the bottom right corner; a staff tilts.
          if (one.kind === 'staff') edit((x) => tiltStaff(x, one.id, dy));
          else if (one.kind === 'mark' || one.kind === 'text') {
            const b = boxOf(pi, one)!;
            const to: [number, number, number, number] = [b[0], b[1], Math.max(b[0] + 1, b[2] + dx), Math.max(b[1] + 1, b[3] + dy)];
            edit((x) => (one.kind === 'mark' ? resizeMark(x, one.id, to) : resizeText(x, one.id, to)));
          }
          return;
        }
        const mark = one?.kind === 'mark' ? pi.mark.get(one.id) : undefined;
        if (mark && hasPosition(mark.cls) && mark.staff !== null && (dir === 'up' || dir === 'down')) {
          edit((x) => stepPosition(x, mark.id, dir === 'up' ? 1 : -1));
        } else if (sel.length) {
          edit((x) => moveRefs(x, sel, dx, dy));
        } else if (f) {
          const next = neighbourCell(pi, f, dir);
          if (next) {
            setFocus(next);
            setRevealKey({});
          }
        }
        return;
      }
      if (e.altKey) return;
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

  const status = (
    <>
      <span className="spacer" />
      {job ? (
        <span className="job">
          <span>{jobText(job)}</span>
          <button className="tb text small" onClick={() => stop.current?.abort()}>Stop waiting</button>
        </span>
      ) : error ? (
        <span className="flagged">
          {error}
          {broken && <button className="tb text small" onClick={() => run(async () => void (await reconcile()), false)}>Reload</button>}
        </span>
      ) : pending > 0 ? <span>Saving</span>
        : <span title={notice?.detail || undefined}>{notice ? `Saved · ${notice.text}` : 'Saved'}</span>}
    </>
  );

  const sidebar = project && (
    <Sidebar
      pages={project.pages} page={pageId} onPage={goTo} adding={adding ? job : null} busy={adding} onAdd={addPages}
      flags={flags ?? null} current={selectedFlag} where={where} onFlag={showFlag} onStep={stepFlag}
      accepted={summary?.state === 'accepted'} canAccept={!!summary} onAccept={accept} onExport={exportXml}
      service={address} onService={onService}
    />
  );

  if (!project) {
    return (
      <div className={theme}>
        {toolbar}
        <div className="empty">
          <div className="message">{error ?? 'Connecting'}</div>
          <AddressField address={address} onService={onService} />
        </div>
      </div>
    );
  }

  if (!doc || !p || !files || !summary || !pageId) {
    return (
      <div className={theme}>
        {toolbar}
        <div className="body edit">
          {sidebar}
          <div className="empty"><div className="message">{project.pages.length ? 'Loading' : 'No pages'}</div></div>
        </div>
        <div className="status">{status}</div>
      </div>
    );
  }

  return (
    <div className={theme}>
      {toolbar}
      <div className="body edit">
        {sidebar}
        <EditCanvas
          doc={doc} image={image} pageWidth={summary.width} pageHeight={summary.height} width={width} onZoom={setWidth}
          layers={layers} flaggedCells={flaggedCells} flaggedMarks={flaggedMarks} focus={focus} selection={selection}
          onSelect={(s, f) => {
            setSelection(s);
            setFocus(f);
          }}
          tool={tool} newClass={newClass} newRole={newRole}
          onEdit={(next, select) => state.current.doc && act({ kind: 'edit', before: state.current.doc, after: next }, select)}
          stale={summary.stale_staves} onReread={(staff) => act({ kind: 'reread', staves: [staff] })}
          revealKey={revealKey} dark={dark}
        />
        <Panel
          p={p} focus={focus} cells={files.events ? cells : null} outOfDate={summary.stale.includes('events')} flags={flags ?? []}
          right={focus ? summary.right.includes(focus) : false} selection={selection} classes={classes} partName={partName}
          stale={summary.stale_staves} autoReread={autoReread}
          onAutoReread={(on) => {
            localStorage.setItem(AUTO_KEY, String(on));
            setAutoReread(on);
          }}
          onClass={(ids, cls) => edit((d) => setClass(d, ids, cls))}
          onStaff={(ids, staff) => edit((d) => setStaff(d, ids, staff))}
          onStep={(id, steps) => edit((d) => stepPosition(d, id, steps))}
          onKind={(id, kind: BarlineKind) => edit((d) => setBarlineKind(d, id, kind))}
          onRole={(id, role) => edit((d) => setTextRole(d, id, role))}
          onReread={(staff) => act({ kind: 'reread', staves: [staff] })}
          onRight={() => markRight(focus)}
          onFlag={showFlag}
        />
      </div>
      <div className="status">
        <span>staff space {(doc.layout.systems[0]?.staves[0]?.staff_space ?? 0).toFixed(1)} px</span>
        <span>{doc.symbols.marks.length} marks</span>
        <span>{doc.layout.cells.length} cells</span>
        {summary.stale.length > 0 && <span className="flagged">{summary.stale.join(' and ')} out of date</span>}
        {status}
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
