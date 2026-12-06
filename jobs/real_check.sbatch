#!/bin/bash
# The real-scan check of a symbol-reader checkpoint (scripts/real_check/check.py): the reader on
# the 70 validation pages, compared with their MusicXML; the numbers go to a JSON and, with a
# W&B run id, to a file that run's trainer logs under `real/` (scorista.reader.real_results;
# this job never writes to the run itself). Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/real_check.sbatch <checkpoint> <W&B run id or -> [epoch]
# Once, before the first check, the fixed evaluation set (staves, bars, expected values):
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/real_check.sbatch build
# The checkpoint is copied before it is read.
#SBATCH -J real_check
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:1
#SBATCH -c 4
#SBATCH --mem=16G
#SBATCH -t 30
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
cd "$SLURM_SUBMIT_DIR"
target=${1:?checkpoint, or build}

nvidia-smi --query-gpu=name,memory.total --format=csv
echo "host $(hostname), job $SLURM_JOB_ID, commit $(git rev-parse --short HEAD), $*"

unset VIRTUAL_ENV
export UV_PROJECT_ENVIRONMENT="$SCORISTA_DATA/envs/train-scorista"
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"
export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv"
export PYTHONDONTWRITEBYTECODE=1
export YOLO_CONFIG_DIR="$SCORISTA_DATA/weights/ultralytics/settings"

# The Python runs directly in the background (no uv in between, no exec).
if [[ $target == build ]]; then
  # The geometry prototype needs scipy, which the training environment lacks; the study that
  # this set follows ran it in the layout-baseline environment (same torch and Ultralytics).
  PYTHONPATH="$PWD/src" "$SCORISTA_DATA/envs/layout-baseline/bin/python" scripts/real_check/fixed_set.py &
else
  uv="$HOME/.local/bin/uv"
  # Use the shared environment when its dependencies match this checkout.
  if ! "$uv" sync --locked --group train --no-install-project --inexact --check; then
    export UV_PROJECT_ENVIRONMENT="$SCORISTA_DATA/envs/train-$(basename "$PWD")"
    "$uv" sync --locked --group train
  fi
  python="$UV_PROJECT_ENVIRONMENT/bin/python"
  args=("$target")
  [[ ${2:--} != - ]] && args+=(--run-id "$2")
  [[ -n ${3:-} ]] && args+=(--epoch "$3")
  "$python" scripts/real_check/check.py "${args[@]}" &
fi
wait $!
