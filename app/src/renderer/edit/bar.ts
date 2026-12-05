// A bar as the note panel shows it: its events with written pitches, and the clef, key and time in force. The
// assembler reads staff positions and leaves pitches to the score stage (docs/formats.md, section 10); until that
// stage's output can be asked for, the panel works the pitches out the same way for the one bar it shows: the clef
// and key signs of the bar and of the bars before it on the same part (in page order), a clef change at its onset,
// a printed accidental holding to the end of the bar for its line or space, and ties that end in this bar. Ground
// truth events already carry pitches, which are kept.

import { anchor, cellXRange } from '../../shared/geometry';
import { ALTER_NAMES, divisionsFor, measureXml, parseFraction, scoreXml, type Clef, type MeasureExtras } from '../../shared/notes';
import type { Event, EventCell, Note, Step } from '../../shared/stage';
import type { PageIndex } from './hit';

export interface BarView {
  /** The clef at the bar's start, and the changes inside it. */
  clef: Clef;
  clefChanges: { onset: string; clef: Clef }[];
  /** Key signature in fifths; null when the page shows none so far. */
  key: number | null;
  time: { beats: number; beatType: number } | null;
  /** The events with every note's pitch, and the accidental printed before it. */
  events: Event[];
  /** Notes at which a tie from an earlier note ends. */
  tieStops: Set<string>;
}

const STEPS: Step[] = ['C', 'D', 'E', 'F', 'G', 'A', 'B'];
const ACCIDENTAL_ALTER: Record<string, number> = { sharp: 1, flat: -1, natural: 0, 'double-sharp': 2, 'flat-flat': -2 };

/** The pitch at a staff position under a clef. */
export function pitchAt(clef: Clef, position: number): { step: Step; octave: number } {
  // The clef's line, as a staff position, carries G4, F3 or C4.
  const ref = { G: 4 * 7 + 4, F: 3 * 7 + 3, C: 4 * 7 + 0, percussion: 4 * 7 + 6 }[clef.sign];
  const d = ref + (position - 2 * (clef.line - 3)) + 7 * clef.octave;
  return { step: STEPS[((d % 7) + 7) % 7], octave: Math.floor(d / 7) };
}

/** The alteration a key signature gives a step. */
export const keyAlter = (step: Step, fifths: number) =>
  fifths > 0 ? ('FCGDAEB'.indexOf(step) < fifths ? 1 : 0) : fifths < 0 ? ('BEADGCF'.indexOf(step) < -fifths ? -1 : 0) : 0;

/** The cells of the part a cell belongs to on this page, in reading order, up to and with the cell. */
function partCells(p: PageIndex, cellId: string): string[] {
  const cell = p.layout.cell.get(cellId)!;
  const part = p.layout.staff.get(cell.staff)!.part;
  const out: string[] = [];
  for (const sy of p.doc.layout.systems) {
    for (const st of sy.staves) {
      if (st.id !== cell.staff && (part === null || st.part !== part)) continue;
      for (const id of p.layout.cellsOf.get(st.id) ?? []) {
        out.push(id);
        if (id === cellId) return out;
      }
    }
  }
  return out;
}

/** The clef the staff's last clef mark before the cell names (for files without signs, such as ground truth). */
function clefFromMarks(p: PageIndex, cellId: string): Clef {
  const cell = p.layout.cell.get(cellId)!;
  const [, right] = cellXRange(p.layout, cell);
  let best: { x: number; cls: string; position: number | null } | null = null;
  for (const m of p.doc.symbols.marks) {
    if (m.staff !== cell.staff || !m.cls.startsWith('clef.') || anchor(m)[0] >= right) continue;
    if (!best || m.box[0] > best.x) best = { x: m.box[0], cls: m.cls, position: m.position };
  }
  if (!best) return { sign: 'G', line: 2, octave: 0 };
  const [, shape, variant] = best.cls.split('.');
  const sign = shape === 'f' ? 'F' : shape === 'c' ? 'C' : 'G';
  const line = best.position !== null ? best.position / 2 + 3 : sign === 'F' ? 4 : sign === 'C' ? 3 : 2;
  return { sign, line, octave: variant === '8vb' ? -1 : variant === '8va' ? 1 : 0 };
}

const before = (a: string, b: string) => {
  const p = parseFraction(a), q = parseFraction(b);
  return p.n * q.d < q.n * p.d;
};

/** The events of a cell with pitches and printed accidentals, under a clef (and its changes) and a key. */
function spell(events: Event[], clef: Clef, changes: { onset: string; clef: Clef }[], key: number): Event[] {
  const memory = new Map<string, number>();
  const sorted = [...events].sort((a, b) => (before(a.onset, b.onset) ? -1 : before(b.onset, a.onset) ? 1 : a.voice - b.voice));
  return sorted.map((e) => {
    const inForce = changes.filter((c) => !before(e.onset, c.onset)).at(-1)?.clef ?? clef;
    const notes = e.notes.map((n): Note => {
      if (n.step !== null) {
        // A pitch given: print the accidental a reader needs, as the bar's memory and the key decide.
        const was = memory.get(`${n.step}${n.octave}`) ?? keyAlter(n.step, key);
        memory.set(`${n.step}${n.octave}`, n.alter!);
        return { ...n, accidental: n.accidental ?? (n.alter !== was ? ALTER_NAMES[n.alter!] : null) };
      }
      if (n.position == null) return n;
      const { step, octave } = pitchAt(inForce, n.position);
      const at = `${step}${octave}`;
      const printed = n.accidental ? ACCIDENTAL_ALTER[n.accidental] : undefined;
      if (printed !== undefined) memory.set(at, printed);
      return { ...n, step, octave, alter: printed ?? memory.get(at) ?? keyAlter(step, key) };
    });
    return { ...e, notes };
  });
}

const samePitch = (a: Note, b: Note) => a.step === b.step && a.octave === b.octave && a.alter === b.alter;

export function barView(p: PageIndex, cells: Map<string, EventCell>, cellId: string): BarView {
  const chain = partCells(p, cellId);
  let clef: Clef | null = null;
  let key: number | null = null;
  let time: BarView['time'] = null;
  const clefChanges: BarView['clefChanges'] = [];
  let previous: Event[] = [];
  for (const id of chain) {
    const here = cells.get(id);
    const signs = [...(here?.signs ?? [])].sort((a, b) => (before(a.onset, b.onset) ? -1 : 1));
    const atStart = (onset: string) => !before('0', onset);
    for (const s of signs) {
      if (id === cellId && !atStart(s.onset)) {
        if (s.kind === 'clef') clefChanges.push({ onset: s.onset, clef: s.value });
        continue;
      }
      if (s.kind === 'clef') clef = s.value;
      else if (s.kind === 'key') key = s.value.fifths;
      else time = { beats: s.value.beats, beatType: s.value.beat_type };
    }
    if (id === cellId) break;
    // The bar before, spelled in the clef in force at its end: only its ties into this bar are asked of it.
    previous = spell(here?.events ?? [], clef ?? clefFromMarks(p, id), [], key ?? 0);
  }
  const start = clef ?? clefFromMarks(p, cellId);
  const events = spell(cells.get(cellId)?.events ?? [], start, clefChanges, key ?? 0);
  // A tie ends at the next note of the same pitch in the same voice: in this bar, or from the last bar's end.
  const tieStops = new Set<string>();
  const open = new Map<number, Note[]>();
  for (const e of previous) open.set(e.voice, e.notes.filter((n) => n.tie));
  for (const e of events) {
    const tied = open.get(e.voice) ?? [];
    for (const n of e.notes) if (tied.some((t) => samePitch(t, n))) tieStops.add(n.id);
    if (!e.grace) open.set(e.voice, e.notes.filter((n) => n.tie));
  }
  return { clef: start, clefChanges, key, time, events, tieStops };
}

/** The bar as MusicXML of one part and one measure, for Verovio. */
export function barXml(bar: BarView): string {
  const extras: MeasureExtras = { clefChanges: bar.clefChanges, tieStops: bar.tieStops };
  const attributes = { clef: bar.clef, key: bar.key ?? undefined, time: bar.time ?? undefined };
  return scoreXml([{ id: 'P1', name: '', measures: [measureXml('1', attributes, bar.events, divisionsFor(bar.events), extras)] }]);
}
