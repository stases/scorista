// Builds Scorista.app from this folder, with the engine and models folders named by SCORISTA_ENGINE_DIR and
// SCORISTA_MODELS_DIR (scripts/build-app.mjs), and installs it in /Applications, or in ~/Applications when that fails.
// macOS only. The new copy is made next to the installed one and swapped in by renaming, so an installed app is
// only replaced by a complete copy, and is put back if the swap fails.

import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, readdirSync, renameSync, rmSync } from 'node:fs';
import { build } from './build-app.mjs';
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

// A clean output folder (build() empties it), so that the app found below is the one this build made.
const release = path.join(root, 'release');
build(['--mac', 'dir']);
const built = readdirSync(release)
  .filter((dir) => dir.startsWith('mac'))
  .map((dir) => path.join(release, dir, APP))
  .filter((app) => existsSync(app));
if (built.length !== 1) {
  console.error(`Expected one ${APP} under ${release}, found ${built.length}.`);
  process.exit(1);
}

function install(folder) {
  mkdirSync(folder, { recursive: true });
  const target = path.join(folder, APP);
  const fresh = path.join(folder, `.${APP}.new-${process.pid}`);
  const old = path.join(folder, `.${APP}.old-${process.pid}`);
  try {
    run('ditto', [built[0], fresh]);
  } catch (error) {
    rmSync(fresh, { recursive: true, force: true });
    throw error;
  }
  const replacing = existsSync(target);
  try {
    if (replacing) renameSync(target, old);
    renameSync(fresh, target);
  } catch (error) {
    if (replacing && !existsSync(target) && existsSync(old)) renameSync(old, target);
    rmSync(fresh, { recursive: true, force: true });
    throw error;
  }
  if (replacing) rmSync(old, { recursive: true, force: true });
}

const reason = (error) => (error.status === undefined ? error.message : `ditto exited with status ${error.status}`);
const system = '/Applications';
const user = path.join(homedir(), 'Applications');
try {
  install(system);
  console.log(`Scorista is in ${system}.`);
} catch (error) {
  console.error(`Could not install in ${system} (${reason(error)}). Any copy there is unchanged.`);
  try {
    install(user);
    console.log(`Scorista is in ${user}.`);
  } catch (second) {
    console.error(`Could not install in ${user} either (${reason(second)}). Any copy there is unchanged.`);
    process.exit(1);
  }
}
