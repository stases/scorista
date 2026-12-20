import { Fragment, useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import type { BarView, CellInfo, EditorClient, EventView, Op } from '../../shared/editor';
import type { EngineState } from '../../shared/flow';
import { EngineBanner } from '../flow/Sheets';
import { familyOf } from '../editor/structure/instruments';
import { shownNotices } from '../editor/names';
import { ThemeButton } from '../Toolbar';
import { BarLines } from './BarLines';
import { Reading } from './Reading';
import { Overview, Scan, type Tool } from './Scan';
import { Sheet, RangeSheet, type Change } from './Sheets';
import { MusicDefs, ValueSign } from './Values';
import { EventSigns } from './EventSigns';
import { suggestionsFor, useReview, type OpenBar } from './useReview';
import { printedSigns, insertionSigns } from './signs';
import { sound } from './play';
import {
  anchors,
  beatCount,
  cellId,
  insertValue,
  insertion,
  nextDoubt,
  noteOp,
  numberOf,
  offersInstruments,
  ordered,
  pitch,
  pitchHere,
  placeAt,
  reflow,
  rhythmValue,
  sameCell,
  step,
  valueWords,
  userId,
  values,
  type Place,
  type Value,
} from './music';
import './review.css';

type MenuCommand = 'undo' | 'redo' | 'export';
export interface NotesPassProps {
  client: EditorClient;
  title: string;
  pageImage(page: string): string;
  dark: boolean;
  onTheme(): void;
  onBack(): void;
  onStructure(): void;
  onExport(): Promise<void>;
  commands: { on(listener: (c: MenuCommand) => void): () => void };
}
const findEvent = (bar: BarView, key: string) =>
  bar.voices.flatMap((v) => v.events).find((e) => e.key === key || e.notes.some((n) => n.key === key));
const firstKey = (e?: EventView) => e?.notes[0]?.key ?? e?.key ?? '';
const systemOrdinal = (v: OpenBar) =>
  [...new Set(v.doc.bars.filter((b) => b.page === v.cell.page).map((b) => b.system))].indexOf(v.cell.system_id) + 1;
function partFamily(name: string | null | undefined) {
  if (!name) return undefined;
  const fullName = familyOf(name);
  if (fullName) return fullName;
  // Short printed labels from the score can carry a number or a transposition.
  if (/\b(fl|picc|ob|cl|clar|bsn|fg|cbsn)\b/i.test(name)) return 'Woodwinds';
  if (/\b(hn|tpt|tbn|trb)\b/i.test(name)) return 'Brass';
  if (/\btimp\b/i.test(name)) return 'Percussion';
  if (/\b(vln|vn|vl|vla|va|vc|vlc|cb|db)\b/i.test(name)) return 'Strings';
  return undefined;
}
function ReviewEngineBanner() {
  const flow = window.scorista?.flow;
  const [engine, setEngine] = useState<EngineState>({ state: 'ready' });
  useEffect(() => {
    if (!flow) return;
    let useInitial = true;
    const off = flow.onEngine((next) => {
      useInitial = false;
      setEngine(next);
    });
    void flow.state().then(
      (initial) => {
        if (useInitial) setEngine(initial.engine);
      },
      () => {},
    );
    return () => {
      useInitial = false;
      off();
    };
  }, [flow]);
  return flow && <EngineBanner engine={engine} flow={flow} />;
}
export function NotesPass(p: NotesPassProps) {
  const state = useReview(p.client),
    { view, notice, edit } = state;
  const surface = useRef<HTMLDivElement>(null),
    visited = useRef(new Set<string>()),
    playId = useRef(0),
    stopper = useRef<() => void>(undefined);
  const audio = useRef<AudioContext | null>(null);
  const [selection, select] = useState<string | null>(''),
    [tool, setTool] = useState<Tool>(null),
    [place, setPlace] = useState<Place | null>(null);
  const [inputPane, setInputPane] = useState<'scan' | 'reading' | 'keyboard' | null>(null);
  const [short, setShort] = useState(() => matchMedia('(height < 760px)').matches);
  useEffect(() => {
    const query = matchMedia('(height < 760px)');
    const update = () => setShort(query.matches);
    query.addEventListener('change', update);
    return () => query.removeEventListener('change', update);
  }, []);
  const [override, setOverride] = useState<Value | null>(null),
    [multiple, setMultiple] = useState(false),
    [zoom, setZoom] = useState(1);
  const [keysOpen, setKeysOpen] = useState(false);
  useEffect(() => window.scorista?.onCommand?.((command) => {
    if (command === 'keys' && !document.querySelector('dialog[open]')) setKeysOpen(true);
  }), []);
  const [clean, setClean] = useState(false),
    [originalView, showOriginal] = useState<{ current: BarView; reading: BarView } | null>(null),
    [end, setEnd] = useState(false);
  const [pop, menu] = useState<'parts' | 'play' | 'progress' | null>(null),
    [renaming, rename] = useState(false),
    [name, setName] = useState('');
  const [range, setRange] = useState<{ kind: Change['kind']; carriedKey?: number } | null>(null);
  const [playing, setPlaying] = useState(false),
    [sounding, light] = useState<string[]>([]),
    [tempo, setTempo] = useState('');
  useEffect(() => {
    if (pop !== 'play' || !view || tempo) return;
    let active = true;
    p.client.play(view.cell.part, view.cell.bar, view.cell.bar).then(
      (clip) => {
        if (active) setTempo('♩ = ' + clip.tempo + ' · ' + clip.tempo_source);
      },
      () => {},
    );
    return () => {
      active = false;
    };
  }, [pop, view, p.client, tempo]);
  const [reasonIndex, setReasonIndex] = useState<number | null>(null);
  const [expanded, expand] = useState(false),
    [mark, setMark] = useState(''),
    [cls, setCls] = useState(''),
    [preview, setPreview] = useState<Value | null>(null);
  const stop = () => {
    playId.current++;
    stopper.current?.();
    stopper.current = undefined;
    setPlaying(false);
    light([]);
  };
  const focus = () => surface.current?.focus({ preventScroll: true });
  useEffect(() => {
    focus();
    const release = () => setClean(false),
      up = (e: globalThis.KeyboardEvent) => {
        if (e.code === 'Space') release();
      };
    window.addEventListener('blur', release);
    window.addEventListener('keyup', up);
    return () => {
      window.removeEventListener('blur', release);
      window.removeEventListener('keyup', up);
      playId.current++;
      stopper.current?.();
      void audio.current?.close();
    };
  }, []);
  useEffect(() => {
    if (!pop) return;
    const outside = (e: globalThis.PointerEvent) => {
      if (!(e.target as Element).closest('.rv-pop,.rv-menu-anchor')) menu(null);
    };
    document.addEventListener('pointerdown', outside);
    return () => document.removeEventListener('pointerdown', outside);
  }, [pop]);
  const requestedKey = useRef<string | null>(null),
    keepLines = useRef(false);
  const location = view && cellId(view.cell);
  useEffect(() => {
    focus();
    select(requestedKey.current ?? '');
    requestedKey.current = null;
    setPlace(null);
    setTool(keepLines.current ? 'lines' : null);
    keepLines.current = false;
    showOriginal(null);
    setEnd(false);
    setClean(false);
    menu(null);
    rename(false);
    expand(false);
    setReasonIndex(null);
    setMark('');
    setRange(null);
    setPreview(null);
    setZoom(1);
    setTempo('');
  }, [location]);
  const stopTools = () => {
    setTool(null);
    setPlace(null);
    setOverride(null);
    setRange(null);
    menu(null);
    rename(false);
    setPreview(null);
  };
  const dispatch = (c: MenuCommand) => {
    if (
      surface.current?.querySelector('dialog[open]') ||
      document.activeElement?.matches('input,textarea,select,[contenteditable=true]')
    )
      return;
    stop();
    menu(null);
    if (c !== 'export' && originalView && originalView.current === view?.bar) return;
    if (c === 'export')
      void state
        .settled()
        .then(p.onExport)
        .catch((e) => state.setFault(String(e.message ?? e)));
    else {
      stopTools();
      showOriginal(null);
      state.history(c);
    }
  };
  const menuDispatch = useRef(dispatch);
  menuDispatch.current = dispatch;
  useEffect(() => p.commands.on((c) => menuDispatch.current(c)), [p.commands]);
  const original = originalView && originalView.current === view?.bar ? originalView.reading : null;
  const shown = original ?? view?.bar;
  const signs = useMemo(() => (shown ? printedSigns(shown.musicxml) : []), [shown?.musicxml]);
  const structure = useMemo(() => !!view && offersInstruments(view.doc), [view?.doc]);
  // Warnings about the whole score, shown once above the desk until hidden; a different set of warnings shows again.
  const notices = useMemo(() => shownNotices(view?.doc.notices), [view?.doc.notices]);
  const [hiddenNotices, hideNotices] = useState('');
  if (!view)
    return (
      <div className={'rv t-' + (p.dark ? 'dark' : 'light')}>
        <header className="rv-toolbar">
          <button onClick={p.onBack}>Back to preview</button>
          <strong>{p.title}</strong>
        </header>
        <ReviewEngineBanner />
        <p role="status">{state.fault || 'Opening the score…'}</p>
        {state.fault && (
          <button onClick={() => state.refresh().catch((e) => state.setFault(e.message))}>Try again</button>
        )}
      </div>
    );
  const { doc, cell, order } = view,
    bar = original ?? view.bar;
  const staffVoices = bar.voices.filter((v) => v.staff === cell.staff);
  const all = staffVoices.flatMap((v) => v.events);
  const event =
    selection === null
      ? undefined
      : (all.find((e) => e.key === selection || e.notes.some((n) => n.key === selection)) ?? all[0]);
  const eventIndex = event ? all.indexOf(event) : -1;
  const note = event?.notes.find((n) => n.key === selection) ?? event?.notes[0],
    selected = note?.key ?? event?.key ?? '';
  const voice = staffVoices.find((v) => event && v.events.includes(event)) ?? staffVoices[0];
  const pendingValue =
    state.pendingOp?.op === 'event.duration' && state.pendingOp.target === event?.key ? state.pendingOp.value : null;
  const shownValue = pendingValue ?? preview;
  const detail = bar.cells.find((c) => c.cell === cell.cell && c.page === cell.page);
  const marks = detail?.marks ?? [];
  const chosen = marks.find((m) => m.id === mark);
  const inForce = insertionSigns(bar, voice, cell.staff, place, signs);
  const adding = tool === 'note' || tool === 'rest',
    v = adding
      ? (override ?? insertValue(bar, voice, place))
      : event
        ? pendingValue ?? rhythmValue(event)
        : { type: 'quarter' as const, dots: 0 };
  const part = doc.parts.find((a) => a.id === cell.part)!,
    partName = part.name || 'Part ' + (doc.parts.indexOf(part) + 1);
  const partCells = ordered(doc, cell.part, 'part'),
    queue = ordered(doc, cell.part, order),
    noNext = !step(queue, cell, 1, true);
  const remaining = queue.filter((c) => !c.checked),
    page = doc.bars[cell.bar]?.page ?? cell.page;
  const changeCell = (c: CellInfo, nextOrder = order) => {
    stop();
    stopTools();
    notice('');
    state.run(async ({ doc }) => {
      const actual = doc.cells.find((o) => sameCell(o, c));
      if (actual) await state.open(doc, actual, nextOrder, true);
    });
  };
  const finish = async () => {
    const url = new URL(p.pageImage(page), window.location.href);
    if (url.protocol === 'scorista:' && window.scorista?.flow) {
      const { readings } = await window.scorista.flow.state();
      const reading = readings.find((r) => r.document === url.pathname.split('/')[2]);
      if (reading && reading.done < reading.total && reading.state !== 'done' && reading.state !== 'failed') {
        notice('Page ' + (reading.before + reading.done + 1) + ' is not read yet.');
        return;
      }
    }
    setEnd(true);
  };
  const move = (d: number) => {
    const dest = step(partCells, cell, d);
    if (dest) changeCell(dest);
    else if (d > 0) state.run(finish);
  };
  const pick = (k: string | null) => {
    const targetVoice = bar.voices.find((v) => v.events.some((e) => e.key === k || e.notes.some((n) => n.key === k)));
    const other = doc.cells.find((c) => c.bar === cell.bar && c.part === cell.part && c.staff === targetVoice?.staff);
    if (k && other && !sameCell(other, cell)) {
      requestedKey.current = k;
      changeCell(other);
      return;
    }
    setReasonIndex(null);
    select(k);
    setPreview(null);
    setEnd(false);
    focus();
  };
  const adjacent = (d: number) => {
    const e = all[eventIndex + d];
    if (e) pick(firstKey(e));
  };
  const send = (ops: Op[], label: string) => {
    if (original) return;
    stop();
    edit(() => ops, label);
  };
  const change = (key: string, shift = false) => {
    if (original) return;
    if (adding && (/^[0-5]$/.test(key) || key === '.')) {
      setOverride(key === '.' ? { ...v, dots: v.dots ? 0 : 1 } : { ...v, type: values[+key] });
      return;
    }
    const labels: Record<string, string> = {
      s: 'Change staccato',
      t: 'Change tie',
      '.': 'Change augmentation dot',
      Delete: 'Delete ' + (note ? 'note' : 'rest'),
      Backspace: 'Delete ' + (note ? 'note' : 'rest'),
      ArrowUp: 'Raise pitch',
      ArrowDown: 'Lower pitch',
    };
    stop();
    setPreview(null);
    edit(
      (next) => {
        const e = findEvent(next.bar, selected),
          n = e?.notes.find((n) => n.key === selected),
          op = noteOp(key, next.cell.page, e, n, shift);
        return op ? [op] : [];
      },
      labels[key] ?? 'Set value to ' + valueWords({ type: values[+key], dots: v.dots }),
    );
  };
  const clipped = note?.position === 20 || note?.position === -20;
  const startInsert = (kind: 'note' | 'rest', repeat = false) => {
    if (original) return;
    stop();
    menu(null);
    setEnd(false);
    setTool(tool === kind ? null : kind);
    setMultiple(repeat);
    setInputPane(surface.current?.querySelector('.rv-engraved:hover') ? 'reading' : null);
    setOverride(null);
    const es = voice?.events ?? [],
      xs = anchors(es, cell.box),
      i = event ? es.indexOf(event) : -1,
      a = xs[i] ?? cell.box[0],
      b = xs[i + 1] ?? cell.box[2];
    setPlace(placeAt(es, xs, (a + b) / 2, note?.position ?? 0, (cell.box[3] - cell.box[1]) / 4, kind === 'rest'));
  };
  const insert = (where: Place) => {
    if (!adding || original) return;
    const val = override ?? insertValue(bar, voice, where);
    const op = insertion(cell, voice?.voice ?? 1, where, tool === 'rest' ? 'rest' : 'note', val);
    const id =
      op.op === 'note.add' ? op.value.id : op.op === 'event.insert' ? (op.value.notes[0]?.id ?? op.value.id) : '';
    stop();
    if (!multiple) setTool(null);
    edit(
      () => [op],
      where.chord ? 'Add chord tone' : tool === 'rest' ? 'Insert rest' : 'Insert note',
      (next) => {
        const key = ['u:' + id, id].find((k) => !!findEvent(next.bar, k));
        if (key) select(key);
      },
    );
  };
  const check = (advance: boolean) => {
    stop();
    stopTools();
    showOriginal(null);
    state.run(async (current) => {
      if (!advance || !current.cell.checked)
        await state.write(
          current,
          [
            {
              op: 'review.set',
              target: { page: current.cell.page, cell: current.cell.cell },
              value: { layer: 'notes', checked: advance || !current.cell.checked },
            },
          ],
          (current.cell.checked ? 'Reopen ' : 'Check ') + partName + ', bar ' + current.bar.number,
        );
      if (!advance) {
        setEnd(false);
        return;
      }
      const next = state.current.current!;
      const dest = step(ordered(next.doc, next.cell.part, next.order), next.cell, 1, true);
      if (dest) await state.open(next.doc, dest, next.order, true);
      else await finish();
    });
  };
  const candidates = new Set(visited.current);
  candidates.add(cellId(cell));
  const doubtful = nextDoubt(doc, candidates);
  const doubt = () => {
    stop();
    if (!doubtful) return;
    if (cell.reasons.length) visited.current.add(cellId(cell));
    visited.current.add(cellId(doubtful));
    changeCell(doubtful);
  };
  const play = async (mode: 'bar' | 'previous' | 'all') => {
    menu(null);
    if (original) return;
    if (playing) {
      stop();
      return;
    }
    const id = ++playId.current;
    setPlaying(true);
    try {
      audio.current ??= new AudioContext();
      await audio.current.resume();
      const clip = await p.client.play(
        mode === 'all' ? 'all' : cell.part,
        mode === 'previous' ? Math.max(0, cell.bar - 1) : cell.bar,
        cell.bar,
      );
      if (id !== playId.current) return;
      setTempo('♩ = ' + clip.tempo + ' · ' + clip.tempo_source);
      stopper.current = sound(audio.current, clip, light, () => {
        setPlaying(false);
        stopper.current = undefined;
      });
    } catch {
      if (id === playId.current) {
        stop();
        notice('No sound. Check the sound output of the Mac.');
      }
    }
  };
  const keyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const target = e.target as Element;
    if (e.nativeEvent.isComposing || target.closest('dialog,input,select,textarea,[contenteditable=true]')) return;
    if (state.message) notice('');
    if (e.key === 'Escape') {
      stopTools();
      setEnd(false);
      setClean(false);
      focus();
      return;
    }
    if (e.key === ' ' && (target === surface.current || target.closest('.rv-line-tool > svg'))) {
      e.preventDefault();
      setClean(true);
      return;
    }
    if (target !== surface.current) return;
    const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
    if (e.metaKey || e.ctrlKey) {
      if (key === '/') {
        e.preventDefault();
        setKeysOpen(true);
        return;
      }
      if (key !== 'z' && key !== 'e') return;
      e.preventDefault();
      if (!e.repeat) dispatch(key === 'e' ? 'export' : e.shiftKey ? 'redo' : 'undo');
      return;
    }
    if (e.altKey) return;
    if (
      ![
        'ArrowLeft',
        'ArrowRight',
        'ArrowUp',
        'ArrowDown',
        'Enter',
        'Delete',
        'Backspace',
        'j',
        'k',
        'n',
        'r',
        's',
        't',
        'c',
        'd',
        'p',
        'l',
        '.',
        ...values.map((_, i) => String(i)),
      ].includes(key)
    )
      return;
    e.preventDefault();
    if (e.repeat && ['Enter', 'c', 'd', 'n', 'r', 't', 's', 'p', 'l', '.', 'Delete', 'Backspace'].includes(key)) return;
    if (clean || (original && !['ArrowLeft', 'ArrowRight', 'j', 'k'].includes(key))) return;
    if ((tool === 'draw' || tool === 'marks') && (key === 'Delete' || key === 'Backspace')) {
      if (chosen && tool === 'marks') send([{ op: 'mark.delete', page: cell.page, target: chosen.id }], 'Delete mark');
      return;
    }
    if (adding && ['Delete', 'Backspace', 's', 't'].includes(key)) return;
    if (adding && place) {
      if (key.startsWith('Arrow')) setInputPane('keyboard');
      if (key === 'Enter') {
        insert(place);
        return;
      }
      if (key.startsWith('Arrow')) {
        if (key === 'ArrowUp' || key === 'ArrowDown') {
          setPlace({
            ...place,
            position: Math.max(-20, Math.min(20, place.position + (key === 'ArrowUp' ? 1 : -1) * (e.shiftKey ? 7 : 1))),
          });
          return;
        }
        const es = voice?.events ?? [],
          xs = anchors(es, cell.box),
          positions = [cell.box[0], ...xs, cell.box[2]].flatMap((a, i, arr) =>
            i < arr.length - 1 ? [(a + arr[i + 1]) / 2, ...(i + 1 < arr.length - 1 ? [arr[i + 1]] : [])] : [],
          );
        const x =
          key === 'ArrowRight'
            ? positions.find((x) => x > place.x + 0.01)
            : positions.reverse().find((x) => x < place.x - 0.01);
        if (x !== undefined)
          setPlace(placeAt(es, xs, x, place.position, (cell.box[3] - cell.box[1]) / 4, tool === 'rest'));
        return;
      }
    }
    switch (key) {
      case 'ArrowLeft':
        move(-1);
        break;
      case 'ArrowRight':
        move(1);
        break;
      case 'j':
        adjacent(-1);
        break;
      case 'k':
        adjacent(1);
        break;
      case 'n':
      case 'r':
        startInsert(key === 'n' ? 'note' : 'rest', e.shiftKey);
        break;
      case 'Enter':
        if (end) showEnd();
        else check(true);
        break;
      case 'c':
        check(false);
        break;
      case 'd':
        doubt();
        break;
      case 'l':
      case 'p':
        void play(key === 'l' ? 'previous' : e.shiftKey ? 'all' : 'bar');
        break;
      default:
        change(key, e.shiftKey);
    }
  };
  const openRange = (kind: Change['kind']) => {
    stop();
    menu(null);
    if (original) return;
    if (kind === 'key' && cell.bar > 0) {
      state.run(async (current) => {
        if (!sameCell(current.cell, cell)) return;
        const previous = await p.client.bar(cell.part, cell.bar - 1, 0);
        const last = printedSigns(previous.musicxml)
          .filter((s) => s.key && (!s.staff || s.staff === cell.staff))
          .at(-1);
        setRange({ kind, carriedKey: last?.key?.fifths ?? previous.key.fifths });
      });
    } else setRange({ kind });
  };
  const openMarks = () => {
    stop();
    setTool(tool === 'marks' ? null : 'marks');
    setCls(doc.classes[0]?.cls ?? '');
    setMark('');
  };
  const scoreMenu = (which: typeof pop) => menu(pop === which ? null : which);
  const reasons = original ? original.reasons : cell.reasons;
  const reason = reasonIndex == null ? undefined : reasons[reasonIndex];
  const selectReason = (index: number) => {
    const ids = reasons[index].marks;
    const target = all.find((e) => e.notes.some((n) => n.head && ids.includes(n.head)) || ids.includes(e.key.slice(2)));
    if (target) pick(target.notes.find((n) => n.head && ids.includes(n.head))?.key ?? firstKey(target));
    setReasonIndex(index === reasonIndex ? null : index);
    focus();
  };
  const systemCells = doc.cells.filter((c) => c.page === cell.page && c.system_id === cell.system_id);
  const limit = short ? 1 : 3;
  const compound = !!bar.time && bar.time.beats > 3 && bar.time.beats % 3 === 0;
  const beatType = bar.time?.beat_type ?? 4;
  const unit = beatType / (compound ? 3 : 1);
  const expected = bar.expected === null ? null : numberOf(bar.expected) * unit;
  const totals = staffVoices.length
    ? staffVoices.map((v) => ({ voice: v.voice, beats: numberOf(v.total) * unit, total: v.total }))
    : [{ voice: 1, beats: 0, total: '0' }];
  const restTitle = valueWords(v).replace(/^./, (c) => c.toUpperCase()) + ' rest';
  const saveName = () => {
    const text = name.trim();
    if (text && text !== partName)
      send([{ op: 'part.name', target: part.anchor, value: text }], 'Rename part to ' + text);
    rename(false);
    menu(null);
    focus();
  };
  const showEnd = () => {
    if (remaining[0]) changeCell(remaining[0]);
    else {
      goNextPart();
    }
  };
  const nextPart =
    doc.parts.find((p, i) => i > doc.parts.indexOf(part) && doc.cells.some((c) => c.part === p.id && !c.checked)) ??
    doc.parts.find((p) => p.id !== part.id && doc.cells.some((c) => c.part === p.id && !c.checked));
  const goNextPart = () => {
    const c = nextPart && ordered(doc, nextPart.id, 'part').find((c) => !c.checked);
    if (c) changeCell(c);
    else dispatch('export');
  };
  const noticeKey = notices.map((n) => n.text).join('\n');
  const saveFault = !!(state.fault && state.pendingLabel);
  // Only for the current reading at the document's revision, and not while a failed save waits for Try again.
  const suggestions = saveFault ? [] : suggestionsFor(view.bar, doc.revision, !!original);
  const allChecked = doc.progress.total === doc.progress.checked;
  const nextPartLabel = nextPart && 'Next part: ' + (nextPart.name || 'Part ' + (doc.parts.indexOf(nextPart) + 1));
  const partChecked = partCells.filter((c) => c.checked).length;
  const button = (label: string, key: string, action: () => void, pressed?: boolean, disabled = false) => (
    <button onClick={action} aria-pressed={pressed} disabled={disabled}>
      {label}
      <kbd>{key}</kbd>
    </button>
  );
  return (
    <div
      ref={surface}
      tabIndex={0}
      className={'rv t-' + (p.dark ? 'dark' : 'light')}
      aria-label="Score surface"
      onPointerDownCapture={(e) => {
        if (state.message && !(e.target as Element).closest('.rv-notice')) notice('');
      }}
      onKeyDown={keyDown}
      onClick={(e) => {
        const el = e.target as Element;
        if (tool === 'lines' && el.closest('.rv-line-tool')) {
          surface.current?.querySelector<SVGSVGElement>('.rv-line-tool > svg')?.focus();
          return;
        }
        if (
          !el.closest('input,select,textarea,label,dialog') &&
          !surface.current?.querySelector('dialog[open],input:focus')
        )
          focus();
      }}
    >
      <MusicDefs />
      <header className={'rv-toolbar' + (window.scorista?.platform === 'darwin' ? ' inset' : '')}>
        <button className="rv-quiet" onClick={p.onBack} aria-label="Back to preview" title="Back to preview">
          ‹
        </button>
        <strong>{p.title || doc.title}</strong>
        <span>
          Page {Number(page) || page} · System {systemOrdinal(view)}
        </span>
        <i />
        {structure && (
          <button className="rv-quiet" onClick={p.onStructure}>
            Instruments
          </button>
        )}
        <span role="status">{state.busy ? 'Saving' : state.fault ? '' : 'Saved'}</span>
        <button
          className="rv-quiet rv-history"
          aria-label="Undo"
          title={'Undo ' + (doc.undo?.label ?? '') + '  ⌘Z'}
          disabled={!doc.undo || !!original}
          onClick={() => dispatch('undo')}
        >
          ↶
        </button>
        <button
          className="rv-quiet rv-history"
          aria-label="Redo"
          title={'Redo ' + (doc.redo?.label ?? '') + '  ⇧⌘Z'}
          disabled={!doc.redo || !!original}
          onClick={() => dispatch('redo')}
        >
          ↷
        </button>
        <ThemeButton dark={p.dark} onTheme={p.onTheme} />
        <button className="rv-quiet" title="Keys  ⌘/" onClick={() => setKeysOpen(true)}>
          Keys
        </button>
        <button title="Export  ⌘E" onClick={() => dispatch('export')}>
          Export…
        </button>
      </header>
      <ReviewEngineBanner />
      {notices.length > 0 && hiddenNotices !== noticeKey && (
        <section className="rv-score-notice" aria-label="About the whole score">
          <div>
            {notices.map((n, i) => (
              <p key={i}>{n.text}</p>
            ))}
          </div>
          <button className="rv-quiet" onClick={p.onStructure}>
            Instruments…
          </button>
          <button className="rv-quiet" title="Hide until the warnings change" onClick={() => hideNotices(noticeKey)}>
            Hide
          </button>
        </section>
      )}
      <main className="rv-body">
        <article className="rv-desk">
          <section className={'rv-card' + (clean ? ' clean' : '')}>
            <header className="rv-spread">
              <strong>Scan</strong>
              <div className="rv-group">
                <button
                  aria-label="Zoom out"
                  disabled={zoom <= 0.6}
                  onClick={() => setZoom((z) => Math.max(0.6, z / 1.25))}
                >
                  −
                </button>
                <button onClick={() => setZoom(1)}>Fit</button>
                <button aria-label="Zoom in" disabled={zoom >= 3} onClick={() => setZoom((z) => Math.min(3, z * 1.25))}>
                  +
                </button>
              </div>
            </header>
            {tool === 'lines' ? (
              <BarLines
                client={p.client}
                doc={doc}
                cell={cell}
                detail={detail}
                url={p.pageImage(page)}
                zoom={zoom}
                select={(c) => {
                  keepLines.current = true;
                  changeCell(c);
                }}
                commit={send}
              />
            ) : (
              <div className="rv-pages">
                <div className="rv-context">
                  <Overview doc={doc} cell={cell} url={p.pageImage(page)} clean={clean} select={changeCell} />
                </div>
                <div className={'rv-detail' + (reason ? ' reason-selected' : '')}>
                  <Scan
                    key={location + String(tool)}
                    url={p.pageImage(page)}
                    systemTop={Math.min(...systemCells.map((c) => c.box[1]))}
                    systemBottom={Math.max(...systemCells.map((c) => c.box[3]))}
                    cell={cell}
                    detail={detail}
                    events={voice?.events ?? []}
                    selected={selected}
                    sounding={sounding}
                    zoom={zoom}
                    clean={clean}
                    tool={tool}
                    place={place}
                    clef={inForce.clef}
                    fifths={inForce.key.fifths}
                    value={v}
                    mark={mark}
                    reasonMarks={reason?.marks}
                    cls={cls}
                    select={pick}
                    hover={(where) => {
                      setInputPane('scan');
                      setPlace(where);
                    }}
                    showChip={inputPane !== 'reading'}
                    followGhost={inputPane !== 'scan'}
                    insert={insert}
                    selectMark={(id) => {
                      setMark(id);
                      setCls(marks.find((m) => m.id === id)?.cls || doc.classes[0]?.cls || '');
                    }}
                    commit={send}
                  />
                  <div className="rv-reading-head rv-spread">
                    <strong>Reading</strong>
                    {view.bar.changed && (
                      <div className="rv-segment">
                        {['Current', 'Original'].map((l, i) => (
                          <button
                            key={l}
                            aria-pressed={!!original === !!i}
                            onClick={() => {
                              stopTools();
                              stop();
                              state.run(async (v) =>
                                showOriginal(
                                  i
                                    ? { current: v.bar, reading: await p.client.bar(v.cell.part, v.cell.bar, 0, 1) }
                                    : null,
                                ),
                              );
                            }}
                          >
                            {l}
                          </button>
                        ))}
                      </div>
                    )}
                    <span className="rv-flex" />
                    <div className="rv-group rv-menu-anchor">
                      {button(playing ? '■  Stop' : '▷  Play bar', 'P', () => void play('bar'), undefined, !!original)}
                      <button disabled={!!original} aria-label="Playback options" onClick={() => scoreMenu('play')}>
                        ⌄
                      </button>
                      {pop === 'play' && (
                        <div className="rv-pop right">
                          {button('This bar', 'P', () => void play('bar'))}
                          {button('With the bar before', 'L', () => void play('previous'))}
                          {button('All parts', '⇧P', () => void play('all'))}
                          <small>{tempo || 'Written pitch'}</small>
                        </div>
                      )}
                    </div>
                  </div>
                  {!detail ? (
                    <p className="rv-mismatch">
                      The app cannot match this system to its reading.{' '}
                      <button onClick={() => setTool('lines')}>Move bar lines</button>
                    </p>
                  ) : (
                    <Reading
                      bar={bar}
                      clef={inForce.clef}
                      fifths={inForce.key.fifths}
                      cell={cell}
                      selected={selected}
                      sounding={sounding}
                      voice={voice}
                      kind={adding ? tool : null}
                      place={place}
                      value={v}
                      hover={(where) => {
                        setInputPane('reading');
                        setPlace(where);
                      }}
                      showChip={inputPane === 'reading'}
                      insert={insert}
                      select={pick}
                      onSign={openRange}
                      preview={
                        shownValue && event && voice
                          ? { key: event.key, value: shownValue, onsets: reflow(voice.events, event, shownValue) }
                          : undefined
                      }
                    />
                  )}
                </div>
              </div>
            )}
          </section>
          <div className="rv-under">
            <button disabled={!!original} aria-pressed={tool === 'marks' || tool === 'draw'} onClick={openMarks}>
              Show marks
            </button>
            <button
              disabled={!!original}
              aria-pressed={tool === 'lines'}
              onClick={() => setTool(tool === 'lines' ? null : 'lines')}
            >
              Move bar lines
            </button>
            <button disabled={!!original} onClick={() => openRange('clef')}>
              Clef, key, time…
            </button>
          </div>
          {state.message && (
            <div className="rv-notice" role="status">
              {state.message}{' '}
              {state.undoMessage && (
                <button className="rv-quiet" onClick={() => dispatch('undo')}>
                  Undo
                </button>
              )}
            </div>
          )}
        </article>
        <aside className="rv-inspector" aria-label="Selected bar">
          {state.fault && (
            <div className="rv-notice fault" role="alert">
              {saveFault ? (
                <>
                  <strong>Not saved.</strong> Your change is still on screen.<div>{state.pendingLabel}</div>
                </>
              ) : (
                state.fault
              )}
              <button onClick={() => state.retry()}>Try again</button>
              {saveFault && <button onClick={() => state.retry(true)}>Discard</button>}
            </div>
          )}
          <div className="rv-scroll">
            <div className="rv-spread">
              <div className="rv-menu-anchor">
                <button className="rv-part" aria-expanded={pop === 'parts'} onClick={() => scoreMenu('parts')}>
                  {partName}{' '}
                  <svg width="10" height="8" viewBox="0 0 10 8" aria-hidden="true">
                    <path d="m1 2.5 4 3.5 4-3.5" fill="none" stroke="currentColor" strokeWidth="1.5" />
                  </svg>
                </button>
                {pop === 'parts' && (
                  <div className="rv-pop rv-parts">
                    {doc.parts.map((a, i) => (
                      <Fragment key={a.id}>
                        {doc.parts.length > 6 && partFamily(a.name) !== partFamily(doc.parts[i - 1]?.name) && (
                          <small className="rv-family">{partFamily(a.name)}</small>
                        )}
                        <div className="rv-spread">
                          <button
                            aria-current={a.id === part.id ? 'true' : undefined}
                            onClick={() => {
                              const cells = ordered(doc, a.id, 'part'),
                                dest =
                                  cells.find((c) => c.bar <= cell.bar && c.bar + c.bars > cell.bar) ??
                                  cells.find((c) => c.bar >= cell.bar) ??
                                  cells.at(-1);
                              if (dest) changeCell(dest);
                            }}
                          >
                            {a.name || 'Part ' + (i + 1)}
                          </button>
                          {a.id === part.id && (
                            <button
                              aria-label="Rename part"
                              onClick={() => {
                                setName(partName);
                                rename(true);
                                menu(null);
                              }}
                            >
                              ✎
                            </button>
                          )}
                        </div>
                      </Fragment>
                    ))}
                  </div>
                )}
              </div>
              <div className="rv-order">
                <small>Order</small>
                <div className="rv-segment">
                  {(['part', 'system'] as const).map((o) => (
                    <button
                      key={o}
                      title={o === 'part' ? 'Finish this part before the next part' : 'Review each staff of this bar'}
                      aria-label={'By ' + o}
                      aria-pressed={order === o}
                      onClick={() => changeCell(cell, o)}
                    >
                      {o === 'part' ? 'Part' : 'System'}
                    </button>
                  ))}
                </div>
              </div>
            </div>
            {renaming && (
              <form
                className="rv-row"
                onSubmit={(e) => {
                  e.preventDefault();
                  saveName();
                }}
              >
                <input
                  autoFocus
                  aria-label="Part name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Escape') {
                      rename(false);
                      focus();
                    }
                  }}
                />
                <button>Save</button>
              </form>
            )}
            <div className="rv-spread rv-bar-title">
              <h2>Bar {bar.number}</h2>
              <div className="rv-group">
                <button
                  title="Previous bar  ←"
                  aria-label="Previous bar"
                  disabled={!step(partCells, cell, -1)}
                  onClick={() => move(-1)}
                >
                  ‹
                </button>
                <button title="Next bar  →" aria-label="Next bar" onClick={() => move(1)}>
                  ›
                </button>
              </div>
            </div>
            <section className="rv-status">
              <div className="rv-row">
                <button
                  className={'rv-state ' + (cell.checked ? 'checked' : reasons.length ? 'doubt' : '')}
                  disabled={!!original}
                  title="Check or reopen here  C"
                  onClick={() => check(false)}
                >
                  {cell.checked
                    ? '✓  Checked'
                    : cell.expired
                      ? '○  Changed since checked'
                      : reasons.length
                        ? '△  Doubtful'
                        : '○  Not checked'}
                </button>
                {cell.checked && !original && (
                  <button className="rv-quiet" onClick={() => check(false)}>
                    Reopen
                  </button>
                )}
              </div>
              <div className={cell.checked ? 'rv-muted' : ''}>
                {(expanded ? reasons : reasons.slice(0, limit)).map((r, i) => (
                  <button
                    className="rv-reason"
                    key={i}
                    aria-pressed={reasonIndex === i}
                    onClick={() => selectReason(i)}
                  >
                    {r.text}
                  </button>
                ))}
                {reasons.length > limit && (
                  <button className="rv-quiet" onClick={() => expand(!expanded)}>
                    {expanded ? 'Show fewer' : reasons.length - limit + ' more'}
                  </button>
                )}
              </div>
              {suggestions.length > 0 && (
                <div className="rv-suggestions" role="group" aria-label="Suggested fixes">
                  {suggestions.map((s, i) => (
                    <div className="rv-suggestion" key={i}>
                      <div>
                        <strong>{s.label}</strong>
                        {s.reason && <small>{s.reason}</small>}
                      </div>
                      <button
                        aria-label={'Apply ' + s.label}
                        title="Apply this fix. Undo takes it back."
                        onClick={() => {
                          stop();
                          stopTools();
                          state.suggest(s);
                        }}
                      >
                        Apply
                      </button>
                    </div>
                  ))}
                </div>
              )}
              {totals.map(({ voice, beats, total }) => (
                <div key={voice} className="rv-beat-row">
                  {expected !== null && (
                    <div className="rv-beats">
                      {Array.from({ length: Math.min(64, Math.ceil(expected)) }, (_, i) => {
                        const span = Math.min(1, expected - i);
                        return (
                          <i key={i} style={{ flexGrow: span }}>
                            <b
                              style={{
                                width: Math.min(1, Math.max(0, (beats - i) / span)) * 100 + '%',
                              }}
                            />
                          </i>
                        );
                      })}
                      {beats > expected && <i className="rv-excess" style={{ flexGrow: beats - expected }} />}
                    </div>
                  )}
                  <small>
                    {totals.length > 1 && 'Voice ' + voice + ' · '}
                    {beatCount(total, beatType, compound)}
                    {bar.expected === null
                      ? ' quarter beats. The app found no time signature.'
                      : ' of ' + beatCount(bar.expected, beatType, compound) + ' beats'}
                  </small>
                </div>
              ))}
            </section>
            {end ? (
              <section>
                <h3>
                  {allChecked
                    ? 'All ' + doc.progress.total + ' bars are checked.'
                    : partChecked === partCells.length
                      ? partName + ' is done.'
                      : 'End of ' + partName + '.'}
                </h3>
                {!allChecked && (
                  <p>
                    {partChecked} of {partCells.length} bars checked.
                  </p>
                )}
              </section>
            ) : original ? (
              <section>
                <button
                  onClick={() => {
                    edit(
                      (v) => v.bar.cells.map((c) => ({ op: 'cell.restore', page: c.page, target: c.cell })),
                      'Restore this bar',
                      () => showOriginal(null),
                    );
                  }}
                >
                  Restore this bar
                </button>
              </section>
            ) : tool === 'marks' || tool === 'draw' || tool === 'lines' ? (
              <section>
                <div className="rv-spread">
                  <h3>{tool === 'lines' ? 'Bar lines' : tool === 'draw' ? 'Draw a mark' : 'Show marks'}</h3>
                  <button onClick={stopTools}>Done</button>
                </div>
                {tool === 'lines' ? (
                  <p>Drag a line. Hold ⌥ for one staff.</p>
                ) : (
                  <>
                    <p>
                      {tool === 'draw'
                        ? 'Drag a box around the sign.'
                        : chosen
                          ? (chosen.by === 'user' ? 'Added by you' : 'Read by the app') +
                            ' · ' +
                            (doc.classes.find((c) => c.cls === chosen.cls)?.name ?? 'Note head')
                          : 'Select a sign on the scan.'}
                    </p>
                    {tool === 'marks' && all.some((e) => e.notes.some((n) => !n.head && n.by === 'user')) && (
                      <div className="rv-added">
                        <small>Added by you</small>
                        {all.flatMap((e) =>
                          e.notes
                            .filter((n) => !n.head && n.by === 'user')
                            .map((n) => (
                              <button
                                key={n.key}
                                onClick={() => {
                                  stopTools();
                                  pick(n.key);
                                }}
                              >
                                {pitch(n)}
                              </button>
                            )),
                        )}
                      </div>
                    )}
                    {(chosen || tool === 'draw') && (
                      <label>
                        This is a
                        <select aria-label="Musical sign" value={cls} onChange={(e) => setCls(e.target.value)}>
                          {doc.classes.map((c) => (
                            <option key={c.cls} value={c.cls}>
                              {c.name}
                            </option>
                          ))}
                        </select>
                      </label>
                    )}
                    <div className="rv-row rv-mark-actions">
                      {chosen && tool === 'marks' && (
                        <>
                          <button
                            onClick={() =>
                              send(
                                [{ op: 'mark.class', page: cell.page, target: chosen.id, value: cls }],
                                'Relabel mark',
                              )
                            }
                          >
                            Change
                          </button>
                          <button
                            onClick={() =>
                              send([{ op: 'mark.delete', page: cell.page, target: chosen.id }], 'Delete mark')
                            }
                          >
                            Delete mark
                          </button>
                        </>
                      )}
                      {tool !== 'draw' && doc.classes.length > 0 && (
                        <button onClick={() => setTool('draw')}>Draw a mark</button>
                      )}
                    </div>
                  </>
                )}
              </section>
            ) : (
              <section className="rv-note-tools">
                {(adding || event) && (
                  <>
                    <div className="rv-spread">
                      <small>
                        {adding
                          ? tool === 'note'
                            ? 'Add note'
                            : 'Add rest'
                          : event
                            ? (event.kind === 'rest'
                                ? 'Rest '
                                : event.notes.length > 1
                                  ? 'Chord · ' + event.notes.length + ' notes · '
                                  : 'Note ') +
                              (eventIndex + 1) +
                              ' of ' +
                              all.length
                            : 'Empty bar'}
                      </small>
                      <div className="rv-group">
                        <button
                          aria-label="Previous note"
                          title="Previous note  J"
                          disabled={eventIndex <= 0}
                          onClick={() => adjacent(-1)}
                        >
                          ‹
                        </button>
                        <button
                          aria-label="Next note"
                          title="Next note  K"
                          disabled={eventIndex >= all.length - 1}
                          onClick={() => adjacent(1)}
                        >
                          ›
                        </button>
                      </div>
                    </div>
                    <h3>
                      {adding
                        ? tool === 'rest'
                          ? restTitle
                          : (place ? pitchHere(inForce.clef, inForce.key.fifths, place.position) : 'Note') +
                            ' · ' +
                            valueWords(v)
                        : event
                          ? note
                            ? pitch(note) + ' · ' + valueWords(v)
                            : restTitle
                          : 'Add a note or rest'}
                    </h3>
                    {event && event.notes.length > 1 && !adding && (
                      <div className="rv-tones">
                        {[...event.notes]
                          .sort((a, b) => b.position - a.position)
                          .map((n) => (
                            <button key={n.key} aria-pressed={n.key === selected} onClick={() => pick(n.key)}>
                              {pitch(n)}
                            </button>
                          ))}
                      </div>
                    )}
                    <div className="rv-values">
                      {values.map((t, i) => (
                        <button
                          key={t}
                          aria-label={valueWords({ type: t, dots: 0 })}
                          title={valueWords({ type: t, dots: 0 }) + '  ' + i}
                          aria-pressed={v.type === t}
                          disabled={!event && !adding}
                          onMouseEnter={() => {
                            if (!adding) setPreview({ ...v, type: t });
                          }}
                          onMouseLeave={() => setPreview(null)}
                          onClick={() => change(String(i))}
                        >
                          <ValueSign value={{ type: t, dots: 0 }} />
                        </button>
                      ))}
                      <button
                        aria-label="Dot"
                        title="Augmentation dot  ."
                        disabled={!event && !adding}
                        aria-pressed={v.dots > 0}
                        onClick={() => change('.')}
                      >
                        •
                      </button>
                    </div>
                  </>
                )}
                {!adding && event && (
                  <>
                    <div className="rv-spread">
                      <div className="rv-row">
                        {[
                          ['↓', 'ArrowDown'],
                          ['↑', 'ArrowUp'],
                        ].map(([label, key]) => (
                          <button
                            key={key}
                            aria-label={key === 'ArrowUp' ? 'Pitch up' : 'Pitch down'}
                            title={
                              key === 'ArrowUp'
                                ? 'One step up  ↑ · Octave up  ⇧↑'
                                : 'One step down  ↓ · Octave down  ⇧↓'
                            }
                            disabled={!note || adding || (clipped && (note!.position === 20) === (key === 'ArrowUp'))}
                            onClick={() => change(key)}
                          >
                            {label}
                          </button>
                        ))}
                      </div>
                      <div className="rv-row">
                        {(['flat', 'natural', 'sharp'] as const).map((a, i) => (
                          <button
                            className="rv-accidental"
                            key={a}
                            aria-label={a}
                            title={a}
                            disabled={!note || adding}
                            aria-pressed={note?.accidental === a}
                            onClick={() =>
                              send(
                                [
                                  {
                                    op: 'note.accidental',
                                    page,
                                    target: note!.key,
                                    value: note!.accidental === a ? null : a,
                                  },
                                ],
                                'Change printed accidental',
                              )
                            }
                          >
                            {['♭', '♮', '♯'][i]}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div className="rv-note-actions">
                      {button(
                        'Staccato',
                        'S',
                        () => change('s'),
                        event?.articulations.includes('staccato'),
                        !note || adding,
                      )}
                      {button('Tie', 'T', () => change('t'), note?.tie, !note || adding)}
                      {button('Delete', '⌫', () => change('Delete'), undefined, !event || adding)}
                      <button disabled={!note || adding} onClick={() => event && send([{ op: 'event.rest', page, target: event.key }], 'Make rest')}>
                        Make rest
                      </button>
                    </div>
                    <EventSigns event={event} events={voice?.events ?? []} page={cell.page} send={send} />
                  </>
                )}
                <div className="rv-fill">
                  {button('Add note', 'N', () => startInsert('note'), tool === 'note')}
                  {button('Add rest', 'R', () => startInsert('rest'), tool === 'rest')}
                </div>
                {adding && <small>Click on the staff. Esc to stop.</small>}
                {!all.length && !adding && (
                  <button
                    onClick={() =>
                      send(
                        [
                          {
                            op: 'event.insert',
                            page: cell.page,
                            value: {
                              id: userId(),
                              cell: cell.cell,
                              voice: voice?.voice ?? 1,
                              before: null,
                              kind: 'rest',
                              type: 'whole',
                              dots: 0,
                              notes: [],
                              whole_bar: true,
                            },
                          },
                        ],
                        'Add whole-bar rest',
                      )
                    }
                  >
                    Whole-bar rest
                  </button>
                )}
              </section>
            )}
          </div>
          {!original && (
            <div className="rv-check-area">
              <button className="rv-primary" onClick={() => (end ? showEnd() : check(true))}>
                {end
                  ? allChecked
                    ? 'Export…'
                    : remaining.length
                      ? 'Next bar not checked'
                      : nextPartLabel
                  : cell.checked
                    ? 'Next bar not checked'
                    : noNext
                      ? 'Mark checked'
                      : 'Mark checked · Next'}
                <kbd>{end && allChecked ? '⌘E' : '↵'}</kbd>
              </button>
              {end ? (
                !allChecked &&
                (remaining.length && nextPart ? (
                  <button className="rv-quiet" onClick={goNextPart}>
                    {nextPartLabel}
                  </button>
                ) : (
                  <button className="rv-quiet" onClick={() => dispatch('export')}>
                    Export…
                  </button>
                ))
              ) : (
                <button
                  className="rv-quiet"
                  disabled={!doubtful}
                  title={doubtful ? 'Next doubtful  D' : 'No doubtful bar is left in ' + partName + '.'}
                  onClick={doubt}
                >
                  Next doubtful <kbd>D</kbd>
                </button>
              )}
            </div>
          )}
        </aside>
      </main>
      <footer className="rv-footer rv-menu-anchor">
        <progress max={doc.progress.total || 1} value={doc.progress.checked} />
        <button onClick={() => scoreMenu('progress')}>
          {doc.progress.checked} of {doc.progress.total} bars checked · {partName}{' '}
          {partCells.filter((c) => c.checked).length} of {partCells.length}
        </button>
        {pop === 'progress' && (
          <div className="rv-pop above">
            {doc.parts.map((p, i) => {
              const cells = doc.cells.filter((c) => c.part === p.id);
              return (
                <div className="rv-spread" key={p.id}>
                  {p.name || 'Part ' + (i + 1)}
                  <small>
                    {cells.filter((c) => c.checked).length} of {cells.length}
                  </small>
                </div>
              );
            })}
          </div>
        )}
      </footer>
      {keysOpen && (
        <Sheet
          title="Keys"
          close={() => {
            setKeysOpen(false);
            focus();
          }}
        >
          <dl className="rv-key-list">
            {[
              ['Previous / next bar', '←  →'],
              ['Previous / next note', 'J  K'],
              ['Pitch down / up', '↓  ↑'],
              ['Octave down / up', '⇧↓  ⇧↑'],
              ['Value: whole to thirty-second', '0–5'],
              ['Dot', '.'],
              ['Staccato / tie', 'S  T'],
              ['Add note / rest', 'N  R'],
              ['Keep adding', '⇧N  ⇧R'],
              ['Delete note or rest', '⌫'],
              ['Play bar / with previous', 'P  L'],
              ['Play all parts', '⇧P'],
              ['Mark checked · Next', '↵'],
              ['Check or reopen here', 'C'],
              ['Next doubtful', 'D'],
              ['Clean scan', 'Hold Space'],
              ['Leave tool', 'Esc'],
              ['Undo / redo', '⌘Z  ⇧⌘Z'],
              ['Export', '⌘E'],
            ].map(([label, hint]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{hint}</dd>
              </div>
            ))}
          </dl>
        </Sheet>
      )}
      {range && (
        <RangeSheet
          initial={range.kind}
          carriedKey={range.carriedKey}
          cell={cell}
          bar={view.bar}
          doc={doc}
          close={() => {
            setRange(null);
            focus();
          }}
          apply={(change) => {
            setRange(null);
            send(
              [{ op: 'score.change', target: { cell: cell.cell, page: cell.page }, value: change }],
              'Change ' + change.kind + ' from bar ' + bar.number,
            );
            focus();
          }}
        />
      )}
    </div>
  );
}
