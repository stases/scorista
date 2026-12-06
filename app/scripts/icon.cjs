// Renders build/icon.svg into the app's icons (run by scripts/build-app.mjs with Electron): the PNGs of an iconset for
// macOS (build/icon.iconset, made into build/icon.icns with iconutil on a Mac) and of the Linux build (build/icons).
// The SVG is drawn on a canvas at each size, so that small sizes are drawn, not shrunk.

const { app, BrowserWindow } = require('electron');
const { execFileSync } = require('node:child_process');
const { mkdirSync, readFileSync, rmSync, writeFileSync } = require('node:fs');
const path = require('node:path');

const build = path.join(__dirname, '..', 'build');
const ICONSET = [16, 32, 128, 256, 512].flatMap((s) => [[`icon_${s}x${s}.png`, s], [`icon_${s}x${s}@2x.png`, 2 * s]]);
const LINUX = [16, 32, 48, 64, 128, 256, 512, 1024];

app.whenReady().then(async () => {
  try {
    const svg = readFileSync(path.join(build, 'icon.svg')).toString('base64');
    const win = new BrowserWindow({ show: false, webPreferences: { sandbox: true } });
    await win.loadURL('data:text/html,<!doctype html><body></body>');
    const sizes = [...new Set([...ICONSET.map(([, s]) => s), ...LINUX])];
    const pngs = await win.webContents.executeJavaScript(`(async () => {
      const img = new Image();
      img.src = 'data:image/svg+xml;base64,${svg}';
      await img.decode();
      const out = {};
      for (const s of ${JSON.stringify(sizes)}) {
        const c = document.createElement('canvas');
        c.width = c.height = s;
        c.getContext('2d').drawImage(img, 0, 0, s, s);
        out[s] = c.toDataURL('image/png').split(',')[1];
      }
      return out;
    })()`);
    const iconset = path.join(build, 'icon.iconset');
    rmSync(iconset, { recursive: true, force: true });
    mkdirSync(iconset, { recursive: true });
    for (const [name, s] of ICONSET) writeFileSync(path.join(iconset, name), Buffer.from(pngs[s], 'base64'));
    const icons = path.join(build, 'icons');
    rmSync(icons, { recursive: true, force: true });
    mkdirSync(icons, { recursive: true });
    for (const s of LINUX) writeFileSync(path.join(icons, `${s}x${s}.png`), Buffer.from(pngs[s], 'base64'));
    if (process.platform === 'darwin') execFileSync('iconutil', ['-c', 'icns', iconset, '-o', path.join(build, 'icon.icns')]);
    console.log(`icons in ${build}${process.platform === 'darwin' ? ', icon.icns made' : ''}`);
    app.exit(0);
  } catch (error) {
    console.error(`icons: ${error instanceof Error ? error.message : error}`);
    app.exit(1);
  }
});
