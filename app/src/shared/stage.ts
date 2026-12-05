// The stage files the editor reads and writes (docs/formats.md, version 1): layout.json, symbols.json and events.json
// of one page, and what the local service says about a project and its pages (docs/editor/PLAN.md, "The service").
// Plain data, typed as the files are; the field order of every object is the order the format lists, so that a file
// written back keeps its canonical form.

export type Box = [number, number, number, number];
export type Point = [number, number];
export type Polyline = Point[];

export type By = 'generator' | 'model' | 'rule' | 'person';

export interface Agent {
  kind: By;
  name: string;
}

export interface Producer extends Agent {
  version: string;
}

export interface Header {
  format: string;
  version: 1;
  page: string;
  kind: 'ground-truth' | 'prediction';
  producer: Producer;
  edited_by: Agent[];
}

export interface Staff {
  id: string;
  part: string | null;
  /** Five polylines, top to bottom, sampled at the same x positions. */
  lines: Polyline[];
  staff_space: number;
  by: By;
  score: number | null;
}

export const BARLINE_KINDS = [
  'single', 'double', 'final', 'repeat_start', 'repeat_end', 'repeat_both', 'dashed', 'dotted', 'invisible', 'start',
] as const;
export type BarlineKind = (typeof BARLINE_KINDS)[number];

export interface Crossing {
  staff: string;
  x: number;
}

export interface Barline {
  id: string;
  kind: BarlineKind;
  crossings: Crossing[];
  ink: [number, number][];
  width: number;
  by: By;
  score: number | null;
}

export interface Group {
  id: string;
  kind: string;
  staves: string[];
  box: Box;
  by: By;
  score: number | null;
}

export interface System {
  id: string;
  staves: Staff[];
  barlines: Barline[];
  groups: Group[];
  by: By;
  score: number | null;
}

export interface BarRef {
  number: string | null;
  index: number | null;
  count: number;
}

export interface Cell {
  id: string;
  staff: string;
  left: string | null;
  right: string | null;
  bar: BarRef;
}

export const TEXT_ROLES = [
  'title', 'composer', 'tempo', 'instrument_name', 'dynamic', 'direction', 'lyric', 'bar_number', 'other',
] as const;
export type TextRole = (typeof TEXT_ROLES)[number];

export interface TextBlock {
  id: string;
  box: Box;
  role: TextRole;
  owner: string | null;
  by: By;
  score: number | null;
}

export interface Layout extends Header {
  systems: System[];
  cells: Cell[];
  text_blocks: TextBlock[];
}

export type Geometry =
  | { kind: 'segments'; segments: [Point, Point][]; offset: Point }
  | { kind: 'curve'; points: [Point, Point, Point, Point]; width: number };

export interface Mark {
  id: string;
  cls: string;
  box: Box;
  geometry: Geometry | null;
  open: ('left' | 'right')[];
  staff: string | null;
  cell: string | null;
  position: number | null;
  by: By;
  score: number | null;
}

export interface Symbols extends Header {
  vocabulary: string;
  marks: Mark[];
}

export interface Note {
  id: string;
  step: 'A' | 'B' | 'C' | 'D' | 'E' | 'F' | 'G';
  alter: number;
  octave: number;
  tie: boolean;
}

export interface Event {
  id: string;
  kind: 'note' | 'rest';
  onset: string;
  duration: string;
  voice: number;
  grace: boolean;
  visible: boolean;
  notes: Note[];
  articulations: string[];
}

export interface Events extends Header {
  cells: { cell: string; events: Event[] }[];
}

/** One doubtful thing the checks found in a cell: a short code, a short text to show, and the marks it concerns. */
export interface Flag {
  id: string;
  cell: string;
  code: string;
  text: string;
  marks: string[];
}

export type PageState = 'read' | 'edited' | 'accepted';

export interface PageSummary {
  id: string;
  /** The page's number in the document, from 1. */
  number: number;
  state: PageState;
  flags: number;
  width: number;
  height: number;
  /** Staves whose geometry changed since they were last read. */
  stale: string[];
}

export interface Project {
  name: string;
  pages: PageSummary[];
  /** The class names the symbol reader can output, for the class list of a mark. */
  classes: string[];
  /** Number of entries in the edit log. */
  history: number;
  /** The parts of the document with their names, where known; staves without one are named by their place. */
  parts?: { id: string; name: string }[];
}

/** What a page holds for the editor. */
export interface PageFiles {
  layout: Layout;
  symbols: Symbols;
  events: Events;
  flags: Flag[];
}
