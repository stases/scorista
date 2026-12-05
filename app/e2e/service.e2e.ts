// The editor against the real service in fake mode (docs/editor/service.md, "Fake mode"), when one runs: set
// SCORISTA_SERVICE to its address, on a fresh project folder, for example
//   python -m scorista.service --project <empty folder> --fake --port 18888
//   SCORISTA_SERVICE=http://127.0.0.1:18888 npm run e2e
// One test, since the service keeps its edits; it undoes them all at the end.

import type { AddressInfo } from 'node:net';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium, type Browser, type Page } from 'playwright';
import { createServer, type ViteDevServer } from 'vite';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import type { Mark, Symbols } from '../src/shared/stage';

const service = process.env.SCORISTA_SERVICE;
const APP = fileURLToPath(new URL('..', import.meta.url));
const FIXTURE = path.join(APP, '..', 'tests', 'data', 'fixtures', 'trio', 'pages', '0001');
const marks: Mark[] = (JSON.parse(readFileSync(path.join(FIXTURE, 'symbols.json'), 'utf8')) as Symbols).marks;

describe.runIf(service)('the editor against the service in fake mode', () => {
  let vite: ViteDevServer;
  let browser: Browser;
  let page: Page;
  const errors: string[] = [];

  beforeAll(async () => {
    vite = await createServer({ root: APP, configFile: path.join(APP, 'vite.config.ts'), server: { port: 0, host: '127.0.0.1' }, logLevel: 'error' });
    await vite.listen();
    browser = await chromium.launch();
    page = await browser.newPage({ viewport: { width: 1440, height: 900 }, acceptDownloads: true });
    page.on('pageerror', (e) => errors.push(e.stack ?? e.message));
    // A stage the service has not run answers 404, an export without the score code 501: expected, not errors.
    page.on('console', (m) => m.type() === 'error' && !/status of (404|501)/.test(m.text()) && errors.push(m.text()));
    const port = (vite.httpServer!.address() as AddressInfo).port;
    await page.goto(`http://127.0.0.1:${port}/web.html?service=${encodeURIComponent(service!)}`);
    await page.waitForSelector('.page.editing img');
  });

  afterAll(async () => {
    await browser?.close();
    await vite?.close();
  });

  const saved = async () => {
    await page.waitForFunction(() => document.querySelector('.status .spacer + span')?.textContent?.endsWith('Saved'));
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
  const calls = async () => ((await (await fetch(`${service}/history`)).json()).edits as { call: string }[]).map((e) => e.call);
  const centre = (m: Mark): [number, number] => [(m.box[0] + m.box[2]) / 2, (m.box[1] + m.box[3]) / 2];

  it('edits marks, a barline and a staff, accepts, is told why it cannot export yet, and undoes it all', async () => {
    expect(await page.locator('.sidebar .list-head', { hasText: 'Flags' }).textContent()).toContain('not checked');

    const head = marks.filter((m) => m.cls.startsWith('notehead.') && m.cell === 'c1').sort((a, b) => a.box[0] - b.box[0])[0];
    await click(...centre(head));
    await page.keyboard.press('ArrowDown');
    await saved();
    await page.waitForFunction(() => document.querySelector('.panel .stepper .value')?.textContent === '+1');

    await drag([1180.83, 259.57], [1100, 259.57]);
    await saved();

    await page.getByRole('button', { name: 'Zoom in' }).click();
    await click(1500, 238.32);
    await drag([1500, 238.32], [1500, 252.32]);
    await page.waitForFunction(() => document.querySelector('.status')?.textContent?.includes('Read again: one staff'));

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
      'PUT /pages/0001/symbols', 'PUT /pages/0001/layout', 'PUT /pages/0001/layout', 'PUT /pages/0001/symbols', 'POST /pages/0001/accept',
    ]);
    const stems = ((await (await fetch(`${service}/pages/0001/symbols`)).json()) as Symbols).marks.filter((m) => m.cls === 'stem' && m.by === 'person');
    expect(stems).toHaveLength(1);
    expect(stems[0].geometry?.kind).toBe('segments');

    await page.getByRole('button', { name: 'Export…' }).click();
    // 501 until the score code is merged: the service's reason is shown.
    await page.waitForSelector('.status .spacer + .flagged');

    for (let i = 0; i < 5; i++) {
      await page.keyboard.press('Control+z');
      await page.waitForTimeout(400);
    }
    await page.waitForFunction(() => !document.querySelector('.status')?.textContent?.includes('Saving'));
    expect(await calls()).toEqual([]);
    expect(errors).toEqual([]);
  });
});
