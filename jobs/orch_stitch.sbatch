#!/bin/bash
# Orchestral scores through the stitcher (scripts/pipeline_check/orch_stitch.py): render,
# predict or measure, CPU only. Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/orch_stitch.sbatch render OUT --seeds 1 --scores REL
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/orch_stitch.sbatch predict OUT --models DIR --run RUN
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/orch_stitch.sbatch measure OUT --label L --workers 8
#SBATCH -J orch_stitch
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -n 1
#SBATCH -c 8
#SBATCH --mem=32G
#SBATCH -t 4:00:00
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
cd "$SLURM_SUBMIT_DIR"
echo "host $(hostname), job $SLURM_JOB_ID, commit $(git rev-parse --short HEAD), $*"
unset VIRTUAL_ENV
export UV_PROJECT_ENVIRONMENT="$SCORISTA_DATA/envs/engine-$(basename "$PWD")"
export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv" PYTHONDONTWRITEBYTECODE=1
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
flock uv.lock "$HOME/.local/bin/uv" sync --locked --quiet --group engine
"$UV_PROJECT_ENVIRONMENT/bin/python" scripts/pipeline_check/orch_stitch.py "$@" &
wait $!
