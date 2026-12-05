// electron-builder's afterPack: the packed app must hold the engine and the models, and on macOS every Mach-O file of
// the engine is signed ad hoc, deepest first, before electron-builder signs the app (packaging/engine/README.md,
// "Signing on macOS"). Extended attributes are cleared first: a signed app must not carry any.

const { execFileSync } = require('node:child_process');
const { accessSync, constants, existsSync, readdirSync, statSync } = require('node:fs');
const path = require('node:path');

function files(dir) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name);
    if (e.isSymbolicLink()) throw new Error(`symbolic link in the engine: ${p}`);
    return e.isDirectory() ? files(p) : e.isFile() ? [p] : [];
  });
}

exports.default = async function afterPack(context) {
  const mac = context.electronPlatformName === 'darwin';
  const app = mac ? path.join(context.appOutDir, `${context.packager.appInfo.productFilename}.app`) : context.appOutDir;
  const resources = mac ? path.join(app, 'Contents', 'Resources') : path.join(app, 'resources');
  const launcher = path.join(resources, 'engine', 'bin', 'scorista-engine');
  accessSync(launcher, constants.X_OK);
  for (const f of ['manifest.json']) if (!existsSync(path.join(resources, 'models', f))) throw new Error(`models/${f} is missing`);
  const engine = files(path.join(resources, 'engine'));
  if (!engine.some((f) => f.endsWith('.pyc'))) throw new Error('the engine lost its bytecode (.pyc) in packing');
  console.log(`  • engine: ${engine.length} files, ${(engine.reduce((n, f) => n + statSync(f).size, 0) / 1e6).toFixed(0)} MB`);
  if (!mac) return;
  execFileSync('xattr', ['-cr', app]);
  const machO = engine.filter((f) => /Mach-O/.test(execFileSync('file', ['-b', f]).toString()));
  machO.sort((a, b) => b.split(path.sep).length - a.split(path.sep).length || a.localeCompare(b));
  for (const f of machO) execFileSync('codesign', ['--force', '--sign', '-', '--timestamp=none', f]);
  console.log(`  • signed ${machO.length} Mach-O files of the engine ad hoc`);
};
