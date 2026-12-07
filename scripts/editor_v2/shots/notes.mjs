// From the worktree root, after npm ci in app and uv sync --locked --group infer:
// mkdir -p logs
// Set E2E_NODE_BIN and E2E_X11_ROOT as for jobs/app_e2e.sbatch.
// sbatch -o logs/shots4-%j.log scripts/editor_v2/shots/run.sbatch logs/shots4
// With a built app on delta under Xvfb: node scripts/editor_v2/shots/notes.mjs OUTPUT [trio|orchestra|dense|partial] [1440x900|1100x700] [light|dark]
// SCORISTA_DATA supplies the model bundle and rendered page. SCORISTA_MODELS and SCORISTA_ELECTRON override their locations.
// Edits, exports and history use the desktop app. It answers file pickers and induces save, engraving and audio failures.
// The system-mismatch-injected picture drops the cell mapping from one renderer reply. Other pictures use intact engine replies.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { setTimeout as delay } from 'node:timers/promises';
import { createRequire } from 'node:module';
import { access, chmod, copyFile, mkdir, mkdtemp, readFile, rm, stat } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
const root = resolve(dirname(fileURLToPath(import.meta.url)), '../../..');
const appPath = join(root, 'app');
const requireApp = createRequire(join(appPath, 'package.json'));
const { _electron } = requireApp('playwright');
const [output, onlyScore, onlySize, onlyTheme] = process.argv.slice(2);
if (!output || !process.env.SCORISTA_DATA) throw Error('Supply an output directory and SCORISTA_DATA.');
const dest = resolve(output);
const models = process.env.SCORISTA_MODELS || join(process.env.SCORISTA_DATA, 'tmp/night/ed-build/models');
const scores = {
  trio: join(root, 'tests/data/fixtures/trio/pages/0001/page.png'),
  orchestra: join(root, 'packaging/smoke/orchestra.png'),
  dense: join(process.env.SCORISTA_DATA, 'tmp/orch/rendered/a4/beethoven21_1/clean/pages/0001/page.png'),
};
const sizes = ['1440x900', '1100x700'],
  themes = ['light', 'dark'];
if (
  (onlyScore && onlyScore !== 'partial' && !(onlyScore in scores)) ||
  (onlySize && !sizes.includes(onlySize)) ||
  (onlyTheme && !themes.includes(onlyTheme))
)
  throw Error('Unknown score, size or theme. See usage at the top.');
await Promise.all([
  access(join(models, 'manifest.json')),
  access(join(root, '.venv/bin/python')),
  access(join(appPath, 'dist-electron/main.cjs')),
  mkdir(dest, { recursive: true }),
]);
const missing = new Set();
async function walk(score, size, theme) {
  const config = await mkdtemp(join(tmpdir(), 'scorista-notes-'));
  const [width, height] = size.split('x').map(Number);
  const app = await _electron.launch({
    executablePath: process.env.SCORISTA_ELECTRON || requireApp('electron'),
    args: [appPath, '--no-sandbox', '--disable-dev-shm-usage', '--autoplay-policy=no-user-gesture-required'],
    cwd: appPath,
    env: { ...process.env, PYTHONPATH: join(root, 'src'), SCORISTA_MODELS: models, XDG_CONFIG_HOME: config },
  });
  const page = await app.firstWindow();
  page.setDefaultTimeout(20000);
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const btn = (name) => page.getByRole('button', { name, exact: typeof name === 'string' });
  const click = (name) => btn(name).click();
  const surface = page.getByLabel('Score surface');
  const key = async (k) => {
    await surface.focus();
    await page.keyboard.press(k);
  };
  const settled = async () => {
    await page.waitForFunction(
      () =>
        document.querySelector('.rv-toolbar [role=status]')?.textContent === 'Saved' ||
        document.querySelector('.rv [role=alert]'),
    );
    assert.equal(
      await page
        .locator('.rv [role=alert]')
        .allTextContents()
        .then((x) => x.join()),
      '',
    );
  };
  const shot = async (name, fault = false) => {
    if (!fault) await settled();
    await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));
    const dims = await page.evaluate(() => [innerWidth, innerHeight]);
    assert.deepEqual(dims, [width, height]);
    assert.deepEqual(errors, []);
    const file = size + '-' + theme + '-' + name + '.png';
    await page.screenshot({ path: join(dest, file) });
    console.log(file);
  };
  // Inspect the same read-only IPC routes that supplied the screen. No fixture ids or setup writes.
  let id;
  const get = (route) =>
    page.evaluate(
      async ({ id, route }) => {
        const response = await window.scorista.flow.editor(id, 'GET', '/editor/' + route);
        const text = new TextDecoder().decode(response.body);
        if (response.status !== 200) throw Error(text);
        return JSON.parse(text);
      },
      { id, route },
    );
  const barAt = (c) => get('bar?part=' + encodeURIComponent(c.part) + '&bar=' + c.bar + '&context=0');
  const revise = async (gesture) => {
    const before = (await get('document')).revision;
    await gesture();
    await settled();
    const after = await get('document');
    assert.ok(after.revision > before, 'Gesture did not create an engine revision');
    return after;
  };
  const exported = async (name, picture = false) => {
    const file = join(config, name + '.musicxml');
    await app.evaluate(({ dialog }, path) => {
      dialog.showSaveDialog = async () => ({ canceled: false, filePath: path });
    }, file);
    await click('Export…');
    const sheet = page.getByRole('dialog', { name: 'Export', exact: true });
    await sheet.getByRole('radio', { name: /uncompressed/i }).click();
    if (picture) await shot('export');
    await sheet.getByRole('button', { name: /^Export/ }).click();
    await sheet.waitFor({ state: 'hidden' });
    await copyFile(file, join(dest, size + '-' + theme + '-' + name + '.musicxml'));
    return readFile(file, 'utf8');
  };
  try {
    await app.evaluate(
      ({ BrowserWindow }, [w, h]) => {
        const win = BrowserWindow.getAllWindows()[0];
        win.setMenuBarVisibility(false);
        win.setContentSize(w, h);
      },
      [width, height],
    );
    await page.setViewportSize({ width, height });
    let paths = [scores[score]];
    if (score === 'partial') {
      paths = ['1.png', '2.png', '3.png'].map((name) => join(config, name));
      await Promise.all(paths.map((path, i) => copyFile(i === 2 ? scores.dense : scores.trio, path)));
    }
    await app.evaluate(({ dialog }, filePaths) => {
      dialog.showOpenDialog = async () => ({ canceled: false, filePaths });
    }, paths);
    await click('Open…');
    if (score === 'partial') {
      await page.getByText('Page 3 of 3', { exact: true }).waitFor({ timeout: 180000 });
      await click('Stop');
    }
    await btn('Review notes').click({ timeout: 180000 });
    const proceed = btn(/Continue to notes|Correct the notes|^Skip$/);
    await surface.or(proceed.first()).first().waitFor();
    if (!(await surface.isVisible())) await proceed.first().click();
    await settled();
    if (!(await page.locator('.rv.t-' + theme).count())) await click('Switch between light and dark');
    await page.mouse.move(2, 2);
    const href = await page.locator('.rv-scan image').first().getAttribute('href');
    id = new URL(href).pathname.split('/')[2];
    await page.waitForFunction(async () => {
      const image = new Image();
      image.src = document.querySelector('.rv-scan image').getAttribute('href');
      await image.decode();
      return image.naturalWidth > 0;
    });
    let doc = await get('document');
    const cellId = await page.locator('.rv-scan').getAttribute('data-cell');
    const cell = doc.cells.find((c) => c.cell === cellId && c.page === '0001');
    const start = await barAt(cell);
    await page.locator('.rv-verovio g.staff').first().waitFor();
    console.log(score, doc.parts.length, 'parts,', doc.cells.length, 'staff-bars');
    const point = async (pos, chord, targetCell = cell) =>
      page.locator('.rv-scan').evaluate(
        (svg, { box, pos, chord }) => {
          const [x, t, r, b] = box;
          const head = svg.querySelector('[data-note]');
          const px = chord && head ? head.getBBox().x + head.getBBox().width / 2 : x + (r - x) * 0.1;
          const local = new DOMPoint(px, (b + t) / 2 - (pos * (b - t)) / 8).matrixTransform(svg.getScreenCTM());
          return [local.x, local.y];
        },
        { box: targetCell.box, pos, chord },
      );
    // Reach ledger positions through the same expanding paper and scroll area as the musician.
    const aim = async (position, chord, targetCell = cell) => {
      const scroller = page.locator('.rv-scan-scroll');
      for (let i = 0; i < 12; i++) {
        const [px, py] = await point(position, chord, targetCell);
        const box = await scroller.evaluate((el) => {
          const { x, y } = el.getBoundingClientRect();
          return { x, y, width: el.clientWidth, height: el.clientHeight };
        });
        const top = box.y + 3,
          bottom = box.y + box.height - 4;
        const margin = 6; // The scan keeps the ghost about ten pixels inside its frame.
        if (py > top + margin && py < bottom - margin) {
          await page.mouse.move(px, py);
          await page.evaluate(() => new Promise(requestAnimationFrame));
          const [x, y] = await point(position, chord, targetCell);
          if (Math.abs(y - py) < 1) return [x, y];
          continue;
        }
        // Move to the edge first to reveal four more spaces, even if the head
        // itself is already visible but its chip would be above the paper.
        await page.mouse.move(px, py < top + margin ? top : bottom);
        await page.evaluate(() => new Promise(requestAnimationFrame));
        const [, y] = await point(position, chord, targetCell);
        await page.mouse.wheel(0, y - box.y - box.height / 2);
        await delay(55);
      }
      throw Error(
        'Could not point at staff position ' +
          position +
          ' ' +
          JSON.stringify(
            await scroller.evaluate((el) => ({
              frame: el.getBoundingClientRect().toJSON(),
              top: el.scrollTop,
              height: el.scrollHeight,
              paper: el.querySelector('svg').getAttribute('viewBox'),
              ghost: el.querySelector('.rv-ghost')?.getAttribute('data-position'),
            })),
          ),
      );
    };
    if (score === 'partial') {
      for (let i = 0; i <= doc.bars.length; i++) {
        await click('Next bar');
        await settled();
        if (await page.getByText('Page 3 is not read yet.').count()) break;
      }
      await page.getByText('Page 3 is not read yet.').waitFor();
      await shot('page-unread');
      // These aligned scores do not naturally lose a system mapping. Drop only the next bar's mapping at decode.
      await page.evaluate(() => {
        const decode = TextDecoder.prototype.decode;
        TextDecoder.prototype.decode = function (...args) {
          const text = decode.apply(this, args);
          if (!text.startsWith('{') || !text.includes('"musicxml"')) return text;
          const bar = JSON.parse(text);
          if (!Array.isArray(bar.cells) || !Array.isArray(bar.voices)) return text;
          TextDecoder.prototype.decode = decode;
          return JSON.stringify({ ...bar, cells: [] });
        };
      });
      await click('Previous bar');
      await page.getByText('The app cannot match this system to its reading.').waitFor();
      await shot('system-mismatch-injected');
      await page.locator('.rv-under').getByRole('button', { name: 'Move bar lines' }).click();
      await page.locator('.rv-grip').first().waitFor();
      return;
    }
    await shot(score === 'trio' ? 'notes' : score);
    if (score !== 'trio') {
      await page.locator('.rv-part').click();
      await shot(score + '-parts');
      await key('Escape');
      if (score === 'dense') {
        const strings = doc.parts.find((part) => /violin/i.test(part.name ?? ''));
        if (strings) {
          await page.locator('.rv-part').click();
          await page.locator('.rv-parts').getByRole('button', { name: strings.name, exact: true }).first().click();
          await settled();
          await shot('dense-strings');
        }
        const scanCell = await page.locator('.rv-scan').getAttribute('data-cell');
        await key('n');
        const denseCell = doc.cells.find((c) => c.cell === scanCell && c.page === '0001');
        await aim(20, false, denseCell);
        const geometry = await page.locator('.rv-engraved').evaluate((paper) => {
          const staff = paper.querySelector('g.staff');
          const lines = [...staff.querySelectorAll(':scope > path')].map((p) => p.getBoundingClientRect().top);
          const ghost = paper.querySelector('.rv-ghost ellipse');
          const matrix = ghost.getScreenCTM();
          const center = new DOMPoint(ghost.cx.baseVal.value, ghost.cy.baseVal.value).matrixTransform(matrix);
          const radius = Math.hypot(matrix.b * ghost.rx.baseVal.value, matrix.d * ghost.ry.baseVal.value);
          const bounds = paper.getBoundingClientRect();
          return { lines, ghostTop: center.y - radius, paperTop: bounds.top, paperBottom: bounds.bottom };
        });
        assert.ok(geometry.ghostTop >= geometry.paperTop && geometry.lines[4] <= geometry.paperBottom,
          'The reading must show the staff and the highest ghost together: ' + JSON.stringify(geometry));
        await shot('dense-insert-high');
        await aim(-20, false, denseCell);
        await shot('dense-insert-low');
        await key('Escape');
        if (await btn('Move bar lines').count()) {
          await click('Move bar lines');
          const line = page.locator('.rv-grip[data-side=right]');
          await line.waitFor();
          await shot('dense-lines');
          const b = await line.boundingBox();
          await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2);
          await page.mouse.down();
          await page.mouse.move(b.x + b.width / 2 + 12, b.y + b.height / 2);
          await shot('dense-line-drag');
          await revise(() => page.mouse.up());
          await key('Escape');
          await click('Next bar');
          await settled();
          await click('Move bar lines');
          const grips = page.locator('.rv-grip');
          await grips.nth(1).waitFor();
          const leftGrip = await grips.first().boundingBox(),
            rightGrip = await grips.last().boundingBox();
          const x = leftGrip.x + leftGrip.width / 2,
            y = leftGrip.y + leftGrip.height / 2;
          const right = rightGrip.x + rightGrip.width / 2;
          await page.keyboard.down('Alt');
          try {
            await page.mouse.move(right, y);
            await page.mouse.down();
            await page.mouse.move(right - 10, y);
            await shot('dense-line-one-staff');
            await revise(() => page.mouse.up());
          } finally {
            await page.keyboard.up('Alt');
          }
          await page.mouse.move(x + 12, y);
          await page.mouse.down();
          await page.mouse.move(right - 22, y);
          await shot('dense-bar-box');
          await revise(() => page.mouse.up());
          await grips.nth(1).waitFor();
          await shot('dense-box-saved');
          await key('Escape');
        } else missing.add('Dense bar lines require BarView.cells[].edges.');
      }
      return;
    }
    const before = await exported('baseline');
    const events = start.voices.flatMap((v) => v.events);
    const event = events.find((e) => e.notes.length && !e.grace);
    assert.ok(event, 'First trio bar needs a pitched note');
    const index = event.xml_index;
    const note = event.notes[0];
    const choose = page.locator('.rv-rhythm button').nth(events.indexOf(event));
    await page.locator('.rv-engraved').click({ position: { x: 4, y: 3 } });
    assert.equal(await btn('Whole-bar rest').count(), 0);
    await shot('bar-selected');
    const tones = page.locator('.rv-scan [data-note]');
    await tones.nth(1).click({ force: true });
    await shot('link-scan');
    await page.locator('.rv-verovio g[data-key] g.notehead').first().click({ force: true });
    await shot('link-engraving');
    await choose.click();
    await shot('selection');
    // Make only this disposable project's journal unwritable, then retry the same gesture.
    const userData = await app.evaluate(({ app }) => app.getPath('userData'));
    assert.ok(userData.startsWith(config + '/'));
    const project = join(userData, 'projects', id);
    const mode = (await stat(project)).mode;
    await chmod(project, 0o500);
    try {
      await key('.');
      await page.getByText('Not saved.', { exact: true }).waitFor();
      await page.getByText('Change: dot on ' + note.step + note.octave + '.', { exact: true }).waitFor();
      await shot('save-failed', true);
    } finally {
      await chmod(project, mode);
    }
    await revise(() => click('Try again'));
    await shot('save-retried');
    const savedRevision = (await get('document')).revision;
    await chmod(project, 0o500);
    try {
      await key('.');
      await page.getByText('Not saved.', { exact: true }).waitFor();
    } finally {
      await chmod(project, mode);
    }
    await click('Discard');
    await settled();
    assert.equal((await get('document')).revision, savedRevision);
    await shot('discarded');
    await revise(() => page.locator('.rv-toolbar').getByRole('button', { name: 'Undo', exact: true }).click());

    const type = event.type === '16th' ? 'eighth' : '16th';
    await page.locator('.rv-verovio g.staff').first().waitFor();
    await page.evaluate(() => {
      document.addEventListener('keydown', () => {
        const started = performance.now();
        const area = document.querySelector('.rv-verovio');
        const previous = area.querySelector('svg');
        const observer = new MutationObserver(() => {
          if (previous === area.querySelector('svg') || !area.querySelector('g.staff')) return;
          observer.disconnect();
          requestAnimationFrame(() => { window.notesRedrawMs = performance.now() - started; });
        });
        observer.observe(area, { childList: true });
      }, { capture: true, once: true });
    });
    await revise(() => key(type === '16th' ? '4' : '3'));
    await page.waitForFunction(() => Number.isFinite(window.notesRedrawMs));
    console.log(size, theme, 'value key to engraved frame (ms)', await page.evaluate(() => Math.round(window.notesRedrawMs)));
    await shot('value');
    assert.equal((await page.locator('.rv-rhythm .edited').count()) > 0, true);
    await key(type === '16th' ? '4' : '3');
    await settled();
    await shot('no-change');
    await revise(() => key('ArrowUp'));
    await shot('pitch');
    await revise(() => key('s'));
    await shot('staccato');
    const edited = await barAt(cell);
    const expected = edited.voices.flatMap((v) => v.events).find((e) => e.key === event.key);
    assert.equal(expected.type, type);
    assert.equal(expected.notes[0].position, note.position + 1);
    assert.notEqual(expected.articulations.includes('staccato'), event.articulations.includes('staccato'));
    const after = await exported('corrected', true);
    assert.notEqual(before, after);
    const readNote = (xml) =>
      page.evaluate(
        ({ xml, part, index }) => {
          const dom = new DOMParser().parseFromString(xml, 'application/xml');
          const measure = [...dom.querySelectorAll('part')].find((p) => p.id === part).querySelector('measure');
          const n = measure.querySelectorAll('note')[index];
          return [
            n.querySelector('type')?.textContent,
            n.querySelector('step')?.textContent,
            Number(n.querySelector('octave')?.textContent),
            !!n.querySelector('articulations > staccato'),
          ];
        },
        { xml, part: cell.part, index },
      );
    assert.deepEqual(await readNote(after), [
      type,
      expected.notes[0].step,
      expected.notes[0].octave,
      expected.articulations.includes('staccato'),
    ]);
    console.log('Export verified:', await readNote(before), '->', await readNote(after));
    await click('Back to preview');
    await click('Review notes');
    await settled();
    if (await btn('Original').count()) {
      await click('Original');
      await btn('Restore this bar').waitFor();
      assert.equal(await page.locator('.rv-rhythm .edited').count(), 0, 'Original must show engine original');
      await shot('original');
      await revise(() => click('Restore this bar'));
      assert.deepEqual(await readNote(await exported('restored')), await readNote(before));
      await shot('restored');
    } else missing.add('Original and Restore require BarView.changed and the original route.');
    await choose.click();
    await revise(() => key('t'));
    await shot('tie');
    await revise(() => click('sharp'));
    await shot('accidental');
    await btn('sixteenth').hover();
    await shot('reflow');
    await click('Zoom in');
    await shot('zoom');
    await click('Fit');
    // Exercise a failed engraving after a successful engine write. The drawing retries the original engine XML.
    await page.evaluate(() => {
      const serialize = XMLSerializer.prototype.serializeToString;
      XMLSerializer.prototype.serializeToString = function (doc) {
        if (doc.querySelector?.('score-partwise')) {
          XMLSerializer.prototype.serializeToString = serialize;
          throw Error('Drawing unavailable');
        }
        return serialize.call(this, doc);
      };
    });
    await revise(() => key('.'));
    await page.getByText('Saved. The drawing is not ready.', { exact: false }).first().waitFor();
    await shot('drawing-failed');
    await click('Try again');
    await page.locator('.rv-verovio g.staff').first().waitFor();
    await shot('drawing-retried');
    if (size === '1100x700' && theme === 'light') {
      assert.ok(
        await btn(/^Add note/).evaluate((el) => {
          const r = el.getBoundingClientRect();
          return el.contains(document.elementFromPoint(r.left + 8, r.bottom - 2));
        }),
        'Add note must be visible without scrolling the inspector',
      );
      await shot('doubtful-add-note');
    }
    await click('Keys');
    await shot('keys');
    await page.keyboard.press('Escape');
    await key('n');
    await shot('add-note');
    await aim(20, false);
    await shot('insert-high');
    await revise(() => key('Enter'));
    await shot('inserted');
    await key('n');
    const onHead = await aim(-19, true);
    await shot('insert-low');
    await page.locator('.rv-scan .rv-ghost[data-chord="true"]').waitFor({ state: 'attached' });
    await shot('insert-chord');
    await revise(() => page.mouse.click(...onHead));
    await shot('chord');
    await key('n');
    await key('Escape');
    await key('n');
    const reading = page.locator('.rv-engraved');
    await reading.scrollIntoViewIfNeeded();
    await reading.click({ position: { x: 18, y: 55 } });
    await settled();
    await shot('insert-reading');
    await revise(() => page.locator('.rv-toolbar').getByRole('button', { name: 'Undo', exact: true }).click());
    await key('r');
    await shot('add-rest');
    await revise(() => key('Enter'));
    await shot('inserted-rest');
    await revise(() => key('Delete'));
    await shot('deleted');
    await page.locator('.rv-notice button').click();
    await shot('undo');
    await revise(() => click('Redo'));
    await shot('redo');
    await click('Playback options');
    await shot('play-menu');
    await click('This bar P');
    await page.locator('.rv-play-line').first().waitFor({ state: 'attached' });
    await shot('playing');
    await key('p');
    await page.evaluate(() => {
      const resume = AudioContext.prototype.resume;
      AudioContext.prototype.resume = function () {
        AudioContext.prototype.resume = resume;
        return Promise.reject(Error('No output'));
      };
    });
    await key('p');
    await page.getByText('No sound. Check the sound output of the Mac.').waitFor();
    await shot('no-sound');
    await click('Clef, key, time…');
    await shot('clef');
    await page.getByText(/^Nothing changes\./).waitFor();
    assert.ok(await btn(/^Apply/).isDisabled());
    await shot('range-unchanged');
    await click('Time');
    await shot('time');
    await click('Key');
    await page.getByLabel('Key signature').selectOption(String(start.key.fifths === -2 ? -1 : -2));
    await shot('key');
    await revise(() => click(/^Apply/));
    await shot('applied');
    let capturedReasons = false;
    const captureReasons = async () => {
      const moreReasons = btn(/^\d+ more$/);
      if (capturedReasons || !(await moreReasons.count())) return;
      await shot('reasons');
      await moreReasons.click();
      await shot('reasons-expanded');
      await page.locator('.rv-reason').last().click();
      await shot('reason-selected');
      capturedReasons = true;
    };
    await captureReasons();
    await click('Show marks');
    await shot('marks');
    if (await page.locator('.rv-mark').count()) {
      await page.locator('.rv-mark').first().click({ force: true });
      await shot('mark');
      await click('Draw a mark');
      await page.getByLabel('Musical sign').selectOption('notehead.black');
      const [x, y] = await point(0, false);
      await page.mouse.move(x, y);
      await page.mouse.down();
      await page.mouse.move(x + 10, y + 8);
      await shot('draw');
      await revise(() => page.mouse.up());
      await shot('mark-added');
      await captureReasons();
      await key('Escape');
      await click('Show marks');
      await page.locator('.rv-mark.user').last().click({ force: true });
      await page.getByLabel('Musical sign').selectOption('notehead.half');
      await shot('relabel');
      await revise(() => click('Change'));
      await shot('mark-changed');
      await revise(() => click('Delete mark'));
      await shot('mark-deleted');
    } else missing.add('Mark editing requires BarView.cells[].marks.');
    assert.ok(capturedReasons, 'The walkthrough must capture the expanded reasons and a selected reason.');
    await key('Escape');
    await key('c');
    await settled();
    await shot('checked');
    await revise(() => click('Reopen'));
    await shot('reopened');
    // Keep the inspection names for the row that now contains Make rest.
    const restAction = btn('Make rest');
    await restAction.scrollIntoViewIfNeeded();
    await shot('more');
    assert.ok(
      await restAction.evaluate((el) => {
        const r = el.getBoundingClientRect();
        return [r.top + 1, r.bottom - 1].every((y) => el.contains(document.elementFromPoint(r.left + 12, y)));
      }),
      'Make rest must be visible above the panel foot',
    );
    if (size === '1440x900' && theme === 'light') await shot('more-open');
    await revise(() => click('Make rest'));
    await shot('made-rest');
    await page.locator('.rv-part').click();
    await shot('parts');
    await click('Rename part');
    await shot('rename');
    await page.getByLabel('Part name').fill('Solo violin');
    await revise(() => page.getByLabel('Part name').press('Enter'));
    await shot('renamed');
    await page.locator('.rv-footer button').first().click();
    await shot('progress');
    await key('Escape');
    await surface.focus();
    await page.keyboard.down('Space');
    await shot('clean');
    await page.keyboard.up('Space');
    await revise(() => key('Enter'));
    await shot('step');
    if (await btn(/Next doubtful/).isEnabled()) {
      await page.mouse.move(2, 2);
      await key('d');
      await settled();
      await shot('doubtful');
    }
    // Reach an empty bar through the normal delete action, then insert a full-measure rest.
    const now = await get('document');
    const chosenCell =
      now.cells.find(
        (c) => c.part === now.cursor?.part && c.bar === now.cursor.bar && c.staff === (now.cursor.staff ?? 1),
      ) ?? cell;
    const es = (await barAt(chosenCell)).voices.filter((v) => v.staff === chosenCell.staff).flatMap((v) => v.events);
    for (let i = 0; i < es.reduce((sum, e) => sum + Math.max(1, e.notes.length), 0); i++)
      await revise(() => key('Delete'));
    await btn('Whole-bar rest').waitFor();
    const visibleRests = page.locator('.rv-verovio g:is(.mRest,.rest):visible');
    await page.locator('.rv-verovio g.staff').first().waitFor();
    assert.equal(await visibleRests.count(), 0, 'Empty editable staff shows a padding rest');
    await shot('empty');
    await revise(() => click('Whole-bar rest'));
    await visibleRests.first().waitFor();
    await shot('whole-bar-rest');
    const full = await barAt(chosenCell);
    assert.ok(
      full.voices.some(
        (v) => v.staff === chosenCell.staff && v.events.some((e) => e.kind === 'rest' && e.duration === full.expected),
      ),
    );
    // Visit the final bar without checking the intervening bars.
    for (let i = 0; i <= doc.bars.length && !(await page.getByText(/^End of .+\.$/).count()); i++) {
      await click('Next bar');
      await settled();
    }
    await shot('end-open');
    for (let i = 0; i <= doc.cells.length && !(await page.getByText(/ is done\.$/).count()); i++) {
      await page.locator('.rv-check-area .rv-primary').click();
      await settled();
    }
    await shot('part-done');
    await page.locator('.rv-check-area .rv-primary').click();
    await settled();
    await key('l');
    await page.locator('.rv-play-line').first().waitFor({ state: 'attached' });
    await shot('lead-in-playing');
    await key('p');
    await key('Shift+p');
    await page.locator('.rv-play-line').first().waitFor({ state: 'attached' });
    await shot('all-parts-playing');
    await key('p');
    await click('By system');
    await shot('order-system');
    // End the pass from its usual primary action, including any earlier open bars.
    for (let i = 0; i < doc.cells.length * 2 + 2; i++) {
      if (await page.getByText(/^All \d+ bars are checked\.$/).count()) break;
      await page.locator('.rv-check-area .rv-primary').click();
      await settled();
    }
    await page.getByText(/^All \d+ bars are checked\.$/).waitFor();
    await shot('all-checked');
    // Stop only this disposable app's own engine. It restarts once automatically, then offers Restart.
    const parent = app.process().pid;
    let previous;
    for (let death = 0; death < 2; death++) {
      let enginePid;
      for (let i = 0; i < 100 && !enginePid; i++) {
        const children = execFileSync('ps', ['-o', 'pid=', '--ppid', String(parent)], { encoding: 'utf8' })
          .trim()
          .split(/\s+/);
        for (const pid of children) {
          const args = await readFile('/proc/' + pid + '/cmdline', 'utf8').catch(() => '');
          const argv = args.split('\0');
          if (
            pid !== previous &&
            argv.includes('scorista.service') &&
            argv.includes(join(userData, 'projects')) &&
            argv[argv.indexOf('--parent-pid') + 1] === String(parent)
          )
            enginePid = pid;
        }
        if (!enginePid) await delay(100);
      }
      assert.ok(enginePid, 'Locate the fresh app’s child engine');
      await get('document'); // The replacement must have published its port and reopened this project.
      process.kill(Number(enginePid), 'SIGTERM');
      previous = enginePid;
    }
    await page.getByText('Reading stopped. Pages already read are kept.').waitFor();
    await shot('engine-stopped', true);
    await click('Restart');
    await btn('Restart').waitFor({ state: 'hidden' });
    assert.equal((await get('document')).progress.checked, doc.cells.length);
    await shot('engine-restarted');
  } catch (e) {
    console.error(score, size, theme, (await page.locator('body').innerText()).slice(-1800));
    throw e;
  } finally {
    await app.close();
    await rm(config, { recursive: true, force: true });
  }
}
const failures = [];
for (const score of onlyScore ? [onlyScore] : [...Object.keys(scores), 'partial'])
  for (const size of onlySize ? [onlySize] : sizes)
    for (const theme of onlyTheme ? [onlyTheme] : themes)
      try {
        await walk(score, size, theme);
      } catch (error) {
        console.error(error);
        failures.push(score + '/' + size + '/' + theme);
      }
if (missing.size || failures.length) throw Error([...missing, ...failures].join('\n'));
