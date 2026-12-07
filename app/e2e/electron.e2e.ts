// The built app in Electron, end to end, against the stand-in engine (app/standin/engine.py: the engine with the
// fixture page for models): files in, pages, the two views, export, stopping, deleting, the engine dying, no engine
// left behind, and the scripted session of the smoke test. Needs `npm run build`, the repository's .venv and a display
// (on the cluster: Xvfb, ~/.cache/hadji-dev/withx); skipped without a display.

import { execFileSync, spawnSync } from 'node:child_process';
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { inflateRawSync } from 'node:zlib';
import { _electron as electron, type ElectronApplication, type Page } from 'playwright';
import { afterEach, beforeAll, describe, expect, it } from 'vitest';

const APP = fileURLToPath(new URL('..', import.meta.url));
const REPO = path.join(APP, '..');
const PYTHON = path.join(REPO, '.venv', 'bin', 'python');
const PAGE = path.join(REPO, 'tests', 'data', 'fixtures', 'trio', 'pages', '0001', 'page.png');
const ELECTRON = path.join(APP, 'node_modules', 'electron', 'dist', 'electron');

let files: string;
let app: ElectronApplication | null = null;
let win: Page;
let config: string;
let stderr = '';

const data = () => path.join(config, 'Scorista');
const engines = (): number[] => {
  const r = spawnSync('pgrep', ['-f', `engine.py --project-root ${data()}/projects`]);
  return r.stdout.toString().trim().split('\n').filter(Boolean).map(Number);
};
const alive = (pid: number) => {
  try {
    process.kill(pid, 0);
    return true;
  } catch {
    return false;
  }
};
const until = async (test: () => boolean | Promise<boolean>, ms = 20000) => {
  const end = Date.now() + ms;
  while (!(await test())) {
    if (Date.now() > end) throw new Error('timed out');
    await new Promise((r) => setTimeout(r, 100));
  }
};

beforeAll(() => {
  if (!existsSync(path.join(APP, 'dist-electron', 'main.cjs'))) throw new Error('run npm run build first');
  files = mkdtempSync(path.join(tmpdir(), 'scorista-files-'));
  execFileSync(PYTHON, ['-c', `
import pymupdf, sys
d = pymupdf.open()
for i in range(2):
    p = d.new_page(width=595, height=842)
    p.insert_image(p.rect, filename=sys.argv[1])
d.save(sys.argv[2])`, PAGE, path.join(files, 'Trio.pdf')]);
  for (let i = 1; i <= 4; i++) cpSync(PAGE, path.join(files, `Scan ${i}.png`));
  // A title page without music, the fixture page, and a page the stand-in's model fails on (1234 pixels wide).
  execFileSync(PYTHON, ['-c', `
import pymupdf, sys
from PIL import Image
Image.new('L', (1234, 1745), 255).save(sys.argv[3])
d = pymupdf.open()
t = d.new_page(width=595, height=842)
t.insert_text((180, 300), "String Trio", fontsize=28)
p = d.new_page(width=595, height=842)
p.insert_image(p.rect, filename=sys.argv[1])
q = d.new_page(width=595, height=842)
q.insert_image(q.rect, filename=sys.argv[3])
d.save(sys.argv[2])`, PAGE, path.join(files, 'With title.pdf'), path.join(files, 'blank.png')]);
  writeFileSync(path.join(files, 'notes.pdf'), 'these are not notes');
});

async function launch(env: Record<string, string> = {}, prepare?: (data: string) => void) {
  config = mkdtempSync(path.join(tmpdir(), 'scorista-app-'));
  prepare?.(data());
  app = await electron.launch({ args: [APP, '--no-sandbox'], cwd: APP, env: { ...process.env, XDG_CONFIG_HOME: config, ...env } as Record<string, string> });
  stderr = '';
  app.process().stderr?.on('data', (chunk: Buffer) => {
    stderr += chunk.toString();
  });
  win = await app.firstWindow();
  await win.waitForSelector('.drop');
  if (!prepare) await until(() => engines().length === 1);
}

afterEach(async () => {
  await app?.close().catch(() => {});
  app = null;
  // No window asked for anything outside the app.
  expect(stderr).not.toContain('blocked request');
});

/** Files dropped on the Dock icon (macOS sends them one `open-file` event each). */
const dock = (list: string[]) => app!.evaluate(({ app: a }, f) => f.forEach((x) => a.emit('open-file', { preventDefault() {} }, x)), list);
const thumbs = () => win.locator('.strip .thumb:not(.waiting)').count();
const reading = () => win.locator('.progress').count();

/** The MusicXML the engine's own code makes of a project folder. */
const engineXml = (folder: string) => execFileSync(PYTHON, ['-c', `
import sys
from pathlib import Path
from scorista.service.app import Service
from scorista.service.project import Project
sys.stdout.write(Service(Project(Path(sys.argv[1])), None).musicxml())`, folder], { cwd: REPO }).toString();

function unzipScore(file: string): string {
  const zip = readFileSync(file);
  const at = zip.indexOf('score.musicxml');
  const local = zip.lastIndexOf(Buffer.from([0x50, 0x4b, 0x03, 0x04]), at);
  const size = zip.readUInt32LE(local + 18);
  const start = local + 30 + zip.readUInt16LE(local + 26) + zip.readUInt16LE(local + 28);
  return inflateRawSync(zip.subarray(start, start + size)).toString('utf8');
}

describe.skipIf(!process.env.DISPLAY)('the app in Electron', () => {
  it('reads a PDF of two pages opened with Open…, shows both, switches views and exports the engine\'s MusicXML', async () => {
    await launch();
    await app!.evaluate(({ dialog }, f) => {
      dialog.showOpenDialog = (async () => ({ canceled: false, filePaths: [f] })) as typeof dialog.showOpenDialog;
    }, path.join(files, 'Trio.pdf'));
    await win.getByRole('button', { name: 'Open…' }).click();
    await win.waitForSelector('.progress');
    await until(async () => (await thumbs()) === 2 && (await reading()) === 0);
    expect(await win.locator('.toolbar .name').textContent()).toBe('Trio');
    await win.waitForSelector('.page.score svg');
    // Both systems of the page, three bars each, line up with the scan: a bar under the pointer is lit on both sides.
    expect(await win.locator('.page.score g.system').count()).toBe(2);
    const scan = (await win.locator('.page.scan').first().boundingBox())!;
    await win.mouse.move(scan.x + scan.width * 0.5, scan.y + scan.height * 0.12);
    await until(async () => (await win.locator('.page.score g.measure.hover').count()) === 1);
    await win.getByRole('button', { name: 'Page 2' }).click();
    await win.getByRole('button', { name: 'Boxes' }).click();
    await until(async () => (await win.locator('.pane .page.scan').count()) === 2);
    await win.getByRole('button', { name: 'Notes', exact: true }).click();
    await win.waitForSelector('.page.score svg');

    const out = mkdtempSync(path.join(tmpdir(), 'scorista-export-'));
    for (const [label, file] of [['MusicXML, uncompressed', 'Trio.musicxml'], ['MusicXML', 'Trio.mxl'], ['MIDI', 'Trio.mid'], ['PDF', 'Trio.pdf']]) {
      await app!.evaluate(({ dialog }, f) => {
        dialog.showSaveDialog = (async () => ({ canceled: false, filePath: f })) as typeof dialog.showSaveDialog;
      }, path.join(out, file));
      await win.getByRole('button', { name: 'Export…' }).first().click();
      await win.getByRole('radio', { name: new RegExp(`^${label} \\.`) }).click();
      await win.locator('.sheet .buttons').getByRole('button', { name: 'Export…' }).click();
      await win.waitForSelector('.sheet.export', { state: 'detached' });
      expect(existsSync(path.join(out, file))).toBe(true);
    }
    const doc = readdirSync(path.join(data(), 'documents'))[0].replace('.json', '');
    // The document is listed with its pages.
    await win.getByRole('button', { name: 'Documents' }).click();
    await expect(win.locator('.doc-row').textContent()).resolves.toContain('2 pages');
    // The engine's own code on the project, once the app (and its engine, which holds the project) has quit.
    await app!.close();
    app = null;
    const expected = engineXml(path.join(data(), 'projects', doc));
    expect(expected).toContain('<score-partwise');
    expect(readFileSync(path.join(out, 'Trio.musicxml'), 'utf8')).toBe(expected);
    expect(unzipScore(path.join(out, 'Trio.mxl'))).toBe(expected);
    expect(readFileSync(path.join(out, 'Trio.mid')).subarray(0, 4).toString()).toBe('MThd');
    expect(readFileSync(path.join(out, 'Trio.pdf')).subarray(0, 5).toString()).toBe('%PDF-');
  }, 120000);

  it('keeps a page without music and a page it could not read, and says so quietly', async () => {
    await launch();
    await dock([path.join(files, 'With title.pdf')]);
    await until(async () => (await thumbs()) === 3 && (await reading()) === 0);
    const lines = await win.locator('.strip .thumb .number').allTextContents();
    expect(lines.map((l) => l.trim())).toEqual(['1 · no music', '2', '3 · not read']);
    expect(await win.locator('.strip .skipped').textContent()).toBe('2 pages skipped');
    expect(await win.locator('.strip .thumb .number').nth(2).getAttribute('title')).toContain('1234 pixels wide');
    await win.getByRole('button', { name: 'Page 1' }).click();
    await win.waitForSelector('.pane-note:has-text("No music on this page")');
    await win.getByRole('button', { name: 'Page 3' }).click();
    await win.waitForSelector('.pane-note:has-text("This page could not be read")');
    expect(await win.locator('.pane-note').getAttribute('title')).toContain('1234 pixels wide');
    // The engine's words stay out of the view; the page with music is engraved as the only page of the score.
    expect(await win.locator('.panes').textContent()).not.toContain('RuntimeError');
    await win.getByRole('button', { name: 'Page 2' }).click();
    await win.waitForSelector('.page.score svg');
    expect(await win.locator('.page.score g.system').count()).toBe(2);
  }, 120000);

  it('stops a reading: the pages read so far stay, the rest are not read', async () => {
    await launch({ SCORISTA_STANDIN_DELAY: '1.5' });
    await dock([1, 2, 3, 4].map((i) => path.join(files, `Scan ${i}.png`)));
    await until(async () => (await thumbs()) >= 1);
    await win.getByRole('button', { name: 'Stop' }).click();
    await until(async () => (await reading()) === 0);
    const kept = await thumbs();
    expect(kept).toBeGreaterThanOrEqual(1);
    expect(kept).toBeLessThan(4);
    await new Promise((r) => setTimeout(r, 3000));
    expect(await thumbs()).toBe(kept);
    await win.getByRole('button', { name: 'Documents' }).click();
    await expect(win.locator('.doc-row').textContent()).resolves.toContain(`${kept} page`);
  }, 120000);

  it('deletes a document after asking in the window', async () => {
    await launch();
    await dock([path.join(files, 'Scan 1.png')]);
    await until(async () => (await thumbs()) === 1 && (await reading()) === 0);
    await win.getByRole('button', { name: 'Documents' }).click();
    const doc = readdirSync(path.join(data(), 'documents'))[0].replace('.json', '');
    await win.locator('.doc-row').hover();
    await win.getByRole('button', { name: 'Delete', exact: true }).click();
    await win.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click();
    expect(await win.locator('.doc-row').count()).toBe(1);
    await win.locator('.doc-row').hover();
    await win.getByRole('button', { name: 'Delete', exact: true }).click();
    await win.getByRole('dialog').getByRole('button', { name: 'Delete' }).click();
    await until(async () => (await win.locator('.doc-row').count()) === 0);
    expect(existsSync(path.join(data(), 'projects', doc))).toBe(false);
    expect(existsSync(path.join(data(), 'documents', `${doc}.json`))).toBe(false);
  }, 60000);

  it('says what cannot be read, in place', async () => {
    await launch();
    await dock([path.join(files, 'notes.pdf')]);
    await win.waitForSelector('.file-errors');
    expect(await win.locator('.file-errors').textContent()).toContain('notes.pdf cannot be read');
    await win.getByRole('button', { name: 'Documents' }).click();
    await expect(win.locator('.doc-row').textContent()).resolves.toContain('One file not read');
  }, 60000);

  it('starts the engine again when it dies while idle, and says so when it dies again', async () => {
    await launch();
    await dock([path.join(files, 'Scan 1.png')]);
    await until(async () => (await thumbs()) === 1 && (await reading()) === 0);
    const first = engines()[0];
    process.kill(first, 'SIGKILL');
    await until(() => engines().length === 1 && engines()[0] !== first);
    await win.getByRole('button', { name: 'Documents' }).click();
    await win.locator('.doc-row').click();
    await win.waitForSelector('.page.score svg');
    expect(await win.locator('.banner').count()).toBe(0);
    process.kill(engines()[0], 'SIGKILL');
    await win.waitForSelector('.banner');
    expect(await win.locator('.banner').textContent()).toContain('Reading stopped. Pages already read are kept.');
    expect(engines()).toEqual([]);
    await win.getByRole('button', { name: 'Restart' }).click();
    await win.waitForSelector('.banner', { state: 'detached' });
    expect(engines()).toHaveLength(1);
  }, 90000);

  it('goes on reading when the engine dies in the middle, and names the file it lost', async () => {
    await launch({ SCORISTA_STANDIN_DELAY: '1.5' });
    await dock([1, 2, 3].map((i) => path.join(files, `Scan ${i}.png`)));
    await until(async () => (await thumbs()) === 1);
    process.kill(engines()[0], 'SIGKILL');
    await until(async () => (await reading()) === 0, 60000);
    expect(await thumbs()).toBe(2);
    expect(await win.locator('.file-error').textContent()).toContain('Scan 2.png');
    expect(await win.locator('.file-error').textContent()).toContain('Reading stopped before this file was done.');
    expect(await win.locator('.banner').count()).toBe(0);
  }, 90000);

  it('keeps the engine\'s token out of the window', async () => {
    await launch();
    const environ = readFileSync(`/proc/${engines()[0]}/environ`, 'utf8').split('\0');
    const token = environ.find((v) => v.startsWith('SCORISTA_TOKEN='))!.slice('SCORISTA_TOKEN='.length);
    expect(token).toMatch(/^[0-9a-f]{48}$/);
    // Not on the engine's command line, not in anything the window holds or is given.
    expect(readFileSync(`/proc/${engines()[0]}/cmdline`, 'utf8')).not.toContain(token);
    const seen = await win.evaluate(async () => JSON.stringify({
      api: Object.keys(window.scorista), flow: Object.keys(window.scorista.flow ?? {}), state: await window.scorista.flow!.state(),
      about: await window.scorista.flow!.about(), page: document.documentElement.outerHTML, storage: { ...localStorage },
    }));
    expect(seen).not.toContain(token);
  }, 60000);

  it('stays open and says so when the engine cannot start', async () => {
    // The projects folder is a file: the engine cannot make its log there and stops at once.
    await launch({}, (dir) => {
      mkdirSync(dir, { recursive: true });
      writeFileSync(path.join(dir, 'projects'), '');
    });
    // Nothing is said until reading is asked for; then the file's screen and the notice say it.
    await new Promise((r) => setTimeout(r, 2000));
    expect(await win.locator('.banner').count()).toBe(0);
    await dock([path.join(files, 'Scan 1.png')]);
    await win.waitForSelector('.file-errors');
    expect(await win.locator('.file-errors').textContent()).toContain('Reading could not start.');
    expect(await win.locator('.banner').textContent()).toContain('Reading could not start.');
    expect(await win.getByRole('button', { name: 'Show log' }).count()).toBe(1);
    expect(await win.getByRole('button', { name: 'Open another…' }).count()).toBe(1);
    await new Promise((r) => setTimeout(r, 3000));
    expect(alive(app!.process().pid!)).toBe(true);
    expect(await win.locator('.banner').count()).toBe(1);
  }, 60000);

  it('leaves no engine behind: on quit, after a crash of the window, and when the app is killed', async () => {
    await launch();
    await app!.close();
    app = null;
    await until(() => engines().length === 0, 8000);

    await launch();
    const engine = engines()[0];
    await app!.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].webContents.forcefullyCrashRenderer());
    // The crashed window loads again (Playwright's page for it is gone; ask the main process).
    await until(() => app!.evaluate(({ BrowserWindow }) => {
      const w = BrowserWindow.getAllWindows()[0].webContents;
      return !w.isCrashed() && !w.isLoading() && w.executeJavaScript('!!document.querySelector(".drop")').catch(() => false);
    }).catch(() => false));
    expect(engines()).toEqual([engine]);

    const main = app!.process().pid!;
    process.kill(main, 'SIGKILL');
    await until(() => !alive(engine), 8000);
    app = null;
  }, 90000);

  it('runs the scripted session of the smoke test, and fails it plainly', () => {
    const dir = mkdtempSync(path.join(tmpdir(), 'scorista-smoke-'));
    const run = (open: string) => spawnSync(ELECTRON, [APP, '--no-sandbox', '--smoke-open', open, '--smoke-export', path.join(dir, 'out.musicxml'),
      '--smoke-screenshot', path.join(dir, 'shot.png')], { env: { ...process.env, XDG_CONFIG_HOME: dir }, timeout: 120000 });
    const ok = run(path.join(files, 'Trio.pdf'));
    expect(ok.status, ok.stderr.toString()).toBe(0);
    expect(readFileSync(path.join(dir, 'out.musicxml'), 'utf8')).toContain('<score-partwise');
    expect(statSync(path.join(dir, 'shot.png')).size).toBeGreaterThan(20000);
    const bad = run(path.join(files, 'notes.pdf'));
    expect(bad.status).not.toBe(0);
    expect(bad.stderr.toString()).toMatch(/^smoke: notes\.pdf: .+\n$/m);
    config = dir;
    expect(engines()).toEqual([]);
  }, 300000);
});
