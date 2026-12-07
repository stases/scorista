// Real-model projects are read once by the job. Each test opens its own copy from Documents.
import { execFileSync } from 'node:child_process';
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { _electron, type ElectronApplication, type Locator, type Page } from 'playwright';
import { expect } from 'vitest';
import type { Op } from '../src/shared/editor';

const appDir = fileURLToPath(new URL('..', import.meta.url));
export const repo = path.resolve(appDir, '..');
const scratch = () => process.env.SCORISTA_ACCEPTANCE!;
type Log = { revision: number; transactions: { ops: Op[] }[] };

export class Walk {
  readonly dir = mkdtempSync(path.join(tmpdir(), 'editor-walk-'));
  private project = '';
  private documents = new Map<string, string>();
  private app?: ElectronApplication;
  win!: Page;
  count = 0;
  private clicks = 0;
  private characters = 0;
  readonly counts: Record<string, number[]> = {};
  start = 0;

  async open(name: string, others: string[] = []) {
    const library = path.join(this.dir, 'Scorista/documents');
    mkdirSync(library, { recursive: true });
    for (const [i, title] of [name, ...others].entries()) {
      const id = 'd' + String(i + 1).padStart(7, '0');
      const project = path.join(this.dir, 'Scorista/projects', id);
      cpSync(path.join(scratch(), title), project, { recursive: true });
      const pages = JSON.parse(readFileSync(path.join(project, 'project.json'), 'utf8')).pages.length;
      writeFileSync(path.join(library, id + '.json'), JSON.stringify({ name: title, pages, sources: [], created: new Date().toISOString() }));
      this.documents.set(title, project);
    }
    this.app = await _electron.launch({ cwd: appDir, args: [appDir, '--no-sandbox'], env: {
      ...process.env, XDG_CONFIG_HOME: this.dir, SCORISTA_MODELS: process.env.E2E_MODELS!,
    } });
    this.win = await this.app.firstWindow();
    this.win.setDefaultTimeout(15000);
    await this.choose(name);
    this.count = 0; // Each walk starts on the preview of the already-read score.
    this.start = performance.now();
  }
  async choose(name: string) {
    await this.click(this.win.getByRole('button').filter({ has: this.win.getByText(name, { exact: true }) }));
    this.project = this.documents.get(name)!;
    await this.btn('Review notes').waitFor();
  }

  async close() {
    try { await this.app?.close(); } finally { rmSync(this.dir, { recursive: true, force: true }); }
  }

  btn(name: string | RegExp) { return this.win.getByRole('button', { name, exact: typeof name === 'string' }); }
  async click(loc: Locator) { await loc.click(); this.count++; this.clicks++; }
  async button(name: string | RegExp) { await this.click(this.btn(name)); }
  async key(key: string) { await this.win.keyboard.press(key); this.count++; }
  async type(text: string) {
    await this.win.keyboard.type(text);
    this.characters += [...text].length;
    this.count += [...text].length;
  }
  async listen(key: 'p' | 'l' | 'Shift+p') {
    await this.key(key);
    const stop = this.btn(/Stop.*P$/);
    await stop.waitFor();
    await stop.waitFor({ state: 'hidden' });
    expect(await this.win.getByText(/No sound/).count()).toBe(0);
  }
  async measure(label: string, action: () => Promise<void>) {
    const before = this.count;
    const clicks = this.clicks, characters = this.characters;
    await action();
    (this.counts[label] ??= []).push(this.count - before);
    if (this.characters !== characters) console.log(JSON.stringify({
      action: label, inputs: this.count - before, clicks: this.clicks - clicks, characters: this.characters - characters,
    }));
  }
  async saved() { await this.win.getByText('Saved', { exact: true }).first().waitFor(); }
  log(): Log {
    const file = path.join(this.project, 'corrections.json');
    return existsSync(file) ? JSON.parse(readFileSync(file, 'utf8')) : { revision: 0, transactions: [] };
  }
  async changed(action: () => Promise<void>, kind?: Op['op']) {
    const revision = this.log().revision;
    await action();
    const error = this.win.locator('.rv-notice.fault, .instrument-error');
    await expect.poll(async () => (await error.isVisible()) ? await error.innerText() : this.log().revision,
      { timeout: 10000, message: kind ?? 'history step' }).toBe(revision + 1);
    if (kind) expect(this.log().transactions.at(-1)?.ops.map(op => op.op) ?? [], 'saved operation').toContain(kind);
    await this.saved();
  }
  async undo() {
    await this.changed(() => this.click(this.win.locator('header').getByRole('button', { name: 'Undo', exact: true })));
  }
  async review() { await this.button('Review notes'); await this.win.getByLabel('Enlarged staff').waitFor(); }
  event(n: number) { return this.win.getByRole('button', { name: /^Voice 1, (note|rest) \d+$/ }).nth(n); }

  // Point at the printed staff. The overview bracket surrounds its five lines by one space on each side.
  async scanPoint(position: number, x: 'end' | 'head' | 'start') {
    const cell = await this.win.locator('.rv-overview .selected').evaluate(el => {
      const { x, y, width, height } = (el as SVGGraphicsElement).getBBox();
      return { x, mid: y + height / 2, width, space: height / 6 };
    });
    const scan = this.win.getByLabel('Enlarged staff');
    const point = () => scan.evaluate((el, { cell, x, position }) => {
      const head = el.querySelector<SVGRectElement>('[data-note]')?.getBBox();
      const px = x === 'end' ? cell.x + cell.width - 0.4 * cell.space :
        x === 'head' && head ? head.x + head.width / 2 : cell.x + cell.space;
      const p = new DOMPoint(px, cell.mid - position * cell.space / 2).matrixTransform((el as SVGSVGElement).getScreenCTM()!);
      return { x: p.x, y: p.y, visible: el.contains(document.elementFromPoint(p.x, p.y)) };
    }, { cell, x, position });
    await scan.scrollIntoViewIfNeeded();
    let p = await point();
    if (!p.visible) {
      const frame = await this.win.locator('.rv-scan-window').boundingBox();
      if (!frame) throw Error('Enlarged staff is missing');
      await this.win.mouse.move(frame.x + frame.width / 2, frame.y + frame.height / 2);
      await this.win.mouse.wheel(p.x - frame.x - frame.width / 2, p.y - frame.y - frame.height / 2);
      this.count++;
      await expect.poll(async () => (await point()).visible).toBe(true);
      p = await point();
    }
    return p;
  }
  async insert(position: number, x: 'head' | 'end', value?: string) {
    await this.key('n');
    if (value) await this.key(value);
    const p = await this.scanPoint(position, x);
    const ghost = this.win.locator('.rv-scan .rv-ghost');
    await this.win.mouse.move(p.x, p.y);
    // Fitted lines can slope. Follow the pitch guide at the pointer until it shows the
    // requested height, just as on a ledger line without a printed notehead.
    const screenStep = await this.win.locator('.rv-overview .selected').evaluate(el => {
      const scan = document.querySelector<SVGSVGElement>('.rv-scan')!;
      return (el as SVGGraphicsElement).getBBox().height / 12 * scan.getScreenCTM()!.d;
    });
    for (let i = 0; i < 3; i++) {
      const actual = Number(await ghost.getAttribute('data-position'));
      if (actual === position) break;
      p.y += (actual - position) * screenStep;
      await this.win.mouse.move(p.x, p.y);
    }
    await ghost.waitFor();
    expect(await ghost.getAttribute('data-position')).toBe(String(position));
    expect(await ghost.getAttribute('data-chord')).toBe(String(x === 'head'));
    await this.win.mouse.click(p.x, p.y);
    this.count++;
  }

  async export() {
    const file = path.join(this.dir, 'export.musicxml');
    rmSync(file, { force: true });
    // Playwright cannot drive the OS save panel. Only its path selection is substituted.
    await this.app!.evaluate(({ dialog }, output) => {
      dialog.showSaveDialog = (async () => ({ canceled: false, filePath: output })) as typeof dialog.showSaveDialog;
    }, file);
    await this.button('Export…');
    const radio = this.win.getByRole('radio', { name: /MusicXML, uncompressed/ });
    // Round one has a review summary before the format sheet.
    const summary = this.win.locator('dialog[open]').getByRole('button', { name: 'Export', exact: true });
    await radio.or(summary).first().waitFor();
    if (!(await radio.isVisible())) await this.click(summary);
    await this.click(radio);
    await this.click(this.win.getByRole('dialog').getByRole('button', { name: /^Export(?:…)?$/ }));
    await this.win.getByRole('dialog').waitFor({ state: 'hidden' });
    return readFileSync(file);
  }
  scoreExport(name: string) {
    return JSON.parse(execFileSync(path.join(repo, '.venv/bin/python'), [
      path.join(repo, 'scripts/editor_v2/acceptance/compare.py'), name,
      path.join(this.dir, 'export.musicxml'),
    ], { encoding: 'utf8' }));
  }
  async compare(name: string, expected: number) {
    await this.export();
    const seconds = Number(((performance.now() - this.start) / 1000).toFixed(2));
    const result = this.scoreExport(name);
    console.log(JSON.stringify({ walk: name, seconds, inputs: this.count, frequentTarget: [3, 4], corrections: this.counts, ...result }));
    expect(result.bars).toMatchObject({ expected, got: expected, exact_notes: expected, moved: 0 });
    return result;
  }
}
