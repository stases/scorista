#!/bin/bash
#SBATCH --partition=delta
#SBATCH --account=deltausers
#SBATCH --gres=gpu:0
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=16G
#SBATCH --time=60
set -eu
export PATH="$HOME/.hermes/node/bin:$HOME/.local/bin:$PATH:$HOME/.cache/hadji-dev/libs/bin"
export LD_LIBRARY_PATH="$HOME/.cache/hadji-dev/libs/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export SCORISTA_DATA="${SCORISTA_DATA:-/nvmestore/$USER/scorista}"
export SCORISTA_MODELS="${SCORISTA_MODELS:-$SCORISTA_DATA/tmp/night/ed-build/models}"
export OMP_NUM_THREADS=4
(cd app && npm run build)
"$HOME/.cache/hadji-dev/withx" node scripts/editor_v2/shots/notes.mjs "$@"
