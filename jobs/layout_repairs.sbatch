#!/bin/bash
# Paired CPU evaluation. Submit "before", then "after", from the repair checkout.
#SBATCH -J layout-repairs
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -n 1
#SBATCH -c 16
#SBATCH --mem=48G
#SBATCH -t 10:00:00
set -euo pipefail
cd "$SLURM_SUBMIT_DIR"
mode=${1:?before or after}
case "$mode" in before|after) ;; *) exit 2 ;; esac
out="$SCORISTA_DATA/tmp/night/l2-layout/$SLURM_JOB_ID-$mode"
mkdir -p "$out"
git archive 91658bb src | tar -x -C "$out"
if [[ $mode == after ]]; then
    cp -r src/scorista/pipeline/. "$out/src/scorista/pipeline/"
fi
# Use the same evaluator and published cohort as the per-kind baseline.
git archive 1e59dff5 scripts/pipeline_check/reader_v3_before.md src/scorista/eval | tar -x -C "$out"
export PYTHONPATH="$out/src" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
python="$SCORISTA_DATA/envs/engine-orch-stitch/bin/python"
"$python" scripts/layout_study/repair_chain.py "$out"
# Real comparison uses this checkout's evaluator in both arms.
git archive 91658bb src/scorista/eval | tar -x -C "$out"
"$python" scripts/pipeline_check/real_to_musicxml.py compare --out "$out/real"
