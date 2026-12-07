import { useEffect, useState } from 'react';
import type { FlowApi } from '../../shared/api';
import type { EditorClient, ExportSummary } from '../../shared/editor';
import { EXPORTS, type ExportFormat } from '../../shared/flow';
import { useEngraving, type Engraving } from '../flow/Score';
import { Sheet } from '../flow/Sheets';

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
export function EditorExport({ client, flow, document, skipped, onClose }: {
  client: EditorClient; flow: FlowApi; document: string; skipped: boolean; onClose(): void;
}) {
  const [summary,setSummary] = useState<ExportSummary | null>(null);
  const [format,setFormat] = useState<ExportFormat>('mxl');
  const [xml, setXml] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const engraving = useEngraving(xml);
  useEffect(() => {
    let current = true;
    client.exportSummary().then((next) => current && setSummary(next), (e: Error) => current && setError(e.message));
    flow.get(document, '/musicxml').then((r) => {
      if (r.status !== 200) throw new Error('The notes could not be prepared.');
      if (current) setXml(new TextDecoder().decode(r.body));
    }).catch((e: Error) => current && setError(e.message));
    return () => { current = false; };
  }, [client, flow, document]);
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
  const engraved = !!engraving && !('error' in engraving);
  return <Sheet label="Export" className="export editor-export" onClose={() => { if (!busy) onClose(); }}>
    <h3>Export</h3>
    <div className="choices-list" role="radiogroup" aria-label="Format">{EXPORTS.map((f) =>
      <button key={f.format} className="choice" role="radio" aria-checked={format === f.format}
        disabled={busy || (!engraved && (f.format === 'midi' || f.format === 'pdf'))} onClick={() => setFormat(f.format)}>
        <span className="radio" />{f.label}<small className="ext">.{f.extension}</small></button>)}</div>
    {summary && <>
      <div className="export-parts">{summary.parts.map((part,i) => {
        const checked = rangeCount(part.checked), total = checked+rangeCount(part.unchecked);
        return <div key={part.id} title={part.name ?? undefined}><span>{part.name || `Part ${i+1}`}</span>
          <progress aria-label={`Bars checked for ${part.name || 'part '+(i+1)}`} value={checked} max={total || 1} />
          <small>{checked} of {total}</small></div>;
      })}</div>
      <p>{summary.total === summary.checked ? 'All bars are checked.' :
        `${summary.total-summary.checked} of ${summary.total} bars are not checked. The file lists them.`}</p>
      {summary.questions > 0 && <p>{skipped ? 'Instruments not checked' :
        `${summary.questions} ${summary.questions === 1 ? 'question' : 'questions'} about the instruments`}</p>}
      {summary.systems_joined?.map((line,i) => <p key={i}>{line}</p>)}
    </>}
    {error && <p role="alert" className="sheet-error">{error}</p>}
    <div className="buttons"><button className="tb text" disabled={busy} onClick={onClose}>Cancel</button>
      <button className="tb text solid" autoFocus disabled={busy} onClick={() => void save(format)}>{busy ? 'Exporting' : 'Export'}</button></div>
  </Sheet>;
}

/** Each entry is one printed bar number or an inclusive range, such as 14–17. */
function rangeCount(ranges: string[]) {
  return ranges.reduce((n, range) => {
    const pair = /^(\d+)\s*[–-]\s*(\d+)$/.exec(range);
    return n + (pair ? Math.max(1, Number(pair[2])-Number(pair[1])+1) : 1);
  },0);
}
