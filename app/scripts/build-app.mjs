// Builds the installable app (npm run dist; npm run app uses it too): checks the engine and models folders it is
// given, renders the icons, builds the code and runs electron-builder with the targets of electron-builder.config.cjs, or with
// the arguments given (for example `-- --mac dir`, or `-- --linux dir` for the packaging test on Linux).
//
//   SCORISTA_ENGINE_DIR=<engine bundle> SCORISTA_MODELS_DIR=<models folder> npm run dist

import { execFileSync } from 'node:child_process';
import { accessSync, constants, existsSync, readFileSync, rmSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import electron from 'electron';

const root = fileURLToPath(new URL('..', import.meta.url));
const run = (command, args) => execFileSync(command, args, { cwd: root, stdio: ['ignore', 'inherit', 'inherit'] });
const fail = (message) => {
  console.error(message);
  process.exit(1);
};

/** The engine and models folders, checked, as absolute paths in the environment electron-builder reads. */
export function resources() {
  const engine = process.env.SCORISTA_ENGINE_DIR, models = process.env.SCORISTA_MODELS_DIR;
  if (!engine || !models) {
    fail('Set SCORISTA_ENGINE_DIR to the engine bundle (packaging/engine/build.sh) and SCORISTA_MODELS_DIR to the models folder (manifest.json).');
  }
  const launcher = path.join(engine, 'bin', 'scorista-engine');
  try {
    accessSync(launcher, constants.X_OK);
  } catch {
    fail(`No engine launcher at ${launcher}.`);
  }
  let manifest;
  try {
    manifest = JSON.parse(readFileSync(path.join(models, 'manifest.json'), 'utf8'));
  } catch {
    fail(`No readable manifest.json in ${models}.`);
  }
  for (const part of ['layout', 'reader']) {
    if (!manifest[part]?.file || !existsSync(path.join(models, manifest[part].file))) fail(`The models folder lacks the ${part} model.`);
  }
  process.env.SCORISTA_ENGINE_DIR = path.resolve(engine);
  process.env.SCORISTA_MODELS_DIR = path.resolve(models);
}

export function build(targets) {
  resources();
  rmSync(path.join(root, 'release'), { recursive: true, force: true });
  // Electron draws the icons; on Linux without a display it draws without one.
  const headless = process.platform === 'linux' && !process.env.DISPLAY ? ['--ozone-platform=headless'] : [];
  run(electron, [...headless, path.join(root, 'scripts', 'icon.cjs')]);
  run('npm', ['run', 'build']);
  run('npx', ['electron-builder', '--config', 'electron-builder.config.cjs', ...targets, '--publish', 'never']);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const given = process.argv.slice(2);
  build(given.length ? given : process.platform === 'darwin' ? ['--mac'] : ['--linux', 'dir']);
}
