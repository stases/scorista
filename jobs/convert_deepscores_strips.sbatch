#!/bin/bash
# DeepScoresV2 dense pages to staff strips ($SCORISTA_DATA/derived/deepscores_strips_v1).
# Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/convert_deepscores_strips.sbatch
# An existing dataset is never replaced: the job fails if the destination exists. Pass
# --out <folder> to build a new version elsewhere.
# Resources from measured use (job 312935: 8.6 cores on average, 3.4 GiB peak memory).
#SBATCH -J convert_deepscores_strips
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -c 16
#SBATCH --mem=12G
#SBATCH -t 60
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
cd "$SLURM_SUBMIT_DIR"
echo "host $(hostname), commit $(git rev-parse --short HEAD), dir $PWD"
# The environment lives on /nvmestore, so the job writes nothing into the checkout.
unset VIRTUAL_ENV
export UV_PROJECT_ENVIRONMENT="$SCORISTA_DATA/envs/default-$(basename "$PWD")"
export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv"
export PYTHONDONTWRITEBYTECODE=1
# Do not exec uv: Slurm starts the batch shell with SIGCHLD blocked, and exec passes that on.
"$HOME/.local/bin/uv" run --locked python -m scorista.reader.deepscores_strips convert \
  --workers "$SLURM_CPUS_PER_TASK" "$@"
du -sh "$SCORISTA_DATA/derived/deepscores_strips_v1"
