import { useEffect, useId, useRef, useState, type PointerEvent } from 'react';
import type { Barline, Point } from '../../shared/stage';
import type { BarView, CellInfo, DocumentModel, EditorClient, Op } from '../../shared/editor';
import { cellId, sameCell } from './music';

interface Props {
  client: EditorClient;
  doc: DocumentModel;
  cell: CellInfo;
  detail?: BarView['cells'][number];
  url: string;
  zoom: number;
  select(c: CellInfo): void;
  commit(ops: Op[], label: string): void;
}
interface Drag {
  cell: CellInfo;
  edge?: Barline;
  start: Point;
  point: Point;
  single: boolean;
  snapped: boolean;
}
/** Keep the tilt of each crossing when the column moves. */
export function moveLine(edge: Barline, cell: CellInfo, to: number, single: boolean): Op {
  const x = edge.crossings.find((c) => c.staff === cell.staff_id)!.x;
  return {
    op: 'barline.move',
    page: cell.page,
    target: edge.id,
    value: {
      crossings: edge.crossings
        .filter((c) => !single || c.staff === cell.staff_id)
        .map((c) => ({ ...c, x: Math.round((c.x + to - x) * 100) / 100 })),
    },
  };
}
function pagePoint(e: PointerEvent<SVGSVGElement>): Point {
  const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(e.currentTarget.getScreenCTM()!.inverse());
  return [p.x, p.y];
}
/** A vertical ink run crossing the spaces between staff lines, nearest to the drag. */
function snapToInk(img: HTMLImageElement | null, c: CellInfo, x: number, tolerance: number) {
  if (!img) return null;
  const left = Math.max(0, Math.floor(x - tolerance)),
    right = Math.min(img.naturalWidth, Math.ceil(x + tolerance) + 1);
  const top = Math.max(0, Math.ceil(c.box[1])),
    height = Math.round(c.box[3] - top),
    width = right - left;
  if (width < 1 || height < 1) return null;
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  if (!ctx) return null;
  ctx.drawImage(img, left, top, width, height, 0, 0, width, height);
  try {
    const ink = ctx.getImageData(0, 0, width, height).data,
      candidates: number[] = [];
    for (let i = 0; i < width; i++) {
      let dark = 0;
      for (let j = 0; j < height; j++) if (ink[(j * width + i) * 4] < 120) dark++;
      if (dark >= height * 0.88) candidates.push(left + i);
    }
    return candidates.sort((a, b) => Math.abs(a - x) - Math.abs(b - x))[0] ?? null;
  } catch {
    return null;
  }
}
export function BarLines(p: Props) {
  const [details, setDetails] = useState<Map<string, BarView['cells'][number]>>(new Map()),
    [drag, setDrag] = useState<Drag | null>(null);
  const [active, setActive] = useState<'left' | 'right'>('right'),
    [error, setError] = useState('');
  const clip = useId();
  const [scale, setScale] = useState(1);
  const image = useRef<HTMLImageElement | null>(null),
    svg = useRef<SVGSVGElement>(null);
  const [pageSize, setPageSize] = useState<[number, number] | null>(null);
  const list = p.doc.cells.filter((c) => c.page === p.cell.page && c.system_id === p.cell.system_id);
  useEffect(() => {
    let live = true;
    const bars = new Map(list.map((c) => [c.part + '/' + c.bar, c]));
    setDetails(new Map());
    setError('');
    const load = async () => {
      const byCell = new Map<string, BarView['cells'][number]>();
      const queue = [...bars.values()].sort((a, b) => Math.abs(a.bar - p.cell.bar) - Math.abs(b.bar - p.cell.bar));
      while (live && queue.length) {
        const batch = await Promise.all(queue.splice(0, 4).map((c) => p.client.bar(c.part, c.bar, 0)));
        if (!live) break;
        for (const bar of batch) for (const c of bar.cells) byCell.set(cellId(c), c);
        setDetails(new Map(byCell));
      }
    };
    void load().catch(() => {
      if (live) setError('Some bar lines could not be loaded.');
    });
    return () => {
      live = false;
    };
  }, [p.client, p.doc.revision, p.cell.page, p.cell.system_id, p.cell.bar]);
  useEffect(() => {
    const img = new Image();
    img.onload = () => {
      image.current = img;
      setPageSize([img.naturalWidth, img.naturalHeight]);
    };
    img.src = p.url;
    return () => {
      img.onload = null;
      image.current = null;
    };
  }, [p.url]);
  const detail = (c: CellInfo) => details.get(cellId(c)) ?? (sameCell(c, p.cell) ? p.detail : undefined);
  // Every staff crossed by a line contributes marks from its two adjacent bars.
  const readyForLine = (edge: Barline) => edge.crossings.every((crossing) =>
    list.filter((c) => c.staff_id === crossing.staff && c.box[0] <= crossing.x && crossing.x <= c.box[2])
      .every((c) => detail(c)));
  const picked = p.detail ?? detail(p.cell),
    edges = picked?.edges;
  const x0 = Math.min(...list.map((c) => c.box[0])),
    x1 = Math.max(...list.map((c) => c.box[2])),
    top = Math.min(...list.map((c) => c.box[1])),
    bottom = Math.max(...list.map((c) => c.box[3]));
  const space = (p.cell.box[3] - p.cell.box[1]) / 4,
    width = (x1 - x0 + 6 * space) / p.zoom,
    height = (bottom - top + 9 * space) / p.zoom;
  const left = Math.min(x1 - width + 3 * space, Math.max(x0 - 3 * space, (p.cell.box[0] + p.cell.box[2] - width) / 2)),
    y = Math.min(bottom - height + 4 * space, Math.max(top - 5 * space, (p.cell.box[1] + p.cell.box[3] - height) / 2));
  useEffect(() => {
    const el = svg.current;
    if (!el) return;
    const measure = () => setScale(el.getScreenCTM()?.a || 1);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [width, height]);
  const update = (e: PointerEvent<SVGSVGElement>, d: Drag) => {
    const [px, py] = pagePoint(e),
      snapped = e.metaKey || e.ctrlKey ? null : snapToInk(image.current, d.cell, px, 6 / scale);
    return { ...d, point: [snapped ?? px, py] as Point, snapped: snapped !== null };
  };
  const cellAt = (x: number, y: number) =>
    [...list]
      .filter((c) => x >= c.box[0] - space && x <= c.box[2] + space)
      .sort(
        (a, b) =>
          Math.abs(y - (a.box[1] + a.box[3]) / 2) - Math.abs(y - (b.box[1] + b.box[3]) / 2) ||
          Math.max(0, a.box[0] - x, x - a.box[2]) - Math.max(0, b.box[0] - x, x - b.box[2]),
      )[0];
  const down = (e: PointerEvent<SVGSVGElement>) => {
    if (e.button !== 0) return;
    const pt = pagePoint(e),
      c = cellAt(...pt);
    if (!c || !detail(c)?.edges) return;
    const edge = Object.values(detail(c)?.edges ?? {})
      .filter((b): b is Barline => !!b)
      .map((edge) => ({
        edge,
        dx: Math.abs(pt[0] - (edge.crossings.find((v) => v.staff === c.staff_id)?.x ?? Infinity)),
      }))
      .sort((a, b) => a.dx - b.dx)[0];
    const line = edge && edge.dx * scale <= 9 ? edge.edge : undefined;
    if (line && !readyForLine(line)) return;
    if (line) setActive(detail(c)?.edges?.left?.id === line.id ? 'left' : 'right');
    e.currentTarget.setPointerCapture(e.pointerId);
    setError('');
    setDrag({ cell: c, start: pt, point: pt, edge: line, single: e.altKey, snapped: false });
  };
  const up = (e: PointerEvent<SVGSVGElement>) => {
    if (!drag) return;
    const d = update(e, drag);
    setDrag(null);
    if (Math.abs(pagePoint(e)[0] - d.start[0]) * scale < 3) {
      if (!sameCell(d.cell, p.cell)) p.select(d.cell);
      return;
    }
    const ops: Op[] = [];
    if (d.edge) ops.push(moveLine(d.edge, d.cell, d.point[0], d.single));
    else {
      const es = detail(d.cell)?.edges;
      if (!es?.left || !es.right) {
        setError('Both sides need a printed bar line.');
        return;
      }
      ops.push(
        moveLine(es.left, d.cell, Math.min(d.start[0], d.point[0]), d.single),
        moveLine(es.right, d.cell, Math.max(d.start[0], d.point[0]), d.single),
      );
    }
    p.commit(ops, d.edge ? 'Move bar line' : 'Redraw bar');
  };
  const nudge = (delta: number) => {
    const edge = edges?.[active];
    if (!edge) return;
    const x = edge.crossings.find((c) => c.staff === p.cell.staff_id)?.x;
    if (x !== undefined) p.commit([moveLine(edge, p.cell, x + delta, false)], 'Move bar line');
  };
  const unique = new Map<string, Barline>();
  for (const c of list) for (const edge of Object.values(detail(c)?.edges ?? {})) if (edge) unique.set(edge.id, edge);
  const oldX = drag?.edge?.crossings.find((c) => c.staff === drag.cell.staff_id)?.x;
  const delta = drag && oldX !== undefined ? drag.point[0] - oldX : 0;
  const heads: BarView['cells'][number]['marks'] = [];
  const reopened = new Set<string>();
  let destination: string | undefined;
  if (drag?.edge && delta) {
    for (const crossing of drag.edge.crossings) {
      if (drag.single && crossing.staff !== drag.cell.staff_id) continue;
      const neighbours = list.filter((c) => c.staff_id === crossing.staff &&
        Object.values(detail(c)?.edges ?? {}).some((edge) => edge?.id === drag.edge?.id));
      const receiving = neighbours.find((c) => detail(c)?.edges[delta > 0 ? 'right' : 'left']?.id === drag.edge?.id);
      if (receiving) destination = p.doc.bars[receiving.bar]?.number;
      const moved = neighbours.flatMap((c) => (detail(c)?.marks ?? []).filter((m) => {
        const x = (m.box[0] + m.box[2]) / 2 - crossing.x;
        return /^(notehead|rest)\./.test(m.cls) && x >= Math.min(0, delta) && x < Math.max(0, delta);
      }));
      heads.push(...moved);
      if (moved.length) for (const c of neighbours) if (c.checked) reopened.add(cellId(c));
    }
  }
  const notesMoved = heads.filter((m) => m.cls.startsWith('notehead.')).length;
  const counts = [[notesMoved, 'note'], [heads.length - notesMoved, 'rest']] as const;
  const moving = counts.filter(([n]) => n).map(([n, word]) => n + ' ' + word + (n === 1 ? '' : 's')).join(' and ');
  const targetPart = p.doc.parts.findIndex((part) => part.id === drag?.cell.part);
  const scope = drag?.single
    ? (p.doc.parts[targetPart]?.name || 'Part ' + (targetPart + 1)) + ' only'
    : (drag?.edge?.crossings.length ?? new Set(list.map((c) => c.staff_id)).size) + ' staves';
  const label =
    drag &&
    (drag.edge
      ? (moving ? moving + (heads.length === 1 ? ' moves' : ' move') + (destination ? ' to bar ' + destination : '') + ' · ' : '') + scope
      : 'New bar ' + p.doc.bars[drag.cell.bar]?.number + ' · ' + scope) +
      (drag.snapped ? ' · On the printed line' : '') +
      (reopened.size ? ' · ' + reopened.size + (reopened.size === 1 ? ' check reopens' : ' checks reopen') : '');
  const screen = svg.current?.getScreenCTM();
  const frame = svg.current?.getBoundingClientRect();
  const cursor = drag && screen && frame && new DOMPoint(...drag.point).matrixTransform(screen);
  const px = cursor && frame ? cursor.x - frame.left : 0;
  const py = cursor && frame ? cursor.y - frame.top : 0;
  return (
    <div className="rv-line-tool">
      <svg
        ref={svg}
        aria-label="System bar lines"
        viewBox={[left, y, width, height].join(' ')}
        onPointerDown={down}
        onPointerMove={(e) => {
          if (drag) setDrag(update(e, drag));
        }}
        onPointerUp={up}
        onPointerCancel={() => setDrag(null)}
        onKeyDown={(e) => {
          if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
            e.preventDefault();
            e.stopPropagation();
            nudge((e.key === 'ArrowRight' ? 1 : -1) * (e.shiftKey ? 5 : 1));
          }
        }}
        tabIndex={0}
      >
        <defs>
          <clipPath id={clip}>
            <rect
              x={x0 - 3 * space}
              y={top - 2.8 * space}
              width={x1 - x0 + 6 * space}
              height={bottom - top + 5.6 * space}
            />
          </clipPath>
        </defs>
        <image href={p.url} opacity=".82" clipPath={'url(#' + clip + ')'} />
        <rect
          x={p.cell.box[0] + (drag?.edge && drag.edge.id === edges?.left?.id ? delta : 0)}
          y={p.cell.box[1] - space}
          width={Math.max(1, p.cell.box[2] - p.cell.box[0] +
            (drag?.edge && drag.edge.id === edges?.right?.id ? delta : 0) -
            (drag?.edge && drag.edge.id === edges?.left?.id ? delta : 0))}
          height={6 * space}
          className="rv-cell selected"
        />
        {list
          .filter((c, i) => list.findIndex((o) => o.bar === c.bar) === i)
          .map((c) => (
            <text
              key={c.cell}
              x={(c.box[0] + c.box[2]) / 2}
              y={top - 2.8 * space}
              textAnchor="middle"
              fontSize={Math.max(space, 11 / scale)}
            >
              {p.doc.bars[c.bar]?.number}
            </text>
          ))}
        {[...unique.values()].map((edge) => {
          const segments = edge.crossings.flatMap((cr) => {
            const c = list.find((c) => c.staff_id === cr.staff);
            return c ? [`M${cr.x} ${c.box[1]}V${c.box[3]}`] : [];
          });
          return (
            <path
              key={edge.id}
              data-edge={edge.id}
              className={drag?.edge?.id === edge.id ? 'prior' : ''}
              d={segments.join(' ')}
            />
          );
        })}
        {(['left', 'right'] as const).map(
          (side, i) =>
            edges?.[side] && readyForLine(edges[side]) && (
              <rect
                key={side}
                data-side={side}
                className={'rv-grip' + (drag?.edge?.id === edges[side]?.id ? ' dragging' : '')}
                rx={3 / scale}
                x={(drag?.edge && drag.edge.id === edges[side]?.id ? drag.point[0] : p.cell.box[2 * i]) - 6 / scale}
                y={(p.cell.box[1] + p.cell.box[3]) / 2 - 14 / scale}
                width={12 / scale}
                height={28 / scale}
              />
            ),
        )}
        {drag && (
          <>
            {drag.edge ? (
              <line
                className={'rv-edge moving' + (drag.snapped ? ' snapped' : '')}
                x1={drag.point[0]}
                x2={drag.point[0]}
                y1={drag.single ? drag.cell.box[1] : top}
                y2={drag.single ? drag.cell.box[3] : bottom}
              />
            ) : (
              <rect
                className="rv-mark user"
                x={Math.min(drag.start[0], drag.point[0])}
                y={drag.cell.box[1] - space * 0.5}
                width={Math.abs(drag.start[0] - drag.point[0])}
                height={5 * space}
              />
            )}
            {drag.edge &&
              [drag.single ? drag.cell.box[1] : top, drag.single ? drag.cell.box[3] : bottom].map((at, i) => (
                <rect
                  key={i}
                  x={drag.point[0] - 5 / scale}
                  y={at - 5 / scale}
                  width={10 / scale}
                  height={10 / scale}
                  fill="#883475"
                />
              ))}
            {heads.map((m) => (
              <ellipse
                key={m.id}
                className="rv-ink-ring"
                cx={(m.box[0] + m.box[2]) / 2}
                cy={(m.box[1] + m.box[3]) / 2}
                rx={(m.box[2] - m.box[0]) / 2 + 3 / scale}
                ry={(m.box[3] - m.box[1]) / 2 + 3 / scale}
              />
            ))}
          </>
        )}
      </svg>
      {drag && frame && (
        <>
          <div
            className="rv-lens"
            style={{
              left: px + 196 <= frame.width ? px + 16 : Math.max(0, px - 196),
              top: Math.max(0, Math.min(frame.height - 120, py - 134)),
            }}
          >
            <svg viewBox={[drag.point[0] - 30 / scale, drag.point[1] - 20 / scale, 60 / scale, 40 / scale].join(' ')}>
              <image href={p.url} />
              {oldX !== undefined && (
                <line
                  className="rv-old-line"
                  x1={oldX}
                  x2={oldX}
                  y1={drag.point[1] - 20 / scale}
                  y2={drag.point[1] + 20 / scale}
                />
              )}
              <line
                className="rv-lens-line"
                x1={drag.point[0]}
                x2={drag.point[0]}
                y1={drag.point[1] - 20 / scale}
                y2={drag.point[1] + 20 / scale}
              />
            </svg>
          </div>
          <span
            className="rv-line-label"
            style={{
              [px > frame.width / 2 ? 'right' : 'left']: px > frame.width / 2 ? frame.width - px + 12 : px + 12,
              top: py - 11,
            }}
          >
            {label}
          </span>
        </>
      )}
      {pageSize && (
        <div className="rv-line-locator" aria-label="System on the page">
          <svg viewBox={'0 0 ' + pageSize.join(' ')}>
            <image href={p.url} width={pageSize[0]} height={pageSize[1]} />
            <rect
              x={Math.max(0, left)}
              y={Math.max(0, y)}
              width={width}
              height={height}
              fill="none"
              stroke="#313943"
              vectorEffect="non-scaling-stroke"
            />
          </svg>
        </div>
      )}
      <div className="rv-line-actions">
        <small>{label || error || 'Drag a line, or drag across the width of a bar.'}</small>
        <button onClick={() => nudge(-1)} aria-label="Move line left">
          ←
        </button>
        <button onClick={() => nudge(1)} aria-label="Move line right">
          →
        </button>
      </div>
    </div>
  );
}
