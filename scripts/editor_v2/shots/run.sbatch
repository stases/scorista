#!/bin/bash
#SBATCH --partition=delta
#SBATCH --account=deltausers
#SBATCH --gres=gpu:0
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=16G
#SBATCH --time=60
set -euo pipefail
: "${SCORISTA_DATA:?}" "${E2E_NODE_BIN:?}" "${E2E_X11_ROOT:?}"
export PATH="$E2E_NODE_BIN:$PATH:$E2E_X11_ROOT/libs/bin"
export LD_LIBRARY_PATH="$E2E_X11_ROOT/libs/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SCORISTA_MODELS="${SCORISTA_MODELS:-$SCORISTA_DATA/tmp/night/ed-build/models}"
export OMP_NUM_THREADS=4
(cd app && npm run build)
"$E2E_X11_ROOT/withx" node scripts/editor_v2/shots/notes.mjs "$@"
