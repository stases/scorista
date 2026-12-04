#!/bin/bash
# Run a module of the reader's inference (scorista.reader.predict, scorista.viewer.samples) in
# the training environment on one delta GPU. Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/predict_reader.sbatch <module> [arguments]
# for example
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/predict_reader.sbatch scorista.reader.predict \
#     --weights W.pt --pages PAGES.json --out OUT.json
# Checkpoints of a live training run are copied first (to $SCORISTA_DATA/weights/), never read
# from the run's folder while it trains.
#SBATCH -J predict_reader
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:1
#SBATCH -c 4
#SBATCH --mem=24G
#SBATCH -t 45
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
cd "$SLURM_SUBMIT_DIR"
module=${1:?python module}
shift

nvidia-smi --query-gpu=name,memory.total --format=csv
echo "host $(hostname), job $SLURM_JOB_ID, commit $(git rev-parse --short HEAD), $module $*"

# The environment of jobs/train_first_reader.sbatch: one training environment per checkout on
# /nvmestore. Its Python runs directly (no uv run, no exec: Slurm starts the batch shell with
# SIGCHLD blocked).
unset VIRTUAL_ENV
export UV_PROJECT_ENVIRONMENT="$SCORISTA_DATA/envs/train-$(basename "$PWD")"
export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv"
export PYTHONDONTWRITEBYTECODE=1
"$HOME/.local/bin/uv" sync --locked --group train
"$UV_PROJECT_ENVIRONMENT/bin/python" -m "$module" "$@" &
wait $!
