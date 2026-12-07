import { useEffect } from 'react';
import type { Commands } from '../src/renderer/editor/Editor';

export function NotesPass(p: { title: string; commands: Commands; onStructure(): void; onBack(): void; onExport(): Promise<void> }) {
  useEffect(() => p.commands.on((c) => { if (c === 'export') void p.onExport(); }), [p]);
  return <section aria-label="Reviewing notes"><h1>{p.title}</h1>
    <button onClick={p.onStructure}>Instrument rows…</button><button onClick={p.onBack}>Back to preview</button></section>;
}
