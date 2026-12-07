// The rules of the simple flow (shared/flow.ts): which files make which document, how far a reading is, and which
// engraved bar is which bar of the scan.

import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import {
  cellsToCheck, duration, partsToCheck, engravedPages, hasReading, groupFiles, plainError, imagesName, matchBars, pageOfJob, scanColumns, secondsLeft, shortDate, type Column,
} from '../src/shared/flow';
import type { Job, Layout } from '../src/shared/stage';
import { readingLabel } from '../src/renderer/flow/Start';

const ROOT = fileURLToPath(new URL('../..', import.meta.url));
const layout = JSON.parse(readFileSync(path.join(ROOT, 'tests/data/fixtures/trio/pages/0001/layout.json'), 'utf8')) as Layout;

describe('files to documents', () => {
  it('makes one document per PDF and one of all images, in natural order of their names', () => {
    const { documents, refused } = groupFiles([
      '/a/Quartet.PDF', '/a/scan 10.png', '/a/scan 2.jpg', '/a/notes.txt', '/a/Other.pdf', '/a/scan 1.TIFF',
    ]);
    expect(documents).toEqual([
      { name: 'Quartet', files: ['/a/Quartet.PDF'] },
      { name: 'Other', files: ['/a/Other.pdf'] },
      { name: 'scan', files: ['/a/scan 1.TIFF', '/a/scan 2.jpg', '/a/scan 10.png'] },
    ]);
    expect(refused).toEqual(['/a/notes.txt']);
  });

  it('names a document of images after what their names share', () => {
    expect(imagesName(['/x/Trio p1.png', '/x/Trio p2.png'])).toBe('Trio');
    expect(imagesName(['/x/haydn_page_01.png', '/x/haydn_page_02.png'])).toBe('haydn');
    expect(imagesName(['/x/IMG_0041.jpg', '/x/IMG_0042.jpg'])).toBe('IMG');
    expect(imagesName(['/x/alpha.png', '/x/beta.png'])).toBe('alpha');
    expect(imagesName(['/x/One page.png'])).toBe('One page');
  });
});

describe('progress', () => {
  const job = (progress: Job['progress']): Job => ({ id: 'j1', what: '', pages: [], state: 'running', progress, result: null, error: null });

  it('takes the page from the engine\'s page counts, else from its stage', () => {
    expect(pageOfJob(job({ stage: 'page 2 of 5: reading staves', done: 1, total: 4, pages_done: 1, pages_total: 5, seconds_per_page: 3 })))
      .toEqual({ page: 2, pages: 5, stage: 'reading staves' });
    expect(pageOfJob(job({ stage: 'publishing', done: 5, total: 5, pages_done: 5, pages_total: 5, seconds_per_page: 3 })))
      .toEqual({ page: 5, pages: 5, stage: 'publishing' });
    expect(pageOfJob(job({ stage: 'page 3 of 4: layout', done: 0, total: 1 }))).toEqual({ page: 3, pages: 4, stage: 'layout' });
    expect(pageOfJob(job({ stage: 'queued', done: 0, total: 0 }))).toBeNull();
    expect(pageOfJob(job(null))).toBeNull();
  });

  it('estimates the time left from the time per page so far', () => {
    expect(secondsLeft(10, 0, 4)).toBeNull();
    expect(secondsLeft(10, 2, 6)).toBe(20);
    expect(secondsLeft(10, 4, 4)).toBe(0);
    expect(duration(4)).toBe('5 s');
    expect(duration(42)).toBe('40 s');
    expect(duration(150)).toBe('3 min');
    expect(duration(3900)).toBe('1 h 5 min');
  });

  it('says how far a document is in the list', () => {
    const r = { document: 'd1', state: 'reading' as const, file: 'a.pdf', fileIndex: 0, files: 1, before: 0, done: 1, total: 4, stage: null,
      secondsLeft: 30, errors: [] };
    expect(readingLabel(r)).toBe('Reading page 2 of 4 · 30 s left');
    expect(readingLabel({ ...r, state: 'stopping' })).toBe('Stopping');
    expect(readingLabel({ ...r, state: 'done' })).toBeNull();
  });

  it('dates today by the time, else by the day', () => {
    const now = new Date(2026, 11, 5, 18, 0);
    expect(shortDate(new Date(2026, 11, 5, 9, 7).toISOString(), now)).toBe('09:07');
    expect(shortDate(new Date(2026, 11, 4, 9, 7).toISOString(), now)).toBe('4 Dec');
    expect(shortDate(new Date(2025, 0, 2).toISOString(), now)).toBe('2 Jan 2025');
  });
});

describe('words', () => {
  it('says in plain words why a file was not read', () => {
    expect(plainError('not a readable PDF: Failed to open stream')).toBe('This file is not a PDF or an image.');
    expect(plainError('no staff lines found')).toBe('No music was found in it.');
    expect(plainError('Reading could not start.')).toBe('Reading could not start.');
    expect(plainError('The engine stopped while reading it.')).toBe('Reading stopped before this file was done.');
    expect(plainError('the page would not be valid; nothing was changed')).toBe('Something in this file could not be read.');
    expect(plainError('not a readable PDF (encrypted, or not a PDF)')).toBe('This PDF has a password, or it cannot be opened.');
    expect(plainError('a GIF image; send PDF, PNG, JPEG or TIFF')).toBe('Images are read as PNG, JPEG or TIFF.');
    expect(plainError('the file has no pages')).toBe('The file has no pages.');
    expect(plainError('500 pages; at most 400 per upload')).toBe('The file is too large to read.');
  });
});

describe('bars of the scan and of the engraving', () => {
  const columns = scanColumns(layout);

  it('finds the columns of each system on the fixture page', () => {
    // Two systems of three staves, three bars each: 18 cells.
    expect(columns.map((s) => s.length)).toEqual([3, 3]);
    for (const system of columns) for (const c of system) expect(c.cells).toHaveLength(3);
    // Columns lie left to right and each spans its three staves.
    const [a, b] = columns[0];
    expect(a.box[2]).toBeLessThanOrEqual(b.box[0] + 1);
    expect(a.box[3] - a.box[1]).toBeGreaterThan(3 * 4 * layout.systems[0].staves[0].staff_space);
  });

  it('matches engraved bars system by system, only where the counts agree', () => {
    const m = matchBars(columns, [3, 3]);
    expect(m.toColumn).toEqual([[0, 0], [0, 1], [0, 2], [1, 0], [1, 1], [1, 2]]);
    expect(m.toMeasures.get('1:1')).toEqual([4]);
    const off = matchBars(columns, [4, 3]);
    expect(off.toColumn.slice(0, 4)).toEqual([null, null, null, null]);
    expect(off.toColumn.slice(4)).toEqual([[1, 0], [1, 1], [1, 2]]);
    expect(matchBars(columns, [6]).toColumn).toEqual([null, null, null, null, null, null]);
  });

  it('tells pages with a reading from pages without music or not read', () => {
    expect(['read', 'edited', 'accepted', 'no_music', 'not_read'].map((state) => hasReading({ state }))).toEqual([true, true, true, false, false]);
    expect(plainError('no page could be read: RuntimeError: x')).toBe('No page of this file could be read.');
  });

  it('counts each preview finding once per cell and leaves other findings in the editor', () => {
    const flag = (cell: string, kind: string) => ({ cell, kind, marks: [], text: '' });
    expect([...cellsToCheck([flag('c1', 'bar_duration'), flag('c2', 'overlap'), flag('c3', 'empty'), flag('c4', 'low_score'),
      flag('c5', 'unattached'), flag('c6', 'no_stem'), flag('c7', 'position'), flag('c6', 'no_head'),
      flag('c8', 'repaired'), flag('c9', 'staff_onset'), flag('c10', 'unused_note_mark'),
      flag('c11', 'weak_notehead'), flag('c12', 'weak_beam')]).keys()]).toEqual(['c1', 'c2', 'c3', 'c6', 'c8', 'c9', 'c10', 'c11', 'c12']);
  });

  it('tints saved findings from older projects and shows the first preview reason for that staff and bar', () => {
    const flag = (cell: string | null, kind: string, text: string) => ({ cell, kind, marks: [], text });
    const tips = cellsToCheck([
      flag('c1', 'unattached', 'Unused dot'), flag('c1', 'repaired', 'Read as triplets'),
      flag('c1', 'no_stem', 'Missing stem'), flag('c2', 'no_head', 'Missing head'),
      flag('c3', 'no_stem', 'Missing stem'), flag(null, 'empty', 'Outside the bars'),
      flag('c5', 'weak_beam', 'The reader scored this beam 0.30.'),
    ]);
    expect([...tips]).toEqual([
      ['c1', 'Check this bar. Read as triplets'], ['c2', 'Check this bar. Missing head'],
      ['c3', 'Check this bar. Missing stem'], ['c5', 'Check this bar. Check the number of beams here.'],
    ]);
    expect(tips.get('c4')).toBeUndefined();
  });

  it('lets a multi-bar rest stand for its bars', () => {
    const cols: Column[][] = [[{ cells: ['a'], box: [0, 0, 1, 1], count: 1 }, { cells: ['b'], box: [1, 0, 2, 1], count: 3 }]];
    const m = matchBars(cols, [4]);
    expect(m.toColumn).toEqual([[0, 0], [0, 1], [0, 1], [0, 1]]);
    expect(m.toMeasures.get('0:1')).toEqual([1, 2, 3]);
  });

  it('gives each scan page with bars its engraved page, and none when the counts differ', () => {
    expect(engravedPages([10, 0, 12, 9], 3)).toEqual([1, null, 2, 3]);
    expect(engravedPages([10, 12], 1)).toEqual([null, null]);
  });
});

describe('partsToCheck', () => {
  const xml = '<score-partwise><part id="P1"><measure number="0"/><measure number="1"/><measure number="2"/><measure number="3"/></part>'
    + '<part id="P2"><measure number="9"/></part></score-partwise>';
  const flag = (kind: string, bar: number | null) => ({ kind, part: null, bar, detail: '' });

  it('is null without a layout or parts flag', () => {
    expect(partsToCheck(null, xml)).toBeNull();
    expect(partsToCheck([flag('hidden staves', 1), flag('transposition', null)], xml)).toBeNull();
  });

  it('gives the printed numbers of the flagged bars of the first part, in order and each once', () => {
    expect(partsToCheck([flag('parts', 3), flag('layout', 1), flag('parts', 1), flag('layout', null)], xml)).toEqual({ bars: ['1', '3'] });
  });

  it('keeps the note when a bar is not in the MusicXML or there is none', () => {
    expect(partsToCheck([flag('parts', 7)], xml)).toEqual({ bars: [] });
    expect(partsToCheck([flag('layout', 0)], null)).toEqual({ bars: [] });
  });
});
