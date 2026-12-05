#!/bin/bash
# Parity of the ONNX models with the torch models (scripts/export_models/parity.py) and their
# speed (scripts/export_models/speed.py), in the export environment. CPU unless submitted with a
# GPU. Submit from the repository root, for example:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/models_parity.sbatch parity.py read --backend onnx-cpu --models DIR --out ROOT
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" --gres=gpu:1 jobs/models_parity.sbatch parity.py read --backend torch-gpu --layout L --reader R --out ROOT
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" -c 4 jobs/models_parity.sbatch speed.py --models DIR --threads 4 --out FILE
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
script=${1:?parity.py or speed.py}; shift
"$UV_PROJECT_ENVIRONMENT/bin/python" "scripts/export_models/$script" "$@" &
wait $!
