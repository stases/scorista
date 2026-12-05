// Events (docs/formats.md, section 10) in words and as MusicXML: the note panel lists a bar's notes and rests in
// plain text ("A4 eighth, tied") and has Verovio engrave the bar; the stand-in service exports its document with the
// same writer.

import type { Event, Note } from './stage';

/** An exact fraction, reduced, with a positive denominator. */
export interface Fraction {
  n: number;
  d: number;
}

const gcd = (a: number, b: number): number => (b === 0 ? Math.abs(a) : gcd(b, a % b));
const lcm = (a: number, b: number) => (a / gcd(a, b)) * b;

export function fraction(n: number, d = 1): Fraction {
  const g = gcd(n, d) || 1;
  return d < 0 ? { n: -n / g, d: -d / g } : { n: n / g, d: d / g };
}

export function parseFraction(text: string): Fraction {
  const m = /^(\d+)(?:\/(\d+))?$/.exec(text);
  if (!m) throw new Error(`Not a fraction: ${text}`);
  return fraction(Number(m[1]), m[2] === undefined ? 1 : Number(m[2]));
}

export const add = (a: Fraction, b: Fraction) => fraction(a.n * b.d + b.n * a.d, a.d * b.d);
export const mul = (a: Fraction, b: Fraction) => fraction(a.n * b.n, a.d * b.d);
export const same = (a: Fraction, b: Fraction) => a.n === b.n && a.d === b.d;
export const formatFraction = (f: Fraction) => (f.d === 1 ? String(f.n) : `${f.n}/${f.d}`);

/** Note values by their length in whole notes, longest first. */
const VALUES: [Fraction, string, string][] = [
  [fraction(2), 'breve', 'breve'],
  [fraction(1), 'whole', 'whole'],
  [fraction(1, 2), 'half', 'half'],
  [fraction(1, 4), 'quarter', 'quarter'],
  [fraction(1, 8), 'eighth', 'eighth'],
  [fraction(1, 16), '16th', '16th'],
  [fraction(1, 32), '32nd', '32nd'],
  [fraction(1, 64), '64th', '64th'],
];

/** How a duration is written: a note value, its dots, and a triplet ratio; null when it is none of these. */
export interface Written {
  type: string;
  name: string;
  dots: number;
  triplet: boolean;
}

export function written(duration: Fraction): Written | null {
  for (const [value, type, name] of VALUES) {
    for (const [dots, factor] of [[0, fraction(1)], [1, fraction(3, 2)], [2, fraction(7, 4)]] as const) {
      if (same(duration, mul(value, factor))) return { type, name, dots, triplet: false };
      if (dots === 0 && same(duration, mul(value, fraction(2, 3)))) return { type, name, dots: 0, triplet: true };
    }
  }
  return null;
}

/** A duration in words: "quarter", "dotted eighth", "triplet eighth", or the fraction of a whole note. */
export function durationName(text: string): string {
  const w = written(parseFraction(text));
  if (!w) return `${text} of a whole`;
  return [w.dots === 1 ? 'dotted' : w.dots === 2 ? 'double-dotted' : '', w.triplet ? 'triplet' : '', w.name]
    .filter(Boolean).join(' ');
}

const ACCIDENTALS: Record<number, string> = { [-2]: '𝄫', [-1]: '♭', 0: '', 1: '♯', 2: '𝄪' };

/** A written pitch: "F♯5", "B♭3". */
export const pitchName = (n: Note) => `${n.step}${ACCIDENTALS[n.alter] ?? `${n.alter > 0 ? '+' : ''}${n.alter}`}${n.octave}`;

/** One event in words: "D5 quarter", "G4 D5 B5 half, tied", "quarter rest", with grace and articulations. */
export function eventText(e: Event): string {
  const value = durationName(e.duration);
  const head = e.kind === 'rest' ? `${value} rest` : `${e.notes.map(pitchName).join(' ')} ${value}`;
  const extra = [
    e.notes.some((n) => n.tie) && 'tied',
    ...e.articulations,
    !e.visible && 'hidden',
  ].filter(Boolean);
  return [e.grace ? `grace ${head}` : head, ...extra].join(', ');
}

/** The events of one cell by voice, each voice in onset order. */
export function byVoice(events: Event[]): [number, Event[]][] {
  const voices = new Map<number, Event[]>();
  for (const e of events) {
    if (!voices.has(e.voice)) voices.set(e.voice, []);
    voices.get(e.voice)!.push(e);
  }
  return [...voices.entries()].sort((a, b) => a[0] - b[0]);
}

// ---- MusicXML

export interface Clef {
  sign: 'G' | 'F' | 'C' | 'percussion';
  line: number;
  octave: number;
}

export interface MeasureAttributes {
  clef?: Clef;
  /** Key signature in fifths. */
  key?: number;
  time?: { beats: number; beatType: number };
}

const ALTER_NAMES: Record<number, string> = { [-2]: 'flat-flat', [-1]: 'flat', 0: 'natural', 1: 'sharp', 2: 'double-sharp' };

const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

/** Divisions per quarter note that express every onset and duration of the events as an integer. */
export function divisionsFor(events: Event[]): number {
  let d = 1;
  for (const e of events) for (const f of [parseFraction(e.onset), parseFraction(e.duration)]) d = lcm(d, fraction(f.n * 4, f.d).d);
  return d;
}

const ticks = (f: Fraction, divisions: number) => (f.n * 4 * divisions) / f.d;

function noteXml(e: Event, n: Note | null, chord: boolean, divisions: number, accidentals: boolean): string {
  const duration = parseFraction(e.duration);
  const w = written(duration);
  const parts: string[] = [];
  if (e.grace) parts.push('<grace/>');
  if (chord) parts.push('<chord/>');
  if (n === null) parts.push('<rest/>');
  else {
    parts.push(`<pitch><step>${n.step}</step>${n.alter ? `<alter>${n.alter}</alter>` : ''}<octave>${n.octave}</octave></pitch>`);
  }
  if (!e.grace) parts.push(`<duration>${ticks(duration, divisions)}</duration>`);
  if (n?.tie) parts.push('<tie type="start"/>');
  parts.push(`<voice>${e.voice}</voice>`);
  if (w) parts.push(`<type>${w.type}</type>`, ...Array.from({ length: w.dots }, () => '<dot/>'));
  if (n && accidentals && n.alter !== 0) parts.push(`<accidental>${ALTER_NAMES[n.alter]}</accidental>`);
  if (w?.triplet) parts.push('<time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>');
  const notations = [
    n?.tie ? '<tied type="start"/>' : '',
    e.articulations.length && !chord ? `<articulations>${e.articulations.map((a) => `<${esc(a)}/>`).join('')}</articulations>` : '',
  ].join('');
  if (notations) parts.push(`<notations>${notations}</notations>`);
  return `<note${e.visible ? '' : ' print-object="no"'}>${parts.join('')}</note>`;
}

/**
 * One measure: its attributes, then each voice in turn, with forwards over gaps and a backup to the bar's start
 * between voices. `accidentals` prints an accidental on every altered note (a bar engraved without its key).
 */
export function measureXml(number: string, attributes: MeasureAttributes, events: Event[], divisions: number,
  accidentals = false): string {
  const parts: string[] = [];
  const a = attributes;
  parts.push('<attributes>', `<divisions>${divisions}</divisions>`);
  if (a.key !== undefined) parts.push(`<key><fifths>${a.key}</fifths></key>`);
  if (a.time) parts.push(`<time><beats>${a.time.beats}</beats><beat-type>${a.time.beatType}</beat-type></time>`);
  if (a.clef) {
    parts.push(`<clef><sign>${a.clef.sign}</sign><line>${a.clef.line}</line>`
      + `${a.clef.octave ? `<clef-octave-change>${a.clef.octave}</clef-octave-change>` : ''}</clef>`);
  }
  parts.push('</attributes>');
  // Where the writing position stands in the bar; every voice after the first backs up from there to the start.
  let at = fraction(0);
  for (const [, voice] of byVoice(events)) {
    if (at.n > 0) parts.push(`<backup><duration>${ticks(at, divisions)}</duration></backup>`);
    at = fraction(0);
    for (const e of voice) {
      const onset = parseFraction(e.onset);
      const gap = add(onset, fraction(-at.n, at.d));
      if (gap.n > 0 && !e.grace) parts.push(`<forward><duration>${ticks(gap, divisions)}</duration><voice>${e.voice}</voice></forward>`);
      if (e.kind === 'rest') parts.push(noteXml(e, null, false, divisions, accidentals));
      else e.notes.forEach((n, i) => parts.push(noteXml(e, n, i > 0, divisions, accidentals)));
      if (!e.grace) at = add(onset, parseFraction(e.duration));
    }
  }
  return `<measure number="${esc(number)}">${parts.join('')}</measure>`;
}

export interface XmlPart {
  id: string;
  name: string;
  measures: string[];
}

export function scoreXml(parts: XmlPart[]): string {
  const list = parts.map((p) => `<score-part id="${esc(p.id)}"><part-name>${esc(p.name)}</part-name></score-part>`).join('');
  const body = parts.map((p) => `<part id="${esc(p.id)}">${p.measures.join('')}</part>`).join('');
  return '<?xml version="1.0" encoding="UTF-8"?>\n'
    + '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" "http://www.musicxml.org/dtds/partwise.dtd">\n'
    + `<score-partwise version="4.0"><part-list>${list}</part-list>${body}</score-partwise>\n`;
}
