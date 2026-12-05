// The project at the left of the page in edit mode: its pages with their state and flags, adding pages, the flags of
// the page shown, and the page's and the document's actions.

import { useRef, useState } from 'react';
import type { Upload } from '../../shared/service';
import type { Flag, PageSummary } from '../../shared/stage';
import { icon } from '../Toolbar';

interface Props {
  pages: PageSummary[];
  page: string;
  onPage(id: string): void;
  upload: Upload | null;
  onAdd(file: File): void;
  flags: Flag[];
  current: Flag | null;
  where(flag: Flag): string;
  onFlag(flag: Flag): void;
  onStep(step: 1 | -1): void;
  accepted: boolean;
  onAccept(): void;
  onExport(): void;
  service: string;
  onService(address: string): void;
}

export function Sidebar(p: Props) {
  const file = useRef<HTMLInputElement>(null);
  const [editing, setEditing] = useState(false);
  return (
    <aside className="sidebar">
      <div className="list-head"><span>Pages</span></div>
      <div className="pages">
        {p.pages.map((s) => (
          <button key={s.id} className="row" aria-pressed={s.id === p.page} onClick={() => p.onPage(s.id)}>
            <span className="cls">
              <span className={`state ${s.state}`} aria-hidden="true" />
              Page {s.number}
            </span>
            <span className="meta">
              <span className="muted">{s.state}</span>
              {s.flags > 0 && <span className="count flagged">{s.flags}</span>}
            </span>
          </button>
        ))}
        {p.upload ? (
          <div className="upload">
            <span className="muted">{p.upload.phase === 'reading' ? 'Reading' : 'Sending'}</span>
            <div className={p.upload.phase === 'reading' || p.upload.sent === null ? 'bar busy' : 'bar'}>
              <div style={{ width: p.upload.phase === 'sending' && p.upload.sent !== null ? `${p.upload.sent * 100}%` : undefined }} />
            </div>
          </div>
        ) : (
          <button className="row add" onClick={() => file.current?.click()}>Add pages…</button>
        )}
        <input ref={file} type="file" accept="image/*,application/pdf" hidden onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = '';
          if (f) p.onAdd(f);
        }} />
      </div>
      <div className="list-head">
        <span>Flags <span className="muted">{p.flags.length}</span></span>
        <span className="group">
          <button className="tb" aria-label="Previous flag" disabled={p.flags.length === 0} onClick={() => p.onStep(-1)}>
            <svg {...icon} width="12" height="12" viewBox="0 0 14 14" strokeWidth="1.6"><path d="M9 2.5 4.5 7 9 11.5" /></svg>
          </button>
          <button className="tb" aria-label="Next flag" disabled={p.flags.length === 0} onClick={() => p.onStep(1)}>
            <svg {...icon} width="12" height="12" viewBox="0 0 14 14" strokeWidth="1.6"><path d="M5 2.5 9.5 7 5 11.5" /></svg>
          </button>
        </span>
      </div>
      <div className="list flags">
        {p.flags.map((f) => (
          <button key={f.id} className="row flag" aria-pressed={f.id === p.current?.id} onClick={() => p.onFlag(f)}>
            <span className="where">{p.where(f)}</span>
            <span className="what">{f.text}</span>
          </button>
        ))}
      </div>
      <div className="actions">
        <button className="tb text primary" disabled={p.accepted} onClick={p.onAccept}>{p.accepted ? 'Accepted' : 'Accept page'}</button>
        <button className="tb text" onClick={p.onExport}>Export…</button>
      </div>
      <div className="service">
        {editing ? (
          <input autoFocus defaultValue={p.service} spellCheck={false} aria-label="Service address"
            onKeyDown={(e) => {
              e.stopPropagation();
              if (e.key === 'Enter') {
                setEditing(false);
                p.onService((e.target as HTMLInputElement).value.trim());
              }
              if (e.key === 'Escape') setEditing(false);
            }}
            onBlur={() => setEditing(false)} />
        ) : (
          <button className="address" title="Service address" onClick={() => setEditing(true)}>{p.service}</button>
        )}
      </div>
    </aside>
  );
}
