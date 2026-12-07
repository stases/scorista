// The app's default mode: files in, a preview of what was read, MusicXML out. The start screen takes files (drop, Open,
// the Dock, Open With) and lists the documents read before; a document shows its pages as they are read, the scan next
// to the reading, and exports. Everything that touches files or the engine happens in the main process (api.flow).

import { useCallback, useEffect, useState } from 'react';
import type { Command, FlowApi, ScoristaApi } from '../../shared/api';
import { active, type DocumentInfo, type EngineState, type Reading } from '../../shared/flow';
import { DocumentView } from './DocumentView';
import { About, EngineBanner } from './Sheets';
import { Start } from './Start';
import { UpdateLine, UpdateSheet, useUpdateStatus } from './Updates';

export function Flow({ api, flow, dark, onTheme, updates, onUpdatesClose }: {
  api: ScoristaApi; flow: FlowApi; dark: boolean; onTheme(): void; updates: boolean; onUpdatesClose(): void;
}) {
  const [documents, setDocuments] = useState<DocumentInfo[] | null>(null);
  const [readings, setReadings] = useState<Map<string, Reading>>(new Map());
  const [engine, setEngine] = useState<EngineState>({ state: 'starting' });
  const [open, setOpen] = useState<string | null>(null);
  const [about, setAbout] = useState(false);
  const [showUpdates, setShowUpdates] = useState(false);
  const [refused, setRefused] = useState<string[]>([]);
  const [dropping, setDropping] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const update = useUpdateStatus(api.updates);

  useEffect(() => {
    let current = true;
    flow.state().then((s) => {
      if (!current) return;
      setDocuments(s.documents);
      setReadings((old) => new Map([...s.readings.map((r) => [r.document, r] as const), ...old]));
      setEngine(s.engine);
      if (s.show) setOpen(s.show);
    }, () => {
      if (!current) return;
      setDocuments([]);
      setProblem('The documents cannot be read.');
    });
    const off = [
      flow.onDocuments(setDocuments),
      flow.onReading((r) => setReadings((old) => new Map(old).set(r.document, r))),
      flow.onEngine(setEngine),
      flow.onShow(setOpen),
      flow.onRefused(setRefused),
    ];
    return () => {
      current = false;
      off.forEach((f) => f());
    };
  }, [flow]);

  useEffect(() => api.onCommand((command: Command) => {
    if (command === 'documents') setOpen(null);
    else if (command === 'about') setAbout(true);
  }), [api]);

  // Files dropped anywhere on the window.
  useEffect(() => {
    let depth = 0;
    const files = (e: DragEvent) => !!e.dataTransfer?.types.includes('Files');
    const enter = (e: DragEvent) => {
      if (!files(e)) return;
      depth += 1;
      setDropping(true);
    };
    const leave = () => {
      depth = Math.max(0, depth - 1);
      if (!depth) setDropping(false);
    };
    const over = (e: DragEvent) => e.preventDefault();
    const drop = (e: DragEvent) => {
      e.preventDefault();
      depth = 0;
      setDropping(false);
      const list = [...(e.dataTransfer?.files ?? [])];
      if (list.length) {
        setRefused([]);
        flow.drop(list);
      }
    };
    window.addEventListener('dragenter', enter);
    window.addEventListener('dragleave', leave);
    window.addEventListener('dragover', over);
    window.addEventListener('drop', drop);
    return () => {
      window.removeEventListener('dragenter', enter);
      window.removeEventListener('dragleave', leave);
      window.removeEventListener('dragover', over);
      window.removeEventListener('drop', drop);
    };
  }, [flow]);

  const openFiles = useCallback(() => {
    setRefused([]);
    flow.open();
  }, [flow]);

  const inset = api.platform === 'darwin';
  const theme = ['sv', 'flow', dark ? 't-dark' : 't-light', dropping ? 'dropping' : ''].join(' ');
  const doc = open ? documents?.find((d) => d.id === open) : undefined;
  const line = api.updates && update && <UpdateLine status={update} onOpen={() => setShowUpdates(true)} />;
  return (
    <div className={theme}>
      {doc ? (
        <DocumentView key={doc.id} api={api} flow={flow} doc={doc} reading={readings.get(doc.id) ?? null} engine={engine}
          othersReading={[...readings.values()].some((r) => r.document !== doc.id && active(r))}
          inset={inset} dark={dark} onTheme={onTheme} onBack={() => setOpen(null)} banner={<><EngineBanner engine={engine} flow={flow} />{line}</>} />
      ) : (
        <Start flow={flow} documents={documents} readings={readings} inset={inset} dark={dark} onTheme={onTheme} onOpen={openFiles}
          onShow={setOpen} refused={refused} problem={problem}
          banner={<>{[...readings.values()].some((r) => r.state !== 'done' && r.state !== 'stopped') && <EngineBanner engine={engine} flow={flow} />}{line}</>} />
      )}
      {about && <About flow={flow} onClose={() => setAbout(false)} />}
      {(updates || showUpdates) && (
        <UpdateSheet api={api.updates} status={update} onClose={() => {
          setShowUpdates(false);
          onUpdatesClose();
        }} />
      )}
    </div>
  );
}
