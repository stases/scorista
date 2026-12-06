// The editor against the real service in fake mode (docs/editor/service.md, "Fake mode"), when one runs: set
// SCORISTA_SERVICE to its address, on a fresh project folder, with the development page's origin allowed, e.g.
//   python -m scorista.service --project <empty folder> --fake --port 18888 --allow-origin 'http://127.0.0.1:*'
//   SCORISTA_SERVICE=http://127.0.0.1:18888 npm run e2e
// One test, since the service keeps its edits; it undoes them at the end. The fake project starts with the fixture's
// ground-truth events, which carry no marks; reading every staff again first lets assembly and the checks run on the
// page, so that its flags and notes come from their code.

import type { AddressInfo } from 'node:net';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium, type Browser, type Page } from 'playwright';
import { createServer, type ViteDevServer } from 'vite';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import type { Mark, Symbols } from '../src/shared/stage';

const service = process.env.SCORISTA_SERVICE;
const shots = process.env.SCORISTA_SHOTS;
const APP = fileURLToPath(new URL('..', import.meta.url));
const FIXTURE = path.join(APP, '..', 'tests', 'data', 'fixtures', 'trio', 'pages', '0001');
const fixtureMarks: Mark[] = (JSON.parse(readFileSync(path.join(FIXTURE, 'symbols.json'), 'utf8')) as Symbols).marks;

const json = async (route: string, init?: RequestInit) => (await fetch(service + route, init)).json();
const calls = async () => ((await json('/history')).edits as { call: string }[]).map((e) => e.call);

/** Waits for a job of the service to finish. */
async function settle() {
  for (let i = 0; i < 200; i++) {
    if ((await json('/project')).job === null) return;
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error('the service kept a job running');
}

describe.runIf(service)('the editor against the service in fake mode', () => {
  let vite: ViteDevServer;
  let browser: Browser;
  let page: Page;
  const errors: string[] = [];

  beforeAll(async () => {
    await fetch(`${service}/pages/0001/reread`, { method: 'POST', body: '{}', headers: { 'content-type': 'application/json' } });
    await settle();
    vite = await createServer({ root: APP, configFile: path.join(APP, 'vite.config.ts'), server: { port: 0, host: '127.0.0.1' }, logLevel: 'error' });
    await vite.listen();
    browser = await chromium.launch();
  });

  afterAll(async () => {
    await browser?.close();
    await vite?.close();
  });

  const open = async (theme: 'light' | 'dark') => {
    page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, acceptDownloads: true });
    page.on('pageerror', (e) => errors.push(e.stack ?? e.message));
    // A stage the service has not run answers 404, an export without the score code 501: expected, not errors.
    page.on('console', (m) => m.type() === 'error' && !/status of (404|501)/.test(m.text()) && errors.push(m.text()));
    await page.addInitScript((t) => localStorage.setItem('scorista.theme', t), theme);
    const port = (vite.httpServer!.address() as AddressInfo).port;
    await page.goto(`http://127.0.0.1:${port}/web.html?service=${encodeURIComponent(service!)}`);
    await page.waitForSelector('.page.editing img');
    await page.waitForSelector('.engraving svg');
    await page.waitForTimeout(500);
  };
  const saved = async () => {
    await page.waitForFunction(() => /Saved/.test(document.querySelector('.status')?.textContent ?? ''), undefined, { timeout: 15000 });
    await page.waitForTimeout(150);
  };
  const at = async (x: number, y: number) => {
    const b = (await page.locator('.page.editing').boundingBox())!;
    return [b.x + (x * b.width) / 2480, b.y + (y * b.width) / 2480] as const;
  };
  const click = async (x: number, y: number) => page.mouse.click(...(await at(x, y)));
  const drag = async (from: [number, number], to: [number, number]) => {
    await page.mouse.move(...(await at(...from)));
    await page.mouse.down();
    await page.mouse.move(...(await at(...to)), { steps: 6 });
    await page.mouse.up();
  };
  const shot = async (name: string) => shots && page.screenshot({ path: `${shots}/${name}.png` });

  it('shows the checks’ flags and the assembled notes, edits, marks right, redoes, and undoes it all', async () => {
    for (const theme of ['dark', 'light'] as const) {
      await open(theme);
      const flags = await page.locator('.sidebar .row.flag').count();
      expect(flags).toBeGreaterThan(0);
      expect(await page.locator('.sidebar .row.flag .what').first().textContent()).toMatch(/^(Low score|Uncertain notehead|This bar lasts|Voice |Unused mark|Empty bar)/);
      // Assembled events carry staff positions; the panel gives them pitches.
      expect(await page.locator('.list.notes .row').allTextContents()).toEqual(['D5 quarter', 'G5 eighth', 'A5 16th', 'B5 16th', 'C6 quarter']);
      await shot(`main_${theme}`);
      if (theme === 'dark') await page.close();
    }
    // A flagged bar, zoomed in.
    for (let i = 0; i < 2; i++) await page.getByRole('button', { name: 'Zoom in' }).click();
    const flagged = page.locator('.sidebar .row.flag', { hasText: /Low score|Uncertain notehead/ }).first();
    await flagged.click();
    await page.waitForTimeout(800);
    await shot('flagged_bar_light');
    await page.locator('.panel').screenshot(shots ? { path: `${shots}/note_panel_light.png` } : {});

    // The cello's bar 2 changes from bass to tenor clef after its first note.
    await page.keyboard.press('Escape');
    const c8 = fixtureMarks.find((m) => m.cls === 'clef.c.change')!;
    await click((c8.box[0] + c8.box[2]) / 2 + 40, (c8.box[1] + c8.box[3]) / 2);
    await page.waitForTimeout(500);
    const cello = await page.locator('.list.notes .row').allTextContents();
    expect(cello[0]).toBe('G2 quarter');
    await shot('clef_change_light');

    // A notehead stepped down, and the flagged bar marked right.
    await page.keyboard.press('Escape');
    const head = fixtureMarks.filter((m) => m.cls.startsWith('notehead.') && m.cell === 'c1').sort((a, b) => a.box[0] - b.box[0])[0];
    await click((head.box[0] + head.box[2]) / 2, (head.box[1] + head.box[3]) / 2);
    await page.keyboard.press('ArrowDown');
    await saved();
    const before = await page.locator('.sidebar .row.flag').count();
    await page.locator('.sidebar .row.flag', { hasText: 'Bar' }).first().click();
    await page.keyboard.press('r');
    await saved();
    expect(await page.locator('.sidebar .row.flag').count()).toBeLessThan(before);

    // A moved staff waits to be read again, and is read when asked.
    await page.keyboard.press('Escape');
    await click(1500, 238.32);
    await drag([1500, 238.32], [1500, 252.32]);
    await saved();
    await page.waitForSelector('.reread');
    await shot('read_again_light');
    await page.locator('.reread').click();
    await page.waitForFunction(() => !document.querySelector('.reread'), undefined, { timeout: 20000 });
    await saved();

    // A stem drawn as a box goes without id and geometry; the service gives it both.
    await page.keyboard.press('Escape');
    await page.getByRole('button', { name: 'Symbol', exact: true }).click();
    const picker = page.locator('.tool-class input');
    await picker.click();
    await picker.fill('stem');
    await picker.press('Enter');
    await drag([700, 200], [703, 270]);
    await saved();
    await page.keyboard.press('Escape');

    await page.getByRole('button', { name: 'Accept page' }).click();
    await saved();
    expect(await calls()).toEqual([
      'POST /pages/0001/reread', 'PUT /pages/0001/symbols', 'POST /pages/0001/right', 'PUT /pages/0001/layout',
      'POST /pages/0001/reread', 'PUT /pages/0001/symbols', 'POST /pages/0001/accept',
    ]);
    const stems = ((await json('/pages/0001/symbols')) as Symbols).marks.filter((m) => m.cls === 'stem' && m.by === 'person');
    expect(stems).toHaveLength(1);
    expect(stems[0].geometry?.kind).toBe('segments');

    const download = page.waitForEvent('download');
    await page.getByRole('button', { name: 'Export…' }).click();
    expect((await download).suggestedFilename()).toMatch(/\.musicxml$/);

    // Undo one, redo it, then undo every edit of the editor's.
    await page.keyboard.press('Control+z');
    await saved();
    expect((await calls()).at(-1)).toBe('PUT /pages/0001/symbols');
    await page.keyboard.press('Control+Shift+z');
    await saved();
    expect((await calls()).at(-1)).toBe('POST /pages/0001/accept');
    for (let i = 0; i < 6; i++) {
      await page.keyboard.press('Control+z');
      await saved();
    }
    expect(await calls()).toEqual(['POST /pages/0001/reread']);
    expect(errors).toEqual([]);
  });
});
