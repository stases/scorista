#!/bin/bash
# Cells read exactly by assembly from predicted marks, with stroke and curve geometry from the
# box alone and measured on the pixels (scripts/pipeline_check/geometry.py), on 40 rendered
# validation pages with the true layout. Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/geometry_check.sbatch [assembly checkout]
# The assembly checkout (default: this one) supplies scorista.assemble and scorista.checks.
#SBATCH -J geometry_check
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:1
#SBATCH -n 1
#SBATCH -c 4
#SBATCH --mem=24G
#SBATCH -t 15
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
cd "$SLURM_SUBMIT_DIR"
assembly=${1:-$PWD}
READER_WEIGHTS=${READER_WEIGHTS:-$SCORISTA_DATA/weights/reader-v2/service/reader-v2-a-last-20261205.pt}
out="$SCORISTA_DATA/derived/pipeline_check/geometry"
mkdir -p "$out"
echo "host $(hostname), job $SLURM_JOB_ID, commit $(git rev-parse --short HEAD), assembly $assembly"
unset VIRTUAL_ENV
export UV_PROJECT_ENVIRONMENT="$SCORISTA_DATA/envs/train-$(basename "$PWD")"
export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv"
export PYTHONDONTWRITEBYTECODE=1
"$HOME/.local/bin/uv" sync --locked --group train
PY="$UV_PROJECT_ENVIRONMENT/bin/python"
cache="$out/detections.json"
[[ -f $cache ]] || "$PY" scripts/pipeline_check/geometry.py detect --reader-weights "$READER_WEIGHTS" --cache "$cache"
for g in box pixels; do
    "$PY" scripts/pipeline_check/geometry.py measure --cache "$cache" --geometry $g \
        --assembly-src "$assembly" --out "$out/$SLURM_JOB_ID" | grep -E '"(all cells|single-voice cells|notes|notes with right onset and duration)"' -A4 | head -30
done
