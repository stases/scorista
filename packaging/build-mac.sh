#!/bin/bash
# Builds Scorista.app for macOS on Apple silicon from this checkout and installs it in
# /Applications, or with --dmg writes Scorista-<version>-arm64.dmg and .zip into build/mac.
#
# Steps: the models from the repository's `models` branch, the engine bundle, the Electron app,
# the engine and models copied into the app's Resources, an ad-hoc signature on every binary
# from the inside out, then the install or the disk image. The GitHub workflow
# .github/workflows/mac-app.yml runs this same script with --dmg.
#
# Needs: a Mac with Apple silicon, git, Node.js 22 or later with npm, uv.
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
# Stand-in until the models branch exists: an app without models (the engine then runs --fake).
if git -C "$root" fetch --depth 1 origin models; then
  mkdir -p "$out/models"
  git -C "$root" archive FETCH_HEAD | tar -x -C "$out/models"
  cat "$out/models/manifest.json"
else
  echo "no models branch on origin: building without models"
fi

stage "engine"
# Stand-in until packaging/engine/build.sh lands: a relocatable Python from uv with the
# service's dependencies and the source tree on its path.
engine_standin() {
  local dest=$1 tmp site
  tmp=$(mktemp -d)
  UV_PYTHON_INSTALL_DIR="$tmp" uv python install 3.12
  mkdir -p "$dest/bin" "$dest/app/tests/data/fixtures"
  mv "$(find "$tmp" -mindepth 1 -maxdepth 1 -type d -name 'cpython-3.12*' | head -1)" "$dest/python"
  uv pip install --python "$dest/python/bin/python3" --system --break-system-packages \
    numpy==2.5.5 pillow==13.0.0 lxml==6.2.1 opencv-python-headless==5.1.0.95 pymupdf==1.28.2
  cp -R "$root/src" "$dest/app/src"
  cp -R "$root/tests/data/fixtures/trio" "$dest/app/tests/data/fixtures/trio"
  site=$("$dest/python/bin/python3" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')
  echo "../../../../app/src" > "$site/scorista.pth"
  "$dest/python/bin/python3" -m compileall -q "$dest/app/src" "$site"
  cat > "$dest/bin/scorista-engine" <<'EOF'
#!/bin/sh
here=$(cd "$(dirname "$0")/.." && pwd -P)
exec "$here/python/bin/python3" -I -B -m scorista.service "$@"
EOF
  chmod +x "$dest/bin/scorista-engine"
  rm -rf "$tmp"
}
engine_standin "$out/engine"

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
if [[ -d $out/models ]]; then
  ditto "$out/models" "$app/Contents/Resources/models"
fi

stage "sign: ad hoc, from the inside out"
# Every Mach-O file, deepest path first; then the nested bundles (frameworks, helper apps),
# deepest first; then the app. Nothing in the app may change after this.
find "$app/Contents" -type f -print0 \
  | xargs -0 file -N -F $'\t' \
  | awk -F '\t' '$2 ~ /Mach-O/ && $1 !~ /\(for architecture / {print $1}' \
  | awk -F / '{print NF "\t" $0}' | sort -rn -k1,1 | cut -f2- > "$out/macho.txt"
echo "$(wc -l < "$out/macho.txt" | tr -d ' ') Mach-O files"
while IFS= read -r file; do
  codesign --force --sign - "$file"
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
