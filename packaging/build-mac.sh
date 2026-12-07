#!/bin/bash
# Builds Scorista.app for macOS on Apple silicon from this checkout and installs it in
# /Applications; with --build-only leaves it in build/mac/Scorista.app (the app's own update
# uses this); with --dmg writes Scorista-<version>-arm64.dmg and .zip into build/mac.
#
# Steps: the models from the repository's `models` branch (checksums checked against their
# manifest) and the instrument-name reader (packaging/part-names.sh), the engine bundle
# (packaging/engine/build.sh), then the app's own build (app/, npm run app or npm run dist),
# which puts engine and models into Contents/Resources and signs ad hoc from the inside out:
# every Mach-O file of the engine, then electron-builder signs the frameworks, helpers and the
# app. Last, every Mach-O file of the app and the app itself are verified. The GitHub workflow
# .github/workflows/mac-app.yml runs this same script with --dmg.
#
# The engine is built again only when its inputs (packaging/engine, src/scorista and the fake
# mode's fixture) differ from the last build's: the last engine is kept in build/engine, or in
# $SCORISTA_ENGINE_CACHE, under the git trees of those inputs. A checkout with changes to them
# always builds a new one.
#
# Without --dmg the app carries Contents/Resources/install.json: this checkout, the PATH of this
# build, the commit and the branch. With it, Check for Updates in the app can pull this checkout
# and build it again (app/src/main/update.ts). A dmg carries none and does not update itself.
#
# Needs: a Mac with Apple silicon, git, Node.js 22 or later with npm, uv; the network (models
# branch, the name reader, npm packages, the engine's Python and wheels). The app runs on macOS
# 15 or later.
set -euo pipefail

mode=install
case "${1:-}" in
  "") ;;
  --dmg) mode=dmg ;;
  --build-only) mode=build ;;
  *) echo "usage: packaging/build-mac.sh [--build-only | --dmg]" >&2; exit 2 ;;
esac
if [[ $(uname -s) != Darwin || $(uname -m) != arm64 ]]; then
  echo "build-mac.sh builds the macOS app and needs a Mac with Apple silicon." >&2
  exit 1
fi

need() { echo "build-mac.sh: $1" >&2; exit 1; }
command -v git > /dev/null || need "needs git: run xcode-select --install"
command -v node > /dev/null && command -v npm > /dev/null \
  || need "needs Node.js 22 or later with npm: install the LTS release from nodejs.org"
node_major=$(node -p 'process.versions.node.split(".")[0]')
(( node_major >= 22 )) || need "needs Node.js 22 or later, found $(node --version): install the LTS release from nodejs.org"
command -v uv > /dev/null \
  || need "needs uv: curl -LsSf https://astral.sh/uv/install.sh | sh, then open a new Terminal window"

root=$(cd "$(dirname "$0")/.." && pwd)
out="$root/build/mac"
app="$out/Scorista.app"
stage() { echo "== $1 (at ${SECONDS} s)"; }

rm -rf "$out"
mkdir -p "$out"

stage "models: the models branch"
git -C "$root" fetch --depth 1 origin +refs/heads/models:refs/remotes/origin/models
mkdir -p "$out/models"
git -C "$root" archive origin/models | tar -x -C "$out/models"
node -e '
const fs = require("fs"), path = require("path"), crypto = require("crypto");
const dir = process.argv[1];
const manifest = JSON.parse(fs.readFileSync(path.join(dir, "manifest.json")));
for (const kind of ["layout", "reader"]) {
  const m = manifest[kind];
  const sha = crypto.createHash("sha256").update(fs.readFileSync(path.join(dir, m.file))).digest("hex");
  if (sha !== m.sha256) throw new Error(`${m.file}: sha256 ${sha}, the manifest says ${m.sha256}`);
  console.log(`${kind}: ${m.name} ${m.version}, ${m.file} matches its sha256`);
}' "$out/models"

bash "$root/packaging/part-names.sh" "$out/models"

inputs=(packaging/engine src/scorista tests/data/fixtures/trio)
engines=${SCORISTA_ENGINE_CACHE:-$root/build/engine}
engine=
if [[ -z $(git -C "$root" status --porcelain -- "${inputs[@]}") ]]; then
  key=$(for i in "${inputs[@]}"; do git -C "$root" rev-parse "HEAD:$i"; done | shasum -a 256 | cut -c1-16)
  engine=$engines/$key
fi
if [[ -n $engine && -f $engine/BUILD.json ]]; then
  stage "engine: inputs unchanged, reusing $engine"
else
  stage "engine: packaging/engine/build.sh"
  if [[ -z $engine ]]; then
    echo "the engine's inputs have changes in this checkout: a new engine, not kept"
    engine=$out/engine
  else
    rm -rf "$engines"
    mkdir -p "$engines"
  fi
  "$root/packaging/engine/build.sh" "$engine.part" --platform macos-arm64
  mv "$engine.part" "$engine"
fi

stage "app: npm ci, then the app's build with the engine and the models"
export SCORISTA_ENGINE_DIR="$engine" SCORISTA_MODELS_DIR="$out/models"
if [[ $mode != dmg ]]; then
  export SCORISTA_INSTALL_RECORD="$out/install.json"
  node -e '
const [file, source, commit, branch] = process.argv.slice(1);
require("fs").writeFileSync(file, JSON.stringify({ source, path: process.env.PATH, commit, branch }, null, 1) + "\n");
' "$SCORISTA_INSTALL_RECORD" "$root" "$(git -C "$root" rev-parse HEAD)" \
    "$(git -C "$root" symbolic-ref --short -q HEAD || echo main)"
  cat "$SCORISTA_INSTALL_RECORD"
fi
(
  cd "$root/app"
  npm ci
  case $mode in
    dmg) npm run dist -- --mac ;;
    build) npm run dist -- --mac dir ;;
    install) npm run app ;;
  esac
)
built=$(ls -d "$root"/app/release/mac*/Scorista.app)

stage "check: the name reader is inside, every Mach-O file carries an ad-hoc signature, and the app verifies"
[[ -f $built/Contents/Resources/models/latin-v5/rec.onnx ]] || need "the instrument-name reader is not in the app"
find "$built/Contents" -type f -print0 \
  | xargs -0 file -N -F $'\t' \
  | awk -F '\t' '$2 ~ /Mach-O/ && $1 !~ /\(for architecture / {print $1}' > "$out/macho.txt"
unsigned=0
while IFS= read -r file; do
  codesign -dv "$file" 2>&1 | grep -q '^Signature=adhoc' || { echo "not signed: $file"; unsigned=$((unsigned + 1)); }
done < "$out/macho.txt"
echo "$(wc -l < "$out/macho.txt" | tr -d ' ') Mach-O files, $unsigned not signed"
[[ $unsigned == 0 ]]
codesign --verify --deep --strict --verbose=2 "$built"
codesign -dv "$built"

if [[ $mode != install ]]; then ditto "$built" "$app"; fi
if [[ $mode == dmg ]]; then
  cp "$root"/app/release/*.dmg "$root"/app/release/*.zip "$out/"
  ls -l "$out"/*.dmg "$out"/*.zip
fi
stage "done"
