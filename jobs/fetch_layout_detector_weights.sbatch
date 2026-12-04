#!/bin/bash
# Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/fetch_layout_detector_weights.sbatch
#SBATCH -J fetch_layout_detector_weights
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -c 1
#SBATCH --mem=1G
#SBATCH -t 02:00:00
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
cd "$SLURM_SUBMIT_DIR"
# Do not exec uv: Slurm starts the batch shell with SIGCHLD blocked, and exec passes that on.
"$HOME/.local/bin/uv" run scripts/fetch/layout_detector_weights.py
