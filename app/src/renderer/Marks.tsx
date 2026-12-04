// Drawing of the labels, as SVG in page pixels. It reads the page model and the selection by id and changes
// neither. Lines are one or two screen pixels wide at every zoom, so that a box never covers the ink it labels.
//
// One layer alone is drawn in the layer colours. With both layers, the truth is a thin outline in one neutral colour
// and the predictions are drawn in the layer colours, lightly filled; in Compare every item takes the colour of its
// match status instead.

import { memo, type SVGProps } from 'react';
import type { Box, LayoutBox, Status, Sym } from '../shared/bundle';
import {
  isFlagged, isNotehead, layoutLayer, positionLabel, type Display, type LayoutLayer, type PageModel, type Rect,
  type Selection, type View,
} from './model';

export interface Layers {
  systems: boolean;
  staves: boolean;
  bars: boolean;
  barlines: boolean;
  text: boolean;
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

/** Colour of each layout layer, and how strongly a prediction is filled when both layers are shown. */
export const LAYER_COLOUR: Record<LayoutLayer | 'symbols', string> = {
  systems: 'var(--systems)',
  staves: 'var(--staves)',
  bars: 'var(--accent)',
  barlines: 'var(--barlines)',
  text: 'var(--text)',
  symbols: 'var(--symbols)',
};
const FILL: Record<LayoutLayer | 'symbols', number> = { systems: 3, staves: 4, bars: 4, barlines: 18, text: 14, symbols: 16 };

function BoxRect({ box, pad = 0, ...rest }: { box: Box; pad?: number } & SVGProps<SVGRectElement>) {
  return <rect x={box[0] - pad} y={box[1] - pad} width={box[2] - box[0] + 2 * pad} height={box[3] - box[1] + 2 * pad} {...rest} />;
}

function AreaRect({ rect, ...rest }: { rect: Rect } & SVGProps<SVGRectElement>) {
  return <rect x={rect.x} y={rect.y} width={rect.width} height={rect.height} {...rest} />;
}

/** One symbol or layout box in the style of the view. */
function ItemRect({ item, layer, view, statusOf }: {
  item: Sym | LayoutBox;
  layer: LayoutLayer | 'symbols';
  view: View;
  statusOf: Display['statusOf'];
}) {
  const status = statusOf?.(item);
  if (status) {
    return (
      <BoxRect box={item.box} style={paint(statusColour(status))} strokeDasharray={DASH[status]}
        strokeWidth={status === 'correct' ? 1 : 1.5} />
    );
  }
  const colour = LAYER_COLOUR[layer];
  if (view === 'both' && item.layer === 'truth') return <BoxRect box={item.box} style={paint('var(--truth)')} strokeWidth={1} />;
  if (view === 'both') {
    return <BoxRect box={item.box} style={paint(colour, `color-mix(in srgb, ${colour} ${FILL[layer]}%, transparent)`)} strokeWidth={1} />;
  }
  if (layer === 'systems' && item.cls === 'system') {
    return <BoxRect box={item.box} style={paint(colour)} strokeWidth={1} strokeDasharray="4 3" />;
  }
  const stroke = layer === 'bars' ? `color-mix(in srgb, ${colour} 55%, transparent)` : colour;
  return <BoxRect box={item.box} style={paint(stroke)} strokeWidth={1} />;
}

interface BoxesProps {
  layers: Layers;
  shown: Display;
  /** The symbols whose boxes are drawn; the crop passes those near it. */
  symbols: Sym[];
  /** Whether to draw layout boxes (the crop does not). */
  layout: boolean;
  /** Margin of the box around a notehead whose two positions differ, in page pixels. */
  flagPad: number;
}

/** Layout and symbol boxes; they do not change with the zoom. */
const Boxes = memo(function Boxes({ layers, shown, symbols, layout, flagPad }: BoxesProps) {
  return (
    <>
      {layout && shown.layout.map((b) => {
        const layer = layoutLayer(b.cls);
        return layers[layer] ? <ItemRect key={b.id} item={b} layer={layer} view={shown.view} statusOf={shown.statusOf} /> : null;
      })}
      {layers.symbols && symbols.map((s) => (
        <ItemRect key={s.id} item={s} layer="symbols" view={shown.view} statusOf={shown.statusOf} />
      ))}
      {layers.symbols && symbols.filter(isFlagged).map((s) => (
        <BoxRect key={`${s.id}!`} box={s.box} pad={flagPad} style={paint('var(--flag)')} strokeWidth={2} />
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
        const fill = flagged ? 'var(--flag)' : view === 'both' && s.layer === 'truth' ? 'var(--truth)' : 'var(--positions)';
        return (
          <text key={s.id} x={s.box[2] + fontSize / 5} y={s.box[1] - fontSize / 6} fontSize={fontSize} fontWeight={600}
            style={{ fontFamily: 'var(--mono)', fill }}>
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
  shown: Display;
  /** The symbols to draw; the inspector's crop passes only those near it. Must keep its identity between renders. */
  symbols: Sym[];
  /** Noteheads among `symbols`, likewise stable. */
  heads: Sym[];
  /** Whether to draw layout boxes. */
  layout: boolean;
  /** Font size of the position numbers, in page pixels. */
  fontSize: number;
}

export function Marks({ model, layers, shown, symbols, heads, layout, fontSize }: MarksProps) {
  return (
    <g className="marks">
      <Boxes layers={layers} shown={shown} symbols={symbols} layout={layout} flagPad={0.3 * model.page.staffSpace} />
      {layers.positions && <Positions model={model} view={shown.view} heads={heads} fontSize={fontSize} />}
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
