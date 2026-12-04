#!/bin/bash
# Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/fetch_deepscores_v2_dense.sbatch
#SBATCH -J fetch_deepscores_v2_dense
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -c 2
#SBATCH --mem=8G
#SBATCH -t 02:00:00
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
cd "$SLURM_SUBMIT_DIR"
# Do not exec uv: Slurm starts the batch shell with SIGCHLD blocked, and exec passes that on.
"$HOME/.local/bin/uv" run scripts/fetch/deepscores_v2_dense.py
