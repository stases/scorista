#!/bin/bash
# Build the engine bundles (Linux and macOS) and prove the Linux one (packaging/engine/):
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/engine_bundle.sbatch [models folder]
# Bundles go to $SCORISTA_DATA/engine/<commit>/, the check's files to .../check/. With a models
# folder (manifest.json) the check also reads three pages with the real models.
#SBATCH -J scorista_engine
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -c 8
#SBATCH --mem=16G
#SBATCH -t 60

set -euo pipefail
cd "$SLURM_SUBMIT_DIR"
models=${1:-}
export PATH="$HOME/.local/bin:/usr/bin:/bin"
unset VIRTUAL_ENV
export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv" SCORISTA_BUILD_CACHE="$SCORISTA_DATA/cache/engine-build"
export UV_PROJECT_ENVIRONMENT="$SCORISTA_DATA/envs/engine-check-$(basename "$PWD")"
commit=$(git rev-parse --short HEAD)
out="$SCORISTA_DATA/engine/$commit"
echo "host $(hostname), job $SLURM_JOB_ID, commit $commit, models ${models:--}"
rm -rf "$out"
mkdir -p "$out"

for p in linux-x86_64 macos-arm64; do
  start=$SECONDS
  packaging/engine/build.sh "$out/$p" --platform "$p"
  # apparent sizes: /nvmestore compresses, so its blocks understate what a Mac stores
  echo "== $p: built in $((SECONDS - start)) s; $(du -sm --apparent-size "$out/$p" | cut -f1) MB," \
    "$(find "$out/$p" -type f | wc -l) files, tar.gz" \
    "$(tar -C "$out" -czf - "$p" | wc -c | awk '{printf "%.0f", $1/1e6}') MB"
  site="$out/$p/python/lib/python3.12/site-packages"
  du -sm --apparent-size "$site"/* "$out/$p/python/lib/python3.12" "$out/$p/python/bin/python3.12" \
    "$out/$p/scorista" | sort -rn | head -12 | sed "s|$out/$p/||"
done
echo "== Mach-O files in the macOS bundle (each must be signed): $out/macho.txt"
(cd "$out/macos-arm64" && find . -type f -print0 | xargs -0 file | grep "Mach-O" |
  sed 's/: .*universal.*/: universal/; s/: .*executable.*/: executable/;
       s/: .*bundle.*/: bundle/; s/: .*shared library.*/: dylib/' |
  sort >"$out/macho.txt")
awk -F': ' '{print $2}' "$out/macho.txt" | sort | uniq -c

uv sync --locked --group engine -q
"$UV_PROJECT_ENVIRONMENT/bin/python" packaging/engine/check.py "$out/linux-x86_64" "$out/check" \
  --strace ${models:+--models "$models"}
# timing without strace (it stops the engine at every system call)
if [[ -n $models ]]; then
  "$UV_PROJECT_ENVIRONMENT/bin/python" packaging/engine/check.py "$out/linux-x86_64" \
    "$out/check-timing" --models "$models" | grep '"page"\|startup_s\|peak_mb\|CHECK'
fi
