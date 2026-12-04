import { mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { crc32, deflateSync } from 'node:zlib';
import { afterAll, describe, expect, it } from 'vitest';
import { loadFolder } from '../src/main/folder';
import { loadBundle, show, type LoadResult } from '../src/shared/bundle';

const SAMPLE = fileURLToPath(new URL('../sample/haydn-op64-6', import.meta.url));

/** A complete PNG file of the given size, bit depth and colour type, with a white image. */
function png(width: number, height: number, depth = 8, colour = 0): Uint8Array {
  const chunk = (type: string, data: Uint8Array) => {
    const out = Buffer.alloc(12 + data.length);
    out.writeUInt32BE(data.length, 0);
    out.write(type, 4, 'latin1');
    out.set(data, 8);
    out.writeUInt32BE(crc32(out.subarray(4, 8 + data.length)), 8 + data.length);
    return out;
  };
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr.set([depth, colour, 0, 0, 0], 8);
  const channels = colour === 2 ? 3 : 1;
  const rows = Buffer.alloc(height * (1 + width * channels), 255);
  for (let y = 0; y < height; y++) rows[y * (1 + width * channels)] = 0;
  const signature = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
  return Buffer.concat([signature, chunk('IHDR', ihdr), chunk('IDAT', deflateSync(rows)), chunk('IEND', Buffer.alloc(0))]);
}

const page = (over: Record<string, unknown> = {}) => ({
  width: 100,
  height: 200,
  staff_space: 4,
  systems: [{ box: [0, 0, 100, 50] }],
  cells: [{ id: 'c1', part: 1, part_name: 'Violin 1', bar: '1', system: 0, box: [0, 10, 100, 26], line_ys: [10, 14, 18, 22, 26] }],
  symbols: [{ id: 's1', cls: 'notehead', box: [10, 12, 15, 16], cell: 'c1', position: 2, position_from_pitch: 2 }],
  ...over,
});

const manifest = (over: Record<string, unknown> = {}) => ({
  format: 'scorista-bundle',
  version: 0,
  title: 'T',
  source: 'S',
  kind: 'ground-truth',
  page_count_total: 23,
  pages: [{ image: 'pages/0001.png', labels: 'pages/0001.json', width: 100, height: 200 }],
  ...over,
});

type Files = Record<string, unknown>;

/** A bundle held in memory: path to content; Uint8Array content is binary, anything else is written as JSON. */
function memory(files: Files) {
  const bytes = (p: string) => {
    const v = files[p];
    return v instanceof Uint8Array ? v : new TextEncoder().encode(typeof v === 'string' ? v : JSON.stringify(v));
  };
  return {
    text: async (p: string) => (Object.hasOwn(files, p) ? new TextDecoder().decode(bytes(p)) : null),
    head: async (p: string, n: number) => (Object.hasOwn(files, p) ? bytes(p).slice(0, n) : null),
    imageUrl: (p: string) => `mem/${p}`,
  };
}

const valid = (): Files => ({ 'bundle.json': manifest(), 'pages/0001.json': page(), 'pages/0001.png': png(100, 200) });

async function errorOf(files: Files): Promise<string> {
  const result: LoadResult = await loadBundle('b', memory(files));
  if (result.ok) throw new Error('expected an error');
  return result.error;
}

const withPage = (over: Record<string, unknown>) => errorOf({ ...valid(), 'pages/0001.json': page(over) });

describe('bundle loading', () => {
  it('reads the sample bundle from disk', async () => {
    const { result, images } = await loadFolder(SAMPLE, (i) => `x://${i}`);
    if (!result.ok) throw new Error(result.error);
    expect(result.bundle.pages).toHaveLength(3);
    expect(result.bundle.pageCountTotal).toBe(23);
    expect(result.bundle.pages[0].image).toBe('x://0');
    expect(images[2]).toBe(path.join(SAMPLE, 'pages', '0003.png'));
    expect(result.bundle.pages[0].cells[0].partName).toBe('Violin 1');
  });

  it('reads a minimal bundle and converts field names', async () => {
    const result = await loadBundle('b', memory(valid()));
    if (!result.ok) throw new Error(result.error);
    expect(result.bundle.pages[0].symbols[0].positionFromPitch).toBe(2);
    expect(result.bundle.pages[0].image).toBe('mem/pages/0001.png');
    expect(result.bundle.pageCountTotal).toBe(23);
  });

  it('says what is missing', async () => {
    expect(await errorOf({})).toBe('bundle.json is missing.');
    const { 'pages/0001.json': _, ...noLabels } = valid();
    expect(await errorOf(noLabels)).toBe('pages/0001.json is missing.');
    const { 'pages/0001.png': __, ...noImage } = valid();
    expect(await errorOf(noImage)).toBe('pages/0001.png is missing.');
    expect(await errorOf({ ...valid(), 'bundle.json': manifest({ pages: [] }) })).toBe('bundle.json lists no pages.');
    expect(await withPage({ cells: undefined })).toBe('pages/0001.json has no "cells" field.');
  });

  it('checks format and version', async () => {
    expect(await errorOf({ ...valid(), 'bundle.json': manifest({ format: undefined }) })).toBe('bundle.json has no "format" field.');
    expect(await errorOf({ ...valid(), 'bundle.json': manifest({ format: 'other' }) })).toContain('format is "other"');
    expect(await errorOf({ ...valid(), 'bundle.json': manifest({ version: undefined }) })).toBe('bundle.json has no "version" field.');
    expect(await errorOf({ ...valid(), 'bundle.json': manifest({ version: 2 }) })).toBe(
      'Bundle version 2 is not supported. This app reads versions 0 and 1.',
    );
    expect(await errorOf({ ...valid(), 'bundle.json': '{oops' })).toBe('bundle.json is not valid JSON.');
  });

  it('requires every key of the format', async () => {
    expect(await errorOf({ ...valid(), 'bundle.json': manifest({ kind: undefined }) })).toBe('bundle.json has no "kind" field.');
    expect(await errorOf({ ...valid(), 'bundle.json': manifest({ kind: 'guess' }) })).toBe(
      'bundle.json: kind is "guess", expected "ground-truth" or "prediction".',
    );
    expect(await errorOf({ ...valid(), 'bundle.json': manifest({ page_count_total: 0 }) })).toContain('page_count_total');
    const { position: _, ...head } = page().symbols[0];
    expect(await withPage({ symbols: [head] })).toBe('pages/0001.json: symbols[0] has no "position" field.');
    const prediction = await loadBundle('b', memory({ ...valid(), 'bundle.json': manifest({ kind: 'prediction' }) }));
    expect(prediction.ok && prediction.bundle.layers).toEqual(['prediction']);
    const truth = await loadBundle('b', memory(valid()));
    expect(truth.ok && truth.bundle.layers).toEqual(['truth']);
    expect(truth.ok && truth.bundle.pages[0].symbols[0].layer).toBe('truth');
  });

  it('formats odd JSON values in messages without failing', async () => {
    expect(await errorOf({ ...valid(), 'bundle.json': manifest({ format: { toString: 1 } }) })).toBe(
      'bundle.json: format is {"toString":1}, expected "scorista-bundle".',
    );
    expect(show('x'.repeat(100))).toHaveLength(40);
    expect(await withPage({ cells: [{ ...page().cells[0], id: { valueOf: 2 } }] })).toBe('pages/0001.json: cells[0].id must be non-empty text.');
  });

  it('refuses paths outside the bundle folder and paths listed twice', async () => {
    const entry = (image: string, labels = 'pages/0001.json') => ({ image, labels, width: 100, height: 200 });
    for (const bad of ['../secret.png', '/etc/x.png', 'C:/x.png', 'pages\\0001.png']) {
      expect(await errorOf({ ...valid(), 'bundle.json': manifest({ pages: [entry(bad)] }) })).toContain('inside the bundle folder');
    }
    const twice = manifest({ page_count_total: 2, pages: [entry('pages/0001.png'), entry('pages/0001.png', 'pages/0002.json')] });
    expect(await errorOf({ ...valid(), 'bundle.json': twice })).toBe('bundle.json: pages[1].image: "pages/0001.png" is listed twice.');
  });

  it('checks the page image header', async () => {
    expect(await errorOf({ ...valid(), 'pages/0001.png': '' })).toBe('pages/0001.png is not a PNG image.');
    expect(await errorOf({ ...valid(), 'pages/0001.png': 'GIF89a and more bytes than a header' })).toBe('pages/0001.png is not a PNG image.');
    expect(await errorOf({ ...valid(), 'pages/0001.png': png(100, 201) })).toBe(
      'pages/0001.png is 100 × 201 pixels; bundle.json says 100 × 200.',
    );
    expect(await errorOf({ ...valid(), 'pages/0001.png': png(100, 200, 8, 2) })).toBe('pages/0001.png must be an 8-bit greyscale PNG.');
    expect(await errorOf({ ...valid(), 'pages/0001.png': png(100, 200, 16, 0) })).toBe('pages/0001.png must be an 8-bit greyscale PNG.');
  });

  it('checks the page labels', async () => {
    expect(await withPage({ width: 99 })).toContain('differs from bundle.json');
    expect(await withPage({ staff_space: 0 })).toBe('pages/0001.json needs a positive "staff_space".');
    const symbol = { id: 's2', cls: 'stem', box: [0, 0, 1, 1], cell: 'nope', position: null, position_from_pitch: null };
    expect(await withPage({ symbols: [symbol] })).toBe('pages/0001.json: symbols[0].cell names a cell "nope" that is not on the page.');
    expect(await withPage({ symbols: [{ ...symbol, id: 'c1', cell: null }] })).toBe('pages/0001.json: id "c1" is used twice.');
    expect(await withPage({ symbols: [{ ...symbol, cell: null, box: [1, 2, 3] }] })).toBe('pages/0001.json: symbols[0].box must be four numbers.');
    expect(await withPage({ symbols: [{ ...symbol, cell: null, position: 3 }] })).toBe(
      'pages/0001.json: symbols[0]: only a notehead has a position; this is a "stem".',
    );
    const head = page().symbols[0];
    expect(await withPage({ symbols: [{ ...head, position: 1.5 }] })).toContain('must be whole numbers or null');
    const cell = page().cells[0];
    const withCell = (over: Record<string, unknown>) => withPage({ cells: [{ ...cell, ...over }], symbols: [] });
    expect(await withCell({ line_ys: [1, 2] })).toBe('pages/0001.json: cells[0].line_ys must be five numbers from top to bottom.');
    expect(await withCell({ line_ys: [10, 14, 12, 22, 26] })).toBe('pages/0001.json: cells[0].line_ys must be five numbers from top to bottom.');
    expect(await withCell({ bar: 4 })).toBe('pages/0001.json: cells[0].bar must be text.');
    expect(await withCell({ part: 0 })).toBe('pages/0001.json: cells[0].part must be a whole number from 1.');
    expect(await withCell({ system: 1 })).toContain('cells[0].system must be the index');
  });

  it('requires boxes in order and inside the page', async () => {
    const symbol = (box: number[]) => ({ ...page().symbols[0], box });
    for (const box of [[15, 12, 10, 16], [10, 16, 15, 12], [-1, 0, 5, 5], [0, 0, 101, 5], [0, 0, 5, 201]]) {
      expect(await withPage({ symbols: [symbol(box)] })).toContain('symbols[0].box');
    }
    const edge = await loadBundle('b', memory({ ...valid(), 'pages/0001.json': page({ symbols: [symbol([0, 0, 100, 200])] }) }));
    expect(edge.ok).toBe(true);
    expect(await withPage({ systems: [{ box: [0, 0, 100, 250] }] })).toContain('systems[0].box');
    expect(await withPage({ cells: [{ ...page().cells[0], box: [0, 10, 120, 26] }] })).toContain('cells[0].box');
  });
});

describe('bundle folders on disk', () => {
  const temp = mkdtempSync(path.join(tmpdir(), 'scorista-test-'));
  afterAll(() => rmSync(temp, { recursive: true, force: true }));

  /** Writes a valid one-page bundle and returns its folder. */
  function folder(name: string): string {
    const dir = path.join(temp, name);
    mkdirSync(path.join(dir, 'pages'), { recursive: true });
    writeFileSync(path.join(dir, 'bundle.json'), JSON.stringify(manifest()));
    writeFileSync(path.join(dir, 'pages', '0001.json'), JSON.stringify(page()));
    writeFileSync(path.join(dir, 'pages', '0001.png'), png(100, 200));
    return dir;
  }
  const errorIn = async (dir: string) => {
    const { result } = await loadFolder(dir, String);
    if (result.ok) throw new Error('expected an error');
    return result.error;
  };
  const outside = path.join(temp, 'outside');
  mkdirSync(outside);
  writeFileSync(path.join(outside, 'page.png'), png(100, 200));
  writeFileSync(path.join(outside, '0001.json'), JSON.stringify(page()));

  it('reads a bundle with a link that stays inside it, and serves real paths', async () => {
    const dir = folder('inside-link');
    rmSync(path.join(dir, 'pages', '0001.png'));
    writeFileSync(path.join(dir, 'pages', 'real.png'), png(100, 200));
    symlinkSync('real.png', path.join(dir, 'pages', '0001.png'));
    const { result, images } = await loadFolder(dir, String);
    expect(result.ok).toBe(true);
    expect(images[0]).toBe(path.join(dir, 'pages', 'real.png'));
  });

  it('refuses a file link that points outside the bundle', async () => {
    const dir = folder('image-link');
    rmSync(path.join(dir, 'pages', '0001.png'));
    symlinkSync(path.join(outside, 'page.png'), path.join(dir, 'pages', '0001.png'));
    expect(await errorIn(dir)).toBe('pages/0001.png leads outside the bundle folder.');
  });

  it('refuses a folder link that leads outside the bundle', async () => {
    const dir = folder('dir-link');
    rmSync(path.join(dir, 'pages'), { recursive: true });
    symlinkSync(outside, path.join(dir, 'pages'));
    expect(await errorIn(dir)).toBe('pages/0001.json leads outside the bundle folder.');
  });

  it('refuses a manifest link and a folder where a file belongs', async () => {
    const dir = folder('manifest-link');
    rmSync(path.join(dir, 'bundle.json'));
    writeFileSync(path.join(outside, 'bundle.json'), JSON.stringify(manifest()));
    symlinkSync(path.join(outside, 'bundle.json'), path.join(dir, 'bundle.json'));
    expect(await errorIn(dir)).toBe('bundle.json leads outside the bundle folder.');
    const dir2 = folder('image-dir');
    rmSync(path.join(dir2, 'pages', '0001.png'));
    mkdirSync(path.join(dir2, 'pages', '0001.png'));
    expect(await errorIn(dir2)).toBe('pages/0001.png is not a file.');
  });

  it('opens a bundle through a link to its folder', async () => {
    const dir = folder('linked-root');
    symlinkSync(dir, path.join(temp, 'root-link'));
    expect((await loadFolder(path.join(temp, 'root-link'), String)).result.ok).toBe(true);
  });

  it('says when a dropped path is not a folder', async () => {
    const { result } = await loadFolder(path.join(SAMPLE, 'bundle.json'), String);
    expect(result).toMatchObject({ ok: false, error: '“bundle.json” is not a folder.' });
    const missing = await loadFolder(path.join(SAMPLE, 'nothing-here'), String);
    expect(missing.result).toMatchObject({ ok: false, error: 'The folder does not exist.' });
  });
});

// ---- version 1

const v1Manifest = (over: Record<string, unknown> = {}) => {
  const { kind: _, pages, ...rest } = manifest({ version: 1 });
  return {
    ...rest,
    pages: (pages as object[]).map((p) => ({ ...p, reference: null })),
    layers: ['truth', 'prediction'],
    models: { reader: 'r', layout: 'l', score_min: 0.1 },
    truth_covers: ['staff', 'symbols'],
    ...over,
  };
};

const v1Page = (over: Record<string, unknown> = {}) => {
  const { symbols: _, ...rest } = page();
  return {
    ...rest,
    truth: [
      { id: 't1', cls: 'noteheadBlack', box: [10, 12, 15, 16], cell: 'c1', position: 2, position_from_pitch: null, match: 'p1', status: 'wrong-position' },
      { id: 't2', cls: 'stem', box: [20, 5, 21, 20], cell: 'c1', position: null, position_from_pitch: null, match: null, status: 'missed' },
    ],
    prediction: [
      { id: 'p1', cls: 'noteheadBlack', box: [10, 12, 15, 16], cell: 'c1', position: 3, score: 0.9, match: 't1', status: 'wrong-position' },
      { id: 'p2', cls: 'slur', box: [30, 5, 60, 10], cell: null, position: null, score: 0.2, match: null, status: 'extra' },
    ],
    layout_truth: [{ id: 'T1', cls: 'staff', box: [0, 10, 100, 26], score: null, match: 'L1', status: 'correct' }],
    layout_prediction: [
      { id: 'L1', cls: 'staff', box: [0, 10, 100, 26], score: 0.9, match: 'T1', status: 'correct' },
      { id: 'L2', cls: 'text_tempo', box: [0, 0, 30, 8], score: 0.5, match: null, status: 'not-comparable' },
    ],
    ...over,
  };
};

const v1 = (manifestOver = {}, pageOver = {}): Files =>
  ({ 'bundle.json': v1Manifest(manifestOver), 'pages/0001.json': v1Page(pageOver), 'pages/0001.png': png(100, 200) });

describe('bundle version 1', () => {
  it('reads both layers, scores, matches and statuses', async () => {
    const result = await loadBundle('b', memory(v1()));
    if (!result.ok) throw new Error(result.error);
    const b = result.bundle;
    expect([b.version, b.layers, b.models, b.truthCovers]).toEqual(
      [1, ['truth', 'prediction'], { reader: 'r', layout: 'l', scoreMin: 0.1 }, ['staff', 'symbols']],
    );
    expect(b.pages[0].layout.map((x) => [x.id, x.layer, x.score, x.status])).toEqual([
      ['T1', 'truth', null, 'correct'], ['L1', 'prediction', 0.9, 'correct'], ['L2', 'prediction', 0.5, 'not-comparable'],
    ]);
    expect(b.pages[0].reference).toBeNull();
    expect(b.pages[0].symbols.map((s) => [s.id, s.layer, s.score, s.match, s.status])).toEqual([
      ['t1', 'truth', null, 'p1', 'wrong-position'],
      ['t2', 'truth', null, null, 'missed'],
      ['p1', 'prediction', 0.9, 't1', 'wrong-position'],
      ['p2', 'prediction', 0.2, null, 'extra'],
    ]);
  });

  it('reads a page with predictions only', async () => {
    const prediction = v1Page().prediction.map((s) => ({ ...s, match: null, status: null }));
    const layout = v1Page().layout_prediction.map((s) => ({ ...s, match: null, status: null }));
    const pages = [{ image: 'pages/0001.png', labels: 'pages/0001.json', width: 100, height: 200, reference: 'pages/0001-reference.png' }];
    const files = v1({ layers: ['prediction'], truth_covers: null, pages }, { truth: null, prediction, layout_truth: null, layout_prediction: layout });
    const result = await loadBundle('b', memory({ ...files, 'pages/0001-reference.png': png(30, 40) }));
    if (!result.ok) throw new Error(result.error);
    expect(result.bundle.pages[0].symbols.length).toBe(2);
    expect(result.bundle.pages[0].reference).toBe('mem/pages/0001-reference.png');
    expect(await errorOf({ ...files, 'pages/0001-reference.png': png(30, 40, 8, 2) })).toContain('8-bit greyscale');
  });

  it('refuses what does not fit the layers', async () => {
    const err = (m = {}, p = {}) => errorOf(v1(m, p));
    expect(await err({ layers: ['prediction', 'truth'] })).toContain('in that order');
    expect(await err({ layers: ['truth'] })).toBe('pages/0001.json: "prediction" must be null.');
    expect(await err({ models: null })).toBe('bundle.json: models must be a JSON object.');
    expect(await err({}, { layout_truth: null })).toBe('pages/0001.json: "layout_truth" must be a list.');
    const [l1, l2] = v1Page().layout_prediction;
    expect(await err({}, { layout_prediction: [l1, { ...l2, cls: 'stave' }] })).toContain('is not a layout class');
    expect(await err({}, { layout_prediction: [{ ...l1, match: null }, l2] })).toContain('do not pair up');
    expect(await err({}, { truth: null })).toBe('pages/0001.json: "truth" must be a list.');
    const [p1, p2] = v1Page().prediction;
    expect(await err({}, { prediction: [{ ...p1, score: 2 }, p2] })).toContain('score must be a number from 0 to 1');
    expect(await err({}, { prediction: [{ ...p1, match: 't2' }, p2] })).toContain('do not pair up');
    expect(await err({}, { prediction: [p1, { ...p2, status: 'missed' }] })).toContain('is not a status this page can have');
    expect(await err({}, { prediction: [p1, { ...p2, position: 1 }] })).toContain('only a notehead has a position');
    expect(await err({}, { prediction: [p1, { ...p2, id: 't2' }] })).toBe('pages/0001.json: id "t2" is used twice.');
  });

  it('reads the DeepScoresV2 sample', async () => {
    const { result } = await loadFolder(fileURLToPath(new URL('../sample/deepscores-val', import.meta.url)), String);
    if (!result.ok) throw new Error(result.error);
    expect(result.bundle.layers).toEqual(['truth', 'prediction']);
    expect(result.bundle.pages.every((p) => p.symbols.some((s) => s.layer === 'prediction'))).toBe(true);
  });
});
