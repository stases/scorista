import type { EventView, Op } from '../../shared/editor';
import { numberOf } from './music';

type Props = {
  event: EventView;
  events: EventView[];
  page: string;
  send(ops: Op[], label: string): void;
};

export function nextForPair(event: EventView, events: EventView[]) {
  const index = events.indexOf(event);
  const next = index >= 0 ? events[index + 1] : undefined;
  if (event.kind !== 'note' || event.grace || event.tremolo || !next || next.kind !== 'note' || next.grace || next.tremolo)
    return null;
  if (event.duration !== next.duration || event.tuplet?.actual !== next.tuplet?.actual
      || event.tuplet?.normal !== next.tuplet?.normal
      || Math.abs(numberOf(event.onset) + numberOf(event.duration) - numberOf(next.onset)) > 1e-8) return null;
  return next.key;
}

export function EventSigns({ event, events, page, send }: Props) {
  const mark = event.tremolo;
  const pair = mark && mark.type !== 'single';
  const mate = mark?.partner ?? nextForPair(event, events);
  const target = event.key;
  const current = mark ? (pair ? 'pair-' : 'single-') + mark.strokes : 'none';
  const counts = Array.from({ length: 8 }, (_, i) => i + 1);
  function change(selection: string) {
    const [mode, count] = selection.split('-');
    const strokes = Number(count ?? 0);
    const partner = mode === 'pair' ? mate : mark?.partner ?? null;
    send([{ op: 'event.tremolo', page, target, value: { strokes, partner } }],
      strokes ? (partner ? 'Set two-note tremolo' : 'Set tremolo') : 'Remove tremolo');
  }
  return (
    <>
      <div className="rv-event-signs">
        <button
          aria-pressed={!!event.fermata}
          title="Hold this note or rest. Playback keeps the written time."
          onClick={() => send([{ op: 'event.fermata', page, target, value: !event.fermata }],
            event.fermata ? 'Remove fermata' : 'Add fermata')}
        >
          Fermata
        </button>
        {event.kind === 'note' && (!event.grace || mark) && (
          <select aria-label="Tremolo" value={current} onChange={(e) => change(e.target.value)}>
            <option value="none">No tremolo</option>
            {mark && (mark.strokes > 8 || (pair && !mate)) &&
              <option value={current} disabled>Check tremolo</option>}
            {!pair && !event.grace && (
              <optgroup label="Repeat this note">
                {counts.map((n) => <option key={n} value={'single-' + n}>Single · {n} {n === 1 ? 'stroke' : 'strokes'}</option>)}
              </optgroup>
            )}
            {mate && (
              <optgroup label={pair ? 'Alternate both notes' : 'Pair with next · halve both durations'}>
                {counts.map((n) => <option key={n} value={'pair-' + n}>Pair · {n} {n === 1 ? 'stroke' : 'strokes'}</option>)}
              </optgroup>
            )}
            {event.grace && mark && mark.strokes <= 8 && !pair &&
              <option value={current} disabled>Single · {mark.strokes}</option>}
          </select>
        )}
      </div>
      {pair && mate && <small>The pair shares one written value. Changing it affects both notes. Removing the tremolo restores both full durations.</small>}
    </>
  );
}
