// The correcting editor's calls between the window and the engine (docs/app/editor-v2/BUILD.md, "Service calls").
// Types only, plus the route check the main process applies. The engine's side is src/scorista/service; the window's
// side is renderer/review (the notes pass) and renderer/editor (the structure step and the frame around both).

import type { Barline, Box, Polyline, Tremolo } from './stage';

/** A note of one page: `h:<head mark id>` for a note read from a notehead, `u:<id>` for a note the user added. */
export type NoteKey = string;
/** An event (note, chord or rest) of one page: `h:<a head mark id of it>`, `r:<rest mark id>`, or `u:<id>` (user). */
export type EventKey = string;
/** A cell, the staff of one bar on one page. */
export interface CellRef { page: string; cell: string }

export type Author = 'model' | 'user';
/** MusicXML note type names, as in events.json `type`. */
export type NoteType = 'whole' | 'half' | 'quarter' | 'eighth' | '16th' | '32nd' | '64th';
export type Accidental = 'sharp' | 'flat' | 'natural' | 'double-sharp' | 'flat-flat';
export type Clef = { sign: 'G' | 'F' | 'C' | 'percussion'; line: number; octave: number };
export type Key = { fifths: number };
export type Time = { beats: number; beat_type: number };

/** A reason to look at a cell again, in plain words (checks of docs/editor/flags.md and the stitcher's flags). */
export interface Reason { kind: string; text: string; marks: string[] }

export interface ReviewState {
  /** The user checked the notes of this cell and they have not changed since. */
  checked: boolean;
  /** The user checked it, and its notes changed afterwards: shown as not checked, with "Changed since checked". */
  expired: boolean;
}

export interface PartInfo { id: string; name: string | null; staves: 1 | 2; anchor: { page: string; staff: string } }
export interface BarInfo { index: number; number: string; page: string; system: string }

export interface CellInfo extends CellRef, ReviewState {
  part: string;
  /** Staff of its part, 1 or 2 (a piano part has two). */
  staff: 1 | 2;
  /** Index into DocumentModel.bars of its first bar; `bars` > 1 for a multi-bar rest. */
  bar: number;
  bars: number;
  staff_id: string;
  system_id: string;
  /** The cell's outline on the page image, page pixels [x0, y0, x1, y1]. */
  box: [number, number, number, number];
  reasons: Reason[];
  /** Some correction of the user applies in this cell. */
  edited: boolean;
}

export interface DocumentModel {
  revision: number;
  title: string;
  settings: Settings;
  undo: { label: string } | null;
  redo: { label: string } | null;
  parts: PartInfo[];
  bars: BarInfo[];
  cells: CellInfo[];
  progress: { checked: number; total: number };
  /** Open structure questions (0 with the setting on "decide automatically"). */
  questions: number;
  /** The structure step opens before the notes pass (an ensemble with open questions and the setting on "ask"). */
  structure_first: boolean;
  /** Names of the mark classes in musical words, for Show marks: class id -> name and family. */
  classes: { cls: string; name: string; family: string }[];
  cursor: Cursor | null;
  /** Warnings about the whole score (a transposition, the parts), said once here instead of on every bar. Optional:
   * an engine without them sends none. */
  notices?: Reason[];
}

export interface Cursor { part: string; bar: number; order: 'part' | 'system'; staff?: 1 | 2 }

export interface NoteView {
  key: NoteKey;
  step: string; alter: number; octave: number;
  /** Sounding MIDI number as exported (written pitch, octave lines applied). */
  midi: number;
  position: number;
  accidental: Accidental | null;
  tie: boolean;
  head: string | null;
  /** The notehead's box on the page image, or null for a note the user added. */
  box: [number, number, number, number] | null;
  by: Author;
}

export interface EventView {
  key: EventKey;
  kind: 'note' | 'rest';
  /** Whole-note fractions as strings, "3/8". */
  onset: string;
  duration: string;
  type: NoteType | null;
  dots: number;
  tuplet: { actual: number; normal: number } | null;
  grace: boolean;
  articulations: string[];
  fermata?: boolean;
  tremolo?: (Tremolo & { partner: EventKey | null }) | null;
  notes: NoteView[];
  /** The event's ink on the page image (union of its marks), or null. */
  box: [number, number, number, number] | null;
  by: Author;
  /** Fields a user correction sets: "duration", "pitch", "accidental", "articulations", "notes", "added", "tremolo", "fermata". */
  edited: string[];
  /** Index of this event's first <note> element in `BarView.musicxml` order (to find it in the engraving). */
  xml_index: number;
}

export interface VoiceView { voice: number; staff: 1 | 2; events: EventView[]; total: string }

export interface BarView {
  revision: number;
  part: string;
  bar: number;
  number: string;
  cells: (CellRef & {
    staff: 1 | 2;
    staff_id: string;
    box: [number, number, number, number];
    /** The five fitted staff lines of this staff, page coordinates, top line first. */
    lines: Polyline[];
    /** The marks of this cell on the scan, for Show marks; `by` user for a mark the user drew or changed. */
    marks: { id: string; cls: string; box: Box; by: Author }[];
    /** The barlines at the cell's two edges (null at an unprinted edge). */
    edges: { left: Barline | null; right: Barline | null };
  })[];
  /** Per kind, the bar index of the next printed change of that kind on this part's staff after this bar, or null. */
  next_change: { clef: number | null; key: number | null; time: number | null };
  /** MusicXML of this part for the bar (and the bar before it when asked), with clef, key and time in force. */
  musicxml: string;
  /** The excerpt starts with the bar before (`context=1`). */
  previous: boolean;
  clef: Clef[];
  key: Key;
  time: Time | null;
  meter_source: 'printed' | 'carried' | 'other staves' | 'unknown';
  /** Length of the music and length expected, whole-note fractions; expected null when unknown. */
  total: string;
  expected: string | null;
  /** The duration in plain words: "3½ of 4 beats · an eighth short", "Fits the bar · 4 of 4 beats". */
  words: string;
  voices: VoiceView[];
  reasons: Reason[];
  review: ReviewState;
  /** This bar differs from the app's original reading (the window then offers Current / Original). */
  changed: boolean;
  /** Corrections that no longer find their note (a mark they were keyed on was deleted). */
  unresolved: { transaction: string; op: number; text: string }[];
  /** Targeted rhythm fixes the engine proposes for this bar at this revision. Nothing applies until the user chooses
   * one; its ops then go as one command (one undo step). Optional: absent or empty when there is none. */
  suggestions?: BarSuggestion[];
}

/** One proposed fix: a short name ("Make the last note a quarter"), why, and the ops that make it. */
export interface BarSuggestion { label: string; reason: string; ops: Op[] }

export interface PlayNote { part: string; midi: number; start: string; duration: string; key: NoteKey | null }
export interface PlayView { tempo: number; tempo_source: 'printed' | 'assumed'; notes: PlayNote[]; length: string }

/** One edit operation; see BUILD.md, "Operations". */
export type Op =
  // On one page: `page` is the page folder; note, event and mark keys are local to it.
  | { op: 'note.position'; page: string; target: NoteKey; value: number }
  | { op: 'note.accidental'; page: string; target: NoteKey; value: Accidental | null }
  | { op: 'note.add'; page: string; target: EventKey; value: { id: string; position: number; accidental: Accidental | null } }
  | { op: 'note.delete'; page: string; target: NoteKey }
  | { op: 'note.tie'; page: string; target: NoteKey; value: boolean }
  | { op: 'event.duration'; page: string; target: EventKey; value: { type: NoteType; dots: number; partner?: EventKey | null } }
  | { op: 'event.fermata'; page: string; target: EventKey; value: boolean }
  | { op: 'event.tremolo'; page: string; target: EventKey; value: { strokes: number; partner: EventKey | null } }
  | { op: 'event.articulation'; page: string; target: EventKey; value: { name: string; on: boolean } }
  | { op: 'event.rest'; page: string; target: EventKey }
  | { op: 'event.insert'; page: string; value: { id: string; cell: string; voice: number; before: EventKey | null; kind: 'note' | 'rest';
      type: NoteType; dots: number; notes: { id: string; position: number; accidental: Accidental | null }[];
      /** A rest that fills the whole bar (whole-bar rest), whatever the time signature: `type` is then ignored. */
      whole_bar?: boolean } }
  /** Releases every correction of the user in this cell (notes and events); later corrections apply as usual. */
  | { op: 'cell.restore'; page: string; target: string }
  | { op: 'event.delete'; page: string; target: EventKey }
  | { op: 'mark.add'; page: string; value: { id: string; staff: string; cls: string; box: [number, number, number, number] } }
  | { op: 'mark.class'; page: string; target: string; value: string }
  | { op: 'mark.move'; page: string; target: string; value: { box: [number, number, number, number] } }
  | { op: 'mark.delete'; page: string; target: string }
  | { op: 'barline.move'; page: string; target: string; value: { crossings: { staff: string; x: number }[] } }
  // Of the score: anchored on a cell or a staff of a page, so that they survive added or reordered pages.
  | { op: 'score.change'; target: CellRef; value: { kind: 'clef'; value: Clef; through: 'next' | 'end' }
      | { kind: 'key'; value: Key; through: 'next' | 'end' } | { kind: 'time'; value: Time; through: 'next' | 'end' } }
  | { op: 'part.name'; target: { page: string; staff: string }; value: string }
  | { op: 'structure.assign'; value: { staves: { page: string; staff: string; part_of: { page: string; staff: string } }[] } }
  /** `true`: a new system starts at this staff (split before it). `false`: this staff, the first of its system, joins the
   * system above it on the same page. Works on the systems of StructureView, the app's effective grouping. */
  | { op: 'structure.break'; target: { page: string; staff: string }; value: boolean }
  | { op: 'review.set'; target: CellRef; value: { layer: 'notes'; checked: boolean } };

export interface CommandRequest { request: string; base_revision: number; label: string; ops: Op[] }
export interface CommandResult {
  revision: number;
  /** The transaction made, or null when the ops changed nothing ("Already set"). */
  transaction: string | null;
  label: string;
  pages: string[];
  /** Cells whose notes, reasons or review changed, and checks that this change reopened. */
  cells: CellRef[];
  reopened: CellRef[];
  /** IDs the engine gave to things the ops created (the ops carry them already; echoed for the window). */
  created: string[];
}
export interface StepResult { revision: number; transaction: string; label: string; pages: string[] }

export interface Settings { instrument_rows: 'ask' | 'auto' }

export interface StructureStaff {
  staff_id: string;
  box: [number, number, number, number];
  part: string;
  /** The printed label beside this staff on this system: its text block, box and transcription (null: not read). */
  label: { block: string; box: [number, number, number, number]; text: string | null } | null;
  /** How the app decided this row: from the fullest system, a label, clefs and order, or the user's answer. */
  decided: 'full' | 'label' | 'clefs' | 'user';
}
export interface StructureSystem {
  page: string;
  system: string;
  box: [number, number, number, number];
  staves: StructureStaff[];
  /** Where the app joined systems of the page's layout into this one, or read one layout system as two; null when neither. */
  joined: { kind: 'joined' | 'split'; layout_systems: string[]; text: string } | null;
}
export type QuestionKind = 'two_fits' | 'unread_label' | 'fewer_staves';
export interface Question {
  id: string;
  kind: QuestionKind;
  page: string;
  system: string;
  /** The question in plain words, for example "Which 9 instruments play here?". */
  text: string;
  /** Where, in plain words: "Page 6, system 1 shows 9 of 18 staves." */
  sub: string;
  staves: string[];
  /** two_fits: the two assignments that fit equally well, a part id per staff. unread_label: up to three
   * instruments, nearest first, each a one-element list with its part id. */
  options: string[][];
  /** Every system this question stands for (equal questions are asked once), with its staves in question. */
  systems: { page: string; system: string; staves: string[] }[];
}
export interface StructureView { revision: number; settings: Settings; parts: PartInfo[]; systems: StructureSystem[]; questions: Question[] }
export interface LabelMatch { page: string; system: string; staff: string; block: string; box: [number, number, number, number] }

export interface ExportSummary {
  revision: number;
  checked: number;
  total: number;
  doubtful: number;
  edited: number;
  questions: number;
  /** Places where the app joined or split systems, in words ("Page 3: two systems read as one"). */
  systems_joined: string[];
  /** The warnings about the whole score of DocumentModel.notices (optional). */
  notices?: Reason[];
  /** Per part: printed bar ranges, such as "1–17". */
  parts: { id: string; name: string | null; checked: string[]; unchecked: string[]; doubtful: string[] }[];
}

/** What the notes pass and the structure step ask of the engine, for one document. */
export interface EditorClient {
  document(): Promise<DocumentModel>;
  /** `original` 1: the bar as the app read it, before any correction of the user (read-only). */
  bar(part: string, bar: number, context: 0 | 1, original?: 0 | 1): Promise<BarView>;
  play(part: string | 'all', first: number, last: number): Promise<PlayView>;
  command(request: CommandRequest): Promise<CommandResult>;
  undo(baseRevision: number): Promise<StepResult>;
  redo(baseRevision: number): Promise<StepResult>;
  structure(): Promise<StructureView>;
  match(page: string, block: string): Promise<LabelMatch[]>;
  settings(settings: Settings, baseRevision: number): Promise<{ revision: number }>;
  cursor(cursor: Cursor): Promise<void>;
  exportSummary(): Promise<ExportSummary>;
}

/** A refusal of the engine: `status` 409 with `revision` when the base revision is no longer current. */
export class EditorError extends Error {
  readonly status: number;
  readonly revision?: number;
  constructor(message: string, status: number, revision?: number) {
    super(message);
    this.status = status;
    this.revision = revision;
  }
}

/** Routes of the editor that the main process passes to the engine; every other route is refused. */
export const EDITOR_ROUTES: readonly { method: 'GET' | 'POST' | 'PUT'; path: RegExp }[] = [
  { method: 'GET', path: /^\/editor\/(document|structure|export-summary)$/ },
  { method: 'GET', path: /^\/editor\/bar\?part=[\w-]+&bar=\d+&context=[01](&original=[01])?$/ },
  { method: 'GET', path: /^\/editor\/play\?part=[\w-]+&first=\d+&last=\d+$/ },
  { method: 'POST', path: /^\/editor\/(commands|undo|redo|structure\/match)$/ },
  { method: 'PUT', path: /^\/editor\/(settings|cursor)$/ },
];

export const isEditorRoute = (method: string, route: string) => EDITOR_ROUTES.some((r) => r.method === method && r.path.test(route));
