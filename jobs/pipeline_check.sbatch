#!/bin/bash
# Read time and accuracy of the page pipeline (scripts/pipeline_check/measure.py) on 5 rendered
# and 5 real validation pages. Submit from the repository root, on one GPU:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/pipeline_check.sbatch cuda
# and on 8 CPU cores:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" --gres=gpu:0 -c 8 -t 40 jobs/pipeline_check.sbatch cpu 8
# Weights: copies under $SCORISTA_DATA/weights/ (never a live run's folder); override with
# LAYOUT_WEIGHTS and READER_WEIGHTS.
#SBATCH -J pipeline_check
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:1
#SBATCH -n 1
#SBATCH -c 4
#SBATCH --mem=24G
#SBATCH -t 15
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
: "${SCORISTA_LOGS:?export SCORISTA_LOGS before sbatch}"
cd "$SLURM_SUBMIT_DIR"
device=${1:-cuda}
threads=${2:-}
LAYOUT_WEIGHTS=${LAYOUT_WEIGHTS:-$SCORISTA_DATA/weights/layout-v1/layout-pages-v1-inked-yolo26s-best.pt}
READER_WEIGHTS=${READER_WEIGHTS:-$SCORISTA_DATA/weights/reader-v2/service/reader-v2-a-last-integration.pt}
echo "host $(hostname), job $SLURM_JOB_ID, commit $(git rev-parse --short HEAD), device $device"
[[ $device == cpu ]] || nvidia-smi --query-gpu=name,memory.total --format=csv

unset VIRTUAL_ENV
export UV_PROJECT_ENVIRONMENT="$SCORISTA_DATA/envs/train-$(basename "$PWD")"
export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv"
export PYTHONDONTWRITEBYTECODE=1
"$HOME/.local/bin/uv" sync --locked --group train
"$UV_PROJECT_ENVIRONMENT/bin/python" scripts/pipeline_check/measure.py \
    --layout-weights "$LAYOUT_WEIGHTS" --reader-weights "$READER_WEIGHTS" --device "$device" \
    ${threads:+--threads "$threads"} \
    --out "$SCORISTA_DATA/derived/pipeline_check/$SLURM_JOB_ID-$device" \
    --overlays "$SCORISTA_LOGS/m2-service/overlays-$SLURM_JOB_ID-$device" &
wait $!
