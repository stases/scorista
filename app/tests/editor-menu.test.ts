import { existsSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { _electron as electron } from 'playwright';
import { expect, it } from 'vitest';

const appDir = fileURLToPath(new URL('../', import.meta.url));
const built = existsSync(path.join(appDir, 'dist-electron/main.cjs'));
const display = process.platform !== 'linux' || !!process.env.DISPLAY;

it.skipIf(!built || !display)('delivers each native review menu command once through the preload', async () => {
  const config = mkdtempSync(path.join(tmpdir(), 'scorista-menu-'));
  const app = await electron.launch({ args: [appDir, '--no-sandbox', '--user-data-dir=' + config], cwd: appDir });
  try {
    const page = await app.firstWindow();
    await page.locator('.drop').waitFor();
    const scan = path.join(appDir, '../tests/data/fixtures/trio/pages/0001/page.png');
    await app.evaluate(({ app }, file) => app.emit('open-file', { preventDefault() {} }, file), scan);
    await page.getByRole('button', { name: 'Review notes' }).waitFor();
    const width = await page.evaluate(async () => {
      const flow = window.scorista.flow!;
      const { documents } = await flow.state();
      const image = new Image();
      image.src = `scorista://page/document/${documents[0].id}/0001`;
      await image.decode();
      return image.naturalWidth;
    });
    expect(width).toBe(2480);
    await page.getByRole('button', { name: 'Review notes' }).click();
    await page.getByRole('button', { name: 'Back to preview' }).waitFor();
    await page.evaluate(() => {
      const received: string[] = [];
      Object.assign(window, { received });
      window.scorista.onCommand((c) => received.push(c));
    });
    const menu = await app.evaluate(({ Menu, BrowserWindow }) => {
      const menus = Menu.getApplicationMenu()!.items;
      const edit = menus.find((m) => m.label === 'Edit')!.submenu!;
      const file = menus.find((m) => m.label === 'File')!.submenu!;
      const items = [edit.items.find((m) => m.label === 'Undo')!, edit.items.find((m) => m.label === 'Redo')!,
        file.items.find((m) => m.label === 'Export…')!];
      for (const item of items) item.click(undefined, BrowserWindow.getAllWindows()[0]);
      return { keys: items.map((item) => item.accelerator), edit: edit.items.map((item) => item.label) };
    });
    expect(menu.keys).toEqual(['CmdOrCtrl+Z', 'Shift+CmdOrCtrl+Z', 'CmdOrCtrl+E']);
    expect(menu.edit).not.toContain('Accept Page');
    await page.waitForFunction(() => (window as unknown as { received: string[] }).received.length >= 3);
    await app.evaluate(({ BrowserWindow }) => {
      const w = BrowserWindow.getAllWindows()[0];
      w.focus();
      for (const [key, shift] of [['Z', false], ['Z', true], ['E', false]] as const) {
        const modifiers: ('meta' | 'control' | 'shift')[] = [process.platform === 'darwin' ? 'meta' : 'control'];
        if (shift) modifiers.push('shift');
        w.webContents.sendInputEvent({ type: 'keyDown', keyCode: key, modifiers });
        w.webContents.sendInputEvent({ type: 'keyUp', keyCode: key, modifiers });
      }
    });
    await page.waitForFunction(() => (window as unknown as { received: string[] }).received.length >= 6);
    expect(await page.evaluate(() => (window as unknown as { received: string[] }).received))
      .toEqual(['undo', 'redo', 'export', 'undo', 'redo', 'export']);
  } finally { await app.close(); }
}, 30000);
