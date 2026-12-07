import { useCallback, useEffect, useRef, useState } from 'react';
import {
  type CommandRequest,
  type EditorClient,
  type DocumentModel,
  type CellInfo,
  type Cursor,
  type Op,
} from '../../shared/editor';
import { cellId, ordered, sameCell, type DetailedBar } from './music';

export interface OpenBar {
  doc: DocumentModel;
  cell: CellInfo;
  bar: DetailedBar;
  order: Cursor['order'];
}
type Action = (current: OpenBar) => Promise<void>;
export function useReview(client: EditorClient) {
  const [view, setView] = useState<OpenBar | null>(null),
    [busy, setBusy] = useState(false),
    [message, notice] = useState(''),
    [fault, setFault] = useState('');
  const current = useRef<OpenBar | null>(null),
    queue = useRef(Promise.resolve()),
    epoch = useRef(0),
    pending = useRef(0);
  const activeClient = useRef<EditorClient | null>(null);
  const ensureCurrent = () => {
    if (activeClient.current !== client) throw new Error('Document closed.');
  };
  const originals = useRef(new Map<string, DetailedBar>());
  const retryRequest = useRef<CommandRequest | null>(null);
  const retryStep = useRef<{ revision: number; cell: string } | null>(null);
  const open = useCallback(
    async (doc: DocumentModel, c: CellInfo, order: Cursor['order'], save = false) => {
      const generation = epoch.current;
      const bar = (await client.bar(c.part, c.bar, 0)) as DetailedBar;
      if (generation !== epoch.current) return;
      const k = c.part + '/' + c.bar;
      if (!doc.cells.some((o) => o.part === c.part && o.bar === c.bar && o.edited)) originals.current.set(k, bar);
      const next = { doc, cell: c, bar, order };
      current.current = next;
      setView(next);
      if (save) await client.cursor({ part: c.part, bar: c.bar, order });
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
        doc.cells.find((c) => c.part === doc.cursor?.part && c.bar === doc.cursor.bar) ||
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
    originals.current.clear();
    retryRequest.current = null;
    retryStep.current = null;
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
  const run = (action: Action) => {
    const gen = epoch.current;
    pending.current++;
    setBusy(true);
    queue.current = queue.current
      .then(async () => {
        if (gen !== epoch.current || !current.current) return;
        setFault('');
        retryRequest.current = null;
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
    await refresh(v);
    ensureCurrent();
    // One undo is a complete bar restore only when this was its first and only edit.
    const local = req.ops.every((op) => 'page' in op && /^(note|event)\./.test(op.op));
    retryStep.current =
      result.transaction && local && !v.cell.edited ? { revision: result.revision, cell: cellId(v.cell) } : null;
    notice(
      result.transaction
        ? result.reopened.length
          ? result.reopened.length + ' checks reopened.'
          : ''
        : 'Already set.',
    );
    return result;
  };
  const write = (v: OpenBar, ops: Op[], label: string) =>
    submit(v, { request: crypto.randomUUID(), base_revision: v.doc.revision, label, ops });
  const retry = () => {
    const req = retryRequest.current;
    run(async (v) => {
      if (req) await submit(v, req);
      else await refresh(v);
    });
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
  const history = (dir: 'undo' | 'redo') =>
    run(async (v) => {
      if (!v.doc[dir]) return;
      const res = await client[dir](v.doc.revision);
      ensureCurrent();
      await refresh(v);
      ensureCurrent();
      notice((dir === 'undo' ? 'Undid ' : 'Redid ') + res.label + '.');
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
    history,
    refresh,
    retry,
    canRestore:
      view && retryStep.current?.revision === view.doc.revision && retryStep.current.cell === cellId(view.cell),
    original: view?.bar.original ?? (view && originals.current.get(view.cell.part + '/' + view.cell.bar)),
  };
}
