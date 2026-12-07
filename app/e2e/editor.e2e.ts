// The editor's main flows, end to end: the browser entry (Vite) in Chromium against the stand-in service. Each test
// starts from a fresh stand-in, so that edits of one test do not reach the next; a test that needs the stand-in to
// fail, wait or start otherwise opens it again with those options.

import { readFileSync } from 'node:fs';
import type { Server } from 'node:http';
import { once } from 'node:events';
import { connect, type AddressInfo } from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium, type Browser, type Page } from 'playwright';
import { createServer, type ViteDevServer } from 'vite';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import { createStandin, type StandinOptions } from '../standin/standin';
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
let standin: Server | null = null;
let page: Page;
let service: string;
let errors: string[] = [];

beforeAll(async () => {
  vite = await createServer({ root: APP, configFile: path.join(APP, 'vite.config.ts'), server: { port: 0, host: '127.0.0.1' }, logLevel: 'error' });
  await vite.listen();
  browser = await chromium.launch();
});

afterAll(async () => {
  await browser?.close();
  await vite?.close();
});

const appUrl = (address: string) => `http://127.0.0.1:${(vite.httpServer!.address() as AddressInfo).port}/web.html?service=${encodeURIComponent(address)}`;

async function startStandin(options: Partial<StandinOptions> = {}, port = 0) {
  standin = createStandin({ fixture: FIXTURE, readDelay: 300, ...options });
  await new Promise<void>((resolve) => standin!.listen(port, '127.0.0.1', resolve));
  service = `http://127.0.0.1:${(standin.address() as AddressInfo).port}`;
}

async function stopStandin() {
  const server = standin;
  standin = null;
  if (!server) return;
  await new Promise<void>((resolve, reject) => {
    server.close(err => err ? reject(err) : resolve());
    // Chromium can open a TCP connection before sending its first HTTP request.
    // close() alone waits for that socket, even when it closes idle keep-alives.
    server.closeAllConnections();
  });
}

/** A fresh stand-in with these options, and the editor opened on it. */
async function open(options: Partial<StandinOptions> = {}) {
  await page?.close();
  await stopStandin();
  await startStandin(options);
  page = await browser.newPage({ viewport: { width: 1440, height: 900 }, acceptDownloads: true });
  errors = [];
  page.on('pageerror', (e) => errors.push(e.stack ?? e.message));
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
  await page.goto(appUrl(service));
  if ((options.pages ?? 1) > 0) {
    await page.waitForSelector('.page.editing img');
    await saved();
  }
}

/** Failed requests that a test caused on purpose are not errors of the app. */
const expectFailedRequests = (pattern: RegExp) => {
  errors = errors.filter((e) => !(/Failed to load resource/.test(e) && pattern.test(e)));
};

beforeEach(() => open());

afterEach(async () => {
  try {
    expect(errors).toEqual([]);
  } finally {
    await page.close();
    await stopStandin();
  }
});

/** Waits until every change has reached the service and the window shows its state. */
async function saved() {
  await page.waitForFunction(() => /Saved/.test(document.querySelector('.status')?.textContent ?? ''));
  await page.waitForTimeout(100);
}

const status = async () => (await page.locator('.status').textContent()) ?? '';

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

async function dragPage(from: [number, number], to: [number, number], wait = true) {
  const a = await at(...from), b = await at(...to);
  await page.mouse.move(a.x, a.y);
  await page.mouse.down();
  await page.mouse.move((a.x + b.x) / 2, (a.y + b.y) / 2, { steps: 4 });
  await page.mouse.move(b.x, b.y, { steps: 4 });
  await page.mouse.up();
  if (wait) await saved();
}

const centre = (m: Mark): [number, number] => [(m.box[0] + m.box[2]) / 2, (m.box[1] + m.box[3]) / 2];
const notes = () => page.locator('.list.notes .row').allTextContents();
const LOW = 'Low score';
const SHORT = 'This bar lasts 2 beats. Expected 3 beats.';
const flags = () => page.locator('.sidebar .row.flag .what').allTextContents();
const json = async (p: string) => (await fetch(service + p)).json();
const calls = async () => ((await json('/history')).edits as { call: string }[]).map((e) => e.call);
const serviceMark = async (id: string) => ((await json('/pages/0001/symbols')) as Symbols).marks.find((m) => m.id === id);

describe('the editor against the stand-in service', () => {
  it('shows the page, its flags in a few words, and the notes of the bar in focus', async () => {
    expect(await flags()).toEqual([LOW, SHORT]);
    expect(await page.locator('.sidebar .row.flag .what').nth(1).getAttribute('title')).toBe('This bar lasts 2 beats. Expected 3 beats.');
    expect(await notes()).toEqual(['D5 quarter', 'A5 eighth', 'A5 16th', 'B5 16th', 'C6 quarter']);
    await page.waitForSelector('.engraving svg');
  });

  it('steps once per marked symbol even when two noteheads have the same sentence', async () => {
    const head1 = headOf('n1').id, head2 = headOf('n2').id;
    const stem = marks.find((m) => m.cell === 'c1' && m.cls === 'stem')!.id;
    const flag = (id: string, kind: string, text: string) => ({ cell: 'c1', kind, marks: [id], text });
    const findings = [flag(head1, 'low_score', 'Low score'), flag(head2, 'low_score', 'Low score'),
      flag(stem, 'unattached', 'Unused mark'), flag(stem, 'unused_note_mark', 'Check this stem.'),
      flag(head1, 'weak_notehead', 'Check this notehead.'), flag(head2, 'weak_notehead', 'Check this notehead.')];
    await page.route('**/pages/0001/flags', (route) => route.fulfill({ json: { page: '0001', flags: findings } }));
    await page.reload();
    await page.waitForSelector('.sidebar .row.flag');
    expect(await flags()).toEqual(['Uncertain notehead', 'Uncertain notehead', 'Unused stem or accidental']);
    const rows = page.locator('.sidebar .row.flag');
    for (const i of [0, 1, 2, 0]) {
      await page.getByRole('button', { name: 'Next flag' }).click();
      expect(await rows.evaluateAll((buttons) => buttons.map((b) => b.getAttribute('aria-pressed'))))
        .toEqual([0, 1, 2].map((j) => String(i === j)));
    }
    await page.getByRole('button', { name: 'Previous flag' }).click();
    expect(await rows.nth(2).getAttribute('aria-pressed')).toBe('true');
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
    await clickPage(...centre(headOf('n1')));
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

  it('undoes and redoes through the service', async () => {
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
    expect(await calls()).toEqual([]);
    await page.keyboard.press('Control+Shift+z');
    await saved();
    expect(await notes()).toEqual(['A5 eighth', 'A5 16th', 'B5 16th', 'C6 quarter']);
    expect(await calls()).toEqual(['PUT /pages/0001/symbols']);
  });

  it('marks a bar right, which takes its flags away, and takes that back', async () => {
    await page.locator('.sidebar .row.flag').nth(1).click();
    await page.keyboard.press('r');
    await saved();
    expect(await flags()).toEqual([LOW]);
    expect(await page.locator('.panel .section.flags .muted').textContent()).toBe('Marked right');
    await page.getByRole('button', { name: 'Unmark' }).click();
    await saved();
    expect(await flags()).toEqual([LOW, SHORT]);
  });

  it('accepts the page and exports MusicXML under a safe file name', async () => {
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

  it('marks a moved staff to be read again, reads it on request, and reads at once when asked to', async () => {
    await page.getByRole('button', { name: 'Zoom in' }).click();
    await clickPage(1500, 238.32);
    await dragPage([1500, 238.32], [1500, 250.32]);
    await page.waitForSelector('.reread');
    expect((await json('/project')).pages[0].stale_staves).toEqual(['st1']);
    await page.locator('.reread').click();
    await page.waitForFunction(() => document.querySelector('.status')?.textContent?.includes('reading staves'));
    await saved();
    expect(await page.locator('.reread').count()).toBe(0);
    expect(await calls()).toEqual(['PUT /pages/0001/layout', 'POST /pages/0001/reread']);
    await page.getByText('Read again automatically').click();
    await clickPage(1500, 250.32);
    await dragPage([1500, 250.32], [1500, 262.32]);
    expect(await status()).toContain('Read again: one staff');
    expect(await page.locator('.reread').count()).toBe(0);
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

  it('imports the first page of a new project', async () => {
    await open({ pages: 0 });
    await page.waitForSelector('.empty .message:has-text("No pages")');
    await page.locator('.sidebar input[type=file]').setInputFiles({
      name: 'scan.png', mimeType: 'image/png', buffer: readFileSync(path.join(FIXTURE, 'pages', '0001', 'page.png')),
    });
    await page.waitForSelector('.page.editing img');
    await saved();
    expect(await page.locator('.pages .row:not(.add)').allTextContents()).toEqual(['Page 1read2']);
  });

  it('says when there is no service, and Connect tries again, also at the same address', async () => {
    const port = (standin!.address() as AddressInfo).port;
    // Exercise that shutdown path on every run, independent of Chromium's socket pool.
    const spare = connect(port, '127.0.0.1');
    try {
      await once(spare, 'connect');
      await stopStandin();
    } finally {
      spare.destroy();
    }
    await page.goto(appUrl(`http://127.0.0.1:${port}`));
    await page.waitForSelector('.empty .message:has-text("No service")');
    await startStandin({}, port);
    await page.getByRole('button', { name: 'Connect' }).click();
    await page.waitForSelector('.page.editing img');
    expectFailedRequests(/ERR_CONNECTION_REFUSED/);
  });

  it('shows no save that failed: refused writes and the ones queued after them are not sent, the page comes back', async () => {
    let refused = 0;
    await open({ fault: (call) => (call === 'PUT /pages/0001/symbols' && refused++ === 0 ? 409 : null) });
    const head = headOf('n1');
    // The test promises a queued second write. Hold the first until both key events
    // have run, or a fast 409 and reload can finish before the second key reaches the page.
    let release!: () => void;
    const queued = new Promise<void>(resolve => { release = resolve; });
    await page.route('**/pages/0001/symbols', async route => {
      if (route.request().method() === 'PUT') await queued;
      await route.continue();
    });
    try {
      await clickPage(...centre(head));
      await page.keyboard.press('ArrowRight');
      await page.keyboard.press('ArrowRight');
    } finally {
      release();
    }
    await page.waitForFunction(() => document.querySelector('.status')?.textContent?.includes('not saved'));
    // The error hides "Saving" immediately. Reload disappears when reconciliation finishes.
    await page.getByRole('button', { name: 'Reload', exact: true }).waitFor({ state: 'hidden' });
    expect(await status()).not.toContain('Saved');
    expect(await calls()).toEqual([]);
    expect((await serviceMark(head.id))!.box).toEqual(head.box);
    expect(refused).toBe(1);
    // The window shows the service's page again, and the next edit is saved.
    await page.keyboard.press('ArrowRight');
    await saved();
    expect((await serviceMark(head.id))!.box[0]).toBeCloseTo(head.box[0] + 1, 5);
    expectFailedRequests(/409/);
  });

  it('shows no save that failed: a dropped connection is an error until the page is loaded again', async () => {
    // The browser sends a PUT again on a fresh connection when one drops, so the stand-in drops it until told not to.
    let dropping = true;
    await open({ fault: (call) => (call === 'PUT /pages/0001/symbols' && dropping ? 'drop' : null) });
    await clickPage(...centre(headOf('n1')));
    await page.keyboard.press('Delete');
    await page.waitForFunction(() => document.querySelector('.status')?.textContent?.includes('not saved'));
    // The error hides "Saving" immediately. Reload disappears when reconciliation finishes.
    await page.getByRole('button', { name: 'Reload', exact: true }).waitFor({ state: 'hidden' });
    expect(await status()).not.toContain('Saved');
    expect(await status()).toContain('135 marks');
    expect(((await json('/pages/0001/symbols')) as Symbols).marks).toHaveLength(135);
    dropping = false;
    await clickPage(...centre(headOf('n1')));
    await page.keyboard.press('Delete');
    await saved();
    expect(await status()).toContain('134 marks');
    expectFailedRequests(/./);
  });

  it('waits for a job that holds the page, then loads the page again, and says the edit was not saved', async () => {
    await open({ readDelay: 1500 });
    await fetch(`${service}/pages/0001/reread`, { method: 'POST', body: '{"staves": ["st2"]}', headers: { 'content-type': 'application/json' } });
    await clickPage(...centre(headOf('n1')));
    await page.keyboard.press('ArrowRight');
    await page.waitForFunction(() => document.querySelector('.status')?.textContent?.includes('being read'));
    await page.waitForFunction(() => !document.querySelector('.status .job'), undefined, { timeout: 10000 });
    expect(await calls()).toEqual(['POST /pages/0001/reread']);
    expect(await status()).toContain('not saved');
    expectFailedRequests(/409/);
  });

  it('stops waiting for a job when asked', async () => {
    await open({ readDelay: 20000 });
    await clickPage(1500, 238.32);
    await page.getByRole('button', { name: 'Read again', exact: true }).click();
    await page.getByRole('button', { name: 'Stop waiting' }).click();
    await page.waitForFunction(() => document.querySelector('.status')?.textContent?.includes('Stopped waiting for: read 1 staves again'));
  });

  it('installs no image of a page that is no longer shown', async () => {
    await open({ pages: 2, images: { '0002': path.join(APP, 'sample', 'deepscores-val', 'pages', '0001.png') }, imageDelay: (p) => (p === '0002' ? 1500 : 0) });
    await page.locator('.pages .row', { hasText: 'Page 2' }).click();
    await page.waitForFunction(() => document.querySelector('.pages .row[aria-pressed="true"]')?.textContent?.includes('Page 2'));
    await page.locator('.pages .row', { hasText: 'Page 1' }).click();
    await page.waitForTimeout(2500);
    expect(await page.locator('.pages .row[aria-pressed="true"]').textContent()).toContain('Page 1');
    expect(await page.locator('.page.editing img').evaluate((img: HTMLImageElement) => img.naturalWidth)).toBe(2480);
  });

  it('leaves the keys to a text field: no delete, flag step or undo while typing', async () => {
    await clickPage(...centre(headOf('n1')));
    await page.keyboard.press('ArrowRight');
    await saved();
    const field = page.locator('.panel .picker input');
    await field.click();
    await field.fill('stem');
    for (const key of ['Delete', 'f', 'Control+z', 'Tab']) await field.press(key);
    // Keys and menu commands that reach the window while the field has the keyboard (as Electron's menu sends them).
    await field.focus();
    await page.evaluate(() => {
      for (const init of [{ key: 'Delete' }, { key: 'f' }, { key: 'z', ctrlKey: true }, { key: 'Enter', ctrlKey: true }]) {
        window.dispatchEvent(new KeyboardEvent('keydown', init));
      }
    });
    await page.waitForTimeout(300);
    expect(await calls()).toEqual(['PUT /pages/0001/symbols']);
    expect(await notes()).toHaveLength(5);
  });

  it('keeps a class list open while the keyboard moves into it, and picks from it', async () => {
    await clickPage(...centre(headOf('n1')));
    const field = page.locator('.panel .picker input');
    await field.click();
    await field.fill('notehead.half');
    await page.keyboard.press('Tab');
    await page.waitForTimeout(300);
    expect(await page.evaluate(() => document.activeElement?.textContent)).toBe('notehead.half');
    await page.keyboard.press('Enter');
    await saved();
    expect((await serviceMark(headOf('n1').id))!.cls).toBe('notehead.half');
  });

  it('selects the marks of a bar with Tab and resizes with Alt and the arrows', async () => {
    await page.keyboard.press('Tab');
    const selected = await page.locator('.panel .section .picker input').inputValue();
    expect(selected).toBe('clef.g');
    await page.keyboard.press('Alt+ArrowRight');
    await saved();
    expect(await calls()).toEqual(['PUT /pages/0001/symbols']);
  });

  describe('a page of 2,000 marks', () => {
    it('pans and zooms a page of 2,000 marks without a DOM element per mark', async () => {
      await open({ marks: 2000 });
      expect(await status()).toContain('2000 marks');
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
