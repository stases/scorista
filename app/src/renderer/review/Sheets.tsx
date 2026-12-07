import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import type { BarView, CellInfo, Clef, DocumentModel, Op } from '../../shared/editor';
import { Engraving } from '../edit/Engraving';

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
function signatureXml(clef: Clef, fifths: number, time: BarView['time']) {
  const meter = time ? `<time><beats>${time.beats}</beats><beat-type>${time.beat_type}</beat-type></time>` : '';
  return `<score-partwise version="4.0"><part-list><score-part id="P1"><part-name/></score-part></part-list>
    <part id="P1"><measure number="1"><attributes><divisions>1</divisions><key><fifths>${fifths}</fifths></key>
    ${meter}<clef><sign>${clef.sign}</sign><line>${clef.line}</line>
    <clef-octave-change>${clef.octave}</clef-octave-change></clef></attributes>
    <note print-object="no"><rest/><duration>1</duration><type>quarter</type></note>
    </measure></part></score-partwise>`;
}
export function RangeSheet({
  bar,
  cell,
  doc,
  initial,
  carriedKey,
  close,
  apply,
}: {
  bar: BarView;
  cell: CellInfo;
  doc: DocumentModel;
  initial: Change['kind'];
  carriedKey?: number;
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
  const [fifths, key] = useState(carriedKey ?? bar.key.fifths),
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
  const before = signatureXml(clef, bar.key.fifths, bar.time);
  const after = signatureXml(
    change.kind === 'clef' ? change.value : clef,
    change.kind === 'key' ? change.value.fifths : bar.key.fifths,
    change.kind === 'time' ? change.value : bar.time,
  );
  const next = bar.next_change?.[kind],
    known = through === 'end' || next !== undefined;
  const bars = [
    ...new Set(
      doc.cells
        .filter((c) => c.part === cell.part && c.bar >= cell.bar && (through === 'end' || next == null || c.bar < next))
        .map((c) => c.bar),
    ),
  ].sort((a, b) => a - b);
  const same =
    kind === 'clef'
      ? clef.sign === clefs[ci].value.sign &&
        clef.line === clefs[ci].value.line &&
        clef.octave === clefs[ci].value.octave
      : kind === 'key'
        ? bar.key.fifths === fifths
        : bar.time?.beats === beats && bar.time.beat_type === unit;
  const unchanged = known && same && (through === 'next' || next === null);
  const numbers = bars.length === 1 ? 'Bar ' + bar.number : 'Bars ' + bar.number + '–' + doc.bars[bars.at(-1)!]?.number;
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
          ['Before', before],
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
          {unchanged
            ? 'Nothing changes. ' + numbers + (bars.length === 1 ? ' has' : ' have') + ' this ' + kind + ' already.'
            : numbers}
        </p>
      )}
      <footer>
        <button onClick={close}>Cancel</button>
        <button
          data-initial={carriedKey !== undefined && !unchanged ? true : undefined}
          className="rv-primary"
          disabled={unchanged || !Number.isInteger(beats) || beats < 1 || beats > 64}
          onClick={() => apply(change)}
        >
          {known ? 'Apply to ' + bars.length + (bars.length === 1 ? ' bar' : ' bars') : 'Apply change'}
        </button>
      </footer>
    </Sheet>
  );
}
