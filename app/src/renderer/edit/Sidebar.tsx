// The project at the left of the page in edit mode: its pages with their state and flags, adding pages, the flags of
// the page shown, and the page's and the document's actions.

import { useRef, useState } from 'react';
import type { Flag, Job, PageSummary } from '../../shared/stage';
import { icon } from '../Toolbar';
import { flagLabel } from './flags';

interface Props {
  pages: PageSummary[];
  page: string | null;
  onPage(id: string): void;
  /** Pages are being added: the job reading them, once the service has started it. */
  busy: boolean;
  adding: Job | null;
  onAdd(file: File): void;
  /** The page's flags; null when the checks have not run on it. */
  flags: Flag[] | null;
  current: Flag | null;
  where(flag: Flag): string;
  onFlag(flag: Flag): void;
  onStep(step: 1 | -1): void;
  accepted: boolean;
  /** A page is shown that can be accepted. */
  canAccept: boolean;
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
        {p.pages.map((s, i) => (
          <button key={s.id} className="row" aria-pressed={s.id === p.page} onClick={() => p.onPage(s.id)}>
            <span className="cls">
              <span className={`state ${s.state}`} aria-hidden="true" />
              Page {i + 1}
            </span>
            <span className="meta">
              <span className="muted">{s.state}</span>
              {!!s.flags && <span className="count flagged">{s.flags}</span>}
            </span>
          </button>
        ))}
        {p.busy ? (
          <div className="upload">
            <span className="muted">{p.adding?.progress?.stage ?? 'Sending'}</span>
            <div className={p.adding?.progress?.total ? 'bar' : 'bar busy'}>
              <div style={{ width: p.adding?.progress?.total ? `${(100 * p.adding.progress.done) / p.adding.progress.total}%` : undefined }} />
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
        <span>Flags <span className="muted">{p.flags ? p.flags.length : 'not checked'}</span></span>
        <span className="group">
          <button className="tb" aria-label="Previous flag" disabled={!p.flags?.length} onClick={() => p.onStep(-1)}>
            <svg {...icon} width="12" height="12" viewBox="0 0 14 14" strokeWidth="1.6"><path d="M9 2.5 4.5 7 9 11.5" /></svg>
          </button>
          <button className="tb" aria-label="Next flag" disabled={!p.flags?.length} onClick={() => p.onStep(1)}>
            <svg {...icon} width="12" height="12" viewBox="0 0 14 14" strokeWidth="1.6"><path d="M5 2.5 9.5 7 5 11.5" /></svg>
          </button>
        </span>
      </div>
      <div className="list flags">
        {(p.flags ?? []).map((f, i) => (
          <button key={i} className="row flag" aria-pressed={!!p.current && f.cell === p.current.cell && f.text === p.current.text} onClick={() => p.onFlag(f)}>
            <span className="where">{p.where(f)}</span>
            <span className="what" title={f.text}>{flagLabel(f)}</span>
          </button>
        ))}
      </div>
      <div className="actions">
        <button className="tb text primary" disabled={p.accepted || !p.canAccept} onClick={p.onAccept}>{p.accepted ? 'Accepted' : 'Accept page'}</button>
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
