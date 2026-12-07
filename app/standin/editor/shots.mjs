// Run from app in a Slurm Xvfb allocation. Every picture comes from a working control.
import { chromium } from 'playwright';
import { createServer } from 'vite';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import assert from 'node:assert/strict';
const dest = resolve('../logs/shots');
await mkdir(dest, { recursive: true });
const server = await createServer({ server: { host: '127.0.0.1', port: 0 } });
await server.listen();
const url = 'http://127.0.0.1:' + server.httpServer.address().port + '/standin/editor/';
const browser = await chromium.launch({
  headless: false,
  args: ['--disable-dev-shm-usage', '--autoplay-policy=no-user-gesture-required'],
});
try {
  for (const [width, height] of [
    [1440, 900],
    [1100, 700],
  ])
    for (const theme of ['light', 'dark']) {
      const page = await browser.newPage({ viewport: { width, height }, colorScheme: theme });
      page.setDefaultTimeout(7500);
      const errors = [];
      page.on('pageerror', (e) => errors.push(String(e)));
      const button = (name) => page.getByRole('button', { name, exact: true });
      const click = (name) => button(name).click();
      const key = (k) => page.keyboard.press(k);
      const ready = async () => {
        await page.waitForFunction(() => document.querySelector('.rv-toolbar [role=status]')?.textContent === 'Saved');
      };
      const open = async (fixture = 'trio', part = 'P1', bar = 0) => {
        await page.goto(url + '?' + new URLSearchParams({ fixture, part, bar, theme }));
        await page.waitForSelector('.rv-verovio g[data-key]');
        await ready();
      };
      const shot = async (name) => {
        await ready();
        await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
        await page.screenshot({ path: resolve(dest, width + 'x' + height + '-' + theme + '-' + name + '.png') });
        assert.deepEqual(errors, []);
      };
      const sent = () => page.evaluate(() => window.reviewFixture.client.sent);
      const place = async (position, chord = false) => {
        const coords = await page.evaluate(
          async ({ position, chord }) => {
            const api = window.reviewFixture.client,
              doc = await api.document(),
              svg = document.querySelector('.rv-scan');
            const c = doc.cells.find(
              (c) => c.cell === svg.dataset.cell && c.part === (doc.cursor?.part ?? doc.parts[0].id),
            );
            const bar = await api.bar(c.part, c.bar, 0),
              staff = bar.cells.find((a) => a.cell === c.cell),
              e = bar.voices[0].events.find((e) => e.notes[0]?.box);
            const x = chord ? (e.notes[0].box[0] + e.notes[0].box[2]) / 2 : c.box[0] + (c.box[2] - c.box[0]) * 0.12;
            const { positionY } = await import('/src/shared/geometry.ts');
            const pt = new DOMPoint(x, positionY(staff, x, position)).matrixTransform(svg.getScreenCTM());
            return { x: pt.x, y: pt.y };
          },
          { position, chord },
        );
        await page.mouse.move(coords.x, coords.y);
        await page.waitForSelector('.rv-scan .rv-ghost[data-position="' + position + '"]');
        return coords;
      };
      await open();
      await shot('notes');
      await click('Zoom in');
      const scrollable = await page.locator('.rv-scan-window').evaluate((el) => el.scrollWidth > el.clientWidth);
      assert.equal(scrollable, true);
      await shot('zoom');
      await click('Fit');
      await button('sixteenth').hover();
      await shot('reflow');
      const boxes = await page
        .locator('.rv-rhythm button')
        .evaluateAll((nodes) => nodes.map((el) => el.getBoundingClientRect().left));
      assert.ok(boxes.slice(1).every((x, i) => x - boxes[i] >= 28));
      await page.locator('.rv-scan [data-note]').nth(2).click({ force: true });
      const selectedKey = await page.locator('.rv-scan .selected').getAttribute('data-note');
      assert.equal(await button('Voice 1, note 3').getAttribute('aria-pressed'), 'true');
      await shot('link-scan');
      const second = page.locator('.rv-verovio g[data-key]').nth(1);
      const secondKey = await second.getAttribute('data-key');
      assert.notEqual(selectedKey, secondKey);
      await second.locator('g.notehead').click({ force: true });
      assert.equal(await page.locator('.rv-scan .selected').getAttribute('data-note'), secondKey);
      await shot('link-engraving');
      // Count complete gestures from the open bar, including picking a different note.
      await button('Voice 1, note 2').click();
      await key('4');
      await ready();
      assert.equal((await sent()).at(-1).ops[0].op, 'event.duration');
      await shot('value');
      await button('Voice 1, note 3').click();
      await key('ArrowUp');
      await key('ArrowUp');
      await ready();
      let sends = await sent();
      assert.equal(sends.at(-1).ops[0].value - sends.at(-2).ops[0].value, 1);
      await shot('pitch');
      await button('Voice 1, note 1').click();
      await key('s');
      await ready();
      assert.equal((await sent()).at(-1).ops[0].op, 'event.articulation');
      await shot('staccato');
      await key('t');
      await shot('tie');
      await key('.');
      await shot('dot');
      await click('Original');
      await shot('original');
      await click('Current');
      await key('n');
      const two = await place(8);
      await page.mouse.click(two.x, two.y);
      await ready();
      assert.equal((await sent()).at(-1).ops[0].value.notes[0].position, 8);
      await shot('inserted');
      await key('n');
      await place(20);
      await shot('insert-high');
      await place(-20);
      await shot('insert-low');
      await key('Escape');
      await key('n');
      const joined = await place(8, true);
      await shot('insert-chord');
      await page.mouse.click(joined.x, joined.y);
      await ready();
      assert.equal((await sent()).at(-1).ops[0].op, 'note.add');
      await shot('chord');
      await click('More note tools');
      await shot('more');
      await click('Make rest');
      await shot('rest');
      await key('Delete');
      await shot('deleted');
      await key('r');
      await place(0);
      await shot('add-rest');
      await key('Escape');
      await click('Playback options');
      await shot('audio');
      await click('This bar P');
      await page.waitForSelector('.rv-engraved .rv-play-line', { state: 'attached' });
      await shot('playing');
      await key('p');
      await key('Shift+p');
      await page.waitForSelector('.rv-engraved .rv-play-line', { state: 'attached' });
      await shot('all-parts-playing');
      await key('p');
      await click('Clef, key, time…');
      await shot('clef');
      await click('Key');
      await page.getByLabel('Key signature').selectOption('-2');
      await shot('key');
      await click('Time');
      await shot('time');
      await click('Key');
      await page.getByRole('button', { name: /Apply to/ }).click();
      await shot('applied');
      await click('Show marks');
      await page.locator('.rv-mark').first().click({ force: true });
      await shot('mark');
      await page.getByLabel('Musical sign').selectOption('notehead.half');
      await shot('relabel');
      await click('Change');
      await shot('mark-saved');
      await key('Delete');
      await ready();
      assert.equal((await sent()).at(-1).ops[0].op, 'mark.delete');
      await click('Draw a mark');
      await page.getByLabel('Musical sign').selectOption('notehead.black');
      const scanBox = await page.locator('.rv-scan').boundingBox();
      await page.mouse.move(scanBox.x + scanBox.width * 0.63, scanBox.y + scanBox.height * 0.48);
      await page.mouse.down();
      await page.mouse.move(scanBox.x + scanBox.width * 0.65, scanBox.y + scanBox.height * 0.53);
      await shot('draw');
      await page.mouse.up();
      await ready();
      assert.equal((await sent()).at(-1).ops[0].op, 'mark.add');
      await key('Escape');
      await click('Move bar lines');
      await shot('line');
      const grip = await page.locator('.rv-grip').last().boundingBox();
      await page.mouse.move(grip.x + grip.width / 2, grip.y + grip.height / 2);
      await page.mouse.down();
      await page.mouse.move(grip.x + grip.width / 2 + 20, grip.y + grip.height / 2);
      await shot('line-drag');
      await page.mouse.up();
      await ready();
      assert.equal((await sent()).at(-1).ops[0].op, 'barline.move');
      await key('Escape');
      await open();
      await key('c');
      await shot('checked');
      await key('c');
      await ready();
      await key('Enter');
      await ready();
      assert.equal((await sent()).at(-1).ops[0].op, 'review.set');
      assert.equal(await page.locator('.rv-bar-title h2').textContent(), 'Bar 2');
      await shot('step');
      await key('l');
      await page.waitForSelector('.rv-engraved .rv-play-line', { state: 'attached' });
      await shot('lead-in-playing');
      await key('p');
      await key('d');
      await shot('doubtful');
      await page.locator('.rv-footer button').first().click();
      await shot('progress');
      await key('Escape');
      await page.locator('.rv-part').click();
      await shot('parts');
      await click('Rename part');
      await shot('rename');
      await page.getByLabel('Part name').fill('Violin II');
      await key('Enter');
      await ready();
      await click('Export…');
      await shot('export');
      await page.evaluate(() =>
        document.addEventListener('fixture-export', () => window.reviewFixture.exported++, { once: true }),
      );
      await page.keyboard.press('Enter');
      await page.waitForFunction(() => window.reviewFixture.exported === 1);
      await page.locator('.rv').focus();
      await key('Control+e');
      await page.getByRole('dialog', { name: 'Export' }).waitFor();
      await key('Escape');
      await page.locator('.rv').focus();
      await page.keyboard.down('Space');
      await shot('clean');
      await page.keyboard.up('Space');
      await open('trio', 'P1', 5);
      await click('Next bar');
      await shot('end');
      await open('trio', 'P2', 1);
      await shot('voices');
      await open('trio', 'P1', 4);
      await key('Delete');
      await ready();
      await shot('empty');
      await open('beethoven21-p1', 'P14', 1);
      await shot('dense');
      await page.locator('.rv-part').click();
      await shot('dense-parts');
      await key('Escape');
      await click('Move bar lines');
      await shot('dense-lines');
      await key('Escape');
      await key('n');
      await place(20);
      await shot('dense-insert-high');
      const low = await place(-20);
      await shot('dense-insert-low');
      await page.mouse.click(low.x, low.y);
      await ready();
      assert.equal((await sent()).at(-1).ops[0].value.notes[0].position, -20);
      await open('trio', 'P1', 0);
      await key('4');
      await ready();
      await key('Control+z');
      await ready();
      assert.equal((await page.locator('.rv-note-tools h3').textContent()).includes('quarter'), true);
      await page.evaluate(() => window.reviewFixture.dispatch('redo'));
      await ready();
      assert.equal((await page.locator('.rv-note-tools h3').textContent()).includes('sixteenth'), true);
      await page.evaluate(() =>
        document
          .querySelector('.rv')
          .dispatchEvent(new KeyboardEvent('keydown', { key: 'c', repeat: true, bubbles: true })),
      );
      assert.equal((await sent()).length, 1);
      await dropConflict();
      // Lose the response after the service commits. Retry must reuse the exact request.
      await page.evaluate(() => {
        const api = window.reviewFixture.client,
          command = api.command.bind(api);
        api.command = async (req) => {
          api.command = command;
          await command(req);
          throw Error('Connection interrupted.');
        };
      });
      const before = (await sent()).length;
      await key('ArrowUp');
      await page.getByText('Connection interrupted.').waitFor();
      await page.screenshot({ path: resolve(dest, width + 'x' + height + '-' + theme + '-edit-retry.png') });
      await click('Try again');
      await ready();
      assert.equal((await sent()).length, before + 1);
      await page.locator('.rv').focus();
      await page.keyboard.down('Space');
      await page.evaluate(() => window.dispatchEvent(new Event('blur')));
      await page.keyboard.up('Space');
      assert.equal(await page.locator('.rv-card.clean').count(), 0);
      async function dropConflict() {
        await page.evaluate(async () => {
          const c = window.reviewFixture.client,
            d = await c.document();
          await c.command({
            request: 'other-window',
            base_revision: d.revision,
            label: 'Check elsewhere',
            ops: [
              {
                op: 'review.set',
                target: { page: d.cells[0].page, cell: d.cells[0].cell },
                value: { layer: 'notes', checked: true },
              },
            ],
          });
        });
        await key('ArrowUp');
        await page.getByText('This score changed elsewhere. The bar has been reloaded.').waitFor();
        await shot('conflict');
      }
      await open();
      const visualCell = page.locator('.rv-overview [aria-label="Bar 2, Violin"]');
      await visualCell.click();
      assert.equal(await page.locator('.rv-bar-title h2').textContent(), 'Bar 2');
      await click('By system');
      await ready();
      await key('Enter');
      await ready();
      const cursor = await page.evaluate(async () => (await window.reviewFixture.client.document()).cursor);
      assert.deepEqual(cursor, { part: 'P2', bar: 1, order: 'system' });
      await shot('order-system');
      for (let i = 0; i < 20 && !(await page.getByText('No open reasons').count()); i++) {
        await key('d');
        await ready();
      }
      await page.getByText('No open reasons').waitFor();
      await shot('doubt-end');
      await open();
      await click('By system');
      await ready();
      for (let i = 0; i < 18; i++) {
        await key('Enter');
        await ready();
      }
      await page.getByText('All 18 bars are checked.').waitFor();
      await shot('all-checked');
      await open('beethoven21h', 'P1', 5);
      await shot('hidden-staves');
      await open('orchestra-smoke');
      await shot('orchestra-smoke');
      console.log(
        width,
        height,
        theme,
        'complete · inputs (select + edit): value 2, pitch twice 3, high insert 2, staccato 2, check and next 1',
      );
      await page.close();
    }
} finally {
  await browser.close();
  await server.close();
}
