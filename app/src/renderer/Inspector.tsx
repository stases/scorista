// The selection: where it is, a crop of the page with the same labels, and, for a cell, its symbols and the
// position check, or in Compare the match status of its symbols. A symbol without a cell shows its class, its size
// and its position, if it has one. A selected prediction shows its score.

import { useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import { STATUSES, type Status, type Sym } from '../shared/bundle';
import { Marks, noteheads, positionSize, SelectionMarks, statusColour, type Layers } from './Marks';
import {
  agreement, cellOf, className, isFlagged, positionLabel, STATUS_NAMES, statusCounts, symbolRect, type Display,
  type PageModel, type Rect, type Selection,
} from './model';

interface Props {
  model: PageModel;
  layers: Layers;
  shown: Display;
  selection: Selection;
  onSelect(selection: Selection): void;
}

/** The page around `rect`, with the labels that reach into it. */
function Crop({ model, layers, shown, selection, rect, label }: Omit<Props, 'onSelect'> & { rect: Rect; label: string }) {
  const page = model.page;
  const wrap = useRef<HTMLDivElement>(null);
  const [screenWidth, setScreenWidth] = useState(0);
  useLayoutEffect(() => {
    const observer = new ResizeObserver(([entry]) => setScreenWidth(entry.contentRect.width));
    observer.observe(wrap.current!);
    return () => observer.disconnect();
  }, []);
  const near = useMemo(() => shown.symbols.filter(({ box }) =>
    box[2] >= rect.x && box[0] <= rect.x + rect.width && box[3] >= rect.y && box[1] <= rect.y + rect.height,
  ), [shown, rect]);
  const heads = useMemo(() => noteheads(near), [near]);
  const cropLayers = layers;
  return (
    <div className="crop-wrap">
      <div ref={wrap}>
        {rect.width > 0 && rect.height > 0 && (
          <svg className="crop" viewBox={`${rect.x} ${rect.y} ${rect.width} ${rect.height}`} role="img" aria-label={label}>
            <image href={page.image} x={0} y={0} width={page.width} height={page.height} />
            <Marks model={model} layers={cropLayers} shown={shown} symbols={near} heads={heads} layout={false}
              fontSize={positionSize((screenWidth || rect.width) / rect.width)} />
            <SelectionMarks model={model} selection={selection} cell={false} />
          </svg>
        )}
      </div>
    </div>
  );
}

const swatch = (status: Status) => ({ '--c': statusColour(status) }) as CSSProperties;

/** A selected prediction: its class (unless the head names it already), score and, in Compare, its status. */
function Scored({ s, shown, named = false }: { s: Sym; shown: Display; named?: boolean }) {
  if (s.score === null) return null;
  const status = shown.statusOf?.(s);
  const parts = [!named && className(s.cls), `score ${s.score.toFixed(2)}`, status && STATUS_NAMES[status]];
  return <span className="where">{parts.filter(Boolean).join(' · ')}</span>;
}

/** Counts per match status, each next to its colour; statuses that never occur in the bundle are left out. */
export function StatusCounts({ counts, all }: { counts: Record<Status, number>; all?: boolean }) {
  return (
    <>
      {STATUSES.filter((s) => all || s !== 'not-comparable' || counts[s] > 0).map((s) => (
        <span key={s} className="st" title={STATUS_NAMES[s]}>
          <span className="swatch on" style={swatch(s)} aria-hidden="true" />
          {all && <span>{STATUS_NAMES[s]}</span>}
          <span className="n">{counts[s]}</span>
        </span>
      ))}
    </>
  );
}

export function Inspector({ model, layers, shown, selection, onSelect }: Props) {
  const cell = cellOf(model, selection);
  const symbol = selection?.kind === 'symbol' ? model.symbol.get(selection.id) : undefined;
  const list = useRef<HTMLDivElement>(null);
  const loneRect = useMemo(() => (symbol && !cell ? symbolRect(model, symbol) : undefined), [model, symbol, cell]);
  const visible = useMemo(() => new Set(shown.symbols), [shown]);

  useEffect(() => {
    list.current?.querySelector('[aria-pressed="true"]')?.scrollIntoView({ block: 'nearest' });
  }, [selection]);

  if (cell) {
    const symbols = model.symbolsOf.get(cell.id)!.filter((s) => visible.has(s));
    const check = agreement(symbols);
    const where = [cell.bar && `Bar ${cell.bar}`, `system ${cell.system + 1}`].filter(Boolean).join(' · ');
    return (
      <aside className="inspector">
        <div className="head">
          <span className="part">{cell.partName}</span>
          <span className="where">{where}</span>
          {symbol && <Scored s={symbol} shown={shown} />}
        </div>
        <Crop model={model} layers={layers} shown={shown} selection={selection} rect={model.rect.get(cell.id)!}
          label={`${cell.partName}, ${where}`} />
        <div className="list-head">
          <span>Symbol</span>
          <span>Position</span>
        </div>
        <div className="list" ref={list}>
          {symbols.map((s) => {
            const status = shown.statusOf?.(s);
            const flagged = isFlagged(s) || status === 'wrong-position';
            const mark = status ? swatch(status)
              : shown.view === 'both' ? ({ '--c': s.layer === 'truth' ? 'var(--truth)' : 'var(--symbols)' }) as CSSProperties
              : null;
            return (
              <button key={s.id} className={flagged ? 'row flagged' : 'row'} aria-pressed={s.id === symbol?.id}
                onClick={() => onSelect({ kind: 'symbol', id: s.id })}>
                <span className="cls">
                  {mark && <span className="swatch on" style={mark} />}
                  {className(s.cls)}
                </span>
                <span className="pos">{positionLabel(s, model, shown.view)}</span>
              </button>
            );
          })}
        </div>
        {shown.view === 'truth' && (
          <div className="agree">
            <span>Measured = pitch + clef</span>
            <span className={check.agree < check.comparable ? 'count flagged' : 'count'}>
              {check.agree} / {check.comparable}
            </span>
          </div>
        )}
        {shown.view === 'compare' && (
          <div className="agree statuses">
            <StatusCounts counts={statusCounts(model, symbols, shown.threshold)} />
          </div>
        )}
      </aside>
    );
  }

  if (symbol && loneRect) {
    const [x0, y0, x1, y1] = symbol.box;
    const position = positionLabel(symbol, model, shown.view);
    return (
      <aside className="inspector">
        <div className="head">
          <span className="part">{className(symbol.cls)}</span>
          <span className="where">
            {Math.round(x1 - x0)} × {Math.round(y1 - y0)} px{position && ` · position ${position}`}
          </span>
          <Scored s={symbol} shown={shown} named />
        </div>
        <Crop model={model} layers={layers} shown={shown} selection={selection} rect={loneRect} label={className(symbol.cls)} />
      </aside>
    );
  }

  return <aside className="inspector" />;
}
