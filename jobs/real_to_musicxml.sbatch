#!/bin/bash
# Real validation pages through the whole pipeline to MusicXML, each compared with its LEGATO
# MusicXML (scripts/pipeline_check/real_to_musicxml.py). Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/real_to_musicxml.sbatch read OUT     # one GPU
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" --gres=gpu:0 jobs/real_to_musicxml.sbatch compare OUT
#SBATCH -J real_to_musicxml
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
step=${1:?read or compare} out=${2:?output folder}
LAYOUT_WEIGHTS=${LAYOUT_WEIGHTS:-$SCORISTA_DATA/weights/layout-v1/layout-pages-v1-inked-yolo26s-best.pt}
READER_WEIGHTS=${READER_WEIGHTS:-$SCORISTA_DATA/weights/reader-v2/service/reader-v2-a-last-integration.pt}
echo "host $(hostname), job $SLURM_JOB_ID, commit $(git rev-parse --short HEAD), $step $out"
unset VIRTUAL_ENV
export UV_PROJECT_ENVIRONMENT="$SCORISTA_DATA/envs/train-$(basename "$PWD")"
export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv"
export PYTHONDONTWRITEBYTECODE=1
"$HOME/.local/bin/uv" sync --locked --group train
PY="$UV_PROJECT_ENVIRONMENT/bin/python"
if [[ $step == read ]]; then
    "$PY" scripts/pipeline_check/real_to_musicxml.py read --layout-weights "$LAYOUT_WEIGHTS" \
        --reader-weights "$READER_WEIGHTS" --out "$out" &
else
    "$PY" scripts/pipeline_check/real_to_musicxml.py compare --out "$out" &
fi
wait $!
