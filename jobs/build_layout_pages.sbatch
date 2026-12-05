#!/bin/bash
# Rendered pages with layout boxes and printed versions (scorista.layout.dataset), CPU only.
# Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/build_layout_pages.sbatch [--out <folder>] [--scale 0.012]
# Default destination: $SCORISTA_DATA/derived/layout_pages_v1; an existing one is refused.
# One job on the one delta node: the pool spreads the pages over the CPUs, and the build is
# written to a temporary folder renamed at the end (docs/layout/versions.md).
#SBATCH -J build_layout_pages
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -n 1
#SBATCH -c 64
#SBATCH --mem=160G
#SBATCH -t 180
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
cd "$SLURM_SUBMIT_DIR"
echo "host $(hostname), job $SLURM_JOB_ID, commit $(git rev-parse --short HEAD), options: $*"
unset VIRTUAL_ENV
export UV_PROJECT_ENVIRONMENT="$SCORISTA_DATA/envs/train-$(basename "$PWD")"
export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv"
export PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1
# Build the environment once and call its Python (uv must not run the job itself).
"$HOME/.local/bin/uv" sync --locked --group train
out=$SCORISTA_DATA/derived/layout_pages_v1
"$UV_PROJECT_ENVIRONMENT/bin/python" -m scorista.layout.dataset --out "$out" --workers "$SLURM_CPUS_PER_TASK" "$@"
