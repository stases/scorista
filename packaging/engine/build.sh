#!/usr/bin/env bash
# Build the engine bundle of the Mac app: a relocatable CPython with the engine's dependencies
# and the parts of the scorista package the engine runs (packaging/engine/README.md).
#
#   packaging/engine/build.sh <out folder> [--platform macos-arm64|linux-x86_64]
#
# The platform defaults to the machine's own. Either can be built on either machine (nothing
# is compiled: the Python is a prebuilt one, the packages are wheels); only a bundle of the
# machine's own platform is checked by running it. Needs bash (3.2, as macOS ships it, is
# enough: no associative arrays), curl, tar, uv and, to build for another platform, a
# Python 3.12 that uv can find (for byte-compiling).
set -euo pipefail

PBS_RELEASE=20261201 # python-build-standalone release
PYTHON_VERSION=3.12.16
MACOS_MIN=15.0 # opencv-python-headless 5.1.0.95 has macOS wheels for 15 and later
# sub-packages of scorista the engine runs, whole; and single modules of two others
PACKAGES=(assemble checks edits export formats infer pipeline service stitch structure)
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
# for a platform: the Python's sha256 and target triple, and the wheel platform uv installs for
# (onnxruntime 1.32 needs glibc 2.28)
pbs_for() {
  case $1 in
    macos-arm64)
      pbs_sha256=36a3944fac60849b70a557f7b3ae6bbe71ffd8776a903b836e9517067de83f65
      pbs_triple=aarch64-apple-darwin
      wheel_platform=aarch64-apple-darwin ;;
    linux-x86_64)
      pbs_sha256=9c494efad4224aa6f6ed2e0083ff26abd2a743c6698451fd99758974b453a617
      pbs_triple=x86_64-unknown-linux-gnu
      wheel_platform=x86_64-manylinux_2_28 ;;
    *) die "platform is macos-arm64 or linux-x86_64" ;;
  esac
}
pbs_for "$platform"
target_sha256=$pbs_sha256
[[ ! -e $out ]] || [[ -z "$(ls -A "$out")" ]] || die "$out exists and is not empty"
command -v uv >/dev/null || die "needs uv"

repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
mkdir -p "$out"
out=$(cd "$out" && pwd)
cache=${SCORISTA_BUILD_CACHE:-$HOME/.cache/scorista-engine-build}
mkdir -p "$cache"
sha256() { if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1; }

# 1. the Python, checked against its pinned sha256
# python_into <folder>: the archive of $pbs_triple (cached, checked), unpacked to <folder>/python
python_into() {
  archive=cpython-$PYTHON_VERSION+$PBS_RELEASE-$pbs_triple-install_only_stripped.tar.gz
  if [[ ! -f $cache/$archive ]] || [[ $(sha256 "$cache/$archive") != "$pbs_sha256" ]]; then
    curl -fsSL -o "$cache/$archive.part" \
      "https://github.com/astral-sh/python-build-standalone/releases/download/$PBS_RELEASE/$archive"
    mv "$cache/$archive.part" "$cache/$archive"
  fi
  got=$(sha256 "$cache/$archive")
  [[ $got == "$pbs_sha256" ]] || die "$archive has sha256 $got, expected $pbs_sha256"
  tar -xzf "$cache/$archive" -C "$1"
}
python_into "$out"
lib=$out/python/lib/python3.12
site=$lib/site-packages

# 2. the dependencies: wheels of the target platform, exactly as locked (hashes checked)
MACOSX_DEPLOYMENT_TARGET=$MACOS_MIN uv pip install --quiet --target "$site" \
  --python-platform "$wheel_platform" --python-version 3.12 \
  --only-binary :all: --no-deps --require-hashes -r "$repo/packaging/engine/requirements.txt"

# 3. the scorista package: the engine's parts only, laid out as in the repository so that the
#    fake mode finds its fixture (src/scorista/service/fake.py)
src=$repo/src/scorista
dst=$out/scorista/src/scorista
mkdir -p "$dst"
cp "$src/__init__.py" "$dst/"
for p in "${PACKAGES[@]}"; do
  [[ -d $src/$p ]] || die "scorista.$p is not in this checkout"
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
#    The compiler is the pinned CPython itself: the bundle's own, or, building for the other
#    platform, the same release for this machine (checked against its own sha256).
if [[ $platform == "$host" ]]; then
  hostpy=$out/python/bin/python3.12
else
  [[ $host != other ]] || die "byte-compiling needs a macos-arm64 or linux-x86_64 machine"
  compiler=$(mktemp -d)
  trap 'rm -rf "$compiler"' EXIT
  pbs_for "$host"
  python_into "$compiler"
  hostpy=$compiler/python/bin/python3.12
fi
"$hostpy" -c "import platform, sys; sys.exit(platform.python_version() != '$PYTHON_VERSION')" ||
  die "$hostpy is not CPython $PYTHON_VERSION"
"$hostpy" -I -m compileall -q -j 0 --invalidation-mode unchecked-hash -s "$out" -p /engine \
  "$lib" "$out/scorista/src" >/dev/null

# 7. the launcher: works from any folder, with spaces in its path, with an empty PATH
mkdir -p "$out/bin"
cat >"$out/bin/scorista-engine" <<'EOF'
#!/bin/sh
# The scorista engine (python -m scorista.service); all arguments are passed on.
# -I: no PYTHON* variables, no user site, no current folder; -B: never write bytecode
# (the bundle may be read-only and is code-signed). Other variables pass through unchanged.
# ONNX Runtime's usage events to Microsoft are off before anything can load it.
case "$0" in */*) here=${0%/*} ;; *) here=. ;; esac
ORT_DISABLE_TELEMETRY=1
export ORT_DISABLE_TELEMETRY
exec "$here/../python/bin/python3.12" -I -B -m scorista.service "$@"
EOF
chmod 755 "$out/bin/scorista-engine"

# 8. what was built
commit=$(git -C "$repo" rev-parse --short HEAD 2>/dev/null || echo unknown)
# the time of the commit (or SOURCE_DATE_EPOCH), so that a build of one commit is the same
epoch=${SOURCE_DATE_EPOCH:-$(git -C "$repo" log -1 --format=%ct 2>/dev/null || echo 0)}
built=$("$hostpy" -c "import datetime, sys; print(datetime.datetime.fromtimestamp(int(sys.argv[1]), datetime.UTC).strftime('%Y-%m-%dT%H:%M:%SZ'))" "$epoch")
dirty=$(git -C "$repo" status --porcelain -- src packaging 2>/dev/null | head -1)
cat >"$out/BUILD.json" <<EOF
{"platform": "$platform", "python": "$PYTHON_VERSION", "python_build_standalone": "$PBS_RELEASE",
 "python_sha256": "$target_sha256", "macos_min": "$MACOS_MIN",
 "requirements_sha256": "$(sha256 "$repo/packaging/engine/requirements.txt")",
 "commit": "$commit${dirty:+ (with changes)}", "built": "$built"}
EOF

# 9. a run of the bundle's own Python, when it can run here
if [[ $platform == "$host" ]]; then
  env -i ORT_DISABLE_TELEMETRY=1 "$out/python/bin/python3.12" -I -B -c \
    "import scorista.infer, numpy, cv2, onnxruntime, pymupdf, PIL.Image, scorista.service.__main__"
fi
echo "built $out ($platform): $(du -sh "$out" | cut -f1) on disk"
