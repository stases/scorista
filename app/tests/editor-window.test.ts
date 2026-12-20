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

  const heading = (name: string) => page.getByRole('heading', { name,exact:true });
  const primary = () => page.locator('.question-panel [data-key=Enter]');
  it('starts on the fullest system on page three and requires exactly nine instruments on the shorter system', async () => {
    await open('?nine&later-full'); await button('Answer').click();
    await heading('Is page 3 right?').waitFor();
    await primary().click(); await heading('Which 9 instruments play here?').waitFor();
    expect(await primary().textContent()).toContain('These 9 are right');
    await page.locator('.mapping-labels [aria-pressed=false]').first().click();
    expect(await primary().isDisabled()).toBe(true);
    await page.locator('.mapping-labels [aria-pressed=true]').first().click();
    await primary().click(); await page.locator('.done-message').waitFor();
    expect((await commands())[0].ops[0]).toMatchObject({ op:'structure.assign',value:{ staves:expect.any(Array) } });
    const first = (await commands())[0].ops[0];
    expect(first.op === 'structure.assign' && first.value.staves.length).toBe(9);
  });

  it('opens the fullest page first and advances across pages, keeps skipped questions and marks a split system', async () => {
    await review();
    await heading('Is page 1 right?').waitFor();
    expect(await page.locator('.waiting-question').count()).toBe(3);
    await page.keyboard.press('Enter');
    await heading('What does this label say?').waitFor();
    await button('Not sure').click();
    await heading('Which instruments are these 2 staves?').waitFor();
    expect(await page.locator('.question-picture image').count()).toBe(1);
    expect(await page.locator('.fit-options image').count()).toBe(4);
    expect(await page.getByTitle('The app split this system', { exact:true }).count()).toBe(2);
    expect(await page.locator('.joined-note').allTextContents()).toEqual(['Page 2: the app reads 2 systems here.']);
    await button('Another…').click();
    await heading('Which instruments play here?').waitFor();
    await button('Not sure').click();
    await page.locator('.waiting-question').filter({ hasText:'Which instruments are these 2 staves?' }).click();
    await page.keyboard.press('2');
    await heading('Which 3 instruments play here?').waitFor();
    expect(await page.getByTitle('The app joined these systems', { exact:true }).count()).toBe(1);
    expect(await page.locator('.joined-note').innerText()).toBe('Page 3: the app reads these staves as one system.');
    expect((await commands())[0].ops).toEqual([{ op:'structure.assign',value:{ staves:[
      { page:'0002',staff:'st1',part_of:{ page:'0001',staff:'st2' } },{ page:'0002',staff:'st2',part_of:{ page:'0001',staff:'st3' } },
    ] } }]);
    expect(await page.locator('.mapping-labels button').count()).toBe(8);
    await page.getByRole('button',{ name:'Include Horn, row 3' }).click();
    expect(await primary().isDisabled()).toBe(true);
    await page.getByRole('button',{ name:'Include Part 4, row 4' }).click();
    await primary().click();
    await page.getByText('1 question',{ exact:true }).waitFor();
    expect(await page.locator('.doubt-dot[title]').count()).toBe(1);
    expect(await page.locator('.answer-line').count()).toBe(3);
    expect(await page.locator('.answer-line ~ .waiting-question').count()).toBe(0);
    await page.locator('.answer-line').filter({ hasText:'Page 2' }).click();
    await heading('Which instruments are these 2 staves?').waitFor();
  });

  it('submits the source and selected pictures together, then shows done only when the last question is answered', async () => {
    await review(); await primary().click(); await page.keyboard.press('2');
    await heading('The same label in 2 more places').waitFor();
    expect(await commands()).toEqual([]);
    expect(await page.locator('.match-grid [aria-pressed=true]').count()).toBe(2);
    await page.locator('.match-grid button').first().click();
    expect(await primary().innerText()).toMatch(/^Yes\s+↵$/);
    await page.keyboard.press('Enter');
    await heading('Which instruments are these 2 staves?').waitFor();
    expect((await commands())[0].ops).toEqual([{ op:'structure.assign',value:{ staves:[
      { page:'0001',staff:'st1',part_of:{ page:'0001',staff:'st2' } },{ page:'0003',staff:'st1',part_of:{ page:'0001',staff:'st2' } },
    ] } }]);
    await page.keyboard.press('1'); await heading('Which 3 instruments play here?').waitFor();
    if (await primary().isDisabled()) await page.getByRole('button',{ name:'Include Flute, row 1' }).click();
    await primary().click(); await page.getByText('All instruments are set.',{ exact:false }).waitFor();
    expect(await page.locator('.instrument-pages .doubt-dot').count()).toBe(0);
    await page.keyboard.press('Enter'); await page.getByRole('region',{ name:'Reviewing notes' }).waitFor();
    await button('Instruments…').click();
    await heading('Is page 1 right?').waitFor();
    expect(await page.locator('.question-count').innerText()).toBe('No questions');
    await page.getByLabel('Score page', { exact:true }).selectOption('1');
    await page.locator('.done-message').waitFor();
    expect(await page.locator('.waiting-question, .answer-line').count()).toBe(0);
    await page.getByLabel('Score page', { exact:true }).selectOption('0');
    await primary().click();
    await page.getByText('Page 1 · Looks right', { exact:false }).waitFor();
    expect(await page.locator('.waiting-question').count()).toBe(0);
  });

  it('keeps only the source answer when all matching pictures are off', async () => {
    await review(); await primary().click(); await page.keyboard.press('2');
    const pictures = page.locator('.match-grid button');
    await pictures.first().click();
    await pictures.last().click();
    expect(await primary().innerText()).toMatch(/^None of them\s+↵$/);
    await primary().click();
    await heading('Which instruments are these 2 staves?').waitFor();
    expect((await commands())[0].ops).toEqual([{ op:'structure.assign',value:{ staves:[
      { page:'0001',staff:'st1',part_of:{ page:'0001',staff:'st2' } },
    ] } }]);
  });

  it('names a five-staff group with one command and one undo', async () => {
    await review(); await heading('Is page 1 right?').waitFor();
    const chips = page.locator('.staff-chip');
    const first = (await chips.nth(3).boundingBox())!, last = (await chips.nth(7).boundingBox())!;
    await page.mouse.move(first.x+4,first.y+first.height/2); await page.mouse.down();
    await page.mouse.move(last.x+4,last.y+last.height/2,{ steps:8 });
    const count = page.getByText('5 staves',{ exact:true });
    await count.waitFor(); await page.mouse.up();
    const picker = page.getByRole('dialog',{ name:'Name instruments' });
    await picker.waitFor();
    const band = (await count.boundingBox())!, menu = (await picker.boundingBox())!;
    expect(band.x).toBeGreaterThan(first.x + first.width);
    expect(band.y + band.height <= menu.y || menu.y + menu.height <= band.y ||
      band.x + band.width <= menu.x || menu.x + menu.width <= band.x).toBe(true);
    await page.getByRole('button',{ name:/^Strings/ }).click();
    await page.getByText('Strings set on page 1.').waitFor();
    const names = ['Violin I','Violin II','Viola','Violoncello','Double bass'];
    expect(await page.locator('.staff-chip.user').allTextContents()).toEqual(names);
    const writes = await commands();
    expect(writes.length).toBe(1);
    expect(writes[0].ops).toEqual([{ op:'structure.assign',value:{ staves:names.map((_,i) => ({
      page:'0001',staff:'st'+(i+4),part_of:{ page:'0001',staff:'st'+(i+4) },
    })) } },...names.map((value,i) => ({ op:'part.name',target:{ page:'0001',staff:'st'+(i+4) },value }))]);
    await page.evaluate(() => window.dispatchEvent(new CustomEvent('test-menu',{ detail:'undo' })));
    await page.getByText('Undid: Set instrument').waitFor();
    expect(await page.locator('.staff-chip.user').count()).toBe(0);
    expect(await page.evaluate(() => (window as unknown as { historyCalls: string[] }).historyCalls)).toEqual(['undo']);
  });

  it('opens a chip, accepts a typed name, and keeps the source when the user skips its matches', async () => {
    await review(); await page.locator('.staff-chip').first().click();
    const field = page.getByRole('dialog',{ name:'Name instruments' }).getByLabel('Type a name');
    await field.fill('Cor anglais'); await field.press('Enter');
    await heading('The same label in 2 more places').waitFor(); await button('Not sure').click();
    await page.locator('.staff-chip.user').waitFor();
    expect((await commands())[0].ops[1]).toEqual({ op:'part.name',target:{ page:'0001',staff:'st1' },value:'Cor anglais' });
  });

  it('spans an unnamed staff with one group line and offers only named parts in its menu', async () => {
    await review(); await heading('Is page 1 right?').waitFor();
    await page.getByLabel('Score page', { exact:true }).selectOption('1');
    const lowerSystem = page.locator('.row-page > div').nth(1);
    const woodwinds = lowerSystem.locator('.staff-group');
    expect(await woodwinds.allTextContents()).toEqual(['Woodwinds']);
    const group = (await woodwinds.boundingBox())!;
    const unnamed = lowerSystem.getByRole('button', { name:'System 2, staff 2: Part 6' });
    const chip = (await unnamed.boundingBox())!;
    expect(chip.y).toBeGreaterThan(group.y);
    expect(chip.y + chip.height).toBeLessThan(group.y + group.height);
    await unnamed.click();
    const menu = page.getByRole('dialog', { name:'Name instruments' });
    expect(await menu.getByRole('button').allTextContents()).toEqual(['Horn','Oboe','Flute']);
    const field = menu.getByLabel('Type a name');
    await field.fill('Clarinet 2'); await field.press('Enter');
    await heading('What does this label say?').waitFor();
    await page.getByLabel('Score page', { exact:true }).selectOption('1');
    await lowerSystem.getByRole('button', { name:'System 2, staff 2: Clarinet 2' }).waitFor();
    expect((await commands())[0].ops).toContainEqual({ op:'part.name',target:{ page:'0001',staff:'st6' },value:'Clarinet 2' });
  });

  it('retains the pending assignment after a refused save and retries it once', async () => {
    await open('?refuse-once'); await button('Answer').click(); await primary().click();
    await page.keyboard.press('2'); await primary().click();
    await page.getByText('Not saved. Your change is still on screen.').waitFor();
    expect(await page.locator('.staff-chip.user').first().textContent()).toBe('Oboe');
    expect(await commands()).toEqual([]);
    await button('Try again').click(); await heading('Which instruments are these 2 staves?').waitFor();
    expect((await commands()).length).toBe(1);
  });

  it('keeps the existing row when the print is not an instrument name, without matching that text', async () => {
    await review(); await primary().click(); await button('Not a name').click();
    await heading('Which instruments are these 2 staves?').waitFor();
    expect((await commands())[0].ops).toEqual([{ op:'structure.assign',value:{ staves:[
      { page:'0001',staff:'st1',part_of:{ page:'0001',staff:'st1' } },
    ] } }]);
    expect(await page.evaluate(() => (window as unknown as { lookups:unknown[] }).lookups)).toEqual([]);
    await page.locator('.answer-line').filter({ hasText:'Not a name' }).click();
    await heading('What does this label say?').waitFor();
  });

  it('keeps the remaining questions open when the user chooses the app order for this visit', async () => {
    await review(); await button('Instrument options').click(); await button('Decide the rest automatically').click();
    expect(await page.getByText('The app decides the instrument rows. Change this in Settings.', { exact:true }).count()).toBe(1);
    expect(await page.locator('.waiting-question').count()).toBe(0);
    await primary().click(); await button('Back to preview').click(); await page.getByText('Instruments not checked').waitFor();
    await button('Check').click(); await heading('Is page 1 right?').waitFor();
    expect(await commands()).toEqual([]);
  });

  it('shows the preview line, skips without a command, and changes the project setting from either place', async () => {
    await open(); await page.getByText('3 questions about the instruments').waitFor();
    await button('Skip').click(); await page.getByText('Instruments not checked').waitFor();
    await button('Review notes').click(); await page.getByRole('region',{ name:'Reviewing notes' }).waitFor();
    await button('Back to preview').click(); await button('Check').click();
    await button('Instrument options').click(); await button('Decide automatically from now on').click();
    await page.getByText('No questions',{ exact:true }).waitFor();
    await button('Back to preview').click(); await button('Review notes').waitFor();
    expect(await page.locator('.instrument-banner').count()).toBe(0);
    await page.keyboard.press('Control+,');
    await heading('Instrument rows').waitFor();
    expect(await page.getByRole('radio',{ name:'Decide automatically' }).getAttribute('aria-checked')).toBe('true');
    await page.getByRole('radio',{ name:'Ask when unsure' }).click(); await page.keyboard.press('Escape');
    await button('Answer').click(); await button('Skip').click();
    await button('Back to preview').click(); await page.getByText('Instruments not checked').waitFor();
    expect(await commands()).toEqual([]);
    await open('?reading'); expect(await button('Review notes').count()).toBe(0);
  });

  it('opens Instruments on Answer even when Review notes would start on a bar', async () => {
    await open('?notes'); await button('Answer').click(); await heading('Is page 1 right?').waitFor();
  });

  it('splits and joins systems with no question open and the setting on automatic, as ordinary undoable commands', async () => {
    await open('?auto'); await button('Review notes').click();
    await button('Instruments…').click();
    await heading('Instruments').waitFor();
    expect(await page.locator('.system-gap').count()).toBe(0);
    await button('Split or join systems…').click();
    await heading('Systems on page 1').waitFor();
    await page.getByText('Staves in one system play together. A new system holds the next bars.').waitFor();
    // One system of eight staves: seven places to split, none to join, and nothing sent yet.
    expect(await page.locator('.system-gap.split button').count()).toBe(7);
    expect(await page.locator('.system-gap.join').count()).toBe(0);
    expect(await commands()).toEqual([]);
    await button('Start a new system at staff 4 of system 1').click();
    await page.getByText('New system on page 1.').waitFor();
    expect((await commands()).map((c) => c.ops)).toEqual([[{ op:'structure.break',target:{ page:'0001',staff:'st4' },value:true }]]);
    expect(await page.locator('.system-bracket').count()).toBe(2);
    // Reach Join from the keyboard: Tab from the last split above it, then Return.
    await button('Start a new system at staff 3 of system 1').focus();
    await page.keyboard.press('Tab');
    expect(await page.evaluate(() => document.activeElement?.getAttribute('aria-label'))).toBe('Join system 2 with system 1');
    await page.keyboard.press('Enter');
    await page.getByText('Systems joined on page 1.').waitFor();
    expect((await commands())[1].ops).toEqual([{ op:'structure.break',target:{ page:'0001',staff:'st4' },value:false }]);
    expect(await page.locator('.system-bracket').count()).toBe(1);
    await page.locator('footer').getByRole('button',{ name:'Undo',exact:true }).click();
    await page.getByText('Undid: Set instrument').waitFor();
    expect(await page.locator('.system-bracket').count()).toBe(2);
    await heading('Systems on page 1').waitFor();
    expect(await page.evaluate(() => (window as unknown as { historyCalls: string[] }).historyCalls)).toEqual(['undo']);
    await page.keyboard.press('Escape');
    await page.getByText('The app decides the instrument rows. Change this in Settings.').waitFor();
    expect(await page.locator('.system-gap').count()).toBe(0);
  });

  it('keeps the page as it was and shows the engine refusal when a split is refused', async () => {
    await open('?refuse-break'); await button('Answer').click(); await heading('Is page 1 right?').waitFor();
    await button('Split or join systems…').click();
    await button('Start a new system at staff 2 of system 1').click();
    await page.locator('.instrument-error').filter({ hasText:'This staff cannot start a system.' }).waitFor();
    expect(await page.locator('.system-bracket').count()).toBe(1);
    expect(await commands()).toEqual([]);
    expect(await page.getByText('New system on page 1.').count()).toBe(0);
    await page.getByRole('button',{ name:/^Done/ }).click();
    await heading('Is page 1 right?').waitFor();
  });

  it('shows the warnings about the whole score once in the preview and in the export, with a way to Instruments', async () => {
    await open('?notices&notes');
    const text = 'Clarinet in A: written pitch is shown; it sounds a minor third lower.';
    await page.getByText(text).waitFor();
    expect(await page.getByText(text).count()).toBe(1);
    await button('Review notes').click(); await page.getByRole('region',{ name:'Reviewing notes' }).waitFor();
    await page.evaluate(() => window.dispatchEvent(new CustomEvent('test-menu',{ detail:'export' })));
    const sheet = page.getByRole('dialog',{ name:'Export' });
    await sheet.getByText(text).waitFor();
    expect(await sheet.getByText(text).count()).toBe(1);
    expect(await sheet.getByText('Two staves may be one part. Check the instruments.').count()).toBe(1);
    expect(await button('Export').evaluate((b) => document.activeElement === b)).toBe(true);
    await sheet.getByRole('button',{ name:'Instruments…' }).click();
    await sheet.waitFor({ state:'detached' });
    await heading('Instruments').waitFor();
    expect(await commands()).toEqual([]);
  });

  it('opens the export sheet from notes, focuses Export, and sends the selected format to save', async () => {
    await open('?notes'); await button('Review notes').click();
    await page.getByRole('region',{ name:'Reviewing notes' }).waitFor();
    await page.evaluate(() => window.dispatchEvent(new CustomEvent('test-menu',{ detail:'export' })));
    const sheet = page.getByRole('dialog',{ name:'Export' });
    await sheet.getByText('8 of 12 bars are not checked. The file lists them.').waitFor();
    expect(await sheet.locator('.export-parts small').allTextContents()).toEqual(['3 of 3','0 of 3','1 of 3','0 of 3']);
    expect(await sheet.getByRole('radio').count()).toBe(4);
    expect(await sheet.locator('[aria-checked=true] .radio').evaluate(el => getComputedStyle(el).borderLeftColor)).toBe('rgb(21, 23, 26)');
    expect(await sheet.locator('.ext').first().evaluate(el => getComputedStyle(el).fontFamily === getComputedStyle(el.parentElement!).fontFamily)).toBe(true);
    expect(await sheet.getByText('Page 2: one system read as two.').count()).toBe(1);
    expect(await button('Export').evaluate((b) => document.activeElement === b)).toBe(true);
    await page.keyboard.press('Enter'); await sheet.waitFor({ state:'detached' });
    expect(await page.evaluate(() => (window as unknown as { exported:string }).exported)).toBe('mxl');
  });
});
