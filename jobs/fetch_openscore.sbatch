#!/bin/bash
#SBATCH --job-name=fetch_openscore
#SBATCH -p all
#SBATCH -A basusers
#SBATCH --gres=gpu:0
#SBATCH -c 2
#SBATCH --mem=8G
#SBATCH -t 02:00:00
#SBATCH --output=/home/thadziv/data/scorista/logs/fetch_openscore-%j.out
set -euo pipefail
export SCORISTA_DATA="${SCORISTA_DATA:-/home/thadziv/data/scorista}"
export UV_CACHE_DIR="${UV_CACHE_DIR:-${TMPDIR:-/tmp}/scorista-uv-$UID}"
export UV_NATIVE_TLS=true
cd "$SLURM_SUBMIT_DIR"
# Slurm can start the batch shell with SIGCHLD blocked. uv needs the
# notification to reap Python and propagate its exit status to Slurm.
exec python3 -c 'import os, signal, sys
signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGCHLD})
os.execv(sys.argv[1], sys.argv[1:])' ~/.local/bin/uv run scripts/fetch/openscore.py
