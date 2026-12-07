#!/bin/bash
# The Linux reference of the Mac app's smoke test: builds the Linux engine bundle, takes the
# models of the repository's `models` branch and the instrument-name reader (packaging/part-names.sh,
# as the Mac build), reads the smoke inputs with them and writes
# packaging/smoke/expected.json and packaging/smoke/reference/ (packaging/smoke/smoke.py).
# Rerun and commit the result whenever the models branch or the engine's reading changes:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/smoke_reference.sbatch
#SBATCH -J scorista_smoke_reference
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -c 8
#SBATCH --mem=16G
#SBATCH -t 60

set -euo pipefail
cd "$SLURM_SUBMIT_DIR"
export PATH="$HOME/.local/bin:/usr/bin:/bin"
export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv" SCORISTA_BUILD_CACHE="$SCORISTA_DATA/cache/engine-build"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
git fetch --depth 1 origin +refs/heads/models:refs/remotes/origin/models
mkdir "$work/models"
git archive origin/models | tar -x -C "$work/models"
bash packaging/part-names.sh "$work/models"
packaging/engine/build.sh "$work/engine" --platform linux-x86_64
uv run --no-project --python 3.12 python packaging/smoke/smoke.py --engine "$work/engine" --models "$work/models" \
  --out "$SCORISTA_LOGS/smoke-reference-$SLURM_JOB_ID" --write-expected
