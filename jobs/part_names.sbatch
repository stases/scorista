#!/bin/bash
#SBATCH -J part-names
#SBATCH -n 1
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -c 8
#SBATCH --mem=16G
#SBATCH -t 1:00:00
set -euo pipefail
export PYTHONPATH="$PWD/src" PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
: "${SCORISTA_DATA:?}"
"$SCORISTA_DATA/envs/engine-orch-stitch/bin/python" scripts/pipeline_check/part_names.py "$@"
