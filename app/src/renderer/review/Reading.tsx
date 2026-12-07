import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type PointerEvent } from 'react';
import { toolkit, type Toolkit } from '../verovio';
import type { BarView, CellInfo, Clef, VoiceView } from '../../shared/editor';
import type { Polyline } from '../../shared/stage';
import {
  anchors,
  numberOf,
  placeAt,
  rhythmValue,
  staffPosition,
  valueWords,
  xmlKeys,
  type Place,
  type Value,
} from './music';
import { Ghost } from './Scan';
import { ValueSign } from './Values';

let engine: Promise<Toolkit> | undefined;
const load = () =>
  (engine ??= toolkit({
    scale: 50,
    adjustPageHeight: true,
    adjustPageWidth: true,
    breaks: 'none',
    header: 'none',
    footer: 'none',
    spacingLinear: 0.5,
    spacingNonLinear: 0.65,
    pageMarginTop: 20,
    pageMarginBottom: 20,
    pageMarginLeft: 10,
    pageMarginRight: 10,
    svgViewBox: true,
    mnumInterval: 0,
  }).catch((e) => {
    engine = undefined;
    throw e;
  }));
type Head = { key: string; x: number; y: number; w: number; h: number };
interface Layout {
  heads: Head[];
  top: number;
  space: number;
  width: number;
  height: number;
}
interface Props {
  bar: BarView;
  clef: Clef;
  fifths: number;
  cell: CellInfo;
  selected: string;
  sounding: string[];
  voice?: VoiceView;
  kind: 'note' | 'rest' | null;
  place: Place | null;
  value: Value;
  hover(p: Place): void;
  insert(p: Place): void;
  select(k: string | null): void;
  onSign(kind: 'clef' | 'key' | 'time'): void;
  preview?: { key: string; value: Value; onsets: number[] };
  clean: boolean;
}
function interpolate(x: number, from: number[], to: number[]) {
  const i = Math.max(1, from.findIndex((v) => v >= x) === -1 ? from.length - 1 : from.findIndex((v) => v >= x));
  return to[i - 1] + (to[i] - to[i - 1]) * Math.max(0, Math.min(1, (x - from[i - 1]) / (from[i] - from[i - 1] || 1)));
}
export function Reading(p: Props) {
  const root = useRef<HTMLDivElement>(null),
    area = useRef<HTMLDivElement>(null),
    prefix = 'rv' + useId().replace(/\W/g, '');
  const [drawing, setDrawing] = useState<{ svg: string; ids: string[]; xml: string } | null>(null),
    [error, setError] = useState(''),
    [attempt, retry] = useState(0);
  const [layout, setLayout] = useState<Layout | null>(null);
  const keys = useMemo(() => xmlKeys(p.bar), [p.bar]);
  useEffect(() => {
    let live = true;
    setError('');
    setLayout(null);
    const xml = new DOMParser().parseFromString(p.bar.musicxml, 'application/xml');
    xml.querySelectorAll('score-part > part-name,score-part > part-abbreviation').forEach((el) => {
      el.textContent = '';
    });
    const ids = [...xml.querySelectorAll('part > measure > note')].map((n, i) => {
      const id = n.getAttribute('id') || prefix + 'n' + i;
      n.setAttribute('id', id);
      return id;
    });
    load()
      .then((tk) => {
        if (!live) return;
        if (xml.querySelector('parsererror') || !tk.loadData(new XMLSerializer().serializeToString(xml))) throw Error();
        const svg = tk.renderToSVG(1);
        setDrawing({ svg, ids, xml: p.bar.musicxml });
      })
      .catch(() => {
        if (live) {
          setError('Saved. The drawing is not ready.');
          setDrawing(null);
        }
      });
    return () => {
      live = false;
    };
  }, [p.bar.musicxml, prefix, attempt]);
  const html = useMemo(
    () => ({ __html: drawing?.xml === p.bar.musicxml ? drawing.svg : '' }),
    [drawing, p.bar.musicxml],
  );
  useLayoutEffect(() => {
    const el = root.current,
      container = area.current;
    if (!el || !container || !drawing || drawing.xml !== p.bar.musicxml) return;
    const glyphs = [...el.querySelectorAll<SVGGraphicsElement>('g.note,g.rest,g.mRest')];
    const byId = new Map(glyphs.map((g) => [g.id, g]));
    // An empty measure is padded for MusicXML export. Only show rests the reader found.
    const empty = p.cell.bars === 1 && !p.bar.voices.some((v) => v.staff === p.cell.staff && v.events.length);
    const lastMeasure = [...el.querySelectorAll('g.measure')].at(-1);
    const staff = lastMeasure?.querySelectorAll('g.staff')[p.cell.staff - 1] ?? el.querySelector('g.staff');
    const padding = empty ? [...(staff?.querySelectorAll('g.mRest,g.rest') ?? [])] : [];
    padding.forEach((rest) => rest.setAttribute('visibility', 'hidden'));
    const targets = [...keys].flatMap(([index, key]) => {
      const g = byId.get(drawing.ids[index]) ?? (glyphs.length === drawing.ids.length ? glyphs[index] : undefined);
      if (!g) return [];
      g.dataset.key = key;
      return [{ key, g }];
    });
    const measure = () => {
      const frame = container.getBoundingClientRect();
      const lines = staff?.querySelectorAll(':scope > path');
      if (!lines?.length) return;
      const top = lines[0].getBoundingClientRect().top - frame.top;
      const space = (lines[lines.length - 1].getBoundingClientRect().top - frame.top - top) / 4;
      const heads = targets.map(({ key, g }) => {
        const box = (g.querySelector('g.notehead') ?? g).getBoundingClientRect();
        return {
          key,
          x: box.x + box.width / 2 - frame.x,
          y: box.y + box.height / 2 - frame.y,
          w: box.width,
          h: box.height,
        };
      });
      setLayout({ heads, top, space, width: frame.width, height: frame.height });
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(container);
    ro.observe(el);
    return () => {
      ro.disconnect();
      padding.forEach((rest) => rest.removeAttribute('visibility'));
      targets.forEach(({ g }) => delete g.dataset.key);
    };
  }, [drawing, keys, p.cell.staff, p.cell.bars, p.bar, p.kind]);
  const events = p.voice?.events ?? [],
    [x, , r] = p.cell.box,
    width = layout?.width ?? 1,
    space = layout?.space || 14;
  const scan = [x, ...anchors(events, p.cell.box), r],
    drawn = [
      0,
      ...events.map(
        (e, i) =>
          layout?.heads.find((h) => h.key === (e.notes[0]?.key ?? e.key))?.x ?? (width * (i + 1)) / (events.length + 1),
      ),
      width,
    ];
  const lines: Polyline[] = Array.from({ length: 5 }, (_, i) => [
    [0, (layout?.top ?? 0) + i * space],
    [width, (layout?.top ?? 0) + i * space],
  ]);
  const ghost = p.place && { ...p.place, x: interpolate(p.place.x, scan, drawn) };
  const pointer = (e: PointerEvent<HTMLDivElement>, click: boolean) => {
    if (!p.kind || !layout || p.clean) return;
    const b = e.currentTarget.getBoundingClientRect(),
      px = e.clientX - b.x,
      py = e.clientY - b.y;
    const where = placeAt(events, drawn.slice(1, -1), px, staffPosition(lines, px, py), space, p.kind === 'rest');
    const mapped = { ...where, x: interpolate(where.x, drawn, scan) };
    if (click) p.insert(mapped);
    else p.hover(mapped);
  };
  return (
    <div className="rv-reading">
      <div
        ref={area}
        className={'rv-engraved' + (p.kind ? ' inserting' : '')}
        aria-label="Engraved bar"
        onPointerMove={(e) => pointer(e, false)}
        onPointerDown={(e) => {
          if (e.button === 0) pointer(e, true);
        }}
        onClick={(e) => {
          if (p.kind || p.clean) return;
          const el = e.target as Element,
            k = el.closest('[data-key]')?.getAttribute('data-key');
          if (k) p.select(k);
          else if (el.closest('.clef')) p.onSign('clef');
          else if (el.closest('.keySig')) p.onSign('key');
          else if (el.closest('.meterSig')) p.onSign('time');
          else if (!el.closest('button')) p.select(null);
        }}
      >
        <div className="rv-verovio" ref={root} dangerouslySetInnerHTML={html} />
        {error && (
          <span>
            {error} <button onClick={() => retry((i) => i + 1)}>Try again</button>
          </span>
        )}
        {layout && !p.clean && (
          <svg className="rv-overlay" aria-hidden="true">
            {layout.heads
              .filter((h) => h.key === p.selected || p.sounding.includes(h.key))
              .map((h) => (
                <g key={h.key}>
                  {h.key === p.selected && (
                    <rect
                      className="rv-hit selected"
                      x={h.x - h.w / 2 - 3}
                      y={h.y - h.h / 2 - 3}
                      width={h.w + 6}
                      height={h.h + 6}
                      rx="3"
                    />
                  )}
                  {p.sounding.includes(h.key) && (
                    <line
                      className="rv-play-line"
                      x1={h.x}
                      x2={h.x}
                      y1={layout.top - space * 2}
                      y2={layout.top + space * 6}
                    />
                  )}
                </g>
              ))}
            {p.kind && ghost && (
              <Ghost
                place={ghost}
                lines={lines}
                space={space}
                clef={p.clef}
                fifths={p.fifths}
                value={p.value}
                rest={p.kind === 'rest'}
                right={width}
              />
            )}
          </svg>
        )}
      </div>
      {p.bar.voices.map((v) => {
        const preview = v.events.some((e) => e.key === p.preview?.key) ? p.preview : undefined;
        const positions = v.events.map((e, i) => {
          const x = layout?.heads.find((h) => h.key === (e.notes[0]?.key ?? e.key))?.x;
          if (x === undefined || !preview) return x;
          const shift = preview.onsets[i] - numberOf(e.onset);
          return x + (shift * width) / Math.max(1, numberOf(p.bar.total));
        });
        const aligned = positions.every((p) => p !== undefined) && positions.length * 29 <= width;
        if (aligned) {
          for (let i = 0; i < positions.length; i++)
            positions[i] = Math.max(positions[i]!, i ? positions[i - 1]! + 29 : 14);
          for (let i = positions.length - 1; i >= 0; i--)
            positions[i] = Math.min(positions[i]!, i === positions.length - 1 ? width - 14 : positions[i + 1]! - 29);
        }
        return (
          <div
            className={'rv-rhythm' + (aligned ? ' aligned' : '')}
            key={v.staff + '/' + v.voice}
            aria-label={'Voice ' + v.voice}
          >
            {p.bar.voices.length > 1 && <small>Voice {v.voice}</small>}
            {v.events.map((e, i) => {
              const on = e.key === p.selected || e.notes.some((n) => n.key === p.selected);
              const style = aligned ? { left: positions[i] } : {};
              const value = preview?.key === e.key ? preview.value : rhythmValue(e);
              return (
                <button
                  key={e.key}
                  className={
                    (e.edited.length || e.by === 'user' || e.notes.some((n) => n.by === 'user') ? 'edited ' : '') +
                    (e.grace ? 'grace' : '')
                  }
                  aria-pressed={on}
                  title={valueWords(value) + (e.kind === 'rest' ? ' rest' : '')}
                  aria-label={'Voice ' + v.voice + ', ' + e.kind + ' ' + (i + 1)}
                  onClick={() => p.select(e.notes[0]?.key ?? e.key)}
                  style={style}
                >
                  <ValueSign value={value} rest={e.kind === 'rest'} />
                  {e.tuplet && <sup>{e.tuplet.actual}</sup>}
                </button>
              );
            })}
          </div>
        );
      })}
    </div>
  );
}
