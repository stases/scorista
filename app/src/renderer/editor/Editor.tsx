import { useCallback, useEffect, useMemo, useState } from 'react';
import type { FlowApi, ScoristaApi } from '../../shared/api';
import type { PageSummary } from '../../shared/stage';
import { NotesPass } from '../review/NotesPass';
import { makeEditorClient } from './client';
import { EditorExport } from './Export';
import { Structure } from './structure/Structure';

export type EditorCommand = 'undo' | 'redo' | 'export';
export interface Commands { on(listener: (c: EditorCommand) => void): () => void }

export function Editor({ api, flow, document, title, pages, instruments, dark, onTheme, onBack, skipped, onSkip, settingsVersion }: {
  api: ScoristaApi; flow: FlowApi; document: string; title: string; pages: PageSummary[];
  instruments: boolean; skipped: boolean; onSkip(): void; settingsVersion: number; dark: boolean; onTheme(): void; onBack(): void;
}) {
  const client = useMemo(() => makeEditorClient(flow, document), [flow, document]);
  const [skipEntry] = useState(skipped);
  const [step, setStep] = useState<'notes' | 'structure' | null>(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [exporting, setExporting] = useState(false);
  const commands: Commands = useMemo(() => ({
    on: (listen) => api.onCommand((c) => {
      if (c !== 'undo' && c !== 'redo' && c !== 'export') return;
      if (c !== 'export' && window.document.activeElement?.closest('input,textarea,[contenteditable=true]')) {
        window.document.execCommand(c);
        return;
      }
      if (!exporting && !window.document.querySelector('[role=dialog]')) listen(c);
    }),
  }), [api, exporting]);
  useEffect(() => {
    api.setMode?.('review');
    return () => api.setMode?.('flow');
  }, [api]);
  useEffect(() => {
    let current = true;
    setError('');
    client.document().then((model) => current && setStep((instruments || (model.structure_first && !skipEntry)) ? 'structure' : 'notes'),
      (e: Error) => current && setError(e.message));
    return () => { current = false; };
  }, [client, attempt, skipEntry, instruments]);
  const pageImage = useCallback((page: string) => `scorista://page/document/${document}/${encodeURIComponent(page)}`, [document]);
  const props = { client, title, pageImage, dark, onTheme, onBack, commands, onExport: async () => setExporting(true) };
  return <><div className="document-content" inert={exporting}>
    {step === 'notes' && <NotesPass key={settingsVersion} {...props} onStructure={() => setStep('structure')} />}
    {step === 'structure' && <Structure {...props} pages={pages} settingsVersion={settingsVersion} onSkip={onSkip} inset={api.platform === 'darwin'} onContinue={() => setStep('notes')} />}
    {!step && <><div className={'toolbar' + (api.platform === 'darwin' ? ' inset' : '')}>
      <button className="tb text" onClick={onBack}>Back to preview</button><strong>{title}</strong></div>
      <div className="empty" role="status">{error || 'Opening the score…'} {error &&
        <button className="tb text" onClick={() => setAttempt(attempt + 1)}>Try again</button>}</div></>}
    </div>{exporting && <EditorExport client={client} skipped={skipped} flow={flow} document={document} onClose={() => setExporting(false)}
      onInstruments={step ? () => { setExporting(false); setStep('structure'); } : undefined} />}
  </>;
}
