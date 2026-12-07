// The app's build (scripts/build-app.mjs runs it: npm run dist, npm run app). The engine and the models come from the
// folders the build is given in SCORISTA_ENGINE_DIR (packaging/engine/build.sh) and SCORISTA_MODELS_DIR (manifest.json
// and the two models); they become Contents/Resources/engine and Contents/Resources/models. A build from a checkout
// (packaging/build-mac.sh without --dmg) also gives SCORISTA_INSTALL_RECORD, which becomes Contents/Resources/install.json
// (src/main/update.ts).

const path = require('node:path');

const folder = (name) => {
  const value = process.env[name];
  if (!value) throw new Error(`${name} is not set (scripts/build-app.mjs)`);
  return path.resolve(value);
};

module.exports = {
  appId: 'org.scorista.viewer',
  productName: 'Scorista',
  directories: { output: 'release', buildResources: 'build' },
  files: ['dist/**', 'dist-electron/**', 'package.json'],
  extraResources: [
    { from: 'sample', to: 'sample' },
    { from: folder('SCORISTA_ENGINE_DIR'), to: 'engine' },
    { from: folder('SCORISTA_MODELS_DIR'), to: 'models' },
    ...(process.env.SCORISTA_INSTALL_RECORD ? [{ from: folder('SCORISTA_INSTALL_RECORD'), to: 'install.json' }] : []),
  ],
  // "Open With" in Finder for PDFs and images.
  fileAssociations: [
    { ext: 'pdf', name: 'PDF document', role: 'Viewer', rank: 'Alternate' },
    { ext: ['png', 'jpg', 'jpeg', 'tif', 'tiff'], name: 'Image', role: 'Viewer', rank: 'Alternate' },
  ],
  // Checks the packed resources; on macOS signs every Mach-O file of the engine ad hoc before the app is signed, and
  // verifies the signed app.
  afterPack: 'scripts/after-pack.cjs',
  afterSign: 'scripts/after-sign.cjs',
  mac: {
    target: [{ target: 'dmg', arch: 'arm64' }, { target: 'zip', arch: 'arm64' }],
    icon: 'build/icon.icns',
    category: 'public.app-category.music',
    // The engine's packages (OpenCV) need macOS 15 on arm64 (packaging/engine/README.md).
    minimumSystemVersion: '15.0',
    // Ad-hoc signature (no developer certificate). No hardened runtime: with an ad-hoc signature its library validation
    // would refuse the engine's libraries, and it is only needed for notarisation.
    identity: '-',
    hardenedRuntime: false,
    notarize: false,
  },
  dmg: {
    title: 'Scorista',
    contents: [{ x: 140, y: 190 }, { x: 400, y: 190, type: 'link', path: '/Applications' }],
    window: { width: 540, height: 380 },
  },
  // The same app on Linux, as a test of the packaging on the cluster (npm run dist -- --linux dir).
  linux: { target: 'dir', icon: 'build/icons', category: 'Graphics' },
};
