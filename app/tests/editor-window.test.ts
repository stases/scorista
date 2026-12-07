import { fileURLToPath } from 'node:url';
import { chromium, type Browser, type Page } from 'playwright';
import { createServer, type ViteDevServer } from 'vite';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import type { CommandRequest } from '../src/shared/editor';

// A window with the test preload and the other package's notes pass replaced. Run under Xvfb like the app e2e tests.
describe.skipIf(!process.env.DISPLAY && process.platform === 'linux')('the structure window', () => {
  let vite: ViteDevServer, browser: Browser, page: Page;
  const root = fileURLToPath(new URL('../', import.meta.url));
  beforeAll(async () => {
    vite = await createServer({ root, resolve: { alias: { '../review/NotesPass': root + 'tests/editor-placeholder.tsx' } },
      server: { host: '127.0.0.1', port: 0 }, logLevel: 'error' });
    await vite.listen();
    browser = await chromium.launch();
  }, 60000);
  beforeEach(async () => {
    page = await browser.newPage();
    await page.route('**/fixture.html*', async (route) => {
      const body = await vite.transformIndexHtml('/fixture.html', '<div id="root"></div><script type="module" src="/tests/editor-window.tsx"></script>');
      await route.fulfill({ contentType: 'text/html', body });
    });
  });
  afterEach(async () => { await page?.close(); });
  afterAll(async () => { await browser?.close(); await vite?.close(); });
  async function open(query = '') {
    await page.goto(vite.resolvedUrls!.local[0] + 'fixture.html' + query);
    await page.getByText('Boxes', { exact: true }).waitFor();
  }
  async function review() { await open(); await page.getByRole('button', { name: 'Review notes' }).click(); }
  const button = (name: string) => page.getByRole('button', { name, exact: true });
  const commands = () => page.evaluate(() => (window as unknown as { writes: CommandRequest[] }).writes);

  it('enters either pass, returns to instruments, sends one menu command and goes back to preview', async () => {
    await review();
    await page.getByRole('heading', { name: 'Instrument rows' }).waitFor();
    await page.evaluate(() => window.dispatchEvent(new CustomEvent('test-menu', { detail: 'undo' })));
    await page.getByText('Undid: Set instrument').waitFor();
    expect(await page.evaluate(() => (window as unknown as { historyCalls: string[] }).historyCalls)).toEqual(['undo']);
    await button('Continue to notes').click();
    await button('Instrument rows…').click();
    await button('Back to preview').click();
    await button('Review notes').waitFor();
    await open('?notes');
    await button('Review notes').click();
    await page.getByRole('region', { name: 'Reviewing notes' }).waitFor();
    await page.evaluate(() => window.dispatchEvent(new CustomEvent('test-menu', { detail: 'export' })));
    expect(await page.getByRole('dialog', { name: 'Export' }).getByRole('radio').count()).toBe(4);
    await button('Cancel').click();
    await button('Back to preview').click();
    await button('Review notes').waitFor();
    await open('?reading');
    expect(await button('Review notes').count()).toBe(0);
  });

  it('shows both fits and confirms the prefilled shorter system with one changed staff', async () => {
    await review();
    expect(await page.locator('.fit-options button').count()).toBe(2);
    await page.locator('.fit-options button').last().click();
    await page.getByText('Saved', { exact: true }).waitFor();
    expect((await commands())[0].ops).toEqual([{ op: 'structure.assign', value: { staves: [
      { page: '0001', staff: 'st1', part_of: { page: '0001', staff: 'st2' } },
      { page: '0001', staff: 'st2', part_of: { page: '0001', staff: 'st3' } },
    ] } }]);
    const picker = page.getByRole('combobox', { name: 'Instrument for staff 3', exact: true });
    expect(await picker.inputValue()).toBe('p2');
    await picker.selectOption('p0');
    await button('Confirm these 3 staves').click();
    expect((await commands())[1].ops[0]).toMatchObject({ op: 'structure.assign', value: { staves: [
      { staff: 'st1' }, { staff: 'st2' }, { staff: 'st3', part_of: { staff: 'st1' } },
    ] } });
  });

  it('previews matched labels and submits the source and only ticked staves as one undo step', async () => {
    await review();
    await button('What does this label say?').click();
    await page.getByLabel('Instrument for printed label').selectOption('p1');
    await button('Use Oboe').click();
    await page.getByRole('heading', { name: 'Found on 2 more systems' }).waitFor();
    expect(await commands()).toEqual([]);
    expect(await page.evaluate(() => (window as unknown as { lookups: unknown[] }).lookups)).toEqual([{ page: '0001', block: 't0' }]);
    await page.getByRole('checkbox').first().uncheck();
    await button('Confirm').click();
    await page.getByText('Saved', { exact: true }).waitFor();
    expect(await commands()).toEqual([expect.objectContaining({ base_revision: 3, ops: [{ op: 'structure.assign', value: { staves: [
      { page: '0001', staff: 'st1', part_of: { page: '0001', staff: 'st2' } },
      { page: '0003', staff: 'st1', part_of: { page: '0001', staff: 'st2' } },
    ] } }] })]);
  });

  it('switches modes without writing an assignment and names an unnamed part', async () => {
    await review();
    await button('Decide automatically').click();
    await page.getByRole('heading', { name: 'The app decides the instrument rows.' }).waitFor();
    expect(await page.locator('.waiting-question').count()).toBe(0);
    await button('Ask when unsure').click();
    await page.getByRole('heading', { name: 'Which instruments play these two staves?' }).waitFor();
    expect(await commands()).toEqual([]);
    await button('Rename Part 3').click();
    await page.getByLabel('Instrument name').fill('Cor anglais');
    await button('Save name').click();
    await button('Rename Cor anglais').waitFor();
    expect((await commands())[0].ops).toEqual([{ op: 'part.name', target: { page: '0001', staff: 'st3' }, value: 'Cor anglais' }]);
  });
});
