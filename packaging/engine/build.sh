#!/usr/bin/env bash
# Build the engine bundle of the Mac app: a relocatable CPython with the engine's dependencies
# and the parts of the scorista package the engine runs (packaging/engine/README.md).
#
#   packaging/engine/build.sh <out folder> [--platform macos-arm64|linux-x86_64]
#
# The platform defaults to the machine's own. Either can be built on either machine (nothing
# is compiled: the Python is a prebuilt one, the packages are wheels); only a bundle of the
# machine's own platform is checked by running it. Needs bash, curl, tar, uv and, to build
# for another platform, a Python 3.12 that uv can find (for byte-compiling).
set -euo pipefail

PBS_RELEASE=20261201 # python-build-standalone release
PYTHON_VERSION=3.12.16
declare -A PBS_SHA256=(
  [macos-arm64]=36a3944fac60849b70a557f7b3ae6bbe71ffd8776a903b836e9517067de83f65
  [linux-x86_64]=9c494efad4224aa6f6ed2e0083ff26abd2a743c6698451fd99758974b453a617
)
declare -A PBS_TRIPLE=([macos-arm64]=aarch64-apple-darwin [linux-x86_64]=x86_64-unknown-linux-gnu)
# the wheel platform uv installs for: onnxruntime 1.32 needs glibc 2.28
declare -A WHEEL_PLATFORM=([macos-arm64]=aarch64-apple-darwin [linux-x86_64]=x86_64-manylinux_2_28)
MACOS_MIN=15.0 # opencv-python-headless 5.1.0.95 has macOS wheels for 15 and later
# sub-packages of scorista the engine runs, whole; and single modules of two others
PACKAGES=(assemble checks export formats infer pipeline service stitch)
MODULES=(reader/__init__.py reader/predict.py reader/deepscores_strips.py reader/classes_v2.json
  layout/__init__.py layout/predict.py)
EXCLUDE=(assemble/measure.py) # measuring scripts that need the generator

die() { echo "build.sh: $*" >&2; exit 1; }

out= platform=
while (($#)); do
  case $1 in
    --platform) platform=${2:-}; shift 2 ;;
    -*) die "unknown option $1" ;;
    *) [[ -z $out ]] || die "one out folder"; out=$1; shift ;;
  esac
done
[[ -n $out ]] || die "usage: build.sh <out folder> [--platform macos-arm64|linux-x86_64]"
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64) host=macos-arm64 ;;
  Linux-x86_64) host=linux-x86_64 ;;
  *) host=other ;;
esac
platform=${platform:-$host}
[[ -n ${PBS_TRIPLE[$platform]:-} ]] || die "platform is macos-arm64 or linux-x86_64"
[[ ! -e $out ]] || [[ -z "$(ls -A "$out")" ]] || die "$out exists and is not empty"
command -v uv >/dev/null || die "needs uv"

repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
mkdir -p "$out"
out=$(cd "$out" && pwd)
cache=${SCORISTA_BUILD_CACHE:-$HOME/.cache/scorista-engine-build}
mkdir -p "$cache"
sha256() { if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1; }

# 1. the Python, checked against its pinned sha256
archive=cpython-$PYTHON_VERSION+$PBS_RELEASE-${PBS_TRIPLE[$platform]}-install_only_stripped.tar.gz
if [[ ! -f $cache/$archive ]] || [[ $(sha256 "$cache/$archive") != "${PBS_SHA256[$platform]}" ]]; then
  curl -fsSL -o "$cache/$archive.part" \
    "https://github.com/astral-sh/python-build-standalone/releases/download/$PBS_RELEASE/$archive"
  mv "$cache/$archive.part" "$cache/$archive"
fi
got=$(sha256 "$cache/$archive")
[[ $got == "${PBS_SHA256[$platform]}" ]] || die "$archive has sha256 $got, expected ${PBS_SHA256[$platform]}"
tar -xzf "$cache/$archive" -C "$out" # -> $out/python
lib=$out/python/lib/python3.12
site=$lib/site-packages

# 2. the dependencies: wheels of the target platform, exactly as locked (hashes checked)
MACOSX_DEPLOYMENT_TARGET=$MACOS_MIN uv pip install --quiet --target "$site" \
  --python-platform "${WHEEL_PLATFORM[$platform]}" --python-version 3.12 \
  --only-binary :all: --no-deps --require-hashes -r "$repo/packaging/engine/requirements.txt"

# 3. the scorista package: the engine's parts only, laid out as in the repository so that the
#    fake mode finds its fixture (src/scorista/service/fake.py)
src=$repo/src/scorista
dst=$out/scorista/src/scorista
mkdir -p "$dst"
cp "$src/__init__.py" "$dst/"
for p in "${PACKAGES[@]}"; do
  [[ -d $src/$p ]] || { echo "build.sh: scorista.$p is not in this checkout" >&2; continue; }
  cp -R "$src/$p" "$dst/"
done
for m in "${MODULES[@]}"; do
  mkdir -p "$dst/$(dirname "$m")"
  cp "$src/$m" "$dst/$m"
done
for x in "${EXCLUDE[@]}"; do rm -f "$dst/$x"; done
mkdir -p "$out/scorista/tests/data/fixtures"
cp -R "$repo/tests/data/fixtures/trio" "$out/scorista/tests/data/fixtures/"
echo "../../../../scorista/src" >"$site/scorista.pth" # relative to site-packages

# 4. strip what the engine does not use
rm -rf "$out/python/include" "$out/python/share" "$out/python/lib/pkgconfig" \
  "$out/python/lib/"{itcl,tcl,tk,thread}* "$out/python/lib/"lib{tcl,tk}* \
  "$lib/"{test,idlelib,tkinter,turtledemo,ensurepip,lib2to3,pydoc_data} \
  "$lib/"config-3.12-* "$lib/lib-dynload/"_tkinter* "$lib/lib-dynload/"_test* \
  "$lib/lib-dynload/"xx* "$site/"pip "$site/"pip-* "$site/README.txt" "$site/bin"
find "$out/python/bin" -mindepth 1 ! -name python3.12 -exec rm -rf {} +
# the executable holds the interpreter itself (it links no libpython): libpython is for embedding
rm -f "$out/python/lib/"libpython3*
find "$out/python" -depth \( -name __pycache__ -o -name tests -o -name "*.pyc" \) -exec rm -rf {} +
find "$out/scorista" -depth -name __pycache__ -exec rm -rf {} +
# onnxruntime's model tools (quantisation, transformer fusion, sample data) and the packages it
# declares for them: inference imports none of them (protobuf's is also a universal2 binary)
# The Python module holds the runtime itself; libonnxruntime is its C library for other programs.
rm -rf "$site/onnxruntime/"{tools,transformers,quantization,datasets} "$site/onnxruntime/capi/"libonnxruntime.{so,1}* \
  "$site/"{google,protobuf-*,flatbuffers,flatbuffers-*,packaging,packaging-*}

# 5. no links: a signer and an installer copy files, and nothing may point outside
links=$(find "$out" -type l)
[[ -z $links ]] || die "links left in the bundle: $links"

# 6. byte-compiled ahead, valid whatever the files' times (the bundle is read-only at run time)
if [[ $platform == "$host" ]]; then
  hostpy=$out/python/bin/python3.12
else
  hostpy=$(uv python find 3.12) || die "needs a Python 3.12 to byte-compile for $platform"
fi
"$hostpy" -I -m compileall -q -j 0 --invalidation-mode unchecked-hash -s "$out" -p /engine \
  "$lib" "$out/scorista/src" >/dev/null

# 7. the launcher: works from any folder, with spaces in its path, with an empty PATH
mkdir -p "$out/bin"
cat >"$out/bin/scorista-engine" <<'EOF'
#!/bin/sh
# The scorista engine (python -m scorista.service); all arguments are passed on.
# -I: no PYTHON* variables, no user site, no current folder; -B: never write bytecode
# (the bundle may be read-only and is code-signed). Other variables pass through unchanged.
case "$0" in */*) here=${0%/*} ;; *) here=. ;; esac
exec "$here/../python/bin/python3.12" -I -B -m scorista.service "$@"
EOF
chmod 755 "$out/bin/scorista-engine"

# 8. what was built
commit=$(git -C "$repo" rev-parse --short HEAD 2>/dev/null || echo unknown)
dirty=$(git -C "$repo" status --porcelain -- src packaging 2>/dev/null | head -1)
cat >"$out/BUILD.json" <<EOF
{"platform": "$platform", "python": "$PYTHON_VERSION", "python_build_standalone": "$PBS_RELEASE",
 "python_sha256": "${PBS_SHA256[$platform]}", "macos_min": "$MACOS_MIN",
 "requirements_sha256": "$(sha256 "$repo/packaging/engine/requirements.txt")",
 "commit": "$commit${dirty:+ (with changes)}", "built": "$(date -u +%Y-%m-%dT%H:%M:%SZ)"}
EOF

# 9. a run of the bundle's own Python, when it can run here
if [[ $platform == "$host" ]]; then
  "$out/python/bin/python3.12" -I -B -c \
    "import numpy, cv2, onnxruntime, pymupdf, PIL.Image, scorista.service.__main__"
fi
echo "built $out ($platform): $(du -sh "$out" | cut -f1) on disk"
