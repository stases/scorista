#!/bin/bash
#SBATCH -J parts-round-two
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -n 1
#SBATCH -c 8
#SBATCH --mem=16G
#SBATCH -t 01:00:00
set -euo pipefail
export SCORISTA_DATA="${SCORISTA_DATA:-/nvmestore/$USER/scorista}"
export SCORISTA_LOGS="${SCORISTA_LOGS:-$HOME/scorista-logs}"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
export ROUND_LOG="$SCORISTA_LOGS/night/orch-parts/round-two-$SLURM_JOB_ID"
code="$SCORISTA_DATA/tmp/night/orch-parts/round-two-$SLURM_JOB_ID"
mkdir "$code" "$ROUND_LOG"
cp -r "${1:-src}" "$code/src"
git archive 1e59dff5 src/scorista/eval | tar -x -C "$code"
export PYTHONPATH="$code/src"
if [[ -n ${3:-} ]]; then
    export ROUND_GUARDS="$SCORISTA_DATA/tmp/night/orch-parts/round-two-$3/anonymous-bars"
else
    export RECORD_GUARDS=1 ROUND_GUARDS="$code/anonymous-bars"
fi
if [[ ${2:-} == refresh ]]; then
    export ROUND_LABELS="$code/labels"
    "$SCORISTA_DATA/envs/engine-orch-stitch/bin/python" scripts/pipeline_check/parts_round_two.py refresh render
elif [[ -n ${2:-} ]]; then
    export ROUND_LABELS="$SCORISTA_DATA/tmp/night/orch-parts/round-two-$2/labels"
fi
.venv/bin/python scripts/pipeline_check/parts_round_two.py "${4:-round-two}" render
