#!/bin/bash
# Orchestral and song pages through the whole pipeline on the CPU (ONNX models), against their
# truth (scripts/pipeline_check/orch.py). Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/orch_check.sbatch render
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/orch_check.sbatch read RUN [--only PART ...]
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/orch_check.sbatch real RUN   # the 70 real pages
# `read` also measures and draws overlays into $SCORISTA_LOGS/orch/pipeline/<RUN name>/.
# BASE=<folder with an exported src/ of another commit> reads with that commit's code.
# Rendered pages: $SCORISTA_DATA/tmp/orch/rendered; runs: $SCORISTA_DATA/tmp/orch/runs/RUN.
#SBATCH -J orch_check
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -n 1
#SBATCH -c 8
#SBATCH --mem=24G
#SBATCH -t 2:00:00
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
: "${SCORISTA_LOGS:?export SCORISTA_LOGS before sbatch}"
cd "$SLURM_SUBMIT_DIR"
step=${1:?render or read}
DATA=$SCORISTA_DATA/tmp/orch/rendered
MODELS=${MODELS:-$SCORISTA_DATA/models/layout-v1-reader-v2-a-e033}
echo "host $(hostname), job $SLURM_JOB_ID, commit $(git rev-parse --short HEAD), $step"
unset VIRTUAL_ENV
export UV_PROJECT_ENVIRONMENT="$SCORISTA_DATA/envs/orch-$(basename "$PWD")"
export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv"
export PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=8
"$HOME/.local/bin/uv" sync --locked --group dev --group infer --quiet
PY="$UV_PROJECT_ENVIRONMENT/bin/python"
[[ -n "${BASE:-}" ]] && export PYTHONPATH="$BASE/src"
S=scripts/pipeline_check/orch.py
if [[ $step == render ]]; then
    "$PY" $S render --out "$DATA" "${@:2}" &
    wait $!
elif [[ $step == real ]]; then
    # the two real validation works through the whole pipeline (scripts/pipeline_check/
    # real_to_musicxml.py), on the CPU with the ONNX models, as the app reads them
    out=$SCORISTA_DATA/tmp/orch/real/${2:?run name}
    R=scripts/pipeline_check/real_to_musicxml.py
    "$PY" $R read --models "$MODELS" --out "$out" &
    wait $!
    "$PY" $R compare --out "$out" | tail -40 &
    wait $!
    "$PY" $R compare --out "$out" --single-page > /dev/null &
    wait $!
else
    run=${2:?run name}
    out=$SCORISTA_DATA/tmp/orch/runs/$run
    "$PY" $S read --models "$MODELS" --data "$DATA" --out "$out" "${@:3}" &
    wait $!
    "$PY" $S measure --data "$DATA" --run "$out" &
    wait $!
    "$PY" $S overlay --data "$DATA" --run "$out" --out "$SCORISTA_LOGS/orch/pipeline/$run" &
    wait $!
fi
