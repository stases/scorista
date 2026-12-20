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

export type Step = 'A' | 'B' | 'C' | 'D' | 'E' | 'F' | 'G';

/** A note of an event. The assembler leaves the pitch null and gives the staff position, the printed accidental
 * and the notehead (the fields marked M2 in docs/formats.md, section 10); ground truth has the pitch. */
export interface Note {
  id: string;
  step: Step | null;
  alter: number | null;
  octave: number | null;
  tie: boolean;
  position?: number | null;
  accidental?: string | null;
  head?: string | null;
}

export interface Tremolo { type: 'single' | 'start' | 'stop'; strokes: number }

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
  /** The notated value (MusicXML name), its dots and tuplet, as the assembler read them. */
  type?: string | null;
  dots?: number;
  tuplet?: { actual: number; normal: number } | null;
  tremolo?: Tremolo | null;
  notations?: string[];
  marks?: string[];
}

/** A clef, key or time signature printed in a cell (assembler, M2). */
export type Sign =
  | { kind: 'clef'; onset: string; value: { sign: 'G' | 'F' | 'C' | 'percussion'; line: number; octave: number }; marks: string[] }
  | { kind: 'key'; onset: string; value: { fifths: number }; marks: string[] }
  | { kind: 'time'; onset: string; value: { beats: number; beat_type: number }; marks: string[] };

export interface EventCell {
  cell: string;
  length?: string | null;
  events: Event[];
  signs?: Sign[];
}

export interface Events extends Header {
  cells: EventCell[];
}

/** One doubtful thing the checks found (scorista.checks.flags): its cell (null outside every cell), its kind, the
 * marks it concerns and a short text. */
export interface Flag {
  /** Other reason codes covered by this finding. */
  also?: string[];
  score?: number;
  cell: string | null;
  kind: string;
  marks: string[];
  text: string;
}

/** Older projects put the numeric confidence directly in the finding's sentence. */
export function flagSentence(f: Flag): string {
  if (f.text.startsWith('The reader scored this ')) {
    if (f.kind === 'weak_notehead') return 'Check this notehead against the scan.';
    if (f.kind === 'weak_beam') return 'Check the number of beams here.';
  }
  if (f.kind === 'low_score' && /^(the reader is unsure of this |low score [0-9])/i.test(f.text)) {
    return 'Check this symbol against the scan.';
  }
  return f.text;
}

export interface TextFile extends Header {
  blocks: { block: string; string: string; role: TextRole; by: By; score: number | null }[];
}

/** A page's state; `no_music` (no staff on it) and `not_read` (a model, assembly or validation failed on it) are kept
 * with their image, left out of the MusicXML, and cannot be edited. */
export type PageState = 'read' | 'edited' | 'accepted' | 'no_music' | 'not_read';

export interface PageSummary {
  /** The page's folder: four digits. */
  id: string;
  /** The page id the stage files carry. */
  page: string;
  width: number;
  height: number;
  state: PageState;
  /** Why a page was not read (technical, the engine's words); null for the other states. */
  reason?: string | null;
  /** Stages that are out of date because their code is missing: "events", "flags". */
  stale: string[];
  /** Staves whose lines changed without being read again. */
  stale_staves: string[];
  /** Cells the person marked as right. */
  right: string[];
  /** Number of flags; null without flags.json. */
  flags: number | null;
}

/** A model run of the service: reading pages or staves. */
export interface Job {
  id: string;
  what: string;
  pages: string[];
  state: 'running' | 'done' | 'failed' | 'cancelled';
  /** While pages are read, also the pages of the upload done and in all, and the mean seconds a page took. */
  progress: { stage: string; done: number; total: number; pages_done?: number; pages_total?: number; seconds_per_page?: number | null } | null;
  result: unknown;
  error: { type: string; message: string; problems: string[] } | null;
}

export interface Project {
  title: string;
  fake: boolean;
  /** Number of entries in the edit log. */
  edits: number;
  /** The edits the next undo and redo would apply; null when there is none. */
  undo: string | null;
  redo: string | null;
  job: Job | null;
  /** The mark classes the reader can give. */
  classes: string[];
  pages: PageSummary[];
  /** The stitcher's flags of the document's last MusicXML; null when none has been made since the last change. */
  score_flags?: ScoreFlag[] | null;
}

/** A doubt of the stitcher about the whole score: `bar` is a bar index of the score, null when the flag names a page. */
export interface ScoreFlag {
  kind: string;
  part: string | null;
  bar: number | null;
  detail: string;
}

/** What an edit wrote: its log entry, the files, and every object added, changed or deleted. */
export interface EditResult {
  edit: string | null;
  files: string[];
  changes: { file: string; id: string; op: 'add' | 'change' | 'delete' }[];
  reread?: string[];
  stale_staves?: string[];
  assembled?: boolean;
  note?: string | null;
}

/** What a page holds for the editor; events, flags and text are null where the stage has not run. */
export interface PageFiles {
  layout: Layout;
  symbols: Symbols;
  events: Events | null;
  flags: Flag[] | null;
  text: TextFile | null;
}
