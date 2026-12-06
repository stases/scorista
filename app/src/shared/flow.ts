// The app's simple flow (files in, a preview of the reading, MusicXML out): its documents and readings as the main
// process reports them to the window, and the pure rules behind them, kept free of Electron and of the DOM so that the
// tests can run them: which files make which document, how far a reading is and how long it has left, and which bars
// of the scan are which bars of the engraving.

import { cellBox, indexLayout } from './geometry';
import type { Box, Flag, Job, Layout, ScoreFlag } from './stage';

/** A document: the pages read from one PDF, or from images opened together. */
export interface DocumentInfo {
  id: string;
  name: string;
  /** ISO time it was made. */
  created: string;
  /** Pages read so far. */
  pages: number;
  /** File names it was read from. */
  sources: string[];
}

/** Whether a reading has not ended yet. */
export const active = (r: Reading | null | undefined) => !!r && (r.state === 'waiting' || r.state === 'reading' || r.state === 'stopping');

/** A file of a document that could not be read, in the engine's words. */
export interface FileError {
  file: string;
  message: string;
}

/** A reading in progress, or how the last one ended. */
export interface Reading {
  document: string;
  /** Waiting for another document's reading, being read, being stopped, or how it ended. */
  state: 'waiting' | 'reading' | 'stopping' | 'done' | 'stopped' | 'failed';
  /** File being read, and its place in the files of this reading. */
  file: string;
  fileIndex: number;
  files: number;
  /** Pages the document had before this reading. */
  before: number;
  /** Pages of the document read so far by this reading, and pages it will have read when done (known file by file). */
  done: number;
  total: number;
  /** The page being read within the current file (1-based), when the engine says it. */
  stage: string | null;
  /** Seconds left, from the engine's time per page so far; null before the first page. */
  secondsLeft: number | null;
  errors: FileError[];
}

export type EngineState =
  | { state: 'starting' | 'ready' }
  | { state: 'failed'; message: string };

/** About: the app's version and the models of the engine's manifest (null where there is no manifest). */
export interface AboutInfo {
  version: string;
  models: { layout: ModelInfo; reader: ModelInfo } | null;
}

export interface ModelInfo {
  name: string;
  version: string;
}

export type ExportFormat = 'mxl' | 'musicxml' | 'midi' | 'pdf';

export const EXPORTS: { format: ExportFormat; label: string; extension: string }[] = [
  { format: 'mxl', label: 'MusicXML', extension: 'mxl' },
  { format: 'musicxml', label: 'MusicXML, uncompressed', extension: 'musicxml' },
  { format: 'midi', label: 'MIDI', extension: 'mid' },
  { format: 'pdf', label: 'PDF', extension: 'pdf' },
];

/** Files the app reads, by extension, with the content type the engine is sent. */
export const FILE_TYPES: Record<string, string> = {
  pdf: 'application/pdf',
  png: 'image/png',
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  tif: 'image/tiff',
  tiff: 'image/tiff',
};

const extension = (file: string) => /\.([^./\\]+)$/.exec(file)?.[1].toLowerCase() ?? '';
export const baseName = (file: string) => file.split(/[\\/]/).pop() ?? file;
const stem = (file: string) => baseName(file).replace(/\.[^.]+$/, '');
export const contentType = (file: string): string | undefined => FILE_TYPES[extension(file)];

/** Natural order of file names: "page 2" before "page 10". */
export const naturalCompare = (a: string, b: string) => baseName(a).localeCompare(baseName(b), undefined, { numeric: true, sensitivity: 'base' });

/**
 * Files opened together, as documents: every PDF is a document of its own, and all images together are one document,
 * their pages in the natural order of their names. Files of other kinds are returned as refused.
 */
export function groupFiles(paths: string[]): { documents: { name: string; files: string[] }[]; refused: string[] } {
  const refused = paths.filter((p) => !contentType(p));
  const pdfs = paths.filter((p) => extension(p) === 'pdf');
  const images = paths.filter((p) => contentType(p) && extension(p) !== 'pdf').sort(naturalCompare);
  const documents = pdfs.map((p) => ({ name: stem(p), files: [p] }));
  if (images.length) documents.push({ name: imagesName(images), files: images });
  return { documents, refused };
}

/** The name of a document of images: what their names share at the start, without a trailing page word ("p", "page"),
 * numbers and separators; the first one's name when they share nothing. */
export function imagesName(files: string[]): string {
  const names = files.map(stem);
  if (names.length === 1) return names[0];
  let common = names[0];
  for (const n of names) while (!n.startsWith(common)) common = common.slice(0, -1);
  common = common.replace(/[\s_\-.(]*\d*$/, '').replace(/[\s_\-.(]+(p|pg|page|pages|s|seite)?$/i, '').replace(/[\s_\-.(]+$/, '');
  return common || names[0];
}

/** Which page of its file a reading job is on: from the engine's `pages_done` and `pages_total` where it gives them,
 * else from its stage "page 2 of 5: reading staves"; null when it says neither. */
export function pageOfJob(job: Job): { page: number; pages: number; stage: string } | null {
  const p: NonNullable<Job['progress']> = job.progress ?? { stage: '', done: 0, total: 0 };
  const m = /^page (\d+) of (\d+)(?::\s*(.*))?$/.exec(p.stage ?? '');
  const stage = m ? m[3] ?? '' : p.stage ?? '';
  if (typeof p.pages_done === 'number' && typeof p.pages_total === 'number' && p.pages_total > 0) {
    return { page: Math.min(p.pages_done + 1, p.pages_total), pages: p.pages_total, stage };
  }
  return m ? { page: Number(m[1]), pages: Number(m[2]), stage } : null;
}

/** Seconds left: the time per page so far times the pages left; null before the first page is done. */
export function secondsLeft(elapsedSeconds: number, done: number, total: number): number | null {
  if (done <= 0 || total <= done) return done > 0 ? 0 : null;
  return Math.round((elapsedSeconds / done) * (total - done));
}

/** "40 s", "3 min", "1 h 5 min". */
export function duration(seconds: number): string {
  if (seconds < 60) return `${Math.max(1, Math.round(seconds / 5) * 5 || 1)} s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

/** A date as a short label: "14:05" today, "4 Dec" this year, else "4 Dec 2025". */
export function shortDate(iso: string, now = new Date()): string {
  const d = new Date(iso);
  if (d.toDateString() === now.toDateString()) {
    return d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
  }
  const options: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'short' };
  if (d.getFullYear() !== now.getFullYear()) options.year = 'numeric';
  return d.toLocaleDateString('en-GB', options);
}

/**
 * Why a file was not read, in plain words, from the engine's message (src/scorista/pipeline/source.py, read.py) or the
 * app's own. An unknown message gives a general sentence; the engine's words stay in its log.
 */
export function plainError(message: string): string {
  if (/password|encrypted/i.test(message)) return 'This PDF has a password, or it cannot be opened.';
  if (/image; send PDF, PNG, JPEG or TIFF/i.test(message)) return 'Images are read as PNG, JPEG or TIFF.';
  if (/not a readable PDF|not a PDF|unsupported|cannot identify image|not an image|Content-Type/i.test(message)) return 'This file is not a PDF or an image.';
  if (/has no pages/i.test(message)) return 'The file has no pages.';
  if (/no page could be read/i.test(message)) return 'No page of this file could be read.';
  if (/no staff lines found|no staves/i.test(message)) return 'No music was found in it.';
  if (/too large|at most \d+ (pages|px)|per upload/i.test(message)) return 'The file is too large to read.';
  if (/already open/i.test(message)) return message;
  if (/could not start|is missing from the app/i.test(message)) return 'Reading could not start.';
  if (/stopped while reading/i.test(message)) return 'Reading stopped before this file was done.';
  if (/cannot be opened/i.test(message)) return 'The file cannot be opened.';
  return 'Something in this file could not be read.';
}

/** Whether a page has music that was read: it has a reading and is part of the MusicXML. */
export const hasReading = (s: { state: string }) => s.state !== 'no_music' && s.state !== 'not_read';

export const pagesLabel = (n: number) => `${n} ${n === 1 ? 'page' : 'pages'}`;

// ---- bars of the scan and bars of the engraving ----

/** A bar of a system on the scan: the cells of every staff in one column, the area they cover, and how many bars of
 * the score it stands for (more than one for a multi-bar rest). */
export interface Column {
  cells: string[];
  box: Box;
  count: number;
}

/**
 * The bars of each system of a page, top to bottom and left to right. The columns are those of the top staff; the
 * cells of the other staves join the column they overlap most. Systems without cells are left out.
 */
export function scanColumns(layout: Layout): Column[][] {
  const index = indexLayout(layout);
  const out: Column[][] = [];
  for (const sy of layout.systems) {
    const top = sy.staves.find((st) => (index.cellsOf.get(st.id) ?? []).length);
    if (!top) continue;
    const columns: Column[] = index.cellsOf.get(top.id)!.map((id) => {
      const cell = index.cell.get(id)!;
      return { cells: [id], box: cellBox(index, cell), count: cell.bar.count };
    });
    for (const st of sy.staves) {
      if (st === top) continue;
      for (const id of index.cellsOf.get(st.id) ?? []) {
        const b = cellBox(index, index.cell.get(id)!);
        const overlap = (c: Column) => Math.min(b[2], c.box[2]) - Math.max(b[0], c.box[0]);
        const best = columns.reduce((a, c) => (overlap(c) > overlap(a) ? c : a));
        if (overlap(best) <= 0) continue;
        best.cells.push(id);
        best.box = [Math.min(best.box[0], b[0]), Math.min(best.box[1], b[1]), Math.max(best.box[2], b[2]), Math.max(best.box[3], b[3])];
      }
    }
    out.push(columns);
  }
  return out;
}

/**
 * The kinds of flags (scorista.checks) the preview tints and counts as "to check": those that say the bar's rhythm does
 * not work. A bar with too much or too little time, voices that overlap, or no notes and rests at all (`empty` is never
 * a whole-bar rest, which has its rest). The other kinds (low_score, unattached, repaired, ambiguous, position, no_stem,
 * no_head, unknown) depend on the models' scores and on how marks attach; they fire on many bars that are read right,
 * and stay for the editor.
 */
export const CHECK_KINDS: ReadonlySet<string> = new Set(['bar_duration', 'overlap', 'empty']);

/**
 * The parts to check, when the stitcher could not tell which instrument each staff is on some systems (score flags of
 * kind "layout" or "parts"): the printed numbers of their bars, taken from the MusicXML's first part (a flag's bar is
 * an index of the score's bars), in order and each once. Null when there is no such flag.
 */
export function partsToCheck(flags: ScoreFlag[] | null | undefined, musicxml: string | null): { bars: string[] } | null {
  const doubts = (flags ?? []).filter((f) => f.kind === 'layout' || f.kind === 'parts');
  if (!doubts.length) return null;
  const firstPart = musicxml?.split(/<part\s/)[1] ?? '';
  const numbers = [...firstPart.matchAll(/<measure\b[^>]*\bnumber="([^"]*)"/g)].map((m) => m[1]);
  const bars = [...new Set(doubts.flatMap((f) => (f.bar !== null && numbers[f.bar] !== undefined ? [f.bar] : [])))]
    .sort((a, b) => a - b).map((i) => numbers[i]);
  return { bars };
}

/** The cells the preview marks to check: those with a flag of a kind in CHECK_KINDS. */
export const cellsToCheck = (flags: Flag[]) => new Set(flags.flatMap((f) => (f.cell && CHECK_KINDS.has(f.kind) ? [f.cell] : [])));

/**
 * Which engraved bar is which bar of the scan, on one page: `measures[s]` is the number of bars Verovio drew in system
 * s. A system is matched only when the page has as many systems as the scan and the system as many bars as its
 * columns stand for; otherwise its bars are not matched (null), never matched wrongly. The result maps the engraved
 * bar's place on the page (counting from 0) to its column `[system, column]`, and back.
 */
export function matchBars(columns: Column[][], measures: number[]): { toColumn: ([number, number] | null)[]; toMeasures: Map<string, number[]> } {
  const toColumn: ([number, number] | null)[] = [];
  const toMeasures = new Map<string, number[]>();
  const systemsMatch = columns.length === measures.length;
  measures.forEach((n, s) => {
    const cols = systemsMatch ? columns[s] : [];
    const fits = systemsMatch && cols.reduce((sum, c) => sum + c.count, 0) === n;
    if (!fits) {
      for (let i = 0; i < n; i++) toColumn.push(null);
    } else {
      cols.forEach((c, j) => {
        const list: number[] = [];
        for (let i = 0; i < c.count; i++) {
          list.push(toColumn.length);
          toColumn.push([s, j]);
        }
        toMeasures.set(`${s}:${j}`, list);
      });
    }
  });
  return { toColumn, toMeasures };
}

/**
 * The engraved page of each scan page: the scan pages that have bars, in order, are the engraving's pages (the score
 * starts a new page where the scan does). Null for every page when the counts differ, so that no page is shown with
 * the notes of another.
 */
export function engravedPages(barsPerPage: number[], engraved: number): (number | null)[] {
  const withBars = barsPerPage.filter((n) => n > 0).length;
  let k = 0;
  return barsPerPage.map((n) => (withBars === engraved && n > 0 ? ++k : null));
}
