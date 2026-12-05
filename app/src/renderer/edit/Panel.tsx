// The panel beside the page in edit mode: the bar in focus as it would be exported (engraved small, then its notes
// and rests in words), its flags, and what is selected, with the controls that change it.

import { useEffect, useMemo, useRef, useState } from 'react';
import { byVoice, eventText } from '../../shared/notes';
import { BARLINE_KINDS, TEXT_ROLES, type BarlineKind, type EventCell, type Flag, type TextRole } from '../../shared/stage';
import { formatPosition } from '../model';
import { barView, barXml } from './bar';
import { Engraving } from './Engraving';
import { flagLabel } from './flags';
import type { PageIndex } from './hit';
import { hasPosition, type Ref } from './ops';

interface Props {
  p: PageIndex;
  focus: string | null;
  /** The assembled cells; null where assembly has not run on the page. */
  cells: Map<string, EventCell> | null;
  /** The page's events are out of date (assembly's code is missing). */
  outOfDate: boolean;
  flags: Flag[];
  /** The bar in focus is marked as right. */
  right: boolean;
  selection: Ref[];
  classes: string[];
  partName(part: string | null, staff: string): string;
  /** Staves moved without being read again, and whether a moved staff is read again at once. */
  stale: string[];
  autoReread: boolean;
  onAutoReread(on: boolean): void;
  onClass(ids: string[], cls: string): void;
  onStaff(ids: string[], staff: string | null): void;
  onStep(id: string, steps: number): void;
  onKind(id: string, kind: BarlineKind): void;
  onRole(id: string, role: TextRole): void;
  onReread(staff: string): void;
  onRight(): void;
  onFlag(flag: Flag): void;
}

const ROLE_NAMES: Record<TextRole, string> = {
  title: 'title', composer: 'composer', tempo: 'tempo', instrument_name: 'instrument', dynamic: 'dynamic',
  direction: 'direction', lyric: 'lyric', bar_number: 'bar number', other: 'other',
};
export const roleName = (r: TextRole) => ROLE_NAMES[r];
export const kindName = (k: BarlineKind) => k.replace('_', ' ');

/** A class name as the formats allow it: lowercase, dot-separated, each part starting with a letter. */
const CLASS = /^[a-z][a-z0-9]*(\.[a-z0-9]+)*$/;

/** A text field that filters a list of class names; Enter takes the first match, or the name as typed in full. */
export function ClassPicker({ value, classes, onPick }: { value: string; classes: string[]; onPick(cls: string): void }) {
  const [query, setQuery] = useState<string | null>(null);
  const list = useMemo(() => {
    if (query === null) return [];
    const q = query.trim().toLowerCase();
    const words = q.split(/[\s.]+/).filter(Boolean);
    // The name typed in full first, then names that start with it, then the others that hold every word.
    const rank = (c: string) => (c === q ? 0 : c.startsWith(q) ? 1 : 2);
    return classes.filter((c) => words.every((w) => c.includes(w))).sort((a, b) => rank(a) - rank(b) || a.localeCompare(b)).slice(0, 8);
  }, [query, classes]);
  const pick = (cls: string) => {
    setQuery(null);
    onPick(cls);
  };
  // The list stays while the keyboard is in the field or on one of its choices.
  return (
    <div className="picker" onBlur={(e) => {
      if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setQuery(null);
    }}>
      <input value={query ?? value} spellCheck={false} aria-label="Class"
        onFocus={(e) => {
          if (query === null) setQuery('');
          e.target.select();
        }}
        onChange={(e) => setQuery(e.target.value)}
        onKeyDown={(e) => {
          e.stopPropagation();
          if (e.key === 'Enter') {
            const typed = (query ?? '').trim();
            if (list.includes(typed) || (CLASS.test(typed) && typed.includes('.'))) pick(typed);
            else if (list[0]) pick(list[0]);
          }
          if (e.key === 'Escape') (e.target as HTMLInputElement).blur();
        }} />
      {list.length > 0 && (
        <div className="choices">
          {list.map((c) => (
            <button key={c} className="row" onMouseDown={(e) => e.preventDefault()} onClick={() => pick(c)}
              onKeyDown={(e) => e.stopPropagation()}>{c}</button>
          ))}
        </div>
      )}
    </div>
  );
}

function Selected(props: Props) {
  const { p, selection } = props;
  if (selection.length === 0) return null;
  if (selection.length > 1) {
    const marks = selection.filter((r) => r.kind === 'mark').map((r) => r.id);
    const classes = [...new Set(marks.map((id) => p.mark.get(id)?.cls))];
    return (
      <div className="section">
        <div className="title-row"><span className="label">{selection.length} selected</span></div>
        {marks.length === selection.length && (
          <div className="field"><span>Class</span><ClassPicker value={classes.length === 1 ? classes[0]! : ''} classes={props.classes} onPick={(c) => props.onClass(marks, c)} /></div>
        )}
      </div>
    );
  }
  const ref = selection[0];
  if (ref.kind === 'mark') {
    const m = p.mark.get(ref.id);
    if (!m) return null;
    return (
      <div className="section">
        <div className="title-row">
          <span className="label">Symbol</span>
          <span className="muted">{m.by === 'person' ? 'edited' : m.score !== null ? `score ${m.score.toFixed(2)}` : m.by}</span>
        </div>
        <div className="field"><span>Class</span><ClassPicker value={m.cls} classes={props.classes} onPick={(c) => props.onClass([m.id], c)} /></div>
        <div className="field">
          <span>Staff</span>
          <select value={m.staff ?? ''} onChange={(e) => props.onStaff([m.id], e.target.value || null)} onKeyDown={(e) => e.stopPropagation()}>
            <option value="">none</option>
            {p.doc.layout.systems.flatMap((sy, k) => sy.staves.map((st) => (
              <option key={st.id} value={st.id}>{`${props.partName(st.part, st.id)} · ${k + 1}`}</option>
            )))}
          </select>
        </div>
        {hasPosition(m.cls) && m.staff !== null && (
          <div className="field">
            <span>Position</span>
            <div className="stepper">
              <button className="tb" aria-label="Down one step" onClick={() => props.onStep(m.id, -1)}>−</button>
              <span className="value">{m.position === null ? '—' : formatPosition(m.position)}</span>
              <button className="tb" aria-label="Up one step" onClick={() => props.onStep(m.id, 1)}>+</button>
            </div>
          </div>
        )}
      </div>
    );
  }
  if (ref.kind === 'barline') {
    const b = p.layout.barline.get(ref.id);
    if (!b) return null;
    return (
      <div className="section">
        <div className="title-row"><span className="label">Barline</span></div>
        <div className="field">
          <span>Kind</span>
          <select value={b.kind} onChange={(e) => props.onKind(b.id, e.target.value as BarlineKind)} onKeyDown={(e) => e.stopPropagation()}>
            {BARLINE_KINDS.filter((k) => k !== 'start' || b.kind === 'start').map((k) => <option key={k} value={k}>{kindName(k)}</option>)}
          </select>
        </div>
      </div>
    );
  }
  if (ref.kind === 'text') {
    const t = p.doc.layout.text_blocks.find((b) => b.id === ref.id);
    if (!t) return null;
    return (
      <div className="section">
        <div className="title-row"><span className="label">Text</span></div>
        <div className="field">
          <span>Role</span>
          <select value={t.role} onChange={(e) => props.onRole(t.id, e.target.value as TextRole)} onKeyDown={(e) => e.stopPropagation()}>
            {TEXT_ROLES.map((r) => <option key={r} value={r}>{roleName(r)}</option>)}
          </select>
        </div>
      </div>
    );
  }
  const st = p.layout.staff.get(ref.id);
  if (!st) return null;
  return (
    <div className="section">
      <div className="title-row">
        <span className="label">Staff</span>
        <span className="muted">{props.partName(st.part, st.id)}</span>
      </div>
      <div className="field">
        <span className={props.stale.includes(st.id) ? 'flagged' : undefined}>{props.stale.includes(st.id) ? 'Moved' : 'Read'}</span>
        <button className="tb text" onClick={() => props.onReread(st.id)}>Read again</button>
      </div>
      <label className="check">
        <input type="checkbox" checked={props.autoReread} onChange={(e) => props.onAutoReread(e.target.checked)} />
        <span>Read again automatically</span>
      </label>
    </div>
  );
}

export function Panel(props: Props) {
  const { p, focus } = props;
  const cell = focus ? p.layout.cell.get(focus) : undefined;
  const flags = props.flags.filter((f) => f.cell === focus);
  const bar = useMemo(() => (cell && props.cells ? barView(p, props.cells, cell.id) : null), [p, cell, props.cells]);
  const events = bar?.events ?? [];
  const xml = useMemo(() => (bar && events.length ? barXml(bar) : null), [bar, events]);
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    list.current?.scrollTo(0, 0);
  }, [focus]);
  const system = cell && p.doc.layout.systems.findIndex((sy) => sy.staves.some((st) => st.id === cell.staff));
  const staff = cell && p.layout.staff.get(cell.staff);
  const voices = byVoice(events);
  return (
    <aside className="inspector panel">
      <div className="head">
        <span className="part">{cell && staff ? props.partName(staff.part, staff.id) : 'No bar'}</span>
        {cell && (
          <span className="where">{[cell.bar.number !== null && `Bar ${cell.bar.number}`, `system ${system! + 1}`, props.outOfDate && 'out of date'].filter(Boolean).join(' · ')}</span>
        )}
      </div>
      {cell && (
        <div className="crop-wrap">
          <Engraving xml={xml} />
        </div>
      )}
      {(flags.length > 0 || props.right) && (
        <div className="section flags">
          {flags.map((f, i) => (
            <button key={i} className="row flagged" title={f.text} onClick={() => props.onFlag(f)}>
              <span className="flag-dot" aria-hidden="true" />
              <span>{flagLabel(f)}</span>
            </button>
          ))}
          <div className="actions">
            <button className="tb text" onClick={props.onRight}>{props.right ? 'Unmark' : 'Mark right'}</button>
            {props.right && <span className="muted">Marked right</span>}
          </div>
        </div>
      )}
      {cell && (
        <div className="list notes" ref={list}>
          {events.length === 0 && <div className="row muted">{props.cells ? 'No notes' : 'Not assembled'}</div>}
          {voices.map(([voice, list]) => (
            <div key={voice}>
              {voices.length > 1 && <div className="voice">Voice {voice}</div>}
              {list.map((e) => <div key={e.id} className="row note">{eventText(e)}</div>)}
            </div>
          ))}
        </div>
      )}
      <Selected {...props} />
    </aside>
  );
}
