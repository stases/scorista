#!/bin/bash
# The models folder for the app from the reader's training run (scripts/export_models/export.py):
# snapshots of best.pt and last.pt, the chosen one and the layout model as ONNX with their
# manifest in $SCORISTA_DATA/models/layout-v1-<snapshot>/. CPU only. Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/export_models.sbatch            # = all
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/export_models.sbatch export --layout L --reader R --out DIR
#SBATCH -J export_models
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -n 1
#SBATCH -c 8
#SBATCH --mem=32G
#SBATCH -t 60
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
cd "$SLURM_SUBMIT_DIR"
echo "host $(hostname), job $SLURM_JOB_ID, commit $(git rev-parse --short HEAD)"
unset VIRTUAL_ENV
# An environment of its own: the training group plus onnx and onnxruntime.
export UV_PROJECT_ENVIRONMENT="$SCORISTA_DATA/envs/export-$(basename "$PWD")"
export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv"
export PYTHONDONTWRITEBYTECODE=1
"$HOME/.local/bin/uv" sync --locked --group train --group export
[[ $# -gt 0 ]] || set -- all
"$UV_PROJECT_ENVIRONMENT/bin/python" scripts/export_models/export.py "$@" &
wait $!
