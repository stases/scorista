import { fileURLToPath } from 'node:url';
import { chromium, type Browser, type Page } from 'playwright';
import { createServer, type ViteDevServer } from 'vite';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import type { StandinEditor } from '../standin/editor/client';

describe.skipIf(!process.env.DISPLAY && process.platform === 'linux')('notes window gestures', () => {
  let vite: ViteDevServer, browser: Browser, page: Page;
  beforeAll(async () => {
    vite = await createServer({
      root: fileURLToPath(new URL('../', import.meta.url)),
      cacheDir: '.cache/review-window',
      server: { host: '127.0.0.1', port: 0 },
      logLevel: 'error',
    });
    await vite.listen();
    browser = await chromium.launch();
  }, 60000);
  beforeEach(async () => {
    page = await browser.newPage({ viewport: { width: 1100, height: 700 } });
    await page.goto(vite.resolvedUrls!.local[0] + 'standin/editor/index.html');
    await page.locator('.rv-verovio g.staff').first().waitFor();
  }, 60000);
  afterEach(async () => {
    await page?.close();
  });
  afterAll(async () => {
    await browser?.close();
    await vite?.close();
  });
  const commands = () =>
    page.evaluate(() => (window as unknown as { reviewFixture: { client: StandinEditor } }).reviewFixture.client.sent);
  const surface = () => page.getByLabel('Score surface');
  it('cancels a mark drag on Escape and commits one translated box on release', async () => {
    await page.getByRole('button', { name: 'Show marks' }).click();
    expect(await page.getByLabel('Musical sign').count()).toBe(0);
    const mark = page.locator('.rv-mark[data-mark]').first();
    await mark.click();
    const id = await mark.getAttribute('data-mark');
    const before = await mark.evaluate((el) => {
      const { x, y, width, height } = (el as SVGGraphicsElement).getBBox();
      return { x, y, width, height };
    });
    const box = (await mark.boundingBox())!;
    const start = () => page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    for (const cancel of [true, false]) {
      await start();
      await page.mouse.down();
      await page.mouse.move(box.x + box.width / 2 + 11, box.y + box.height / 2 - 4, { steps: 4 });
      expect(await commands()).toEqual([]);
      if (cancel) await page.keyboard.press('Escape');
      await page.mouse.up();
      if (cancel) expect(await commands()).toEqual([]);
    }
    await expect.poll(async () => (await commands()).length).toBe(1);
    const ops = (await commands())[0].ops;
    expect(ops).toHaveLength(1);
    expect(ops[0]).toMatchObject({ op: 'mark.move', target: id });
    if (ops[0].op !== 'mark.move') throw Error('Expected the translated box');
    const [left, top, right, bottom] = ops[0].value.box;
    expect(left).toBeGreaterThan(before.x);
    expect(top).toBeLessThan(before.y);
    expect(right - left).toBeCloseTo(before.width);
    expect(bottom - top).toBeCloseTo(before.height);
  });
  it('keeps the card, scan and reading still on Add note and on Space', async () => {
    const bounds = () =>
      page.evaluate(() =>
        ['.rv-card', '.rv-scan-window', '.rv-reading'].map((sel) => {
          const { x, y, width, height } = document.querySelector(sel)!.getBoundingClientRect();
          return [x, y, width, height];
        }),
      );
    const before = await bounds();
    await surface().press('n');
    expect(await bounds()).toEqual(before);
    await surface().press('Escape');
    await surface().focus();
    await page.keyboard.down('Space');
    expect(await bounds()).toEqual(before);
    expect(await page.locator('.rv-scan [data-note]').count()).toBe(0);
    expect(await page.locator('.rv-verovio g.staff').count()).toBeGreaterThan(0);
    await page.keyboard.up('Space');
  });
  it('keeps the staff, extreme ghost pitches and their rhythm chips aligned', async () => {
    const paper = page.locator('.rv-engraved');
    const scanChip = page.locator('.rv-scan .rv-ghost-chip');
    const readingChip = paper.locator('.rv-ghost-chip');
    const bounds = (await paper.boundingBox())!;
    const staff = await paper.locator('g.staff').first().evaluate((el) =>
      [...el.querySelectorAll(':scope > path')].map((p) => p.getBoundingClientRect().top));
    const space = (staff[4] - staff[0]) / 4;
    expect(space).toBeCloseTo(bounds.height / 21, 1);
    expect(staff[2]).toBeCloseTo(bounds.y + bounds.height / 2, 0);
    const centers = await paper.locator('g[data-key] .notehead').evaluateAll((els) =>
      els.map((el) => { const r = el.getBoundingClientRect(); return r.x + r.width / 2; }));
    const chips = await page.locator('.rv-rhythm button').evaluateAll((els) =>
      els.map((el) => { const r = el.getBoundingClientRect(); return r.x + r.width / 2; }));
    expect(centers.length).toBeGreaterThan(1);
    centers.forEach((x, i) => {
      expect(chips[i]).toBeCloseTo(x, 0);
      if (i) expect(x - centers[i - 1]).toBeGreaterThanOrEqual(40);
    });
    await surface().press('n');
    expect(await scanChip.isVisible()).toBe(true);
    for (const [position, y] of [[20, 2], [-20, bounds.height - 2]]) {
      await page.mouse.move(bounds.x + bounds.width / 2, bounds.y + y);
      expect(await paper.locator('.rv-ghost').getAttribute('data-position')).toBe(String(position));
      expect(await scanChip.count()).toBe(0);
      const label = (await readingChip.boundingBox())!;
      expect(label.y).toBeGreaterThanOrEqual(bounds.y);
      expect(label.y + label.height).toBeLessThanOrEqual(bounds.y + bounds.height);
      expect(await paper.boundingBox()).toEqual(bounds);
      // Wheel all the way towards the mirrored pitch, as when aiming on the scan.
      const scroller = page.locator('.rv-scan-scroll');
      await scroller.evaluate((el, high) => { el.scrollTop = high ? 0 : el.scrollHeight; }, position > 0);
      const margins = await scroller.evaluate(async (el) => {
        const api = (window as unknown as { reviewFixture: { client: StandinEditor } }).reviewFixture.client;
        const svg = el.querySelector('svg')!;
        const doc = await api.document();
        const { box } = doc.cells.find(c => c.cell === svg.dataset.cell)!;
        const m = svg.getScreenCTM()!;
        const frame = el.getBoundingClientRect();
        const head = el.querySelector('.rv-ghost ellipse')!.getBoundingClientRect();
        return [box[1] * m.d + m.f - frame.top, frame.bottom - (box[3] * m.d + m.f),
          head.top - frame.top, frame.bottom - head.bottom];
      });
      for (const margin of margins) expect(margin).toBeGreaterThanOrEqual(0);
    }
    await surface().press('ArrowUp');
    expect(await scanChip.isVisible()).toBe(true);
    expect(await readingChip.count()).toBe(0);
  });
  it('moves the scan chip 14 pixels beside the ghost only where the paper above contains ink', async () => {
    const scan = page.locator('.rv-scan');
    const { ink, blank, y, image } = await scan.evaluate(async (svg) => {
      const api = (window as unknown as { reviewFixture: { client: StandinEditor } }).reviewFixture.client;
      const doc = await api.document();
      const cell = doc.cells.find(c => c.cell === svg.getAttribute('data-cell'))!;
      const [l, t, r, b] = cell.box;
      const ink = l + (r - l) * 0.3, blank = l + (r - l) * 0.7;
      const canvas = document.createElement('canvas');
      canvas.width = Math.ceil(r + 1);
      canvas.height = Math.ceil(b + 1);
      const ctx = canvas.getContext('2d')!;
      ctx.fillStyle = 'white';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = 'black';
      ctx.fillRect(ink - 10, 0, 20, t);
      return { ink, blank, y: t, image: canvas.toDataURL().split(',')[1] };
    });
    await page.route('**/fixtures/trio/0001.png', route =>
      route.fulfill({ contentType: 'image/png', body: Buffer.from(image, 'base64') }));
    await surface().press('n');
    const chip = scan.locator('.rv-ghost-chip');
    for (const [px, overlaps] of [[ink, true], [blank, false]] as const) {
      const point = await scan.evaluate((el, [x, y]) => {
        const p = new DOMPoint(x, y).matrixTransform((el as SVGSVGElement).getScreenCTM()!);
        return [p.x, p.y] as const;
      }, [px, y]);
      await page.mouse.move(...point);
      const head = (await scan.locator('.rv-ghost ellipse').boundingBox())!;
      const x = head.x + head.width / 2;
      if (overlaps) {
        await expect.poll(async () => (await chip.boundingBox())!.x - x).toBeCloseTo(14, 0);
      } else {
        const label = (await chip.boundingBox())!;
        expect(label.x).toBeLessThan(x);
        expect(label.y + label.height / 2).toBeLessThan(head.y);
      }
    }
  });
  it('keeps the previewed pitch under the pointer when the upper scan margin expands', async () => {
    await surface().press('n');
    const scan = page.getByLabel('Enlarged staff');
    const before = await scan.getAttribute('viewBox');
    const bounds = (await page.locator('.rv-scan-window').boundingBox())!;
    const x = bounds.x + bounds.width * 0.9, y = bounds.y + 4;
    await page.mouse.move(x, y);
    const ghost = scan.locator('.rv-ghost');
    const position = Number(await ghost.getAttribute('data-position'));
    await expect.poll(() => scan.getAttribute('viewBox')).not.toBe(before);
    await page.mouse.click(x, y);
    await expect.poll(async () => (await commands()).length).toBe(1);
    expect((await commands())[0].ops[0]).toMatchObject({
      op: 'event.insert', value: { notes: [{ position }] },
    });
  });
  it('applies a suggested fix only on an explicit Apply, as one command and one undo step, never on the original', async () => {
    await page.goto(vite.resolvedUrls!.local[0] + 'standin/editor/index.html?suggest&notices');
    await page.locator('.rv-verovio g.staff').first().waitFor();
    const fixes = page.getByRole('group', { name: 'Suggested fixes' });
    await fixes.getByText('The bar does not add up, and the print shows this value.').waitFor();
    expect(await commands()).toEqual([]);
    // The warning about the whole score: said once, with a way to Instruments, and it can be hidden.
    const notice = page.getByRole('region', { name: 'About the whole score' });
    expect(await page.getByText('The parts are shown at written pitch.').count()).toBe(1);
    await notice.getByRole('button', { name: 'Instruments…' }).click();
    expect(await page.title()).toBe('Instrument rows');
    const apply = fixes.getByRole('button', { name: /^Apply Make the first note / });
    const label = (await apply.getAttribute('aria-label'))!.slice('Apply '.length);
    await apply.focus();
    await page.keyboard.press('Enter');
    await expect.poll(async () => (await commands()).length).toBe(1);
    const sent = (await commands())[0];
    expect(sent.label).toBe(label);
    expect(sent.ops.map((op) => op.op)).toEqual(['event.duration', 'event.articulation']);
    await page.getByText('Applied “' + label + '”.').waitFor();
    await page.getByRole('button', { name: 'Original', exact: true }).click();
    await expect.poll(() => fixes.count()).toBe(0);
    await page.getByRole('button', { name: 'Current', exact: true }).click();
    await fixes.waitFor();
    await page.evaluate(() =>
      (window as unknown as { reviewFixture: { dispatch(c: 'undo'): void } }).reviewFixture.dispatch('undo'));
    await page.getByText('Undone: ' + label + '.').waitFor();
    const undo = await page.evaluate(async () =>
      (await (window as unknown as { reviewFixture: { client: StandinEditor } }).reviewFixture.client.document()).undo);
    expect(undo).toBeNull();
    expect(await commands()).toHaveLength(1);
    await notice.getByRole('button', { name: 'Hide' }).click();
    expect(await notice.count()).toBe(0);
  });
  it('applies the preceding key from the reading with Return', async () => {
    await page.getByRole('button', { name: /Clef, key, time/ }).click();
    await page.getByRole('button', { name: 'Key', exact: true }).click();
    await page.getByLabel('Key signature').selectOption('-2');
    await page.getByRole('button', { name: /^Apply/ }).click();
    await page.getByText(/^Key changed in/).waitFor();
    await page.getByRole('button', { name: 'Next bar' }).click();
    await page.getByRole('heading', { name: 'Bar 2', exact: true }).waitFor();
    // Give this bar a different key from the preceding one.
    await page.getByRole('button', { name: /Clef, key, time/ }).click();
    await page.getByRole('button', { name: 'Key', exact: true }).click();
    await page.getByLabel('Key signature').selectOption('0');
    await page.getByRole('button', { name: /^Apply/ }).click();
    await page.getByText(/^Key changed in/).waitFor();
    await page.getByRole('button', { name: 'Use the previous key from here' }).click();
    expect(await page.getByLabel('Key signature').inputValue()).toBe('-2');
    await page.keyboard.press('Enter');
    await page.getByText(/^Key changed in/).waitFor();
    expect((await commands()).at(-1)?.ops).toMatchObject([
      { op: 'score.change', value: { kind: 'key', value: { fifths: -2 }, through: 'next' } },
    ]);
  });
});
