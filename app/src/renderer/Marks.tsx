// Drawing of the labels, as SVG in page pixels. It reads the page data and the selection by id and changes
// neither. Lines are one or two screen pixels wide at every zoom, so that a box never covers the ink it labels.

import { memo } from 'react';
import type { Page, Sym } from '../shared/bundle';
import { cellRect, isFlagged, isNotehead, positionLabel } from './model';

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

interface MarksProps {
  page: Page;
  layers: Layers;
  /** The symbols to draw; the inspector's crop passes only those near its cell. */
  symbols: Sym[];
  /** Font size of the position numbers, in page pixels. */
  fontSize: number;
}

export const Marks = memo(function Marks({ page, layers, symbols, fontSize }: MarksProps) {
  const pad = 0.3 * page.staffSpace;
  const heads = symbols.filter(isNotehead);
  return (
    <g className="marks">
      {layers.systems && page.systems.map((s, i) => (
        <rect key={i} x={s.box[0]} y={s.box[1]} width={s.box[2] - s.box[0]} height={s.box[3] - s.box[1]}
          style={paint('var(--systems)')} strokeWidth={1} strokeDasharray="4 3" />
      ))}
      {layers.bars && page.cells.map((c) => {
        const r = cellRect(c, page.staffSpace);
        return (
          <rect key={c.id} x={r.x} y={r.y} width={r.width} height={r.height} strokeWidth={1}
            style={paint('color-mix(in srgb, var(--accent) 55%, transparent)')} />
        );
      })}
      {layers.symbols && symbols.map((s) => (
        <rect key={s.id} x={s.box[0]} y={s.box[1]} width={s.box[2] - s.box[0]} height={s.box[3] - s.box[1]}
          style={paint('var(--symbols)')} strokeWidth={1} />
      ))}
      {layers.symbols && heads.filter(isFlagged).map((s) => (
        <rect key={s.id} x={s.box[0] - pad} y={s.box[1] - pad} width={s.box[2] - s.box[0] + 2 * pad}
          height={s.box[3] - s.box[1] + 2 * pad} style={paint('var(--flag)')} strokeWidth={2} />
      ))}
      {layers.positions && heads.map((s) => (
        <text key={s.id} x={s.box[2] + fontSize / 5} y={s.box[1] - fontSize / 6} fontSize={fontSize} fontWeight={600}
          style={{ fontFamily: 'var(--mono)', fill: isFlagged(s) ? 'var(--flag)' : 'var(--positions)' }}>
          {positionLabel(s)}
        </text>
      ))}
    </g>
  );
});

interface SelectionProps {
  page: Page;
  cell: string | null;
  symbol: string | null;
}

/** The selected cell and symbol, drawn whatever layers are on. */
export function Selection({ page, cell, symbol }: SelectionProps) {
  const c = cell === null ? undefined : page.cells.find((x) => x.id === cell);
  const s = symbol === null ? undefined : page.symbols.find((x) => x.id === symbol);
  const r = c && cellRect(c, page.staffSpace);
  const pad = 0.25 * page.staffSpace;
  return (
    <g className="marks">
      {r && (
        <rect x={r.x} y={r.y} width={r.width} height={r.height} strokeWidth={2}
          style={paint('var(--accent)', 'color-mix(in srgb, var(--accent) 10%, transparent)')} />
      )}
      {s && (
        <rect x={s.box[0] - pad} y={s.box[1] - pad} width={s.box[2] - s.box[0] + 2 * pad}
          height={s.box[3] - s.box[1] + 2 * pad} strokeWidth={2}
          style={paint('var(--accent)', 'color-mix(in srgb, var(--accent) 18%, transparent)')} />
      )}
    </g>
  );
}
