// The simple flow in a browser: the browser entry (Vite) in Chromium against the flow's host of e2e/flow-host.ts (the
// main process's documents, readings and stand-in engine, over HTTP). Files are dropped on the page as a person drops
// them, with real File objects. Needs the repository's .venv for the stand-in engine.

import { execFileSync } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, readdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium, type Browser, type Page } from 'playwright';
import { createServer, type ViteDevServer } from 'vite';
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest';
import { startFlowHost, type FlowHost } from './flow-host';

const APP = fileURLToPath(new URL('..', import.meta.url));
const REPO = path.join(APP, '..');
const PYTHON = path.join(REPO, '.venv', 'bin', 'python');
const PAGE = path.join(REPO, 'tests', 'data', 'fixtures', 'trio', 'pages', '0001', 'page.png');

let vite: ViteDevServer;
let browser: Browser;
let host: FlowHost;
let page: Page;
let pdf: Buffer;
let errors: string[] = [];

beforeAll(async () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'scorista-files-'));
  execFileSync(PYTHON, ['-c', `
import pymupdf, sys
d = pymupdf.open()
for i in range(2):
    p = d.new_page(width=595, height=842)
    p.insert_image(p.rect, filename=sys.argv[1])
d.save(sys.argv[2])`, PAGE, path.join(dir, 'Trio.pdf')]);
  pdf = readFileSync(path.join(dir, 'Trio.pdf'));
  vite = await createServer({ root: APP, configFile: path.join(APP, 'vite.config.ts'), server: { port: 0, host: '127.0.0.1' }, logLevel: 'error' });
  await vite.listen();
  browser = await chromium.launch();
}, 120000);

afterAll(async () => {
  await browser?.close();
  await vite?.close();
});

afterEach(async () => {
  expect(errors).toEqual([]);
  await page?.close();
  await host?.close();
});

async function open() {
  host = await startFlowHost(REPO);
  page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  errors = [];
  page.on('pageerror', (e) => errors.push(e.stack ?? e.message));
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
  const port = (vite.httpServer!.address() as { port: number }).port;
  await page.goto(`http://127.0.0.1:${port}/web.html?host=${encodeURIComponent(host.address)}`);
  await page.waitForSelector('.drop');
}

/** Drops files on the window as the browser delivers a drop. */
async function drop(files: { name: string; bytes: Buffer; type: string }[]) {
  const transfer = await page.evaluateHandle((list) => {
    const dt = new DataTransfer();
    for (const f of list) dt.items.add(new File([Uint8Array.from(atob(f.data), (c) => c.charCodeAt(0))], f.name, { type: f.type }));
    return dt;
  }, files.map((f) => ({ name: f.name, type: f.type, data: f.bytes.toString('base64') })));
  await page.dispatchEvent('body', 'dragenter', { dataTransfer: transfer });
  await page.dispatchEvent('body', 'drop', { dataTransfer: transfer });
}

const until = async (test: () => Promise<boolean>, ms = 30000) => {
  const end = Date.now() + ms;
  while (!(await test())) {
    if (Date.now() > end) throw new Error('timed out');
    await new Promise((r) => setTimeout(r, 100));
  }
};
const thumbs = () => page.locator('.strip .thumb:not(.waiting)').count();

describe('the simple flow in a browser', () => {
  it('reads a dropped PDF of two pages, switches views, and exports the engine\'s MusicXML', async () => {
    await open();
    // A project saved before preview tinting already contains these reasons.
    await page.route(host.address + '/get', async (route) => {
      if (route.request().method() !== 'POST' || route.request().postDataJSON()[1] !== '/pages/0001/flags') {
        return route.continue();
      }
      const flags = ['repaired', 'no_head'].map((kind, i) => ({
        cell: 'c1', kind, marks: [], text: i ? 'Missing notehead.' : 'Read as triplets.',
      }));
      return route.fulfill({ json: { status: 200, type: 'application/json',
        body: Buffer.from(JSON.stringify({ flags })).toString('base64') } });
    });
    await drop([{ name: 'Trio.pdf', bytes: pdf, type: 'application/pdf' }]);
    await page.waitForSelector('.progress');
    await until(async () => (await thumbs()) === 2 && (await page.locator('.progress').count()) === 0);
    await page.waitForSelector('.page.score svg');
    expect(await page.locator('.page.score g.measure').count()).toBe(6);
    const scan = (await page.locator('.page.scan').first().boundingBox())!;
    const hoverFirstBar = async (side: number) => {
      const view = page.locator('.pane .page.scan').nth(side);
      const box = (await view.boundingBox())!;
      await page.mouse.move(box.x + box.width * 600 / 2480, box.y + box.height * 260 / 3507);
      await until(async () => (await view.getAttribute('title')) === 'Check this bar. Read as triplets.');
    };
    await hoverFirstBar(0);
    await page.mouse.move(scan.x + scan.width * 0.5, scan.y + scan.height * 0.12);
    await until(async () => (await page.locator('.page.score g.measure.hover').count()) === 1);
    // The engraved bar under the pointer lights the same bar on the scan.
    const measure = (await page.locator('.page.score g.measure').nth(4).boundingBox())!;
    await page.mouse.move(measure.x + measure.width / 2, measure.y + measure.height / 2);
    await until(async () => (await page.locator('.page.score g.measure.hover').count()) === 1);
    await page.getByRole('button', { name: 'Boxes' }).click();
    await until(async () => (await page.locator('.pane .page.scan').count()) === 2);
    await hoverFirstBar(1);
    await page.getByRole('button', { name: 'Notes' }).click();
    await page.getByRole('button', { name: 'Page 2' }).click();
    await page.waitForSelector('.page.score svg');

    await page.getByRole('button', { name: 'Export…' }).first().click();
    await page.getByRole('radio', { name: /^MusicXML, uncompressed/ }).click();
    await page.locator('.sheet .buttons').getByRole('button', { name: 'Export…' }).click();
    await page.waitForSelector('.sheet.export', { state: 'detached' });
    const doc = readdirSync(path.join(host.data, 'documents'))[0].replace('.json', '');
    // The engine's own code on the project, once the host's engine (which holds the project) has stopped.
    await host.engine.stop();
    const engine = execFileSync(PYTHON, ['-c', `
import sys
from pathlib import Path
from scorista.service.app import Service
from scorista.service.project import Project
sys.stdout.write(Service(Project(Path(sys.argv[1])), None).musicxml())`, path.join(host.data, 'projects', doc)], { cwd: REPO }).toString();
    expect(existsSync(path.join(host.exports, 'Trio.musicxml'))).toBe(true);
    expect(readFileSync(path.join(host.exports, 'Trio.musicxml'), 'utf8')).toBe(engine);
  }, 120000);

  it('refuses a file of another kind, in the window', async () => {
    await open();
    await drop([{ name: 'notes.txt', bytes: Buffer.from('not music'), type: 'text/plain' }]);
    await page.waitForSelector('.refused');
    expect(await page.locator('.refused').textContent()).toBe('Not a PDF or image: notes.txt');
    expect(await page.locator('.doc-row').count()).toBe(0);
  }, 60000);
});
