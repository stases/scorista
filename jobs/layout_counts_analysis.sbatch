#!/bin/bash
# Count-score analysis of a layout checkpoint (scripts/layout_counts_analysis.py) on one GPU.
# Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/layout_counts_analysis.sbatch <weights> <out folder>
# Reads $SCORISTA_DATA/derived/layout_pages_v0 and the real validation scans.
#SBATCH -J layout_counts_analysis
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:1
#SBATCH -n 1
#SBATCH -c 8
#SBATCH --mem=32G
#SBATCH -t 60
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
weights=${1:?weights}
out=${2:?output folder}
cd "$SLURM_SUBMIT_DIR"
echo "host $(hostname), job $SLURM_JOB_ID, commit $(git rev-parse --short HEAD), weights $weights"
export PYTHONDONTWRITEBYTECODE=1 YOLO_CONFIG_DIR="$SCORISTA_DATA/weights/ultralytics/settings"
py="$SCORISTA_DATA/envs/train-$(basename "$PWD")/bin/python"
data=$SCORISTA_DATA/derived/layout_pages_v0
"$py" scripts/layout_counts_analysis.py predict --weights "$weights" --data "$data" --out "$out"
"$py" scripts/layout_counts_analysis.py analyse --data "$data" --out "$out" --draw 4
