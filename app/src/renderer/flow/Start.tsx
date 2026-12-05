// The start screen: a place to drop files or open them, and the documents read before (open, rename, delete).

import { useState, type ReactNode } from 'react';
import type { FlowApi } from '../../shared/api';
import { active, duration, pagesLabel, shortDate, type DocumentInfo, type Reading } from '../../shared/flow';
import { icon, ThemeButton } from '../Toolbar';
import { Confirm } from './Sheets';

interface Props {
  flow: FlowApi;
  documents: DocumentInfo[] | null;
  readings: Map<string, Reading>;
  inset: boolean;
  dark: boolean;
  onTheme(): void;
  onOpen(): void;
  onShow(id: string): void;
  refused: string[];
  /** What went wrong with the documents themselves. */
  problem: string | null;
  banner: ReactNode;
}

/** A document's line under its name: pages and date, or how far its reading is. */
export function readingLabel(r: Reading | undefined): string | null {
  if (!r || !active(r)) return null;
  if (r.state === 'waiting') return 'Waiting';
  if (r.state === 'stopping') return 'Stopping';
  const left = r.secondsLeft !== null && r.secondsLeft > 0 ? ` · ${duration(r.secondsLeft)} left` : '';
  return `Reading page ${Math.min(r.done + 1, Math.max(r.total, 1))} of ${r.total}${left}`;
}

export function Start(p: Props) {
  const [renaming, setRenaming] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<DocumentInfo | null>(null);
  const docs = p.documents ?? [];
  return (
    <>
      <div className={p.inset ? 'toolbar inset' : 'toolbar'}>
        <div className="spacer" />
        <ThemeButton dark={p.dark} onTheme={p.onTheme} />
      </div>
      {p.banner}
      <div className="start">
        <div className={docs.length ? 'start-inner' : 'start-inner alone'}>
          <div className="drop" onDoubleClick={p.onOpen}>
            <svg {...icon} width="28" height="28" viewBox="0 0 28 28" strokeWidth="1.5" className="drop-icon">
              <path d="M8 3.5h8.5L22 9v15.5H8z" /><path d="M16.5 3.5V9H22" /><path d="M11 14.5h8M11 17.5h8M11 20.5h8" />
            </svg>
            <div>Drop PDF or images</div>
            <button className="tb text primary" onClick={p.onOpen}>Open…</button>
          </div>
          {p.problem && <div className="refused">{p.problem}</div>}
          {p.refused.length > 0 && (
            <div className="flagged refused">Not a PDF or image: {p.refused.join(', ')}</div>
          )}
          {docs.length > 0 && (
            <div className="documents">
              <div className="list-head"><span>Documents</span></div>
              {docs.map((d) => {
                const reading = readingLabel(p.readings.get(d.id));
                const errors = p.readings.get(d.id)?.errors.length ?? 0;
                return (
                  <div key={d.id} className="doc-row" role="button" tabIndex={0} onClick={() => renaming !== d.id && p.onShow(d.id)}
                    onKeyDown={(e) => e.key === 'Enter' && renaming !== d.id && p.onShow(d.id)}>
                    <span className="doc-name">
                      {renaming === d.id ? (
                        <input autoFocus defaultValue={d.name} aria-label="Name" spellCheck={false}
                          onClick={(e) => e.stopPropagation()}
                          onKeyDown={(e) => {
                            e.stopPropagation();
                            if (e.key === 'Enter') {
                              setRenaming(null);
                              void p.flow.rename(d.id, e.currentTarget.value);
                            }
                            if (e.key === 'Escape') setRenaming(null);
                          }}
                          onBlur={(e) => {
                            setRenaming(null);
                            if (e.currentTarget.value !== d.name) void p.flow.rename(d.id, e.currentTarget.value);
                          }} />
                      ) : d.name}
                    </span>
                    <span className="doc-meta">
                      {reading ?? (
                        <>
                          {errors > 0 && <span>{errors === 1 ? 'One file not read' : `${errors} files not read`}</span>}
                          <span>{pagesLabel(d.pages)}</span>
                        </>
                      )}
                      <span className="doc-slot">
                        {!reading && <span className="doc-date">{shortDate(d.created)}</span>}
                        <span className="doc-actions">
                          <button className="tb" aria-label="Rename" title="Rename" onClick={(e) => {
                            e.stopPropagation();
                            setRenaming(d.id);
                          }}>
                            <svg {...icon} width="14" height="14" viewBox="0 0 14 14" strokeWidth="1.4"><path d="M9.5 2.5l2 2-7 7H2.5v-2z" /></svg>
                          </button>
                          <button className="tb" aria-label="Delete" title="Delete" onClick={(e) => {
                            e.stopPropagation();
                            setDeleting(d);
                          }}>
                            <svg {...icon} width="14" height="14" viewBox="0 0 14 14" strokeWidth="1.4">
                              <path d="M2.5 3.5h9M5.5 3.5V2.2h3v1.3M3.7 3.5l.6 8.3h5.4l.6-8.3" />
                            </svg>
                          </button>
                        </span>
                      </span>
                    </span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
      {deleting && (
        <Confirm title={`Delete “${deleting.name}”?`} action="Delete" onClose={() => setDeleting(null)} onConfirm={() => {
          const id = deleting.id;
          setDeleting(null);
          void p.flow.remove(id);
        }} />
      )}
    </>
  );
}
