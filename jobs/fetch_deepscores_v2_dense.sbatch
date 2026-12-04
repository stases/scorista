#!/bin/bash
#SBATCH --job-name=fetch_deepscores_v2_dense
#SBATCH -p all
#SBATCH -A basusers
#SBATCH --gres=gpu:0
#SBATCH -c 2
#SBATCH --mem=8G
#SBATCH -t 02:00:00
#SBATCH --output=/home/thadziv/data/scorista/logs/fetch_deepscores_v2_dense-%j.out
set -euo pipefail

: "${SCORISTA_DATA:?Set SCORISTA_DATA before submitting}"
cd "$SLURM_SUBMIT_DIR"
# Some batch nodes leave SIGCHLD blocked. uv needs it to reap the script.
exec python3 -c '
import os, signal, sys
signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGCHLD})
os.execv(sys.argv[1], sys.argv[1:])
' ~/.local/bin/uv run scripts/fetch/deepscores_v2_dense.py
