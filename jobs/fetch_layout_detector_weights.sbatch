#!/bin/bash
#SBATCH --job-name=fetch_layout_detector_weights
#SBATCH -p all
#SBATCH -A basusers
#SBATCH --gres=gpu:0
#SBATCH -c 2
#SBATCH --mem=8G
#SBATCH -t 02:00:00
#SBATCH --output=/home/thadziv/data/scorista/logs/fetch_layout_detector_weights-%j.out

set -eu
cd "$SLURM_SUBMIT_DIR"
export SCORISTA_DATA="${SCORISTA_DATA:-/home/thadziv/data/scorista}"
# Slurm can start a batch shell with SIGCHLD masked. uv needs it to reap Python.
exec /usr/bin/python3 -c '
import os, signal, sys
signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGCHLD})
os.execv(sys.argv[1], sys.argv[1:])
' "$HOME/.local/bin/uv" run --no-cache scripts/fetch/layout_detector_weights.py
