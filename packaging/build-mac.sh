#!/bin/bash
# Builds Scorista.app for macOS on Apple silicon from this checkout and installs it in
# /Applications, or with --dmg writes Scorista-<version>-arm64.dmg and .zip into build/mac.
#
# Steps: the models from the repository's `models` branch, the engine bundle, the Electron app,
# the engine and models copied into the app's Resources, an ad-hoc signature on every binary
# from the inside out, then the install or the disk image. The GitHub workflow
# .github/workflows/mac-app.yml runs this same script with --dmg.
#
# Needs: a Mac with Apple silicon, git, Node.js 22 or later with npm, uv; the network (models
# branch, npm packages, the engine's Python and wheels). The app runs on macOS 15 or later.
set -euo pipefail

mode=install
case "${1:-}" in
  "") ;;
  --dmg) mode=dmg ;;
  *) echo "usage: packaging/build-mac.sh [--dmg]" >&2; exit 2 ;;
esac
if [[ $(uname -s) != Darwin || $(uname -m) != arm64 ]]; then
  echo "build-mac.sh builds the macOS app and needs a Mac with Apple silicon." >&2
  exit 1
fi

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

stage "engine: packaging/engine/build.sh"
"$root/packaging/engine/build.sh" "$out/engine" --platform macos-arm64

stage "app: npm ci, build, electron-builder"
rm -rf "$root/app/release"
(
  cd "$root/app"
  npm ci
  npm run build
  CSC_IDENTITY_AUTO_DISCOVERY=false npx electron-builder --mac dir --arm64 --publish never -c.mac.identity=null
)
ditto "$(ls -d "$root"/app/release/mac*/Scorista.app)" "$app"

stage "resources: engine and models into the app"
ditto "$out/engine" "$app/Contents/Resources/engine"
ditto "$out/models" "$app/Contents/Resources/models"

stage "sign: ad hoc, from the inside out"
# Every Mach-O file, deepest path first; then the nested bundles (frameworks, helper apps),
# deepest first; then the app. Nothing in the app may change after this.
xattr -cr "$app"
find "$app/Contents" -type f -print0 \
  | xargs -0 file -N -F $'\t' \
  | awk -F '\t' '$2 ~ /Mach-O/ && $1 !~ /\(for architecture / {print $1}' \
  | awk -F / '{print NF "\t" $0}' | sort -rn -k1,1 | cut -f2- > "$out/macho.txt"
echo "$(wc -l < "$out/macho.txt" | tr -d ' ') Mach-O files"
while IFS= read -r file; do
  codesign --force --sign - --timestamp=none "$file"
done < "$out/macho.txt"
find "$app/Contents" -depth -type d \( -name '*.framework' -o -name '*.app' \) -print0 \
  | while IFS= read -r -d '' bundle; do codesign --force --sign - "$bundle"; done
codesign --force --sign - "$app"
codesign --verify --deep --strict --verbose=2 "$app"
codesign -dv "$app"

if [[ $mode == dmg ]]; then
  stage "dmg and zip"
  name="Scorista-$(node -p 'require(process.argv[1]).version' "$root/app/package.json")-arm64"
  staging=$(mktemp -d)
  ditto "$app" "$staging/Scorista.app"
  ln -s /Applications "$staging/Applications"
  # hdiutil sometimes fails with "Resource busy" right after the copy; it works when tried again.
  for attempt in 1 2 3; do
    hdiutil create -volname Scorista -srcfolder "$staging" -fs HFS+ -format UDZO -ov "$out/$name.dmg" && break
    [[ $attempt == 3 ]] && exit 1
    sleep 5
  done
  rm -rf "$staging"
  ditto -c -k --keepParent "$app" "$out/$name.zip"
  ls -l "$out/$name.dmg" "$out/$name.zip"
else
  stage "install"
  # The new copy goes next to the installed one and is swapped in by renaming, so an installed
  # app is only ever replaced by a complete copy.
  target=/Applications
  [[ -w $target ]] || target="$HOME/Applications"
  mkdir -p "$target"
  ditto "$app" "$target/.Scorista.app.new"
  if [[ -e $target/Scorista.app ]]; then mv "$target/Scorista.app" "$target/.Scorista.app.old"; fi
  mv "$target/.Scorista.app.new" "$target/Scorista.app"
  rm -rf "$target/.Scorista.app.old"
  echo "Scorista is in $target."
fi
stage "done"
