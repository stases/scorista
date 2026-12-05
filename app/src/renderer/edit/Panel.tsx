// The panel beside the page in edit mode: the bar in focus as it would be exported (engraved small, then its notes
// and rests in words), its flags, and what is selected, with the controls that change it.

import { useEffect, useMemo, useRef, useState } from 'react';
import { byVoice, eventText } from '../../shared/notes';
import { BARLINE_KINDS, TEXT_ROLES, type BarlineKind, type Event, type Flag, type TextRole } from '../../shared/stage';
import { formatPosition } from '../model';
import { barXml, clefOf, Engraving } from './Engraving';
import type { PageIndex } from './hit';
import { hasPosition, type Ref } from './ops';

interface Props {
  p: PageIndex;
  focus: string | null;
  events: Map<string, Event[]>;
  flags: Flag[];
  selection: Ref[];
  classes: string[];
  partName(part: string | null, staff: string): string;
  stale: string[];
  autoReread: boolean;
  onAutoReread(on: boolean): void;
  onClass(ids: string[], cls: string): void;
  onStep(id: string, steps: number): void;
  onKind(id: string, kind: BarlineKind): void;
  onRole(id: string, role: TextRole): void;
  onReread(staff: string): void;
  onRight(cell: string): void;
  onFlag(flag: Flag): void;
}

const ROLE_NAMES: Record<TextRole, string> = {
  title: 'title', composer: 'composer', tempo: 'tempo', instrument_name: 'instrument', dynamic: 'dynamic',
  direction: 'direction', lyric: 'lyric', bar_number: 'bar number', other: 'other',
};
export const roleName = (r: TextRole) => ROLE_NAMES[r];
export const kindName = (k: BarlineKind) => k.replace('_', ' ');

/** A text field that filters a list of class names; Enter or a click takes one. */
export function ClassPicker({ value, classes, onPick }: { value: string; classes: string[]; onPick(cls: string): void }) {
  const [query, setQuery] = useState<string | null>(null);
  const list = useMemo(() => {
    if (query === null) return [];
    const words = query.toLowerCase().split(/[\s.]+/).filter(Boolean);
    return classes.filter((c) => words.every((w) => c.includes(w))).slice(0, 8);
  }, [query, classes]);
  const pick = (cls: string) => {
    setQuery(null);
    onPick(cls);
  };
  return (
    <div className="picker">
      <input value={query ?? value} spellCheck={false} aria-label="Class"
        onFocus={(e) => {
          setQuery('');
          e.target.select();
        }}
        onBlur={() => setTimeout(() => setQuery(null), 120)}
        onChange={(e) => setQuery(e.target.value)}
        onKeyDown={(e) => {
          e.stopPropagation();
          if (e.key === 'Enter' && list[0]) pick(list[0]);
          if (e.key === 'Escape') (e.target as HTMLInputElement).blur();
        }} />
      {list.length > 0 && (
        <div className="choices">
          {list.map((c) => <button key={c} className="row" onMouseDown={(e) => e.preventDefault()} onClick={() => pick(c)}>{c}</button>)}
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
      {props.stale.includes(st.id) && (
        <div className="field"><span className="flagged">Moved</span><button className="tb text" onClick={() => props.onReread(st.id)}>Read again</button></div>
      )}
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
  const events = (focus && props.events.get(focus)) || [];
  const flags = props.flags.filter((f) => f.cell === focus);
  const xml = useMemo(() => (cell && events.length ? barXml(clefOf(p, cell.id), events) : null), [p, cell, events]);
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
          <span className="where">{[cell.bar.number !== null && `Bar ${cell.bar.number}`, `system ${system! + 1}`].filter(Boolean).join(' · ')}</span>
        )}
      </div>
      {cell && (
        <div className="crop-wrap">
          <Engraving xml={xml} />
        </div>
      )}
      {flags.length > 0 && (
        <div className="section flags">
          {flags.map((f) => (
            <button key={f.id} className="row flagged" onClick={() => props.onFlag(f)}>
              <span className="flag-dot" aria-hidden="true" />
              <span>{f.text}</span>
            </button>
          ))}
          <div className="actions"><button className="tb text" onClick={() => props.onRight(focus!)}>Mark right</button></div>
        </div>
      )}
      {cell && (
        <div className="list notes" ref={list}>
          {events.length === 0 && <div className="row muted">No notes</div>}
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
