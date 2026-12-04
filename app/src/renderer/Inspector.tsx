// The selected cell: where it is, its crop with the same labels, its symbols, and the position check.

import { useEffect, useMemo, useRef } from 'react';
import type { Page } from '../shared/bundle';
import { Marks, positionSize, Selection, type Layers } from './Marks';
import { agreement, cellRect, className, isFlagged, positionLabel, type PageModel } from './model';

/** Width of the crop on screen in CSS pixels, near enough for sizing its position numbers. */
const CROP_WIDTH = 268;

interface Props {
  page: Page;
  model: PageModel;
  layers: Layers;
  cell: string | null;
  symbol: string | null;
  onSelectSymbol(id: string): void;
}

export function Inspector({ page, model, layers, cell, symbol, onSelectSymbol }: Props) {
  const c = cell === null ? undefined : model.cell.get(cell);
  const symbols = useMemo(() => (c ? model.symbolsOf.get(c.id) ?? [] : []), [c, model]);
  const crop = c && cellRect(c, page.staffSpace);
  // The crop draws every mark that reaches into it, not only the cell's own.
  const near = useMemo(() => {
    if (!c) return [];
    const r = cellRect(c, page.staffSpace);
    return page.symbols.filter(({ box }) => box[2] >= r.x && box[0] <= r.x + r.width && box[3] >= r.y && box[1] <= r.y + r.height);
  }, [c, page]);
  const cropLayers = useMemo(() => ({ ...layers, systems: false, bars: false }), [layers]);
  const check = agreement(symbols);
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => {
    list.current?.querySelector('[aria-pressed="true"]')?.scrollIntoView({ block: 'nearest' });
  }, [symbol]);

  return (
    <aside className="inspector">
      <div className="head">
        {c && <span className="part">{c.partName}</span>}
        {c && <span className="where">Bar {c.bar} · system {c.system + 1}</span>}
      </div>
      {crop && (
        <div className="crop-wrap">
          <svg className="crop" viewBox={`${crop.x} ${crop.y} ${crop.width} ${crop.height}`} role="img"
            aria-label={`${c.partName}, bar ${c.bar}`}>
            <image href={page.image} x={0} y={0} width={page.width} height={page.height} />
            <Marks page={page} layers={cropLayers} symbols={near} fontSize={positionSize(CROP_WIDTH / crop.width)} />
            <Selection page={page} cell={null} symbol={symbol} />
          </svg>
        </div>
      )}
      <div className="list-head">
        <span>Symbol</span>
        <span>Position</span>
      </div>
      <div className="list" ref={list}>
        {symbols.map((s) => (
          <button key={s.id} className={isFlagged(s) ? 'row flagged' : 'row'} aria-pressed={s.id === symbol}
            onClick={() => onSelectSymbol(s.id)}>
            <span>{className(s.cls)}</span>
            <span className="pos">{positionLabel(s)}</span>
          </button>
        ))}
      </div>
      <div className="agree">
        <span>Measured = pitch + clef</span>
        <span className={check.agree < check.noteheads ? 'count flagged' : 'count'}>
          {check.agree} / {check.noteheads}
        </span>
      </div>
    </aside>
  );
}
