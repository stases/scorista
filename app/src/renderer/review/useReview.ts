import { useCallback, useEffect, useRef, useState } from 'react';
import {
  type BarSuggestion,
  type BarView,
  type CommandRequest,
  type EditorClient,
  type DocumentModel,
  type CellInfo,
  type Cursor,
  type Op,
} from '../../shared/editor';
import { cellId, ordered, sameCell, pitch, valueWords } from './music';

const actions: Record<string, string> = {
  'Set instruments': 'instruments set',
  'Delete note': 'note deleted',
  'Delete rest': 'rest deleted',
  'Make rest': 'changed to a rest',
  'Add chord tone': 'chord tone added',
  'Insert note': 'note added',
  'Insert rest': 'rest added',
  'Add whole-bar rest': 'whole-bar rest added',
  'Raise pitch': 'pitch raised',
  'Lower pitch': 'pitch lowered',
  'Change augmentation dot': 'dot changed',
  'Change staccato': 'staccato changed',
  'Change tie': 'tie changed',
  'Change printed accidental': 'accidental changed',
  'Draw a mark': 'mark added',
  'Delete mark': 'mark deleted',
  'Relabel mark': 'mark relabelled',
  'Move mark': 'mark moved',
  'Move bar line': 'bar line moved',
  'Redraw bar': 'bar redrawn',
  'Restore this bar': 'bar restored',
  'Split system': 'system split',
  'Join systems': 'systems joined',
};
export function historyAction(label: string) {
  return (
    actions[label] ??
    label
      .replace(/^Set value to /, 'value set to ')
      .replace(/^Rename part to /, 'part renamed to ')
      .replace(/^Change (clef|key|time) from /, '$1 changed from ')
      .replace(/^Check (.+)/, '$1 checked')
      .replace(/^Reopen (.+)/, '$1 reopened')
      .replace(/^Name (.+)/, '$1 named')
      .replace(/^Set instrument to /, 'instrument set to ')
  );
}
/** The engine's suggested fixes for the bar on screen: none on the original reading, and none when the bar was read
 * at another revision than the document (stale). Malformed entries are left out. */
export function suggestionsFor(bar: BarView | null | undefined, revision: number, original = false): BarSuggestion[] {
  if (!bar || original || bar.revision !== revision || !Array.isArray(bar.suggestions)) return [];
  return bar.suggestions.filter(
    (s) => !!s && typeof s.label === 'string' && !!s.label && Array.isArray(s.ops) && s.ops.length > 0,
  );
}
/** The chosen suggestion as the newest reading of the bar still offers it (same name, same ops), or undefined. */
export function sameSuggestion(bar: BarView | null | undefined, revision: number, chosen: BarSuggestion) {
  const ops = JSON.stringify(chosen.ops);
  return suggestionsFor(bar, revision).find((s) => s.label === chosen.label && JSON.stringify(s.ops) === ops);
}
export function failedChange(req: CommandRequest, bar: BarView) {
  // A change of several steps (a suggested fix, a restored bar) is named as a whole.
  if (req.ops.length > 1) return 'Change: ' + req.label.replace(/^./, (c) => c.toLowerCase()) + '.';
  const op = req.ops[0];
  const target = 'target' in op ? op.target : undefined;
  const event = bar.voices.flatMap((v) => v.events).find((e) => e.key === target || e.notes.some((n) => n.key === target));
  const note = event?.notes.find((n) => n.key === target);
  const subject = note ? pitch(note) : event?.notes.length ? event.notes.map(pitch).join(' and ') : 'the rest';
  let action = req.label.replace(/^./, (c) => c.toLowerCase());
  if (event) {
    switch (op.op) {
      case 'event.duration': action = (req.label === 'Change augmentation dot' ? 'dot on ' : 'value of ') + subject; break;
      case 'event.articulation': action = op.value.name + ' on ' + subject; break;
      case 'event.fermata': action = 'fermata on ' + subject; break;
      case 'event.tremolo': action = 'tremolo on ' + subject; break;
      case 'note.accidental': action = 'accidental on ' + subject; break;
      case 'note.tie': action = 'tie on ' + subject; break;
      case 'note.position': action = 'pitch of ' + subject; break;
      case 'note.delete': case 'event.delete': action = 'delete ' + subject; break;
      case 'event.rest': action = 'turn ' + subject + ' into a rest'; break;
      case 'note.add': action = 'add a chord tone to ' + subject; break;
    }
  }
  return 'Change: ' + action + '.';
}
export interface OpenBar {
  doc: DocumentModel;
  cell: CellInfo;
  bar: BarView;
  order: Cursor['order'];
}
type Action = (current: OpenBar) => Promise<void>;
export function useReview(client: EditorClient) {
  const [view, setView] = useState<OpenBar | null>(null),
    [busy, setBusy] = useState(false),
    [message, setMessage] = useState(''),
    [undoMessage, setUndoMessage] = useState(false),
    [fault, setFault] = useState('');
  const current = useRef<OpenBar | null>(null),
    queue = useRef(Promise.resolve()),
    epoch = useRef(0),
    pending = useRef(0);
  const activeClient = useRef<EditorClient | null>(null);
  const ensureCurrent = () => {
    if (activeClient.current !== client) throw new Error('Document closed.');
  };
  const retryRequest = useRef<CommandRequest | null>(null);
  const notice = (text: string, undo = false) => {
    setMessage(text);
    setUndoMessage(undo);
  };
  useEffect(() => {
    if (!message) return;
    const timeout = setTimeout(() => setMessage(''), message.startsWith('No change.') ? 3000 : 6000);
    return () => clearTimeout(timeout);
  }, [message]);
  const open = useCallback(
    async (doc: DocumentModel, c: CellInfo, order: Cursor['order'], save = false) => {
      const generation = epoch.current;
      if (save) await client.cursor({ part: c.part, bar: c.bar, order, ...(c.staff === 2 ? { staff: c.staff } : {}) });
      const bar = await client.bar(c.part, c.bar, 0);
      if (generation !== epoch.current) return;
      const next = { doc, cell: c, bar, order };
      current.current = next;
      setView(next);
    },
    [client],
  );
  const refresh = useCallback(
    async (previous?: OpenBar | null) => {
      const generation = epoch.current;
      const doc = await client.document();
      if (generation !== epoch.current) return;
      const cursor = previous ?? doc.cursor;
      const c =
        (previous && doc.cells.find((c) => sameCell(c, previous.cell))) ||
        doc.cells.find(
          (c) => c.part === doc.cursor?.part && c.bar === doc.cursor.bar && c.staff === (doc.cursor.staff ?? 1),
        ) ||
        ordered(doc, doc.parts[0]?.id, 'part')[0] ||
        doc.cells[0];
      if (!c) {
        setFault('The app found no bars in this document.');
        current.current = null;
        setView(null);
        return;
      }
      await open(doc, c, cursor?.order ?? 'part');
    },
    [client, open],
  );
  useEffect(() => {
    const generation = ++epoch.current;
    activeClient.current = client;
    pending.current = 0;
    setBusy(false);
    notice('');
    current.current = null;
    retryRequest.current = null;
    setView(null);
    setFault('');
    queue.current = refresh().catch((e) => {
      if (generation === epoch.current) setFault(String(e.message ?? e));
    });
    return () => {
      activeClient.current = null;
      epoch.current++;
    };
  }, [refresh]);
  const run = (action: Action, recovering = false) => {
    const gen = epoch.current;
    pending.current++;
    setBusy(true);
    queue.current = queue.current
      .then(async () => {
        if (gen !== epoch.current || !current.current) return;
        if (retryRequest.current && !recovering) return;
        setFault('');
        notice('');
        try {
          await action(current.current);
        } catch (e) {
          if (gen !== epoch.current) return;
          if ((e as { status?: number }).status === 409) {
            await refresh(current.current);
            notice('This score changed elsewhere. The bar has been reloaded.');
          } else setFault(e instanceof Error ? e.message : String(e));
        }
      })
      .catch((e) => {
        if (gen === epoch.current) setFault(String(e.message ?? e));
      })
      .finally(() => {
        if (gen === epoch.current && --pending.current === 0) setBusy(false);
      });
  };
  const submit = async (v: OpenBar, req: CommandRequest) => {
    retryRequest.current = null;
    let result;
    try {
      result = await client.command(req);
    } catch (e) {
      if (activeClient.current === client && (e as { status?: number }).status !== 409) retryRequest.current = req;
      throw e;
    }
    ensureCurrent();
    try {
      await refresh(v);
    } catch {
      throw new Error('Saved. The drawing is not ready.');
    }
    ensureCurrent();
    const op = req.ops[0];
    const announcements: Partial<Record<Op['op'], string>> = {
      'note.add': 'Chord tone added.',
      'note.delete': 'Note deleted.',
      'event.delete': 'Rest deleted.',
      'event.rest': 'Changed to a rest.',
      'barline.move': 'Bar line moved.',
      'cell.restore': 'Bar restored.',
      'part.name': 'Part renamed.',
      'mark.add': 'Mark added.',
      'mark.class': 'Mark changed.',
      'mark.delete': 'Mark deleted.',
      'mark.move': 'Mark moved.',
    };
    if (result.transaction && op.op !== 'review.set') {
      let text = announcements[op.op];
      if (op.op === 'event.insert') text = op.value.kind === 'rest' ? 'Rest added.' : 'Note added.';
      if (op.op === 'score.change') {
        const numbers =
          current.current?.doc.cells
            .filter((c) => c.part === v.cell.part && result.cells.some((r) => r.cell === c.cell && r.page === c.page))
            .map((c) => c.bar) ?? [];
        const last = v.doc.bars[Math.max(v.cell.bar, ...numbers)]?.number;
        text =
          op.value.kind[0].toUpperCase() +
          op.value.kind.slice(1) +
          ' changed in ' +
          (last === v.bar.number ? 'bar ' + last : 'bars ' + v.bar.number + '–' + last) +
          '.';
      }
      if (text) notice(text, true);
    } else if (!result.transaction) {
      const value = op.op === 'event.duration' && valueWords(op.value);
      notice(
        value
          ? 'No change. The note is already ' + (/^[aeiou]/.test(value) ? 'an ' : 'a ') + value + '.'
          : 'No change.',
      );
    }
    return result;
  };
  const write = (v: OpenBar, ops: Op[], label: string) =>
    submit(v, { request: crypto.randomUUID(), base_revision: v.doc.revision, label, ops });
  const retry = (discard = false) => {
    const req = retryRequest.current;
    if (discard) retryRequest.current = null;
    run(async (v) => {
      if (req && !discard) await submit(v, req);
      else await refresh(v);
    }, true);
  };
  const edit = (make: (v: OpenBar) => Op[] | undefined, label: string, done?: (v: OpenBar) => void) => {
    const anchor = view && cellId(view.cell);
    run(async (v) => {
      if (cellId(v.cell) !== anchor) return;
      const ops = make(v);
      if (!ops?.length) return;
      await write(v, ops, label);
      if (current.current) done?.(current.current);
    });
  };
  /** Apply a suggested fix the user chose: all its ops in one command, so that one undo takes it back. Only when the
   * bar is still the one it was offered for and the newest reading of it still offers the same fix. */
  const suggest = (chosen: BarSuggestion) => {
    const anchor = view && cellId(view.cell);
    run(async (v) => {
      if (cellId(v.cell) !== anchor) return;
      const s = sameSuggestion(v.bar, v.doc.revision, chosen);
      if (!s) {
        notice('This suggestion no longer fits the bar. Nothing was changed.');
        return;
      }
      const result = await write(v, s.ops, s.label);
      if (result.transaction) notice('Applied “' + s.label + '”.', true);
    });
  };
  const history = (dir: 'undo' | 'redo') =>
    run(async (v) => {
      if (!v.doc[dir]) return;
      const res = await client[dir](v.doc.revision);
      ensureCurrent();
      await refresh(v);
      ensureCurrent();
      notice((dir === 'undo' ? 'Undone: ' : 'Done again: ') + historyAction(res.label) + '.');
    });
  return {
    view,
    current,
    busy,
    message,
    notice,
    fault,
    setFault,
    run,
    open,
    write,
    edit,
    suggest,
    history,
    refresh,
    retry,
    settled: () => queue.current,
    undoMessage,
    pendingLabel: retryRequest.current && view ? failedChange(retryRequest.current, view.bar) : null,
    pendingOp: retryRequest.current?.ops[0],
  };
}
