// Builds Scorista.app from this folder and installs it in /Applications (or ~/Applications when /Applications is
// not writable). macOS only.

import { execFileSync } from 'node:child_process';
import { accessSync, constants, existsSync, mkdirSync, readdirSync, rmSync, statSync } from 'node:fs';
import { homedir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('..', import.meta.url));
const APP = 'Scorista.app';
const run = (command, args) => execFileSync(command, args, { cwd: root, stdio: ['ignore', 'inherit', 'inherit'] });

if (process.platform !== 'darwin') {
  console.error('npm run app builds the macOS app and works only on a Mac. Use npm start to run the viewer here.');
  process.exit(1);
}

run('npm', ['run', 'build']);
run('npx', ['electron-builder', '--mac', 'dir', '--publish', 'never']);

const release = path.join(root, 'release');
const built = readdirSync(release)
  .filter((dir) => dir.startsWith('mac'))
  .map((dir) => path.join(release, dir, APP))
  .filter((app) => existsSync(app))
  .sort((a, b) => statSync(b).mtimeMs - statSync(a).mtimeMs)[0];
if (!built) {
  console.error(`No ${APP} under ${release}.`);
  process.exit(1);
}

const writable = (dir) => {
  try {
    accessSync(dir, constants.W_OK);
    return true;
  } catch {
    return false;
  }
};
const folder = writable('/Applications') ? '/Applications' : path.join(homedir(), 'Applications');
mkdirSync(folder, { recursive: true });
const target = path.join(folder, APP);
rmSync(target, { recursive: true, force: true });
run('ditto', [built, target]);
console.log(`Scorista is in ${folder}.`);
