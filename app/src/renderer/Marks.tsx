// Drawing of the labels, as SVG in page pixels. It reads the page model and the selection by id and changes
// neither. Lines are one or two screen pixels wide at every zoom, so that a box never covers the ink it labels.

import { memo, type SVGProps } from 'react';
import type { Box, Status, Sym } from '../shared/bundle';
import { isFlagged, isNotehead, positionLabel, type PageModel, type Rect, type Selection, type View } from './model';

export interface Layers {
  systems: boolean;
  bars: boolean;
  symbols: boolean;
  positions: boolean;
}

/** Size of position numbers in page pixels, as in the mockup, while that is at most this many screen pixels. */
const POSITION_SIZE = 19;
const POSITION_MAX_SCREEN = 13;

export const positionSize = (screenPerPage: number) => Math.min(POSITION_SIZE, POSITION_MAX_SCREEN / screenPerPage);

// Colours go through style, not presentation attributes, so that CSS variables apply.
const paint = (stroke: string, fill = 'none') => ({ stroke, fill, vectorEffect: 'non-scaling-stroke' as const });

/** The colour of a match status (styles.css). */
export const statusColour = (status: Status) => `var(--st-${status})`;
/** Missed boxes are dashed and boxes without a counterpart dotted, so that they differ by more than colour. */
const DASH: Partial<Record<Status, string>> = { missed: '5 3', 'not-comparable': '1.5 2.5' };

function BoxRect({ box, pad = 0, ...rest }: { box: Box; pad?: number } & SVGProps<SVGRectElement>) {
  return <rect x={box[0] - pad} y={box[1] - pad} width={box[2] - box[0] + 2 * pad} height={box[3] - box[1] + 2 * pad} {...rest} />;
}

function AreaRect({ rect, ...rest }: { rect: Rect } & SVGProps<SVGRectElement>) {
  return <rect x={rect.x} y={rect.y} width={rect.width} height={rect.height} {...rest} />;
}

interface BoxesProps {
  model: PageModel;
  systems: boolean;
  bars: boolean;
  /** The symbols whose boxes are drawn, or none. */
  symbols: Sym[] | null;
  /** In Compare, each symbol's match status, which gives its colour. */
  statusOf: ((s: Sym) => Status | null) | null;
}

/** Systems, cells and symbol boxes; they do not change with the zoom. */
const Boxes = memo(function Boxes({ model, systems, bars, symbols, statusOf }: BoxesProps) {
  const pad = 0.3 * model.page.staffSpace;
  return (
    <>
      {systems && model.page.systems.map((s, i) => (
        <BoxRect key={i} box={s.box} style={paint('var(--systems)')} strokeWidth={1} strokeDasharray="4 3" />
      ))}
      {bars && model.page.cells.map((c) => (
        <AreaRect key={c.id} rect={model.rect.get(c.id)!} strokeWidth={1}
          style={paint('color-mix(in srgb, var(--accent) 55%, transparent)')} />
      ))}
      {symbols?.map((s) => {
        const status = statusOf?.(s);
        if (!status) return <BoxRect key={s.id} box={s.box} style={paint('var(--symbols)')} strokeWidth={1} />;
        return (
          <BoxRect key={s.id} box={s.box} style={paint(statusColour(status))} strokeDasharray={DASH[status]}
            strokeWidth={status === 'correct' ? 1 : 1.5} />
        );
      })}
      {symbols?.filter(isFlagged).map((s) => (
        <BoxRect key={s.id} box={s.box} pad={pad} style={paint('var(--flag)')} strokeWidth={2} />
      ))}
    </>
  );
});

interface PositionsProps {
  model: PageModel;
  view: View;
  heads: Sym[];
  fontSize: number;
}

/** Position numbers next to the noteheads; their size follows the zoom. */
const Positions = memo(function Positions({ model, view, heads, fontSize }: PositionsProps) {
  return (
    <>
      {heads.map((s) => {
        const flagged = isFlagged(s) || (view === 'compare' && s.status === 'wrong-position');
        return (
          <text key={s.id} x={s.box[2] + fontSize / 5} y={s.box[1] - fontSize / 6} fontSize={fontSize} fontWeight={600}
            style={{ fontFamily: 'var(--mono)', fill: flagged ? 'var(--flag)' : 'var(--positions)' }}>
            {positionLabel(s, model, view)}
          </text>
        );
      })}
    </>
  );
});

interface MarksProps {
  model: PageModel;
  layers: Layers;
  view: View;
  /** The symbols to draw; the inspector's crop passes only those near it. Must keep its identity between renders. */
  symbols: Sym[];
  /** Noteheads among `symbols`, likewise stable. */
  heads: Sym[];
  /** In Compare, each symbol's status at the current threshold; stable between renders. */
  statusOf: ((s: Sym) => Status | null) | null;
  /** Font size of the position numbers, in page pixels. */
  fontSize: number;
}

export function Marks({ model, layers, view, symbols, heads, statusOf, fontSize }: MarksProps) {
  return (
    <g className="marks">
      <Boxes model={model} systems={layers.systems} bars={layers.bars} symbols={layers.symbols ? symbols : null}
        statusOf={statusOf} />
      {layers.positions && <Positions model={model} view={view} heads={heads} fontSize={fontSize} />}
    </g>
  );
}

export const noteheads = (symbols: Sym[]) => symbols.filter(isNotehead);

interface SelectionProps {
  model: PageModel;
  selection: Selection;
  /** Whether to draw the cell the selection belongs to (the page does, the crop does not). */
  cell: boolean;
}

/** The selected cell and symbol, drawn whatever layers are on. */
export function SelectionMarks({ model, selection, cell }: SelectionProps) {
  const s = selection?.kind === 'symbol' ? model.symbol.get(selection.id) : undefined;
  const cellId = selection?.kind === 'cell' ? selection.id : s?.cell;
  const r = cell && cellId != null ? model.rect.get(cellId) : undefined;
  return (
    <g className="marks">
      {r && (
        <AreaRect rect={r} strokeWidth={2} style={paint('var(--accent)', 'color-mix(in srgb, var(--accent) 10%, transparent)')} />
      )}
      {s && (
        <BoxRect box={s.box} pad={0.25 * model.page.staffSpace} strokeWidth={2}
          style={paint('var(--accent)', 'color-mix(in srgb, var(--accent) 18%, transparent)')} />
      )}
    </g>
  );
}
