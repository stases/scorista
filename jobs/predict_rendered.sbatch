#!/bin/bash
# Predicted stage files of rendered validation pages for the round trip
# (scripts/pipeline_check/predict_rendered.py), on one delta GPU. Submit from the repository
# root; jobs of this name run one at a time:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/predict_rendered.sbatch truth|predicted RUN_DIR [score ids]
# Weights: copies under $SCORISTA_DATA/weights/; override with LAYOUT_WEIGHTS, READER_WEIGHTS.
#SBATCH -J predict_rendered
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:1
#SBATCH -n 1
#SBATCH -c 4
#SBATCH --mem=24G
#SBATCH -t 15
#SBATCH --dependency=singleton
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
cd "$SLURM_SUBMIT_DIR"
layout=${1:?truth or predicted} out=${2:?run folder}
shift 2
LAYOUT_WEIGHTS=${LAYOUT_WEIGHTS:-$SCORISTA_DATA/weights/layout-v1/layout-pages-v1-inked-yolo26s-best.pt}
READER_WEIGHTS=${READER_WEIGHTS:-$SCORISTA_DATA/weights/reader-v2/service/reader-v2-a-last-integration.pt}
echo "host $(hostname), job $SLURM_JOB_ID, commit $(git rev-parse --short HEAD), $layout $out $*"
unset VIRTUAL_ENV
export UV_PROJECT_ENVIRONMENT="$SCORISTA_DATA/envs/train-$(basename "$PWD")"
export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv"
export PYTHONDONTWRITEBYTECODE=1
"$HOME/.local/bin/uv" sync --locked --group train
"$UV_PROJECT_ENVIRONMENT/bin/python" scripts/pipeline_check/predict_rendered.py --layout "$layout" \
    --layout-weights "$LAYOUT_WEIGHTS" --reader-weights "$READER_WEIGHTS" --out "$out" \
    --max-minutes 12 ${1:+--scores "$@"} &
wait $!
