import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import type { BarView, CellInfo, Clef, DocumentModel, ExportSummary, Op } from '../../shared/editor';
import { Engraving } from '../edit/Engraving';
import { pitchAt, keyAlter } from '../edit/bar';
import type { DetailedBar } from './music';

export type Change = Extract<Op, { op: 'score.change' }>['value'];
export function Sheet({ title, close, children }: { title: string; close(): void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    (dialog.querySelector<HTMLElement>('[data-initial]') ?? dialog.querySelector<HTMLElement>('select'))?.focus();
    return () => dialog.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className="rv-sheet"
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (
          e.target === ref.current &&
          (e.clientX < ref.current!.getBoundingClientRect().left ||
            e.clientY < ref.current!.getBoundingClientRect().top ||
            e.clientX > ref.current!.getBoundingClientRect().right ||
            e.clientY > ref.current!.getBoundingClientRect().bottom)
        )
          close();
      }}
    >
      <header>
        <h2>{title}</h2>
        <button className="rv-quiet" aria-label="Close sheet" onClick={close}>
          ×
        </button>
      </header>
      {children}
    </dialog>
  );
}
const clefs: { name: string; value: Clef }[] = [
  { name: 'Treble', value: { sign: 'G', line: 2, octave: 0 } },
  { name: 'Bass', value: { sign: 'F', line: 4, octave: 0 } },
  { name: 'Alto', value: { sign: 'C', line: 3, octave: 0 } },
  { name: 'Tenor', value: { sign: 'C', line: 4, octave: 0 } },
  { name: 'Treble, octave lower', value: { sign: 'G', line: 2, octave: -1 } },
];
const accidentalAlter = { sharp: 1, flat: -1, natural: 0, 'double-sharp': 2, 'flat-flat': -2 };
function child(el: Element, tag: string, text?: string) {
  let n = el.querySelector(':scope > ' + tag);
  if (!n) {
    n = el.ownerDocument.createElement(tag);
    el.append(n);
  }
  if (text !== undefined) n.textContent = text;
  return n;
}
/** Only the local preview is rewritten. Apply sends the musical change, and the engine supplies the resulting excerpt. */
function previewXml(bar: BarView, staff: number, change: Change) {
  const doc = new DOMParser().parseFromString(bar.musicxml, 'application/xml');
  const measure = doc.querySelector('part > measure:last-of-type');
  if (!measure) return bar.musicxml;
  const attr = child(measure, 'attributes');
  const sign =
    change.kind === 'clef'
      ? ([...attr.querySelectorAll('clef')].find((s, i) => Number(s.getAttribute('number') ?? i + 1) === staff) ??
        child(attr, 'clef'))
      : child(attr, change.kind);
  if (change.kind === 'clef') {
    child(sign, 'sign', change.value.sign);
    child(sign, 'line', String(change.value.line));
    child(sign, 'clef-octave-change', String(change.value.octave));
  } else if (change.kind === 'key') child(sign, 'fifths', String(change.value.fifths));
  else {
    child(sign, 'beats', String(change.value.beats));
    child(sign, 'beat-type', String(change.value.beat_type));
  }
  const els = doc.querySelectorAll('part > measure > note');
  if (change.kind !== 'time') {
    const memory = new Map<string, number>();
    for (const voice of bar.voices)
      for (const e of voice.events)
        e.notes.forEach((note, i) => {
          if (change.kind === 'clef' && voice.staff !== staff) return;
          const n = els[e.xml_index + i],
            xml = n?.querySelector('pitch');
          if (!xml) return;
          const clef = change.kind === 'clef' ? change.value : bar.clef[voice.staff - 1];
          if (!clef) return;
          const { step, octave } = pitchAt(clef, note.position);
          const id = voice.staff + '/' + step + octave;
          const alter = note.accidental
            ? accidentalAlter[note.accidental]
            : (memory.get(id) ?? keyAlter(step, change.kind === 'key' ? change.value.fifths : bar.key.fifths));
          memory.set(id, alter);
          child(xml, 'step', step);
          child(xml, 'octave', String(octave));
          child(xml, 'alter', String(alter));
        });
  }
  return new XMLSerializer().serializeToString(doc);
}
export function RangeSheet({
  bar,
  cell,
  doc,
  initial,
  close,
  apply,
}: {
  bar: DetailedBar;
  cell: CellInfo;
  doc: DocumentModel;
  initial: Change['kind'];
  close(): void;
  apply(change: Change): void;
}) {
  const [kind, tab] = useState(initial),
    [through, scope] = useState<'next' | 'end'>('next');
  const clef = bar.clef[cell.staff - 1] ?? bar.clef[0];
  const [ci, setCi] = useState(
    Math.max(
      0,
      clefs.findIndex(
        (c) => c.value.sign === clef.sign && c.value.line === clef.line && c.value.octave === clef.octave,
      ),
    ),
  );
  const [fifths, key] = useState(bar.key.fifths),
    [beats, setBeats] = useState(bar.time?.beats ?? 4),
    [unit, setUnit] = useState(bar.time?.beat_type ?? 4);
  const change = useMemo<Change>(
    () =>
      kind === 'key'
        ? { kind, value: { fifths }, through }
        : kind === 'clef'
          ? { kind, value: clefs[ci].value, through }
          : { kind, value: { beats, beat_type: unit }, through },
    [kind, fifths, ci, beats, unit, through],
  );
  const after = useMemo(() => previewXml(bar, cell.staff, change), [bar, cell.staff, change]);
  const next = bar.next_change?.[kind],
    known = through === 'end' || next !== undefined;
  const bars = [
    ...new Set(
      doc.cells
        .filter((c) => c.part === cell.part && c.bar >= cell.bar && (through === 'end' || next == null || c.bar < next))
        .map((c) => c.bar),
    ),
  ].sort((a, b) => a - b);
  const names = ['C♭', 'G♭', 'D♭', 'A♭', 'E♭', 'B♭', 'F', 'C', 'G', 'D', 'A', 'E', 'B', 'F♯', 'C♯'];
  return (
    <Sheet title="Clef, key, time" close={close}>
      <div className="rv-tabs">
        {(['clef', 'key', 'time'] as const).map((k) => (
          <button key={k} aria-pressed={kind === k} onClick={() => tab(k)}>
            {k[0].toUpperCase() + k.slice(1)}
          </button>
        ))}
      </div>
      <div className="rv-field">
        {kind === 'clef' ? (
          <label>
            Clef
            <select value={ci} onChange={(e) => setCi(+e.target.value)}>
              {clefs.map((c, i) => (
                <option key={i} value={i}>
                  {c.name}
                </option>
              ))}
            </select>
          </label>
        ) : kind === 'key' ? (
          <label>
            Key signature
            <select value={fifths} onChange={(e) => key(+e.target.value)}>
              {names.map((n, i) => (
                <option key={n} value={i - 7}>
                  {n} major ·{' '}
                  {i === 7
                    ? 'no sharps or flats'
                    : Math.abs(i - 7) + ' ' + (i < 7 ? 'flat' : 'sharp') + (Math.abs(i - 7) > 1 ? 's' : '')}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <div className="rv-row">
            <label>
              Beats
              <input type="number" min="1" max="64" value={beats} onChange={(e) => setBeats(+e.target.value)} />
            </label>
            <label>
              Beat value
              <select value={unit} onChange={(e) => setUnit(+e.target.value)}>
                {[1, 2, 4, 8, 16, 32, 64].map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            </label>
          </div>
        )}
      </div>
      <div className="rv-before-after">
        {[
          ['Before', bar.musicxml],
          ['After', after],
        ].map(([label, xml]) => (
          <div key={label}>
            <small>{label}</small>
            <Engraving xml={xml} />
          </div>
        ))}
      </div>
      <label>
        From bar {bar.number}
        <select value={through} onChange={(e) => scope(e.target.value as 'next' | 'end')}>
          <option value="next">Through the next printed change</option>
          <option value="end">To the end of the part</option>
        </select>
      </label>
      {known && (
        <p>
          Bars {doc.bars[bars[0]]?.number}–{doc.bars[bars.at(-1)!]?.number}
        </p>
      )}
      <footer>
        <button onClick={close}>Cancel</button>
        <button className="rv-primary" disabled={beats < 1 || beats > 64} onClick={() => apply(change)}>
          {known ? 'Apply to ' + bars.length + (bars.length === 1 ? ' bar' : ' bars') : 'Apply change'}
        </button>
      </footer>
    </Sheet>
  );
}
export function ExportSheet({
  summary,
  doc,
  close,
  save,
  busy,
}: {
  summary: ExportSummary;
  doc: DocumentModel;
  close(): void;
  save(): void;
  busy: boolean;
}) {
  return (
    <Sheet title="Export" close={close}>
      <div className="rv-export-meta">
        <span>MusicXML</span>
        <strong>
          {summary.checked} of {summary.total} checked
        </strong>
      </div>
      <p>
        {summary.total - summary.checked} of {summary.total} bars are not checked. The file lists them.
      </p>
      <p className="rv-muted">
        {summary.doubtful} doubtful · {summary.edited} edited
        {summary.questions ? ' · ' + summary.questions + ' instrument questions' : ''}
      </p>
      <div className="rv-part-ranges">
        {summary.parts.map((p, i) => {
          const cells = doc.cells.filter((c) => c.part === p.id),
            checked = cells.filter((c) => c.checked).length;
          return (
            <section key={p.id}>
              <div className="rv-spread">
                <strong>{p.name || 'Part ' + (i + 1)}</strong>
                <progress value={checked} max={cells.length || 1} />
                <span>
                  {checked} of {cells.length}
                </span>
              </div>
              {(
                [
                  ['Checked', p.checked],
                  ['Not checked', p.unchecked],
                  ['Doubtful', p.doubtful],
                ] as const
              )
                .filter(([, v]) => v.length)
                .map(([label, v]) => (
                  <small key={label}>
                    {label} · {v.join(', ')}
                  </small>
                ))}
            </section>
          );
        })}
      </div>
      <footer>
        <button onClick={close}>Cancel</button>
        <button data-initial className="rv-primary" disabled={busy} onClick={save}>
          Export
        </button>
      </footer>
    </Sheet>
  );
}
