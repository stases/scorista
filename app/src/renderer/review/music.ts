// The scan and the engraving share a selection, a staff position and a place in one voice.
import type {
  BarView,
  CellInfo,
  Clef,
  Cursor,
  DocumentModel,
  EventView,
  NoteType,
  NoteView,
  Op,
  VoiceView,
} from '../../shared/editor';
import type { Box, Polyline } from '../../shared/stage';
import { rawPosition } from '../../shared/geometry';
import { keyAlter, pitchAt } from '../edit/bar';
import { fraction, mul, parseFraction, written } from '../../shared/notes';

export const values = ['whole', 'half', 'quarter', 'eighth', '16th', '32nd'] as const;
export type Value = { type: NoteType; dots: number };
export const numberOf = (s: string) => {
  const [n, d = 1] = s.split('/').map(Number);
  return n / d;
};
const beatGlyphs: Record<string, string> = {
  '1/2': '½', '1/3': '⅓', '2/3': '⅔', '1/4': '¼', '3/4': '¾',
  '1/8': '⅛', '3/8': '⅜', '5/8': '⅝', '7/8': '⅞',
};
export function beatCount(duration: string, beatType: number, compound: boolean) {
  const { n, d } = mul(parseFraction(duration), fraction(beatType, compound ? 3 : 1));
  const whole = Math.floor(n / d);
  const rest = n % d;
  if (!rest) return String(whole);
  const ratio = rest + '/' + d;
  return (whole || '') + (beatGlyphs[ratio] ?? ((whole ? ' ' : '') + ratio));
}
export const duration = ({ type, dots }: Value) => (2 - 2 ** -dots) / 2 ** [...values, '64th'].indexOf(type);
export function pitch(n: Pick<NoteView, 'step' | 'alter' | 'octave'>) {
  return n.step + (['𝄫', '♭', '', '♯', '𝄪'][n.alter + 2] ?? '') + n.octave;
}
export function pitchHere(clef: Clef, fifths: number, position: number) {
  const p = pitchAt(clef, position);
  return pitch({ ...p, alter: keyAlter(p.step, fifths) });
}
export function valueWords(e: Value) {
  const words: Record<string, string> = { '16th': 'sixteenth', '32nd': 'thirty-second', '64th': 'sixty-fourth' };
  return (e.dots === 1 ? 'dotted ' : e.dots > 1 ? 'double-dotted ' : '') + (words[e.type] ?? e.type);
}
export function hasEnsembleSystem(cells: CellInfo[]) {
  const systems = new Map<string, Set<string>>();
  for (const c of cells) {
    const id = c.page + '/' + c.system_id;
    const staves = systems.get(id) ?? new Set<string>();
    staves.add(c.staff_id);
    if (staves.size >= 5) return true;
    systems.set(id, staves);
  }
  return false;
}
/** Keep Instruments available after a bad split has made every staff its own system. */
export function offersInstruments(doc: Pick<DocumentModel, 'cells' | 'parts' | 'questions' | 'notices'>) {
  if (doc.parts.length > 1 || doc.questions > 0 || (doc.notices?.length ?? 0) > 0) return true;
  const first = new Map<string, string>();
  return doc.cells.some((c) => {
    const staff = first.get(c.page);
    if (staff === undefined) first.set(c.page, c.staff_id);
    return staff !== undefined && staff !== c.staff_id;
  });
}
export function linesOf(box: Box, cell: BarView['cells'][number] | undefined) {
  return (
    cell?.lines ??
    Array.from({ length: 5 }, (_, i): Polyline => {
      const y = box[1] + (i * (box[3] - box[1])) / 4;
      return [
        [box[0], y],
        [box[2], y],
      ];
    })
  );
}
export const staffPosition = (lines: Polyline[], x: number, y: number) =>
  Math.max(-20, Math.min(20, Math.round(rawPosition({ lines }, x, y)))) || 0;
export const ledgers = (position: number) =>
  Array.from(
    { length: Math.min(8, Math.max(0, Math.floor((Math.abs(position) - 4) / 2))) },
    (_, i) => Math.sign(position) * (6 + i * 2),
  );
export const sameCell = (a: CellInfo, b: CellInfo) => a.page === b.page && a.cell === b.cell;
export function ordered(doc: DocumentModel, part: string, order: Cursor['order']) {
  return doc.cells
    .filter((c) => order === 'system' || c.part === part)
    .sort((a, b) => a.bar - b.bar || a.box[1] - b.box[1] || a.box[0] - b.box[0]);
}
export function step(list: CellInfo[], from: CellInfo, direction: number, pending = false) {
  const i = list.findIndex((c) => sameCell(c, from));
  if (i < 0) return undefined;
  const after = direction > 0 ? list.slice(i + 1) : list.slice(0, i).reverse();
  return after.find((c) => !pending || !c.checked);
}
function doubtRank(c: CellInfo) {
  return Math.min(
    ...c.reasons.map((r) =>
      /structure|layout|part/.test(r.kind)
        ? 0
        : /duration|length|overlap|empty|short|overfull|underfull/.test(r.kind)
          ? 1
          : 2,
    ),
  );
}
export function nextDoubt(doc: DocumentModel, visited: Set<string>) {
  return ordered(doc, '', 'system')
    .filter((c) => !c.checked && c.reasons.length && !visited.has(cellId(c)))
    .sort((a, b) => doubtRank(a) - doubtRank(b))[0];
}
export const cellId = (c: { page: string; cell: string }) => c.page + '/' + c.cell;
export const userId = () => 'u' + crypto.randomUUID().replaceAll('-', '').slice(0, 8);
export function anchors(events: EventView[], box: Box) {
  // User-added notes have no ink. Interpolate between their nearest anchored neighbours.
  const xs = events.map((e) => {
    const b = e.notes.find((n) => n.box)?.box ?? e.box;
    return b ? (b[0] + b[2]) / 2 : null;
  });
  return xs.map((x, i) => {
    if (x !== null) return x;
    let left = i - 1,
      right = i + 1;
    while (left >= 0 && xs[left] === null) left--;
    while (right < xs.length && xs[right] === null) right++;
    const a = xs[left] ?? box[0],
      b = xs[right] ?? box[2];
    return a + ((b - a) * (i - left)) / (right - left);
  });
}
export interface Place {
  x: number;
  position: number;
  before: string | null;
  chord: string | null;
}
export function placeAt(
  events: EventView[],
  xs: number[],
  x: number,
  position: number,
  space: number,
  rest = false,
): Place {
  let nearest = -1;
  for (let i = 0; i < events.length; i++) {
    if (
      !rest &&
      events[i].kind === 'note' &&
      Math.abs(xs[i] - x) <= 0.75 * space &&
      (nearest < 0 || Math.abs(xs[i] - x) < Math.abs(xs[nearest] - x))
    )
      nearest = i;
  }
  return {
    x: nearest < 0 ? x : xs[nearest],
    position: rest ? 0 : position,
    chord: events[nearest]?.key ?? null,
    before: events.find((_, i) => xs[i] > x)?.key ?? null,
  };
}
export function insertValue(bar: BarView, voice: VoiceView | undefined, place: Place | null): Value {
  const gap = bar.expected ? numberOf(bar.expected) - numberOf(voice?.total ?? '0') : 0;
  for (const type of values)
    for (const dots of [0, 1, 2]) {
      if (Math.abs(duration({ type, dots }) - gap) < 1e-8) return { type, dots };
    }
  const es = voice?.events ?? [];
  const i = es.findIndex((e) => e.key === place?.before);
  const e = es.find((e) => e.key === place?.chord) ?? (i < 0 ? es.at(-1) : es[Math.max(0, i - 1)]);
  return { type: e?.type ?? 'quarter', dots: e?.dots ?? 0 };
}
export function insertion(cell: CellInfo, voice: number, p: Place, kind: 'rest' | 'note', value: Value): Op {
  const head = { id: userId(), position: p.position, accidental: null };
  return p.chord && kind === 'note'
    ? { op: 'note.add', page: cell.page, target: p.chord, value: head }
    : {
        op: 'event.insert',
        page: cell.page,
        value: {
          id: userId(),
          cell: cell.cell,
          voice,
          before: p.before,
          kind,
          ...value,
          notes: kind === 'rest' ? [] : [head],
        },
      };
}
export function noteOp(key: string, page: string, e?: EventView, n?: NoteView, shift = false): Op | undefined {
  if (!e) return;
  const target = e.key;
  if (/^[0-5]$/.test(key) || key === '.')
    return {
      op: 'event.duration',
      page,
      target,
      value: {
        type: values[Number(key)] ?? e.type ?? 'quarter',
        dots: key === '.' ? (e.dots ? 0 : 1) : e.dots,
        ...(e.tremolo && e.tremolo.type !== 'single' ? { partner: e.tremolo.partner } : {}),
      },
    };
  if (key === 's' && n)
    return {
      op: 'event.articulation',
      page,
      target,
      value: { name: 'staccato', on: !e.articulations.includes('staccato') },
    };
  if (key === 'Delete' || key === 'Backspace')
    return n ? { op: 'note.delete', page, target: n.key } : { op: 'event.delete', page, target };
  if (!n) return;
  if (key === 'ArrowUp' || key === 'ArrowDown')
    return {
      op: 'note.position',
      page,
      target: n.key,
      value: Math.max(-20, Math.min(20, n.position + (key === 'ArrowUp' ? 1 : -1) * (shift ? 7 : 1))),
    };
  if (key === 't') return { op: 'note.tie', page, target: n.key, value: !n.tie };
}
export function reflow(events: EventView[], target: EventView, value: Value) {
  let shift = 0;
  return events.map((e) => {
    const onset = numberOf(e.onset) + shift;
    const source = e.key === target.key ? target : e.key === target.tremolo?.partner ? e : null;
    if (source && !source.grace) {
      const ratio = source.tuplet ? source.tuplet.normal / source.tuplet.actual : 1;
      const pair = source.tremolo && source.tremolo.type !== 'single';
      shift += duration(value) * ratio / (pair ? 2 : 1) - numberOf(source.duration);
    }
    return onset;
  });
}
export function rhythmValue(e: EventView): Value {
  const f = e.duration.split('/').map(Number);
  const w = written(fraction(f[0], f[1] ?? 1));
  return { type: e.type ?? (w?.type as NoteType) ?? 'whole', dots: e.type ? e.dots : (w?.dots ?? 0) };
}
export function xmlKeys(bar: BarView) {
  const keys = new Map<number, string>();
  for (const voice of bar.voices)
    for (const e of voice.events) {
      if (e.xml_index < 0) continue;
      if (!e.notes.length) keys.set(e.xml_index, e.key);
      else e.notes.forEach((n, i) => keys.set(e.xml_index + i, n.key));
    }
  return keys;
}
export class Pace {
  private last: number;
  private active = 0;
  private samples: number[] = [];
  constructor(now: number) {
    this.last = now;
  }
  input(now: number) {
    this.active += Math.min(60000, Math.max(0, now - this.last));
    this.last = now;
  }
  check(now: number) {
    this.input(now);
    this.samples = [...this.samples.slice(-19), this.active];
    this.active = 0;
  }
  minutes(left: number) {
    return this.samples.length < 5
      ? null
      : Math.ceil(((this.samples.reduce((a, b) => a + b, 0) / this.samples.length) * left) / 60000);
  }
}
