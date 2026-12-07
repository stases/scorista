import { useId, useLayoutEffect, useRef, useState, type PointerEvent } from 'react';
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
  right,
}: {
  place: Place;
  lines: Polyline[];
  space: number;
  clef: Clef;
  fifths: number;
  value: Value;
  rest: boolean;
  right: number;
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
  const left = Math.max(lines[0][0][0], Math.min(right - w, x - w / 2));
  const top =
    position < -4
      ? y(ladder.at(-1) ?? position) + 0.42 * chip
      : Math.min(y(position) - 2.5 * s, y(ladder.at(-1) ?? position) - 1.9 * chip);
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
              transform={`translate(${x + s * 0.58} ${y(position) - s * 2.35}) scale(${s / 250})`}
            />
          )}
          {value.type !== 'whole' && (
            <line x1={x + s * 0.58} x2={x + s * 0.58} y1={y(position)} y2={y(position) - s * 2.35} />
          )}
        </>
      )}
      <rect x={left} y={top} width={w} height={chip * 1.6} rx={chip * 0.28} />
      <text className="rv-ghost-label" x={left + chip * 0.45} y={top + chip * 1.08} fontSize={chip * 0.79}>
        {pitchName}
      </text>
      <svg
        x={left + chip * (0.7 + pitchName.length * 0.47)}
        y={top + chip * 0.12}
        width={chip}
        height={chip * 1.37}
        viewBox="0 0 22 28"
      >
        <ValueSign value={value} rest={rest} />
      </svg>
      {suffix && (
        <text
          className="rv-ghost-label"
          x={left + w - chip * 0.34}
          y={top + chip * 1.05}
          textAnchor="end"
          fontSize={chip * 0.65}
        >
          {suffix}
        </text>
      )}
    </g>
  );
}

interface Props {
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
    mid = (y + b) / 2;
  const lines = linesOf(box, p.detail),
    xs = anchors(p.events, box);
  const adding = p.tool === 'note' || p.tool === 'rest',
    w = (r - x + 4 * s) / Math.min(1, p.zoom);
  const left = (x + r - w) / 2,
    h = (s * (adding ? 28 : 12)) / (adding ? Math.min(1, p.zoom) : p.zoom);
  const [drag, setDrag] = useState<{ a: Point; b: Point } | null>(null);
  const pointer = useRef<number | null>(null);
  const update = (e: PointerEvent<SVGSVGElement>) => {
    const [px, py] = point(e),
      ax = Math.min(r - 0.01, Math.max(x + 0.01, px));
    return placeAt(p.events, xs, ax, staffPosition(lines, ax, py), s, p.tool === 'rest');
  };
  const end = (e: PointerEvent<SVGSVGElement>) => {
    if (pointer.current !== e.pointerId || !drag) return;
    pointer.current = null;
    setDrag(null);
    const [ex, ey] = point(e),
      [sx, sy] = drag.a;
    if (p.tool === 'draw' && Math.abs(ex - sx) > 1 && Math.abs(ey - sy) > 1) {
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
    if (p.tool === 'draw') {
      e.currentTarget.setPointerCapture(e.pointerId);
      pointer.current = e.pointerId;
      setDrag({ a: [px, py], b: [px, py] });
      return;
    }
    const target = (e.target as Element).closest('[data-note],[data-mark]');
    if (target?.hasAttribute('data-mark')) p.selectMark(target.getAttribute('data-mark')!);
    else if (target?.hasAttribute('data-note')) p.select(target.getAttribute('data-note')!);
    else if (!p.tool) p.select(null);
  };
  const clipBox: Box = [x, y - 2.8 * s, r, b + 2.8 * s];
  const markMode = p.tool === 'marks' || p.tool === 'draw';
  return (
    <div className={'rv-scan-window' + (adding ? ' inserting' : '')}>
      <svg
        className={'rv-scan' + (adding || p.tool === 'draw' ? ' cross' : '')}
        aria-label="Enlarged staff"
        data-cell={p.cell.cell}
        style={{
          width: Math.max(100, 100 * p.zoom) + '%',
          minWidth: adding ? ((14 * w) / s) * Math.max(1, p.zoom) : undefined,
          minHeight: adding ? 392 * Math.max(1, p.zoom) : undefined,
        }}
        viewBox={[left, mid - h / 2, w, h].join(' ')}
        onPointerDown={start}
        onPointerUp={end}
        onPointerCancel={() => {
          setDrag(null);
          pointer.current = null;
        }}
        onPointerMove={(e) => {
          if (drag) setDrag({ ...drag, b: point(e) });
          else if (adding && !p.clean) p.hover(update(e));
        }}
      >
        <defs>
          <clipPath id={id + '-surround'}>
            <rect {...rect([left, y - 5.0 * s, left + w, b + 6.6 * s])} />
          </clipPath>
          <clipPath id={id}>
            <rect {...rect(clipBox)} />
          </clipPath>
        </defs>
        <image href={p.url} opacity={p.clean ? 1 : 0.35} clipPath={p.clean ? undefined : 'url(#' + id + '-surround)'} />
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
                    py = positionY({ lines }, px, n?.position ?? 0);
                  const hit = n?.box ??
                    (e.kind === 'rest' ? e.box : null) ?? [px - s * 0.6, py - s * 0.5, px + s * 0.6, py + s * 0.5];
                  return (
                    <g key={k}>
                      <rect
                        data-note={k}
                        className={'rv-hit' + (p.selected === k ? ' selected' : '')}
                        rx={s * 0.18}
                        {...rect([hit[0] - s * 0.18, hit[1] - s * 0.18, hit[2] + s * 0.18, hit[3] + s * 0.18])}
                      />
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
            {drag && (
              <rect
                className="rv-mark user"
                {...rect(
                  bounds([
                    [...drag.a, ...drag.a],
                    [...drag.b, ...drag.b],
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
                right={left + w}
              />
            )}
          </>
        )}
      </svg>
    </div>
  );
}
