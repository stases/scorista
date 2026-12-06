#!/bin/bash
#SBATCH -J ed2-engine
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -n 1
#SBATCH -c 8
#SBATCH --mem=16G
#SBATCH -t 60
set -eu
cd "$SLURM_SUBMIT_DIR"
export PYTHONPATH="$PWD/src" PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
export SCORISTA_PROVIDER=cpu OMP_NUM_THREADS=8
: "${SCORISTA_DATA:?}"
"$SCORISTA_DATA/envs/export-sa-models/bin/python" "scripts/editor_v2/$1.py" "${@:2}"
