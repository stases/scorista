// The editor's main flows, end to end: the browser entry (Vite) in Chromium against the stand-in service. Each test
// starts from a fresh stand-in, so that edits of one test do not reach the next.

import { readFileSync } from 'node:fs';
import type { Server } from 'node:http';
import type { AddressInfo } from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium, type Browser, type Page } from 'playwright';
import { createServer, type ViteDevServer } from 'vite';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import { createStandin } from '../standin/standin';
import type { Mark, Symbols } from '../src/shared/stage';

const APP = fileURLToPath(new URL('..', import.meta.url));
const ROOT = path.join(APP, '..');
const FIXTURE = path.join(ROOT, 'tests', 'data', 'fixtures', 'trio');
const marks: Mark[] = (JSON.parse(readFileSync(path.join(FIXTURE, 'pages', '0001', 'symbols.json'), 'utf8')) as Symbols).marks;
const truth = JSON.parse(readFileSync(path.join(FIXTURE, 'pages', '0001', 'truth.json'), 'utf8')).marks as Record<string, { events: string[] }>;
const headOf = (note: string) => marks.find((m) => m.cls.startsWith('notehead.') && truth[m.id].events.includes(note))!;
const PAGE_WIDTH = 2480;

let vite: ViteDevServer;
let browser: Browser;
let standin: Server;
let page: Page;
let service: string;

beforeAll(async () => {
  vite = await createServer({ root: APP, configFile: path.join(APP, 'vite.config.ts'), server: { port: 0, host: '127.0.0.1' }, logLevel: 'error' });
  await vite.listen();
  browser = await chromium.launch();
});

afterAll(async () => {
  await browser?.close();
  await vite?.close();
});

/** Marks on the page of the next test (the fixture has 135). */
let padTo = 0;

beforeEach(async () => {
  standin = createStandin({ fixture: FIXTURE, readDelay: 300, marks: padTo });
  await new Promise<void>((resolve) => standin.listen(0, '127.0.0.1', resolve));
  service = `http://127.0.0.1:${(standin.address() as AddressInfo).port}`;
  page = await browser.newPage({ viewport: { width: 1440, height: 900 }, acceptDownloads: true });
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.stack ?? e.message));
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
  (page as Page & { errors: string[] }).errors = errors;
  const port = (vite.httpServer!.address() as AddressInfo).port;
  await page.goto(`http://127.0.0.1:${port}/web.html?service=${encodeURIComponent(service)}`);
  await page.waitForSelector('.page.editing img');
  await saved();
});

afterEach(async () => {
  expect((page as Page & { errors: string[] }).errors).toEqual([]);
  await page.close();
  await new Promise((resolve) => standin.close(resolve));
});

/** Waits until every change has reached the service and the window shows its state. */
async function saved() {
  await page.waitForFunction(() => document.querySelector('.status')?.textContent?.includes('Saved'));
  await page.waitForTimeout(100);
}

/** A point of the page in screen coordinates. */
async function at(x: number, y: number) {
  const box = (await page.locator('.page.editing').boundingBox())!;
  const k = box.width / PAGE_WIDTH;
  return { x: box.x + x * k, y: box.y + y * k };
}

async function clickPage(x: number, y: number) {
  const p = await at(x, y);
  await page.mouse.click(p.x, p.y);
}

async function dragPage(from: [number, number], to: [number, number]) {
  const a = await at(...from), b = await at(...to);
  await page.mouse.move(a.x, a.y);
  await page.mouse.down();
  await page.mouse.move((a.x + b.x) / 2, (a.y + b.y) / 2, { steps: 4 });
  await page.mouse.move(b.x, b.y, { steps: 4 });
  await page.mouse.up();
  await saved();
}

const centre = (m: Mark): [number, number] => [(m.box[0] + m.box[2]) / 2, (m.box[1] + m.box[3]) / 2];
const notes = () => page.locator('.list.notes .row').allTextContents();
const LOW = 'low score 0.41';
const SHORT = 'the bar lasts 1/2, its time signature 3/4';
const flags = () => page.locator('.sidebar .row.flag .what').allTextContents();
const json = async (p: string) => (await fetch(service + p)).json();

describe('the editor against the stand-in service', () => {
  it('shows the page, its flags, and the notes of the bar in focus', async () => {
    expect(await flags()).toEqual([LOW, SHORT]);
    expect(await notes()).toEqual(['D5 quarter', 'A5 eighth', 'A5 16th', 'B5 16th', 'C6 quarter']);
    await page.waitForSelector('.engraving svg');
  });

  it('moves a barline, and the bar’s notes change', async () => {
    await dragPage([1180.83, 259.57], [990, 259.57]);
    expect(await notes()).toEqual(['D5 quarter', 'A5 eighth', 'A5 16th', 'B5 16th']);
    const layout = await json('/pages/0001/layout');
    expect(layout.systems[0].barlines[1].crossings[0].x).toBeCloseTo(990, -1);
    const events = await json('/pages/0001/events');
    expect(events.cells.find((c: { cell: string }) => c.cell === 'c2').events[0].notes[0]).toMatchObject({ step: 'C', octave: 6 });
  });

  it('puts a notehead a step lower with the arrow key, and its flag goes', async () => {
    await page.locator('.sidebar .row.flag').first().click();
    await page.keyboard.press('ArrowDown');
    await saved();
    expect(await notes()).toEqual(['D5 quarter', 'G5 eighth', 'A5 16th', 'B5 16th', 'C6 quarter']);
    expect(await flags()).toEqual([SHORT]);
    expect(await page.locator('.panel .stepper .value').textContent()).toBe('+5');
  });

  it('deletes a symbol and adds one by drawing it', async () => {
    const d5 = headOf('n1');
    await clickPage(...centre(d5));
    await page.keyboard.press('Delete');
    await saved();
    expect(await notes()).toEqual(['A5 eighth', 'A5 16th', 'B5 16th', 'C6 quarter']);

    // The missing dot of the half note in bar 5, drawn with the symbol tool.
    const half = headOf('n35');
    await page.getByRole('button', { name: 'Symbol', exact: true }).click();
    const picker = page.locator('.tool-class input');
    await picker.click();
    await picker.fill('dot');
    await page.locator('.tool-class .choices .row', { hasText: /^dot$/ }).click();
    const [x, y] = [half.box[2] + 6, centre(half)[1]];
    await dragPage([x, y - 7], [x + 14, y + 7]);
    // Bar 1 now lacks its first quarter; bar 5 has its dot back.
    expect(await flags()).toEqual([SHORT, LOW]);
    await page.keyboard.press('Escape');
    await clickPage(...centre(half));
    expect(await notes()).toEqual(['D5 dotted half']);
  });

  it('undoes the last edit, and the one before, through the service', async () => {
    await clickPage(...centre(headOf('n1')));
    await page.keyboard.press('Delete');
    await saved();
    await clickPage(...centre(headOf('n3')));
    await page.keyboard.press('ArrowDown');
    await saved();
    expect(await notes()).toEqual(['A5 eighth', 'G5 16th', 'B5 16th', 'C6 quarter']);
    await page.keyboard.press('Control+z');
    await saved();
    await page.keyboard.press('Control+z');
    await saved();
    expect(await notes()).toEqual(['D5 quarter', 'A5 eighth', 'A5 16th', 'B5 16th', 'C6 quarter']);
    expect((await json('/history')).edits).toEqual([]);
    // Nothing left to undo, and no redo: the keys change nothing.
    await page.keyboard.press('Control+z');
    await page.keyboard.press('Control+Shift+z');
    await saved();
    expect(await notes()).toHaveLength(5);
  });

  it('accepts the page and exports MusicXML', async () => {
    await page.getByRole('button', { name: 'Accept page' }).click();
    await saved();
    expect(await page.locator('.pages .row[aria-pressed="true"] .muted').textContent()).toBe('accepted');
    const download = page.waitForEvent('download');
    await page.getByRole('button', { name: 'Export…' }).click();
    const file = await download;
    expect(file.suggestedFilename()).toBe('Trio fixture.musicxml');
    const xml = readFileSync(await file.path(), 'utf8');
    expect(xml).toContain('<score-partwise version="4.0">');
    expect(xml.match(/<measure /g)).toHaveLength(18);
  });

  it('reads a moved staff again, showing the job, and reads a staff again on request', async () => {
    await page.getByRole('button', { name: 'Zoom in' }).click();
    await clickPage(1500, 238.32);
    await dragPage([1500, 238.32], [1500, 250.32]);
    expect(await page.locator('.status').textContent()).toContain('Read again: one staff');
    expect((await json('/history')).edits.map((e: { call: string }) => e.call)).toEqual(['PUT /pages/0001/layout']);
    await page.getByRole('button', { name: 'Read again' }).click();
    await page.waitForFunction(() => document.querySelector('.status')?.textContent?.includes('reading staves'));
    await saved();
    expect((await json('/history')).edits).toHaveLength(2);
  });

  it('adds a page from a file, with its progress shown, and opens it', async () => {
    await page.locator('.sidebar input[type=file]').setInputFiles({
      name: 'scan.pdf', mimeType: 'application/pdf', buffer: readFileSync(path.join(FIXTURE, 'pages', '0001', 'page.png')),
    });
    await page.waitForSelector('.upload');
    await page.waitForSelector('.upload', { state: 'detached' });
    await saved();
    expect(await page.locator('.pages .row:not(.add)').allTextContents()).toEqual(['Page 1read2', 'Page 2read2']);
    expect(await page.locator('.pages .row[aria-pressed="true"]').textContent()).toContain('Page 2');
  });

  it('says when there is no service at the address, and takes another one', async () => {
    await page.locator('.sidebar .address').click();
    await page.locator('.sidebar .service input').fill('http://127.0.0.1:59999');
    await page.keyboard.press('Enter');
    await page.waitForSelector('.empty .message:has-text("No service")');
    expect(await page.locator('.empty .message').textContent()).toBe('No service at http://127.0.0.1:59999');
    const errors = (page as Page & { errors: string[] }).errors;
    errors.splice(0, errors.length, ...errors.filter((e) => !e.includes('ERR_CONNECTION_REFUSED')));
    await page.locator('.connect input').fill(service);
    await page.getByRole('button', { name: 'Connect' }).click();
    await page.waitForSelector('.page.editing img');
  });

  describe('a page of 2,000 marks', () => {
    beforeAll(() => {
      padTo = 2000;
    });
    afterAll(() => {
      padTo = 0;
    });

  it('pans and zooms a page of 2,000 marks without a DOM element per mark', async () => {
    expect(await page.locator('.status').textContent()).toContain('2000 marks');
    expect(await page.locator('.page.editing *').count()).toBeLessThan(10);
    await page.getByRole('button', { name: 'Zoom in' }).click();
    await page.getByRole('button', { name: 'Zoom in' }).click();
    // Time per scroll step, each followed by the canvas being drawn again.
    const ms = await page.evaluate(async () => {
      const desk = document.querySelector('.desk')!;
      const frame = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
      const t0 = performance.now();
      for (let i = 0; i < 40; i++) {
        desk.scrollBy(i % 2 ? -60 : 80, 40);
        await frame();
      }
      return (performance.now() - t0) / 40;
    });
    console.log(`2,000 marks: ${ms.toFixed(1)} ms per scroll step and redraw (two animation frames)`);
    expect(ms).toBeLessThan(100);
  });
  });
});
