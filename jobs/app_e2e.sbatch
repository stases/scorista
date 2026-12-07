#!/bin/bash
#SBATCH -J app-e2e
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -n 1
#SBATCH -c 8
#SBATCH --mem=16G
#SBATCH -t 90

# From the checkout: mkdir -p logs
# sbatch --output=logs/app-e2e-%j.out jobs/app_e2e.sbatch all 3
# SCORISTA_DATA holds the models and validation data.
# E2E_NODE_BIN contains node and npm; E2E_X11_ROOT contains withx, libs/bin and libs/lib.
# Put uv on PATH. Playwright's matching Chromium must be installed in its normal cache
# or in PLAYWRIGHT_BROWSERS_PATH. Optional arguments: all|legacy|acceptance and repeat count.
set -euo pipefail
: "${SCORISTA_DATA:?}" "${E2E_NODE_BIN:?}" "${E2E_X11_ROOT:?}"
suite=${1:-all}
runs=${2:-1}
[[ $suite =~ ^(all|legacy|acceptance)$ && $runs =~ ^[1-9][0-9]*$ ]]
export PATH="$E2E_NODE_BIN:$PATH:$E2E_X11_ROOT/libs/bin"
export LD_LIBRARY_PATH="$E2E_X11_ROOT/libs/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=4 SCORISTA_PROVIDER=cpu
unset ELECTRON_RUN_AS_NODE VIRTUAL_ENV SCORISTA_TOKEN SCORISTA_SERVICE SCORISTA_SHOTS SCORISTA_MODELS SCORISTA_ACCEPTANCE
src=$SLURM_SUBMIT_DIR
work=$(mktemp -d "${SLURM_TMPDIR:-/tmp}/scorista-e2e.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
export TMPDIR="$work/tmp"
mkdir "$TMPDIR"
# Build the working tree, including uncommitted tests, without modifying a running build.
cd "$src"
echo "Suite $suite, working tree $(git rev-parse --short HEAD), $runs run(s)"
git ls-files -co --exclude-standard -z -- app src tests/data packaging/smoke scripts/editor_v2/acceptance scripts/scan_look/realguard.py pyproject.toml uv.lock .python-version README.md |
    tar --null -T - -cf - | tar -C "$work" -xf -
cd "$work"
export PYTHONPATH="$work/src" UV_CACHE_DIR="${UV_CACHE_DIR:-$SCORISTA_DATA/cache/uv}"
uv sync --locked --group infer
cd app
npm ci --prefer-offline --no-audit --no-fund
npm run build
if [[ $suite != legacy ]]; then
    export E2E_MODELS="$SCORISTA_DATA/tmp/night/ed-build/models"
    export SCORISTA_ACCEPTANCE="$TMPDIR/acceptance"
    ../.venv/bin/python ../scripts/editor_v2/acceptance/fixtures.py "$SCORISTA_ACCEPTANCE"
fi
status=0
for ((i=1; i<=runs; i++)); do
    echo "Run $i/$runs (job $SLURM_JOB_ID)"
    "$E2E_X11_ROOT/withx" ../.venv/bin/python ../scripts/editor_v2/acceptance/run.py "$suite" || status=1
done
exit "$status"
