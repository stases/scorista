// The page: its image, the labels over it, clicking to select, pinch or Ctrl-scroll to zoom around the pointer.

import { useEffect, useMemo, useState, type MouseEvent } from 'react';
import { Marks, noteheads, positionSize, SelectionMarks, type Layers } from './Marks';
import { cellAt, cellOf, hit, symbolAt, type Display, type PageModel, type Selection } from './model';
import { reveal, useDesk } from './useDesk';

interface Props {
  model: PageModel;
  layers: Layers;
  /** The view, the threshold and the symbols they show; keeps its identity while they stay the same. */
  shown: Display;
  /** Show the page's reference picture instead of the page, without labels. */
  reference: boolean;
  /** Displayed page width in CSS pixels. */
  width: number;
  onZoom(width: number): void;
  selection: Selection;
  onSelect(selection: Selection): void;
  /** Changes when the selected cell must be scrolled into view. */
  reveal: object;
}

export function PageView({ model, layers, shown, reference, width, onZoom, selection, onSelect, reveal: asked }: Props) {
  const page = model.page;
  const { desk, sheet, record } = useDesk(width, onZoom, page);
  const [pointer, setPointer] = useState(false);
  const heads = useMemo(() => noteheads(shown.symbols), [shown]);

  useEffect(() => {
    const c = cellOf(model, selection);
    if (c) reveal(desk.current!, sheet.current!, width / page.width, model.rect.get(c.id)!);
    // Only when asked: a click selects what is already in view.
  }, [asked]);

  const toPage = (e: MouseEvent) => {
    const rect = sheet.current!.getBoundingClientRect();
    return { x: ((e.clientX - rect.left) * page.width) / rect.width, y: ((e.clientY - rect.top) * page.height) / rect.height };
  };

  const click = (e: MouseEvent) => {
    if (reference) return;
    const { x, y } = toPage(e);
    const target = hit(model, x, y, layers.symbols ? shown.symbols : null);
    if (target !== null) onSelect(target);
  };

  const move = (e: MouseEvent) => {
    if (reference) return;
    const { x, y } = toPage(e);
    const over = (layers.symbols && symbolAt(model, x, y, shown.symbols) !== null) || cellAt(model, x, y) !== null;
    if (over !== pointer) setPointer(over);
  };

  return (
    <div className="desk" ref={desk} onScroll={record}>
      <div className="desk-inner">
        <div className={pointer ? 'page on-mark' : 'page'} ref={sheet} style={{ width }} onClick={click} onMouseMove={move}>
          {reference && page.reference ? (
            <img src={page.reference} alt="Reference" draggable={false} />
          ) : (
            <>
              <img src={page.image} alt="Page" draggable={false} width={page.width} height={page.height} />
              <svg viewBox={`0 0 ${page.width} ${page.height}`} aria-hidden="true">
                <Marks model={model} layers={layers} shown={shown} symbols={shown.symbols} heads={heads} layout
                  fontSize={positionSize(width / page.width)} />
                <SelectionMarks model={model} selection={selection} cell />
              </svg>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
