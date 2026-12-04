// The selection: where it is, a crop of the page with the same labels, and, for a cell, its symbols and the
// position check. A symbol without a cell shows its class, its size and its position, if it has one.

import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Marks, noteheads, positionSize, SelectionMarks, type Layers } from './Marks';
import {
  agreement, cellOf, className, isFlagged, positionLabel, symbolRect, type PageModel, type Rect, type Selection,
} from './model';

interface Props {
  model: PageModel;
  layers: Layers;
  selection: Selection;
  onSelect(selection: Selection): void;
}

/** The page around `rect`, with the labels that reach into it. */
function Crop({ model, layers, selection, rect, label }: Pick<Props, 'model' | 'layers' | 'selection'> & { rect: Rect; label: string }) {
  const page = model.page;
  const wrap = useRef<HTMLDivElement>(null);
  const [screenWidth, setScreenWidth] = useState(0);
  useLayoutEffect(() => {
    const observer = new ResizeObserver(([entry]) => setScreenWidth(entry.contentRect.width));
    observer.observe(wrap.current!);
    return () => observer.disconnect();
  }, []);
  const near = useMemo(() => page.symbols.filter(({ box }) =>
    box[2] >= rect.x && box[0] <= rect.x + rect.width && box[3] >= rect.y && box[1] <= rect.y + rect.height,
  ), [page, rect]);
  const heads = useMemo(() => noteheads(near), [near]);
  const cropLayers = useMemo(() => ({ ...layers, systems: false, bars: false }), [layers]);
  return (
    <div className="crop-wrap">
      <div ref={wrap}>
        {rect.width > 0 && rect.height > 0 && (
          <svg className="crop" viewBox={`${rect.x} ${rect.y} ${rect.width} ${rect.height}`} role="img" aria-label={label}>
            <image href={page.image} x={0} y={0} width={page.width} height={page.height} />
            <Marks model={model} layers={cropLayers} symbols={near} heads={heads}
              fontSize={positionSize((screenWidth || rect.width) / rect.width)} />
            <SelectionMarks model={model} selection={selection} cell={false} />
          </svg>
        )}
      </div>
    </div>
  );
}

export function Inspector({ model, layers, selection, onSelect }: Props) {
  const cell = cellOf(model, selection);
  const symbol = selection?.kind === 'symbol' ? model.symbol.get(selection.id) : undefined;
  const list = useRef<HTMLDivElement>(null);
  const loneRect = useMemo(() => (symbol && !cell ? symbolRect(model, symbol) : undefined), [model, symbol, cell]);

  useEffect(() => {
    list.current?.querySelector('[aria-pressed="true"]')?.scrollIntoView({ block: 'nearest' });
  }, [selection]);

  if (cell) {
    const symbols = model.symbolsOf.get(cell.id)!;
    const check = agreement(symbols);
    return (
      <aside className="inspector">
        <div className="head">
          <span className="part">{cell.partName}</span>
          <span className="where">Bar {cell.bar} · system {cell.system + 1}</span>
        </div>
        <Crop model={model} layers={layers} selection={selection} rect={model.rect.get(cell.id)!}
          label={`${cell.partName}, bar ${cell.bar}`} />
        <div className="list-head">
          <span>Symbol</span>
          <span>Position</span>
        </div>
        <div className="list" ref={list}>
          {symbols.map((s) => (
            <button key={s.id} className={isFlagged(s) ? 'row flagged' : 'row'} aria-pressed={s.id === symbol?.id}
              onClick={() => onSelect({ kind: 'symbol', id: s.id })}>
              <span>{className(s.cls)}</span>
              <span className="pos">{positionLabel(s)}</span>
            </button>
          ))}
        </div>
        <div className="agree">
          <span>Measured = pitch + clef</span>
          <span className={check.agree < check.comparable ? 'count flagged' : 'count'}>
            {check.agree} / {check.comparable}
          </span>
        </div>
      </aside>
    );
  }

  if (symbol && loneRect) {
    const [x0, y0, x1, y1] = symbol.box;
    const position = positionLabel(symbol);
    return (
      <aside className="inspector">
        <div className="head">
          <span className="part">{className(symbol.cls)}</span>
          <span className="where">
            {Math.round(x1 - x0)} × {Math.round(y1 - y0)} px{position && ` · position ${position}`}
          </span>
        </div>
        <Crop model={model} layers={layers} selection={selection} rect={loneRect} label={className(symbol.cls)} />
      </aside>
    );
  }

  return <aside className="inspector" />;
}
