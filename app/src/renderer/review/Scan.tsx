import { useEffect, useId, useLayoutEffect, useRef, useState, type PointerEvent } from 'react';
import { positionY } from '../../shared/geometry';
import type { BarView, CellInfo, Clef, DocumentModel, EventView, Op } from '../../shared/editor';
import type { Box, Point, Polyline } from '../../shared/stage';
import {
  values,
  anchors,
  ledgers,
  linesOf,
  pitchHere,
  placeAt,
  sameCell,
  staffPosition,
  userId,
  type Place,
  type Value,
} from './music';
import { ValueSign } from './Values';
import { scanInk } from './scanInk';
export type Tool = 'note' | 'rest' | 'marks' | 'draw' | 'lines' | null;

function rect([x, y, r, b]: Box) {
  return { x, y, width: Math.max(1, r - x), height: Math.max(1, b - y) };
}
function point(e: PointerEvent<SVGSVGElement>): Point {
  const svg = e.currentTarget,
    p = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM()!.inverse());
  return [p.x, p.y];
}
const bounds = (list: Box[]): Box => [
  Math.min(...list.map((b) => b[0])),
  Math.min(...list.map((b) => b[1])),
  Math.max(...list.map((b) => b[2])),
  Math.max(...list.map((b) => b[3])),
];
export function Overview({
  doc,
  cell,
  url,
  clean,
  select,
}: {
  doc: DocumentModel;
  cell: CellInfo;
  url: string;
  clean: boolean;
  select: (c: CellInfo) => void;
}) {
  const clip = useId(),
    cells = doc.cells.filter((c) => c.page === cell.page && c.system_id === cell.system_id);
  const [x, y, r, b] = bounds(cells.map((c) => c.box)),
    margin = (r - x) * 0.045,
    s = (cell.box[3] - cell.box[1]) / 4;
  const columns = cells.filter((c, i) => cells.findIndex((o) => o.bar === c.bar) === i);
  return (
    <svg
      className="rv-overview"
      aria-label="Printed system"
      preserveAspectRatio="xMidYMin meet"
      viewBox={[x - margin, y - 5 * s, r - x + 2 * margin, b - y + 8 * s].join(' ')}
    >
      <defs>
        <clipPath id={clip + '-system'}>
          <rect {...rect([x - margin, y - 2.4 * s, r + margin, b + 2.2 * s])} />
        </clipPath>
        <clipPath id={clip}>
          <rect {...rect([cell.box[0], cell.box[1] - 1.5 * s, cell.box[2], cell.box[3] + 1.5 * s])} />
        </clipPath>
      </defs>
      <image href={url} opacity={clean ? 1 : 0.36} clipPath={'url(#' + clip + '-system)'} />
      <image href={url} clipPath={'url(#' + clip + ')'} />
      {!clean && (
        <>
          {columns.map((c) => (
            <text
              key={c.cell}
              x={(c.box[0] + c.box[2]) / 2}
              y={y - 2.8 * s}
              textAnchor="middle"
              fontSize={(r - x) * 0.032}
              fill="#555b63"
            >
              {doc.bars[c.bar]?.number}
            </text>
          ))}
          {cells.map((c) => (
            <rect
              key={c.cell}
              {...rect([c.box[0], c.box[1] - s, c.box[2], c.box[3] + s])}
              data-cell={c.cell}
              aria-label={
                'Bar ' + doc.bars[c.bar]?.number + ', ' + (doc.parts.find((p) => p.id === c.part)?.name ?? 'Part')
              }
              className={'rv-cell' + (sameCell(c, cell) ? ' selected' : '')}
              onClick={() => select(c)}
            />
          ))}
        </>
      )}
    </svg>
  );
}
export function Ghost({
  place,
  lines,
  space,
  clef,
  fifths,
  value,
  rest,
  showChip,
  right,
  hasInk,
}: {
  place: Place;
  lines: Polyline[];
  space: number;
  clef: Clef;
  fifths: number;
  value: Value;
  rest: boolean;
  showChip: boolean;
  right: number;
  hasInk?: (box: Box) => boolean;
}) {
  const { x, position } = place,
    y = (p: number) => positionY({ lines }, x, p),
    s = space;
  const group = useRef<SVGGElement>(null);
  const [unit, setUnit] = useState(1);
  // Keep the text legible in screen pixels on both the page image and the engraving.
  useLayoutEffect(() => {
    const svg = group.current?.ownerSVGElement;
    if (!svg) return;
    const measure = () => {
      const matrix = svg.getScreenCTM();
      if (matrix?.a) setUnit(1 / Math.abs(matrix.a));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(svg);
    return () => observer.disconnect();
  }, [s, right]);
  const chip = 16 * unit;
  const valueIndex = value.type === '64th' ? 6 : values.indexOf(value.type);
  const pitchName = rest ? 'Rest' : pitchHere(clef, fifths, position);
  const suffix = place.chord ? 'in chord' : position === 20 ? 'highest' : position === -20 ? 'lowest' : '';
  const label = [pitchName, value.type, suffix].filter(Boolean).join(' ');
  const ladder = ledgers(position),
    direction = Math.sign(position);
  if (ladder.length && ladder.length < 8) ladder.push(ladder.at(-1)! + direction * 2);
  const w = (2.7 + pitchName.length * 0.5 + suffix.length * 0.46) * chip;
  // At ledger pitches keep the chip beside the ladder and inside the 21-space reading.
  const side = x + s + 32 * unit;
  const above = Math.abs(position) <= 4;
  const left = Math.max(lines[0][0][0], Math.min(right - w, !above
    ? (side + w <= right ? side : x - w - s) : x - w / 2));
  const top = Math.abs(position) > 4
    ? y(position) - (position < 0 ? 1.4 : 0.2) * chip
    : y(position) - Math.max(2.5 * s, 1.9 * chip);
  const chipRef = useRef<HTMLDivElement>(null);
  const [beside, setBeside] = useState<number | null>(null);
  useLayoutEffect(() => {
    const el = chipRef.current;
    if (!el || !above || !hasInk) return setBeside(null);
    const width = el.offsetWidth * unit;
    const overlaps = hasInk([left, top, left + width, top + el.offsetHeight * unit]);
    const gap = 14 * unit;
    setBeside(overlaps ? (x + gap + width <= right ? x + gap : Math.max(lines[0][0][0], x - gap - width)) : null);
  }, [hasInk, above, left, top, unit, x, right, lines, label, value.dots, showChip]);
  const stemDown = position > 0;
  const stemX = x + (stemDown ? -1 : 1) * s * 0.58;
  const stemEnd = y(position) + (stemDown ? 1 : -1) * s * 2.35;
  return (
    <g
      ref={group}
      className="rv-ghost"
      data-position={position}
      data-chord={!!place.chord}
      aria-label={label}
      pointerEvents="none"
    >
      {!place.chord && (
        <line className="rv-caret" x1={x} x2={x} y1={y(Math.max(6, position + 2))} y2={y(Math.min(-6, position - 2))} />
      )}
      {ladder.map((p) => (
        <g key={p}>
          <line x1={x - s} x2={x + s} y1={y(p)} y2={y(p)} />
          {
            <text x={Math.min(right - 20 * unit, x + s + 6 * unit)} y={y(p) + 3 * unit} fontSize={11 * unit}>
              {pitchHere(clef, fifths, p)}
            </text>
          }
        </g>
      ))}
      {rest ? (
        <use href={'#rv-E4E' + (valueIndex + 3)} transform={`translate(${x - s * 0.5} ${y(0)}) scale(${s / 250})`} />
      ) : (
        <>
          <ellipse cx={x} cy={y(position)} rx={s * 0.65} ry={s * 0.43} transform={`rotate(-20 ${x} ${y(position)})`} />
          {valueIndex >= 3 && (
            <use
              href={'#rv-E24' + (valueIndex - 3) * 2}
              transform={`translate(${stemX} ${stemEnd}) scale(${s / 250} ${(stemDown ? -1 : 1) * s / 250})`}
            />
          )}
          {value.type !== 'whole' && (
            <line x1={stemX} x2={stemX} y1={y(position)} y2={stemEnd} />
          )}
        </>
      )}
      {showChip && (
        <foreignObject x={beside ?? left} y={beside === null ? top : y(position) - 12 * unit} width={w + chip * 2} height={chip * 1.8}>
          <div ref={chipRef} style={{ transform: `scale(${unit})`, transformOrigin: 'top left' }} className="rv-ghost-chip">
            {pitchName}
            <ValueSign value={value} rest={rest} />
            {suffix && <span>{suffix}</span>}
          </div>
        </foreignObject>
      )}
    </g>
  );
}

interface Props {
  systemTop: number;
  systemBottom: number;
  url: string;
  cell: CellInfo;
  detail?: BarView['cells'][number];
  events: EventView[];
  selected: string;
  sounding: string[];
  zoom: number;
  clean: boolean;
  tool: Tool;
  place: Place | null;
  followGhost: boolean;
  showChip: boolean;
  clef: Clef;
  fifths: number;
  value: Value;
  mark: string;
  cls: string;
  reasonMarks?: string[];
  select: (key: string | null) => void;
  hover: (p: Place) => void;
  insert: (p: Place) => void;
  selectMark: (id: string) => void;
  commit: (ops: Op[], label: string) => void;
}
export function Scan(p: Props) {
  const id = useId(),
    box = p.cell.box,
    [x, y, r, b] = box,
    s = Math.max(0.5, (b - y) / 4),
    ink = p.detail?.marks ?? [];
  const lines = linesOf(box, p.detail),
    xs = anchors(p.events, box);
  const adding = p.tool === 'note' || p.tool === 'rest',
    w = (r - x + 4 * s) / Math.min(1, p.zoom);
  const left = (x + r - w) / 2;
  const clipBox: Box = [
    x,
    Math.min(y - 3 * s, ...ink.map((m) => m.box[1] - s)),
    r,
    Math.max(b + 3 * s, ...ink.map((m) => m.box[3] + s)),
  ];
  // Leave room for a printed direction above high ledger notes on the first staff.
  const inkTop = y <= p.systemTop + s && clipBox[1] < y - 5 * s ? clipBox[1] - 2.5 * s : clipBox[1];
  const [hasInk, setHasInk] = useState<(box: Box) => boolean>();
  const inkBottom = clipBox[3];
  useEffect(() => {
    if (!adding) return;
    let active = true;
    scanInk(p.url, [x, inkTop, r, inkBottom]).then(
      (check) => { if (active) setHasInk(() => check); },
      () => { if (active) setHasInk(undefined); },
    );
    return () => { active = false; };
  }, [adding, p.url, x, inkTop, r, inkBottom]);
  const pane = useRef<HTMLDivElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const horizontal = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 1, height: 1 });
  useLayoutEffect(() => {
    const el = pane.current!;
    const measure = () => setSize({ width: el.clientWidth, height: el.clientHeight });
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  const middle = (y + b) / 2;
  const contentHeight = 2 * Math.max(middle - inkTop, clipBox[3] - middle);
  const [padding, pad] = useState({ above: 0, below: 0 });
  const fitScale = Math.min(size.width / w, size.height / contentHeight);
  // Reduce Fit only if the ghost and the opposite staff line cannot fit together.
  const headMargin = Math.max(10, 0.7 * s * fitScale + 2);
  const ghostY = adding && p.place ? positionY({ lines }, p.place.x, p.place.position) : middle;
  const span = Math.max(b, ghostY) - Math.min(y, ghostY);
  const scale = (adding && p.zoom <= 1
    ? Math.min(fitScale, Math.max(1, size.height - headMargin - 3) / span)
    : fitScale) * Math.max(1, p.zoom);
  useLayoutEffect(() => {
    // At Fit, the reading and scan share their left and right margins.
    if (p.zoom === 1) pane.current?.parentElement?.style.setProperty(
      '--bar-inset', Math.min(size.width * 0.15, (size.width - (r - x) * fitScale) / 2) + 'px',
    );
  }, [p.zoom, size.width, r, x, fitScale]);
  const baseHeight = size.height / scale;
  const baseTop = middle - baseHeight / 2;
  const scrollAnchor = useRef<{ pageY: number; screenY: number } | null>(null);
  useLayoutEffect(() => {
    // Growing the paper can change its scale and introduce a scrollbar.
    const anchor = scrollAnchor.current, el = scroll.current;
    const matrix = el?.querySelector('svg')?.getScreenCTM();
    if (anchor && el && matrix) el.scrollTop += anchor.pageY * matrix.d + matrix.f - anchor.screenY;
    scrollAnchor.current = null;
  }, [padding]);
  const top = baseTop - padding.above * s;
  const height = baseHeight + (padding.above + padding.below) * s;
  // Limit both wheel travel and automatic scrolling to the paper the ladder needs.
  const growAt = (px: number, py: number) => {
    const margin = headMargin / scale;
    const staffMargin = 2 / scale;
    let next;
    if (py < top + 2 * s) {
      let limit = positionY({ lines }, px, 20) - margin;
      if (p.zoom <= 1) limit = Math.max(limit, b + staffMargin - baseHeight);
      const above = Math.min(padding.above + 4, (baseTop - limit) / s);
      if (above > padding.above) next = { ...padding, above };
    } else if (py > top + height - 2 * s) {
      let limit = positionY({ lines }, px, -20) + margin;
      if (p.zoom <= 1) limit = Math.min(limit, y - staffMargin + baseHeight);
      const below = Math.min(padding.below + 4, (limit - baseTop - baseHeight) / s);
      if (below > padding.below) next = { ...padding, below };
    }
    if (!next) return false;
    const matrix = scroll.current?.querySelector('svg')?.getScreenCTM();
    if (matrix) scrollAnchor.current = { pageY: py, screenY: py * matrix.d + matrix.f };
    pad(next);
    return true;
  };
  // Follow the reading or keys. At the pitch stops the scan can also reveal
  // the whole head without changing which pitch is under the pointer.
  useLayoutEffect(() => {
    const el = scroll.current;
    if (!adding || !p.place || !el || (!p.followGhost && Math.abs(p.place.position) < 20)) return;
    if (growAt(p.place.x, ghostY)) return;
    const matrix = el.querySelector('svg')?.getScreenCTM();
    if (!matrix) return;
    const cy = ghostY * matrix.d + matrix.f - el.getBoundingClientRect().top;
    if (cy < headMargin) el.scrollTop += cy - headMargin;
    else if (cy > el.clientHeight - headMargin) el.scrollTop += cy + headMargin - el.clientHeight;
  }, [adding, p.place, p.followGhost, top, height, scale]);
  const dragStart = useRef<{ pointer: number; a: Point; mark?: (typeof ink)[number] } | null>(null);
  const [dragPoint, setDragPoint] = useState<Point | null>(null);
  const cancel = () => {
    dragStart.current = null;
    setDragPoint(null);
  };
  const drag = dragStart.current;
  const movedBox = (box: Box, a: Point, b: Point): Box => [
    box[0] + b[0] - a[0],
    box[1] + b[1] - a[1],
    box[2] + b[0] - a[0],
    box[3] + b[1] - a[1],
  ];
  const update = (e: PointerEvent<SVGSVGElement>) => {
    const [px, py] = point(e),
      ax = Math.min(r - 0.01, Math.max(x + 0.01, px));
    return placeAt(p.events, xs, ax, staffPosition(lines, ax, py), s, p.tool === 'rest');
  };
  const end = (e: PointerEvent<SVGSVGElement>) => {
    const drag = dragStart.current;
    if (!drag || drag.pointer !== e.pointerId) return;
    cancel();
    const [ex, ey] = point(e),
      [sx, sy] = drag.a;
    if (drag.mark && Math.hypot(ex - sx, ey - sy) * scale >= 3) {
      p.commit(
        [
          {
            op: 'mark.move',
            page: p.cell.page,
            target: drag.mark.id,
            value: { box: movedBox(drag.mark.box, drag.a, [ex, ey]) },
          },
        ],
        'Move mark',
      );
    } else if (p.tool === 'draw' && Math.abs(ex - sx) > 1 && Math.abs(ey - sy) > 1) {
      p.commit(
        [
          {
            op: 'mark.add',
            page: p.cell.page,
            value: {
              id: userId(),
              staff: p.cell.staff_id,
              cls: p.cls,
              box: [Math.min(sx, ex), Math.min(sy, ey), Math.max(sx, ex), Math.max(sy, ey)],
            },
          },
        ],
        'Draw a mark',
      );
    }
  };
  const start = (e: PointerEvent<SVGSVGElement>) => {
    if (p.clean || e.button !== 0) return;
    const [px, py] = point(e);
    if (adding) {
      if (px >= x && px <= r) p.insert(update(e));
      return;
    }
    const target = (e.target as Element).closest('[data-note],[data-mark]');
    const mark = ink.find((m) => m.id === target?.getAttribute('data-mark'));
    if (p.tool === 'draw' || (p.tool === 'marks' && mark)) {
      if (p.tool === 'marks' && mark) p.selectMark(mark.id);
      e.currentTarget.setPointerCapture(e.pointerId);
      dragStart.current = { pointer: e.pointerId, a: [px, py], mark: p.tool === 'marks' ? mark : undefined };
      setDragPoint([px, py]);
    } else if (target?.hasAttribute('data-note')) p.select(target.getAttribute('data-note')!);
    else if (!p.tool) p.select(null);
  };

  useEffect(() => {
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && dragStart.current) {
        e.stopPropagation();
        cancel();
      }
    };
    window.addEventListener('keydown', escape, true);
    return () => window.removeEventListener('keydown', escape, true);
  }, []);
  const paperWidth = p.zoom > 1 ? Math.max(size.width, w * scale) : size.width;
  const markMode = p.tool === 'marks' || p.tool === 'draw';
  return (
    <div ref={pane} className={'rv-scan-window' + (adding ? ' inserting' : '')}>
      <div
        className="rv-scan-scroll"
        ref={scroll}
        onScroll={(e) => {
          if (horizontal.current) horizontal.current.scrollLeft = e.currentTarget.scrollLeft;
        }}
      >
        <svg
          className={'rv-scan' + (adding || p.tool === 'draw' ? ' cross' : '')}
          aria-label="Enlarged staff"
          data-cell={p.cell.cell}
          style={{
            width: paperWidth > size.width ? paperWidth : '100%',
            height: Math.floor(height * scale),
          }}
          viewBox={[left, top, w, height].join(' ')}
          onPointerDown={start}
          onPointerUp={end}
          onPointerCancel={cancel}
          onLostPointerCapture={cancel}
          onPointerMove={(e) => {
            if (drag && drag.pointer === e.pointerId) setDragPoint(point(e));
            else if (adding && !p.clean) {
              const [px, py] = point(e);
              p.hover(update(e));
              growAt(px, py);
            }
          }}
        >
          <defs>
            <clipPath id={id}>
              <rect {...rect([x, inkTop, r, clipBox[3]])} />
            </clipPath>
            <clipPath id={id + '-context'}>
              <rect
                {...rect([
                  left,
                  Math.min(inkTop, p.systemTop - 3 * s),
                  left + w,
                  Math.max(clipBox[3], p.systemBottom + 3 * s),
                ])}
              />
            </clipPath>
          </defs>
          <image href={p.url} opacity={p.clean ? 1 : 0.35} clipPath={'url(#' + id + '-context)'} />
          <image href={p.url} clipPath={'url(#' + id + ')'} />
          {!p.clean && (
            <>
              <path
                className="rv-bracket"
                d={`M${x + s * 0.6} ${y - s * 0.65}h${-s * 0.6}v${b - y + s * 1.3}h${s * 0.6} M${r - s * 0.6} ${y - s * 0.65}h${s * 0.6}v${b - y + s * 1.3}h${-s * 0.6}`}
              />
              {!markMode &&
                p.events.flatMap((e, i) =>
                  (e.notes.length ? e.notes : [null]).map((n) => {
                    const k = n?.key ?? e.key,
                      px = xs[i],
                      hit = n?.box ?? (e.kind === 'rest' && e.key.startsWith('r:') ? e.box : null);
                    return (
                      <g key={k}>
                        {hit && (
                          <rect
                            data-note={k}
                            className={'rv-hit' + (p.selected === k ? ' selected' : '')}
                            rx={s * 0.18}
                            {...rect([hit[0] - s * 0.18, hit[1] - s * 0.18, hit[2] + s * 0.18, hit[3] + s * 0.18])}
                          />
                        )}
                        {p.sounding.includes(k) && (
                          <line className="rv-play-line" x1={px} x2={px} y1={y - 2 * s} y2={b + 2 * s} />
                        )}
                      </g>
                    );
                  }),
                )}
              {!markMode &&
                p.detail?.marks
                  ?.filter((m) => p.reasonMarks?.includes(m.id))
                  .map((m) => <rect key={m.id} className="rv-reason-box" {...rect(m.box)} />)}
              {markMode &&
                p.detail?.marks?.map((m) => (
                  <rect
                    key={m.id}
                    data-mark={m.id}
                    className={'rv-mark ' + m.by + (m.id === p.mark ? ' chosen' : '')}
                    {...rect(m.box)}
                  />
                ))}
              {drag && dragPoint && (
                <rect
                  className="rv-mark user"
                  pointerEvents="none"
                  {...rect(
                    drag.mark
                      ? movedBox(drag.mark.box, drag.a, dragPoint)
                      : bounds([
                          [...drag.a, ...drag.a],
                          [...dragPoint, ...dragPoint],
                        ]),
                  )}
                />
              )}
              {adding && p.place && (
                <Ghost
                  place={p.place}
                  lines={lines}
                  space={s}
                  clef={p.clef}
                  fifths={p.fifths}
                  value={p.value}
                  rest={p.tool === 'rest'}
                  showChip={p.showChip}
                  hasInk={hasInk}
                  right={left + w}
                />
              )}
            </>
          )}
        </svg>
      </div>
      {paperWidth > size.width && (
        <div
          ref={horizontal}
          className="rv-horizontal-scroll"
          aria-label="Scroll scan horizontally"
          onScroll={(e) => {
            if (scroll.current) scroll.current.scrollLeft = e.currentTarget.scrollLeft;
          }}
        >
          <div style={{ width: paperWidth }} />
        </div>
      )}
    </div>
  );
}
