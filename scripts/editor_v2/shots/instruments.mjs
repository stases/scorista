// On delta under Xvfb, from a built checkout:
// node scripts/editor_v2/shots/instruments.mjs logs/shots3 [1440x900|1100x700] [light|dark]
import assert from 'node:assert/strict';
import { chmod, copyFile, mkdir, mkdtemp, rm, stat } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../../..');
const appPath = join(root, 'app');
const requireApp = createRequire(join(appPath, 'package.json'));
const { _electron } = requireApp('playwright');
const data = process.env.SCORISTA_DATA;
const [output, onlySize, onlyTheme] = process.argv.slice(2);
const sizes = ['1440x900', '1100x700'], themes = ['light', 'dark'];
assert.ok(output && data && (!onlySize || sizes.includes(onlySize)) && (!onlyTheme || themes.includes(onlyTheme)), 'See usage above.');
const dest = resolve(output);
await mkdir(dest, { recursive: true });
const inputs = ['beethoven21_1/clean/pages/0001', 'beethoven21_1h/clean/pages/0002', 'beethoven21_1h/clean/pages/0003']
  .map(dir => join(data, 'tmp/orch/rendered/a4', dir, 'page.png'));
const labels = ['full', 'later-1', 'later-2'];

async function walk(size, theme) {
  const config = await mkdtemp(join(tmpdir(), 'scorista-instruments-'));
  const [width, height] = size.split('x').map(Number);
  const app = await _electron.launch({
    executablePath: process.env.SCORISTA_ELECTRON || requireApp('electron'),
    args: [appPath, '--no-sandbox', '--disable-dev-shm-usage'],
    cwd: appPath,
    env: { ...process.env, PYTHONPATH: join(root, 'src'), SCORISTA_MODELS: process.env.SCORISTA_MODELS ||
      join(data, 'tmp/night/ed-build/models'), XDG_CONFIG_HOME: config },
  });
  const page = await app.firstWindow();
  page.setDefaultTimeout(20000);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const btn = name => page.getByRole('button', { name, exact: typeof name === 'string' });
  const click = name => btn(name).click();
  try {
    await app.evaluate(({ BrowserWindow }, [w,h]) => {
      const win = BrowserWindow.getAllWindows()[0];
      win.setMenuBarVisibility(false);
      win.setContentSize(w,h);
    }, [width,height]);
    await page.setViewportSize({ width, height });
    const files = inputs.map((_, i) => join(config, 'Symphony page ' + (i+1) + '.png'));
    await Promise.all(files.map((file, i) => copyFile(inputs[i], file)));
    await app.evaluate(({ dialog }, filePaths) => {
      dialog.showOpenDialog = async () => ({ canceled: false, filePaths });
    }, files);
    await click('Open…');
    await btn('Review notes').waitFor({ timeout: 240000 });
    if (!await page.locator('.sv.t-' + theme).count()) await click('Switch between light and dark');
    const [doc] = await page.evaluate(async () => (await window.scorista.flow.state()).documents);
    assert.equal(doc.pages, 3);
    const id = doc.id;
    const structure = () => page.evaluate(async id => {
      const response = await window.scorista.flow.editor(id, 'GET', '/editor/structure');
      if (response.status !== 200) throw Error('Structure status ' + response.status);
      return JSON.parse(new TextDecoder().decode(response.body));
    }, id);
    const view = await structure();
    console.log('Systems', view.systems.map(s => [s.page,s.staves.length,s.staves.filter(r=>r.label).length,s.joined?.kind]));
    console.log('Questions', view.questions.map(q=>[q.page,q.kind,q.staves.length]));
    assert.deepEqual(view.systems.map(s => s.staves.length), [18,18,18]);
    assert.deepEqual(view.questions, [], 'These pages now have questions. Include their cards in the walk.');
    const shot = async name => {
      await page.evaluate(async () => {
        await Promise.all([...document.images].filter(img => img.getClientRects().length && img.src).map(img => img.decode()));
        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      });
      assert.deepEqual(await page.evaluate(() => [innerWidth, innerHeight]), [width,height]);
      assert.deepEqual(errors, []);
      const file = size + '-' + theme + '-' + name + '.png';
      await page.screenshot({ path:join(dest,file) });
      console.log(file);
    };
    const settings = name => page.getByRole('radio', { name, exact:true });
    await click('Boxes');
    for (const [i,label] of labels.entries()) {
      await click('Page ' + (i+1));
      await page.locator('.panes .page.scan img').first().waitFor();
      await shot(label+'-preview');
      await page.keyboard.press('Control+,');
      const ask = settings('Ask when unsure'), auto = settings('Decide automatically');
      await page.getByRole('radio', { name:'Ask when unsure', checked:true }).waitFor();
      const prefix = i === 0 ? '' : label+'-';
      await shot(prefix+'settings-ask');
      await auto.click();
      await page.getByRole('radio', { name:'Decide automatically', checked:true }).waitFor();
      await shot(prefix+'settings-auto');
      await ask.click();
      await page.getByRole('radio', { name:'Ask when unsure', checked:true }).waitFor();
      await click('Close Settings');
    }

    const openInstruments = async () => {
      await click('Review notes');
      await click('Instruments');
      await page.locator('.row-page > img').waitFor();
    };
    const go = i => page.getByRole('combobox', { name:'Score page', exact:true }).selectOption(String(i));
    const paper = page.locator('.row-page'), chips = paper.locator('.staff-chip');
    const menu = page.getByRole('dialog', { name:'Name instruments' });
    const closeMenu = async () => {
      await page.keyboard.press('Escape');
      await menu.waitFor({ state:'detached' });
    };
    const grid = page.locator('.match-grid');
    const project = join(await app.evaluate(({ app }) => app.getPath('userData')), 'projects', id);
    assert.ok(project.startsWith(config+'/'));
    const mode = (await stat(project)).mode;
    for (const [i,label] of labels.entries()) {
      await openInstruments();
      const take = state => shot(label+'-'+state);
      if (i === 0) {
        await click('Look again');
        await page.locator('.proposal').waitFor();
        await take('proposal');
        await page.locator('.proposal .solid').click();
      } else await go(i);
      await page.locator('.done-message').waitFor();
      await take('done');

      const drag = async (rows, capture) => {
        const first = await chips.nth((await chips.count())-rows).boundingBox();
        const last = await chips.last().boundingBox();
        const x = (await paper.boundingBox()).x + 8;
        await page.mouse.move(x, first.y + first.height/2);
        await page.mouse.down();
        await page.mouse.move(x, last.y + last.height/2, { steps:8 });
        await page.getByText(rows+' staves', { exact:true }).waitFor();
        if (capture) await take('drag-band');
        await page.mouse.up();
        await menu.waitFor();
      };
      await drag(4, false);
      await menu.getByRole('button', { name:/^Strings/ }).click();
      await menu.getByRole('checkbox').first().waitFor();
      await take('four-staves');
      await closeMenu();
      await drag(5, true);
      await take('group-menu');
      await click('One instrument…');
      await menu.getByLabel('Type a name').fill('Piano');
      await take('one-instrument');
      await closeMenu();

      // Select a real printed label that the live matcher finds on another system.
      const sys = view.systems[i];
      const clarinet = sys.staves.findIndex(staff => /clarinet/i.test(view.parts.find(p => p.id === staff.part)?.name ?? ''));
      const candidates = [...sys.staves.keys()].sort((a,b) => Number(b === clarinet) - Number(a === clarinet));
      let row = -1;
      for (const j of candidates) {
        const staff = sys.staves[j];
        if (!staff.label) continue;
        const found = await page.evaluate(async ({ id,page,block }) => {
          const r = await window.scorista.flow.editor(id,'POST','/editor/structure/match',{ page,block });
          if (r.status !== 200) throw Error('Match status '+r.status);
          return JSON.parse(new TextDecoder().decode(r.body)).length;
        }, { id,page:sys.page,block:staff.label.block });
        if (found) { row=j; break; }
      }
      assert.ok(row >= 0, 'No matching printed label on '+sys.page);
      await chips.nth(row).click();
      await menu.waitFor();
      await take('chip-menu');
      const name = menu.getByLabel('Type a name');
      await name.fill('Clarinet in A');
      await take('type-name');
      await name.press('Enter');
      await grid.waitFor();
      await take('matches');
      await grid.getByRole('button').first().click();
      await take('matches-off');
      const before = (await structure()).revision;
      await chmod(project, 0o500);
      try {
        await click(/^Yes, all /);
        await page.getByText('Not saved.', { exact:true }).waitFor();
        await take('save-failed');
        assert.equal((await structure()).revision, before);
      } finally {
        await chmod(project, mode);
      }

      if (i === 0) {
        // Drop the actual refresh connection once, after the engine commits the retry.
        await app.evaluate(() => {
          const channel = process.getBuiltinModule('diagnostics_channel').channel('undici:client:sendHeaders');
          const interrupt = ({ request,socket }) => {
            if (request.path !== '/editor/structure' || request.method !== 'GET') return;
            channel.unsubscribe(interrupt);
            socket.destroy();
          };
          channel.subscribe(interrupt);
        });
      }
      await click('Try again');
      if (i === 0) {
        await page.getByText('Saved.', { exact:true }).waitFor();
        await shot('saved-refresh-failed');
        assert.equal((await structure()).revision, before+1);
        await click('Try again');
      }
      await page.locator('.instrument-error').waitFor({ state:'detached' });
      await grid.waitFor({ state:'detached' });
      assert.equal((await structure()).revision, before+1);
      await btn('Undo').click();
      await page.locator('footer').getByText(/^Undid/).waitFor();
      await go(i);

      await drag(5, false);
      await menu.getByRole('button', { name:/^Strings/ }).click();
      const status = page.locator('footer').getByText('Strings set on page '+(i+1)+'.');
      await status.waitFor();
      await page.waitForFunction(() => document.querySelector('.instruments .toolbar [role=status]')?.textContent === 'Saved');
      if (await grid.count()) {
        await take('strings-matched');
        // Keep only this system's names. Each printed match is a separate choice.
        while (await grid.count()) {
          await click('Not sure');
          await page.waitForFunction(() => !document.querySelector('.question-panel fieldset:disabled'));
        }
      }
      await take('strings-set');
      await click('Export…');
      await page.locator('.export-parts').waitFor();
      await page.getByRole('radio', { name:/uncompressed/i }).click();
      await take('export');
      await click('Cancel');
      await click('Instrument options');
      await take('options');
      await click('Decide automatically from now on');
      await page.getByText('The app decides the instrument rows. Change this in Settings.', { exact:true }).waitFor();
      await go(i);
      await take('automatic');
      await click('Instrument options');
      await click('Ask when unsure');
      await page.locator('.proposal').waitFor();
      await go(i);
      await click('Instrument options');
      await click('Decide the rest automatically');
      await page.getByText('The app decides the instrument rows. Change this in Settings.', { exact:true }).waitFor();
      await take('decide-rest');
      await btn('Undo').click();
      await page.locator('footer').getByText(/^Undid/).waitFor();
      await click('Back to preview');
    }
  } catch (e) {
    console.error(size, theme, (await page.locator('body').innerText()).slice(-1800));
    throw e;
  } finally {
    await app.close();
    await rm(config, { recursive:true, force:true });
  }
}
for (const size of onlySize ? [onlySize] : sizes)
  for (const theme of onlyTheme ? [onlyTheme] : themes)
    await walk(size, theme);
