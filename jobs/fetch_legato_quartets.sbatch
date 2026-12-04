#!/bin/bash
#SBATCH --job-name=fetch_legato_quartets
#SBATCH -p all
#SBATCH -A basusers
#SBATCH --gres=gpu:0
#SBATCH -c 2
#SBATCH --mem=8G
#SBATCH -t 02:00:00
#SBATCH --output=/home/thadziv/data/scorista/logs/fetch_legato_quartets-%j.out
set -euo pipefail

: "${SCORISTA_DATA:?Set SCORISTA_DATA to the shared dataset directory}"
cd "$SLURM_SUBMIT_DIR"
export UV_CACHE_DIR="$SCORISTA_DATA/.uv-cache"
export UV_NATIVE_TLS=true
export SSL_CERT_FILE=/etc/pki/tls/certs/ca-bundle.crt
export REQUESTS_CA_BUNDLE="$SSL_CERT_FILE"
export PYTHONUNBUFFERED=1
# Slurm can block SIGCHLD. Unblock it so uv can reap the fetch process.
exec python3 -c '
import os, signal, sys
signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGCHLD})
os.execv(sys.argv[1], sys.argv[1:])
' ~/.local/bin/uv run scripts/fetch/legato_quartets.py
