#!/bin/bash
# Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/fetch_openscore.sbatch
#SBATCH -J fetch_openscore
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -c 2
#SBATCH --mem=8G
#SBATCH -t 02:00:00
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
cd "$SLURM_SUBMIT_DIR"
test -f scripts/fetch/openscore.py || { echo "submit from the repository root" >&2; exit 2; }
# Do not exec uv: Slurm starts the batch shell with SIGCHLD blocked, and exec passes that on.
"$HOME/.local/bin/uv" run scripts/fetch/openscore.py
