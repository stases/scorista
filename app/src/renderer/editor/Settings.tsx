import { useEffect, useState } from 'react';
import type { DocumentModel, EditorClient, Settings } from '../../shared/editor';
import { Sheet } from '../flow/Sheets';

export function InstrumentSettings({ client, onChange, onClose }: {
  client: EditorClient; onChange(): void; onClose(): void;
}) {
  const [model,setModel] = useState<DocumentModel | null>(null);
  const [error,setError] = useState('');
  const [busy,setBusy] = useState(false);
  useEffect(() => {
    let current = true;
    client.document().then((doc) => current && setModel(doc), (e: Error) => current && setError(e.message));
    return () => { current = false; };
  },[client]);
  async function change(instrument_rows: Settings['instrument_rows']) {
    if (!model || model.settings.instrument_rows === instrument_rows || busy) return;
    setBusy(true); setError('');
    try {
      await client.settings({ instrument_rows }, model.revision);
      onChange();
      setModel(await client.document());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setModel(await client.document().catch(() => null));
    } finally { setBusy(false); }
  }
  return <Sheet label="Settings" className="instrument-settings" onClose={() => { if (!busy) onClose(); }}>
    <div className="panel-title"><h3>Instrument rows</h3><button className="quiet" title="Close Settings" aria-label="Close Settings" onClick={onClose} disabled={busy}>×</button></div>
    <div className="choices-list" role="radiogroup" aria-label="Instrument rows">
      {(['ask','auto'] as const).map((setting) => <button className="choice" role="radio" key={setting} disabled={!model || busy}
        autoFocus={setting === 'ask'} aria-checked={model?.settings.instrument_rows === setting} onClick={() => void change(setting)}>
        <span className="radio" />{setting === 'ask' ? 'Ask when unsure' : 'Decide automatically'}</button>)}
    </div>
    <p>Ask: the app asks about staves that it cannot place. Automatic: the app decides alone.</p>
    <p>Only orchestral scores have questions.</p>
    {error && <p role="alert">{error}</p>}
  </Sheet>;
}
