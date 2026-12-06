#!/bin/bash
# cache: measure the original fit and cache the new pixel-only detector passes.
# fit CACHE: ablate the repairs on exactly these pages/detections.
#SBATCH -J layout-counts
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -n 1
#SBATCH -c 16
#SBATCH --mem=48G
#SBATCH -t 04:00:00
set -euo pipefail
cd "$SLURM_SUBMIT_DIR"
out="$SCORISTA_DATA/tmp/night/l2-layout/$SLURM_JOB_ID-$1"
mkdir -p "$out/base"
git archive 91658bb src/scorista/pipeline src/scorista/reader/classes_v2.json | tar -x -C "$out/base"
cp -r src "$out/src"
cp scripts/layout_study/repair_counts.py "$out/"
export PYTHONPATH="$out/src:$PWD/scripts/layout_study" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
"$SCORISTA_DATA/envs/engine-orch-stitch/bin/python" "$out/repair_counts.py" "$out" "$@"
