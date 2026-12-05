#!/bin/bash
# A script in the export environment (torch, Ultralytics and ONNX Runtime): the parity of the
# ONNX models with the torch models (scripts/export_models/parity.py), their speed
# (scripts/export_models/speed.py), the real pages through the ONNX path
# (scripts/pipeline_check/real_to_musicxml.py read --models DIR). CPU unless submitted with a
# GPU. Submit from the repository root, for example:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/models_parity.sbatch scripts/export_models/parity.py read --backend onnx-cpu --models DIR --out ROOT
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" --gres=gpu:1 jobs/models_parity.sbatch scripts/export_models/parity.py read --backend torch-gpu --layout L --reader R --out ROOT
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" -c 4 jobs/models_parity.sbatch scripts/export_models/speed.py --models DIR --threads 4 --out FILE
#SBATCH -J models_parity
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -n 1
#SBATCH -c 8
#SBATCH --mem=24G
#SBATCH -t 120
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
cd "$SLURM_SUBMIT_DIR"
echo "host $(hostname), job $SLURM_JOB_ID, commit $(git rev-parse --short HEAD), cpus $SLURM_CPUS_PER_TASK: $*"
unset VIRTUAL_ENV
export UV_PROJECT_ENVIRONMENT="$SCORISTA_DATA/envs/export-$(basename "$PWD")"
export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv"
export PYTHONDONTWRITEBYTECODE=1
export OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK MKL_NUM_THREADS=$SLURM_CPUS_PER_TASK
"$HOME/.local/bin/uv" sync --locked --group train --group export
script=${1:?a script under scripts/}; shift
"$UV_PROJECT_ENVIRONMENT/bin/python" "$script" "$@" &
wait $!
