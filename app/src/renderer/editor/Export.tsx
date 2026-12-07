import { useEffect, useState } from 'react';
import type { FlowApi } from '../../shared/api';
import type { ExportFormat } from '../../shared/flow';
import { useEngraving, type Engraving } from '../flow/Score';
import { ExportSheet } from '../flow/Sheets';

export async function exportScore(flow: FlowApi, document: string, format: ExportFormat, engraving: Engraving) {
  let payload: string | string[] | undefined;
  if (format === 'midi' || format === 'pdf') {
    if (!engraving || 'error' in engraving) throw new Error('The notes could not be prepared.');
    payload = format === 'midi' ? engraving.tk.renderToMIDI()
      : Array.from({ length: engraving.pages }, (_, i) => engraving.tk.renderToSVG(i + 1));
  }
  return flow.export(document, format, payload);
}

/** Load the corrected score when the sheet opens. MIDI and PDF use this engraving. */
export function EditorExport({ flow, document, onClose }: { flow: FlowApi; document: string; onClose(): void }) {
  const [xml, setXml] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const engraving = useEngraving(xml);
  useEffect(() => {
    let current = true;
    flow.get(document, '/musicxml').then((r) => {
      if (r.status !== 200) throw new Error('The notes could not be prepared.');
      if (current) setXml(new TextDecoder().decode(r.body));
    }).catch((e: Error) => current && setError(e.message));
    return () => { current = false; };
  }, [flow, document]);
  const save = async (format: ExportFormat) => {
    setBusy(true);
    try {
      const result = await exportScore(flow, document, format, engraving);
      if (result.ok) onClose();
      else setError(result.error ?? null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally { setBusy(false); }
  };
  return <ExportSheet busy={busy} error={error} engraved={!!engraving && !('error' in engraving)}
    onClose={onClose} onExport={(format) => void save(format)} />;
}
