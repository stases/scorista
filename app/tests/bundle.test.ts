import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { loadFolder } from '../src/main/folder';
import { loadBundle, type LoadResult } from '../src/shared/bundle';

const SAMPLE = fileURLToPath(new URL('../sample/haydn-op64-6', import.meta.url));

/** A bundle held in memory: file path to content, null content for a file that exists but is not text. */
function memory(files: Record<string, unknown>) {
  return {
    text: async (p: string) => (p in files ? (typeof files[p] === 'string' ? (files[p] as string) : JSON.stringify(files[p])) : null),
    exists: async (p: string) => p in files,
    imageUrl: (p: string) => `mem/${p}`,
  };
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

async function errorOf(files: Record<string, unknown>): Promise<string> {
  const result: LoadResult = await loadBundle('b', memory(files));
  if (result.ok) throw new Error('expected an error');
  return result.error;
}

const valid = () => ({ 'bundle.json': manifest(), 'pages/0001.json': page(), 'pages/0001.png': '' });

describe('bundle loading', () => {
  it('reads the sample bundle from disk', async () => {
    const { result, images } = await loadFolder(SAMPLE, (i) => `x://${i}`);
    expect(result.ok).toBe(true);
    if (!result.ok) return;
    expect(result.bundle.pages).toHaveLength(3);
    expect(result.bundle.pages[0].image).toBe('x://0');
    expect(images[2]).toBe(path.join(SAMPLE, 'pages', '0003.png'));
    expect(result.bundle.pages[0].cells[0].partName).toBe('Violin 1');
  });

  it('reads a minimal bundle and converts field names', async () => {
    const result = await loadBundle('b', memory(valid()));
    expect(result.ok && result.bundle.pages[0].symbols[0].positionFromPitch).toBe(2);
    expect(result.ok && result.bundle.pages[0].image).toBe('mem/pages/0001.png');
  });

  it('says what is missing', async () => {
    expect(await errorOf({})).toBe('bundle.json is missing.');
    const { 'pages/0001.json': _, ...noLabels } = valid();
    expect(await errorOf(noLabels)).toBe('pages/0001.json is missing.');
    const { 'pages/0001.png': __, ...noImage } = valid();
    expect(await errorOf(noImage)).toBe('pages/0001.png is missing.');
    expect(await errorOf({ ...valid(), 'bundle.json': manifest({ pages: [] }) })).toBe('bundle.json lists no pages.');
    expect(await errorOf({ ...valid(), 'pages/0001.json': page({ cells: undefined }) })).toBe('pages/0001.json has no "cells" field.');
  });

  it('checks format and version', async () => {
    expect(await errorOf({ ...valid(), 'bundle.json': manifest({ format: undefined }) })).toBe('bundle.json has no "format" field.');
    expect(await errorOf({ ...valid(), 'bundle.json': manifest({ format: 'other' }) })).toContain('format is "other"');
    expect(await errorOf({ ...valid(), 'bundle.json': manifest({ version: undefined }) })).toBe('bundle.json has no "version" field.');
    expect(await errorOf({ ...valid(), 'bundle.json': manifest({ version: 1 }) })).toBe(
      'Bundle version 1 is not supported. This app reads version 0.',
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
    expect(await errorOf({ ...valid(), 'pages/0001.json': page({ symbols: [head] }) })).toBe(
      'pages/0001.json: symbols[0] has no "position" field.',
    );
    const prediction = await loadBundle('b', memory({ ...valid(), 'bundle.json': manifest({ kind: 'prediction' }) }));
    expect(prediction.ok && prediction.bundle.kind).toBe('prediction');
  });

  it('refuses paths outside the bundle folder', async () => {
    const pages = [{ image: '../secret.png', labels: 'pages/0001.json', width: 100, height: 200 }];
    expect(await errorOf({ ...valid(), 'bundle.json': manifest({ pages }) })).toContain('inside the bundle folder');
    const absolute = [{ image: '/etc/x.png', labels: 'pages/0001.json', width: 100, height: 200 }];
    expect(await errorOf({ ...valid(), 'bundle.json': manifest({ pages: absolute }) })).toContain('inside the bundle folder');
  });

  it('checks the page labels', async () => {
    const withPage = (over: Record<string, unknown>) => errorOf({ ...valid(), 'pages/0001.json': page(over) });
    expect(await withPage({ width: 99 })).toContain('differs from bundle.json');
    expect(await withPage({ staff_space: 0 })).toBe('pages/0001.json needs a positive "staff_space".');
    const symbol = { id: 's2', cls: 'stem', box: [0, 0, 1, 1], cell: 'nope', position: null, position_from_pitch: null };
    expect(await withPage({ symbols: [symbol] })).toContain('names a cell "nope"');
    const twice = { ...symbol, id: 'c1', cell: null };
    expect(await withPage({ symbols: [twice] })).toBe('pages/0001.json: id "c1" is used twice.');
    expect(await withPage({ symbols: [{ ...symbol, cell: null, box: [1, 2, 3] }] })).toBe('pages/0001.json: symbols[0].box must be four numbers.');
    const cell = page().cells[0];
    expect(await withPage({ cells: [{ ...cell, line_ys: [1, 2] }], symbols: [] })).toBe('pages/0001.json: cells[0].line_ys must be five numbers.');
    expect(await withPage({ cells: [{ ...cell, bar: 4 }], symbols: [] })).toBe('pages/0001.json: cells[0].bar must be text.');
    expect(await withPage({ cells: [{ ...cell, system: 1 }], symbols: [] })).toContain('cells[0].system must be the index');
    expect(await withPage({ symbols: [{ ...page().symbols[0], position: 1.5 }] })).toContain('must be whole numbers or null');
  });

  it('says when a dropped path is not a folder', async () => {
    const { result } = await loadFolder(path.join(SAMPLE, 'bundle.json'), String);
    expect(result).toMatchObject({ ok: false, error: '“bundle.json” is not a folder.' });
    const missing = await loadFolder(path.join(SAMPLE, 'nothing-here'), String);
    expect(missing.result).toMatchObject({ ok: false, error: 'The folder does not exist.' });
  });
});
