// Acceptance walks in the built desktop app. Run via the Slurm harness for real inputs.
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import { Walk, repo } from './acceptance-window';
import { shownName } from '../src/renderer/editor/names';

const scratch = process.env.SCORISTA_ACCEPTANCE;
let w: Walk;
afterEach(async () => { await w?.close(); });

async function open(name: string, others: string[] = []) {
  w = new Walk();
  await w.open(name, others);
}
async function checkBars(parts: number, bars: number, visit: (part: number, bar: number) => Promise<void>) {
  await w.button('By system');
  for (let bar = 1; bar <= bars; bar++) {
    for (let part = 1; part <= parts; part++) {
      await w.win.getByRole('heading', { name: 'Bar ' + bar, exact: true }).waitFor();
      const seq = (bar - 1) * parts + part;
      await visit(part, bar);
      await w.changed(() => w.button(/Mark checked/), 'review.set');
      await w.btn(new RegExp('^' + seq + ' of ' + parts * bars + ' bars checked')).waitFor();
    }
  }
}

async function duration(index: number, key: '3' | '4') {
  await w.click(w.event(index));
  await w.changed(() => w.key(key), 'event.duration');
}

// Event ordinals (including rests) of the missing printed dots in the Haydn walk.
const staccatos: Record<string, number[]> = {
  '2/1': [1, 2, 3, 5, 6, 7], '2/2': [1, 2, 3], '2/5': [1, 6], '4/6': [5, 6, 7],
  '3/9': [0, 2], '1/10': [2, 3], '1/12': [2], '2/12': [0, 2], '3/15': [2, 3, 4], '3/16': [3],
};

async function instruments() {
  await w.button('Review notes');
  const panel = w.win.getByRole('heading', { name: 'Instruments', exact: true });
  await panel.or(w.win.getByLabel('Enlarged staff')).first().waitFor();
  if (!(await panel.isVisible())) await w.button(/^(Instruments|Instrument rows…?)$/);
  await panel.waitFor();
}

describe.runIf(scratch)('correcting editor acceptance', () => {
  it('selects half and whole notes through the hollow center in Reading', async () => {
    await open('trio');
    await w.review();
    const first = w.event(0);
    const head = w.win.locator('.rv-engraved [data-key] g.notehead').first();
    for (const [value, duration] of [['1', 'half'], ['0', 'whole']]) {
      await w.changed(() => w.key(value), 'event.duration');
      await expect.poll(() => first.getAttribute('title')).toBe(duration);
      await w.click(w.event(1));
      expect(await first.getAttribute('aria-pressed')).toBe('false');
      // Aim at the center explicitly so hitting only the rim cannot pass.
      await head.waitFor();
      const box = await head.boundingBox();
      if (!box) throw Error('Missing engraved notehead');
      await w.win.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
      await expect.poll(() => first.getAttribute('aria-pressed')).toBe('true');
    }
  });

  it('trio, tie the last D4 across the system break and keep the printed natural', async () => {
    await open('trio');
    await w.review();
    await checkBars(3, 6, async (part, bar) => {
      if (part === 3 && bar === 4) await w.listen('l');
      if (part === 3 && bar === 3) await w.listen('p');
      if (part === 3 && bar === 3) await w.measure('cello 3 tie', async () => {
        await w.click(w.win.getByRole('button', { name: /^Voice 1, note / }).last());
        await w.win.getByRole('heading', { name: /D4 · half/ }).waitFor();
        await w.changed(() => w.key('t'), 'note.tie');
      });
    });
    const result = await w.compare('trio', 18);
    expect(result.differences).toEqual({ 'accidental display': 1 });
    expect(result.accidentals).toEqual([[2, 5]]);
  }, 180000);

  it('quartet, repair the missing viola entry, carried key, sharp and violin rhythms', async () => {
    await open('quartet');
    await w.review();
    await checkBars(4, 17, async (part, bar) => {
      if (part === 4 && bar === 1) {
        await w.win.keyboard.down('Space');
        w.count++;
        try {
          await w.win.locator('.rv-card.clean').waitFor();
        } finally {
          await w.win.keyboard.up('Space');
        }
      }
      if (part === 3 && bar === 8) {
        await w.measure('viola 8 insert F5', () => w.changed(() => w.insert(10, 'end', '3'), 'event.insert'));
        await w.win.getByRole('heading', { name: /F5 · eighth/ }).waitFor();
        await w.measure('viola 8 staccato', () => w.changed(() => w.key('s'), 'event.articulation'));
        await w.listen('p');
      }
      for (const index of staccatos[part + '/' + bar] ?? []) {
        await w.measure(`part ${part} bar ${bar} staccatos`, async () => {
          await w.click(w.event(index));
          expect(await w.btn(/^Staccato/).getAttribute('aria-pressed')).toBe('false');
          await w.changed(() => w.key('s'), 'event.articulation');
        });
      }
      if (part !== 1) return;
      if (bar === 9) {
        await w.measure('violin I 9 carried key', async () => {
          await w.button('Use the previous key from here');
          const sheet = w.win.getByRole('dialog', { name: 'Clef, key, time' });
          expect(await sheet.getByRole('button', { name: 'Key', exact: true }).getAttribute('aria-pressed')).toBe('true');
          expect(await sheet.getByLabel('Key signature').inputValue()).toBe('-1');
          await w.changed(() => w.key('Enter'), 'score.change');
        });
        await w.measure('violin I 9 sharp', async () => {
          await w.click(w.win.getByRole('button', { name: /^Voice 1, note / }).first());
          await w.win.getByRole('heading', { name: /^C6/ }).waitFor();
          await w.changed(() => w.button('sharp'), 'note.accidental');
        });
      }
      if (bar === 11) await w.measure('violin I 11 last E4', () => duration(-1, '4'));
      if (bar === 13) await w.measure('violin I 13 rhythm', async () => {
        const notes = w.win.getByRole('button', { name: /^Voice 1, note / });
        expect(await notes.count()).toBe(12);
        for (let i = 0; i < 12; i++) {
          const eighth = i >= 4 && i < 8;
          if (await notes.nth(i).getAttribute('title') !== (eighth ? 'eighth' : 'sixteenth')) {
            await duration(i, eighth ? '3' : '4');
          }
        }
      });
      if (bar === 13) await w.listen('p');
      if (bar === 15) await w.measure('violin I 15 E4', () => duration(2, '4'));
      if (bar === 17) await w.measure('violin I 17 B flat', async () => {
        await w.click(w.event(5));
        await w.win.getByRole('heading', { name: /^B♭5 · quarter/ }).waitFor();
        await w.changed(() => w.key('3'), 'event.duration');
      });
    });
    const result = await w.compare('quartet', 68);
    expect(result.differences).toEqual({ articulation: 1 });
  }, 360000);

  it('orchestra, confirm the hidden rows, name three parts and repair two deliberate changes', async () => {
    await open('hidden', ['orchestra']);
    await instruments();
    const rows: string[][][] = JSON.parse(readFileSync(path.join(scratch!, 'reference/rows.json'), 'utf8'));
    const chips = w.win.getByRole('button', { name: /^System \d+, staff \d+:/ });
    await chips.first().waitFor();
    expect(rows[0][0]).toHaveLength(18);
    if (!(await w.btn(/^Yes\b/).isVisible())) await w.button(/^Is page 1 right/);
    await w.button(/^Yes\b/);
    for (const [i, page] of rows.entries()) {
      await w.button('Page ' + (i + 1));
      await expect.poll(() => chips.evaluateAll(els => els.map(el => el.getAttribute('aria-label')))).toEqual(
        page.flatMap((rows, sys) => rows.map((part, staff) => `System ${sys + 1}, staff ${staff + 1}: ${shownName(part)}`)));
    }
    await w.button('Back to preview');
    await w.button('Documents');
    await w.choose('orchestra');
    await instruments();
    for (const [staff, name] of [[9, 'Horn I in C'], [10, 'Horn II in C'], [18, 'Double bass']] as const) {
      await w.measure('name ' + name, async () => {
        await w.button(new RegExp('^System 1, staff ' + staff + ':'));
        await w.click(w.win.getByRole('textbox', { name: 'Type a name' }));
        await w.type(name);
        await w.changed(() => w.key('Enter'), 'part.name');
      });
    }
    if (!(await w.btn(/^Yes\b/).isVisible())) await w.button(/^Is page 1 right/);
    await w.button(/^Yes\b/);
    await w.button(/^Correct the notes/);
    await checkBars(18, 4, async (part, bar) => {
      if (part === 1) await w.listen('Shift+p');
      if (part === 1 && bar === 1) {
        await w.measure('insert ledger note', () => w.changed(() => w.insert(16, 'end'), 'event.insert'));
        await w.measure('remove ledger note', () => w.undo());
        await w.measure('raise pitch', async () => {
          await w.click(w.win.getByRole('button', { name: /^Voice 1, note / }).first());
          await w.changed(() => w.key('ArrowUp'), 'note.position');
        });
        await w.measure('repair pitch', () => w.undo());
      }
    });
    const result = await w.compare('orchestra', 72);
    expect(result.differences).toEqual({ 'accidental display': 11 });
    expect(result.accidentals).toEqual([[1, 3], [2, 1], [3, 3], [4, 1], [4, 2], [5, 1],
      [14, 1], [14, 2], [14, 3], [14, 4], [15, 4]]);
  }, 360000);

  it('Haydn 104, answer the printed clarinet label and confirm its match', async () => {
    await open('haydn104');
    await instruments();
    const footer = w.win.locator('footer');
    await footer.getByText('1 question · 3 pages').waitFor();

    async function checkReading() {
      const { bars, rows }: { bars: { exact_notes: number; expected: number }; rows: string[][][] } = w.scoreExport('haydn104');
      expect(bars).toMatchObject({ exact_notes: 399, expected: 432, got: 432, moved: 0 });
      expect(rows.flat().map(sys => sys.length)).toEqual([18, 13, 6, 5, 18]);
      const chips = w.btn(/^System \d+, staff \d+:/);
      for (const [page, systems] of rows.entries()) {
        await w.button('Page ' + (page + 1));
        await expect.poll(() => chips.evaluateAll(els => els.map(el => el.getAttribute('aria-label')))).toEqual(
          systems.flatMap((sys, i) => sys.map((part, j) => `System ${i+1}, staff ${j+1}: ${shownName(part)}`)));
      }
      return { correctStaves: rows.flat(2).length, exactNotes: bars.exact_notes, partBars: bars.expected };
    }

    const original = await w.export();
    const before = await checkReading();
    await w.button('Page 1');
    await w.button(/^Yes\b/);
    await w.win.getByRole('heading', { name: 'What does this label say?' }).waitFor();
    await w.win.getByText('Page 2, staff 6', { exact: true }).waitFor();
    await w.measure('answer Cl 2 and confirm match', async () => {
      await w.button(/^Clarinet 2 in A\s*1$/);
      await w.win.getByRole('heading', { name: 'The same label in 1 more place' }).waitFor();
      expect(await w.btn('Page 3, label 1').getAttribute('aria-pressed')).toBe('true');
      await w.changed(() => w.button('Yes ↵'), 'structure.assign');
    });
    expect(w.log().transactions.at(-1)?.ops).toEqual([{ op: 'structure.assign', value: { staves:
      ['0002','0003'].map(page => ({ page, staff: 'st6', part_of: { page: '0001', staff: 'st6' } })) } }]);
    await footer.getByText('No questions · 3 pages', { exact: true }).waitFor();
    expect((await w.export()).equals(original)).toBe(false);
    const after = await checkReading();
    await w.button('Instrument options');
    await w.button('Decide automatically from now on');
    await w.win.getByText('The app decides the instrument rows. Change this in Settings.').waitFor();
    expect((await w.export()).equals(original)).toBe(true);
    console.log(JSON.stringify({ walk: 'haydn104', before, after, inputs: w.count, corrections: w.counts }));
  });

  for (const file of ['page.png', 'pages.pdf', 'title-and-music.pdf', 'orchestra.png']) {
    it('exports unchanged smoke bytes on ask and auto for ' + file, async () => {
      await open(file);
      const expected = readFileSync(path.join(repo, 'packaging/smoke/reference', file, 'score.musicxml'));
      for (const setting of ['Ask when unsure', 'Decide automatically']) {
        await w.key('Control+,');
        const option = w.win.getByRole('radio', { name: setting });
        if (setting === 'Decide automatically') await w.click(option);
        await expect.poll(() => option.getAttribute('aria-checked')).toBe('true');
        await w.button('Close Settings');
        expect((await w.export()).equals(expected), setting).toBe(true);
        expect(w.log().transactions).toHaveLength(0);
      }
    }, 120000);
  }
});

type Kind = import('../src/shared/editor').Op['op'];
const press = (key: string) => () => w.key(key);
async function drag(from: { x: number; y: number }, dx: number, dy: number) {
  await w.win.mouse.move(from.x, from.y);
  await w.win.mouse.down();
  await w.win.mouse.move(from.x + dx, from.y + dy, { steps: 6 });
  await w.win.mouse.up();
  w.count++;
}
const mark = () => w.win.locator('.rv-scan [data-mark]').first();
const actions = {
  'note.position': press('ArrowUp'),
  'note.accidental': () => w.button('sharp'),
  'note.add': () => w.insert(3, 'head'),
  'note.delete': press('Delete'),
  'note.tie': press('t'),
  'event.duration': press('4'),
  'event.articulation': press('s'),
  'event.fermata': () => w.button('Fermata'),
  'event.tremolo': async () => { await w.win.getByLabel('Tremolo', { exact: true }).selectOption('single-2'); },
  'event.rest': () => w.button('Make rest'),
  'event.insert': () => w.insert(8, 'end'),
  'event.delete': press('Delete'),
  'cell.restore': async () => { await w.button('Original'); await w.button('Restore this bar'); },
  'mark.add': async () => {
    await w.button('Show marks');
    await w.button('Draw a mark');
    await w.win.getByLabel('Musical sign').selectOption('notehead.black');
    await drag(await w.scanPoint(2, 'start'), 10, 8);
  },
  'mark.class': async () => {
    await w.button('Show marks');
    await w.click(mark());
    await w.win.getByLabel('Musical sign').selectOption('notehead.half');
    await w.button('Change');
  },
  'mark.move': async () => {
    await w.button('Show marks');
    await w.click(mark());
    const box = await mark().boundingBox();
    if (!box) throw Error('Selected mark is outside the scan');
    await drag({ x: box.x + box.width / 2, y: box.y + box.height / 2 }, 9, 3);
  },
  'mark.delete': async () => { await w.button('Show marks'); await w.click(mark()); await w.button('Delete mark'); },
  'barline.move': async () => { await w.button('Move bar lines'); await w.button('Move line right'); },
  'score.change': async () => {
    await w.button(/Clef, key, time/);
    await w.button('Key');
    await w.win.getByLabel('Key signature').selectOption('-1');
    await w.button(/^Apply/);
  },
  'part.name': async () => {
    await w.click(w.win.locator('.rv-part'));
    await w.button('Rename part');
    await w.win.getByRole('textbox', { name: 'Part name' }).fill('Solo violin');
    await w.key('Enter');
  },
  'structure.assign': async () => {
    await w.button('Page 2');
    const chip = w.btn(/^System 1, staff 1:/);
    const name = (await chip.getAttribute('aria-label'))!.split(': ')[1];
    await w.click(chip);
    const revision = w.log().revision;
    await w.click(w.win.getByRole('dialog', { name: 'Name instruments' }).getByRole('button', { name, exact: true }));
    const heading = w.win.getByRole('heading', { name: /^The same label in / });
    await expect.poll(async () => await heading.isVisible() || w.log().revision > revision, { timeout: 10000 }).toBe(true);
    if (await heading.isVisible()) {
      const selected = await w.win.getByRole('button', { name: /^Page \d+, label \d+$/, pressed: true }).count();
      const answer = selected === 0 ? 'None of them' : selected === 1 ? 'Yes' : `Yes, all ${selected}`;
      await w.button(answer + ' ↵');
    }
  },
  'structure.break': async () => {
    await w.button('Split or join systems…');
    await w.button('Start a new system at staff 2 of system 1');
  },
  'review.set': press('c'),
} satisfies Record<Kind, () => Promise<void>>;

describe.runIf(scratch)('undo through the correcting window', () => {
  it('pairs adjacent notes, edits from the second note and undoes back to the original bytes', async () => {
    await open('trio');
    await w.review();
    for (const number of [2, 3]) {
      await w.key('ArrowRight');
      await w.win.getByRole('heading', { name: 'Bar ' + number, exact: true }).waitFor();
    }
    const original = await w.export();
    const select = w.win.getByLabel('Tremolo', { exact: true });
    const set = (value: string) => w.changed(async () => { await select.selectOption(value); }, 'event.tremolo');
    await w.click(w.event(0));
    await set('pair-2');
    const paired = await w.export();
    expect(paired.toString()).toContain('<tremolo type="start">2</tremolo>');
    expect(paired.toString()).toContain('<tremolo type="stop">2</tremolo>');
    await w.click(w.event(1));
    expect(await select.inputValue()).toBe('pair-2');
    await w.changed(() => w.key('1'), 'event.duration');
    const longer = await w.export();
    expect(longer.equals(paired)).toBe(false);
    await w.click(w.event(1));
    await set('none');
    expect((await w.export()).toString()).not.toContain('<tremolo');
    for (const previous of [longer, paired, original]) {
      await w.undo();
      expect((await w.export()).equals(previous)).toBe(true);
    }
  }, 75000);

  for (const kind of Object.keys(actions) as Kind[]) {
    const structural = kind === 'structure.assign' || kind === 'structure.break';
    it('restores the previous MusicXML bytes after ' + kind, async () => {
      await open(structural ? 'hidden' : 'trio');
      if (structural) await instruments();
      else await w.review();
      if (kind === 'event.delete') {
        await w.changed(actions['event.rest'], 'event.rest');
      } else if (kind === 'cell.restore') {
        await w.changed(actions['note.position'], 'note.position');
      }
      const before = await w.export();
      // Activate the selected event again after closing the export dialog.
      if (!structural) await w.click(w.event(0));
      await w.changed(actions[kind], kind);
      expect((await w.export()).equals(before), 'operation changed the export').toBe(false);
      await w.undo();
      expect((await w.export()).equals(before), 'undo restored the exact bytes').toBe(true);
    }, 75000);
  }
});
