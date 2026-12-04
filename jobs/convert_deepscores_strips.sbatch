#!/bin/bash
# DeepScoresV2 dense pages to staff strips ($SCORISTA_DATA/derived/deepscores_strips_v0).
# Submit from the repository root (pass --force through to replace an existing dataset):
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/convert_deepscores_strips.sbatch [--force]
#SBATCH -J convert_deepscores_strips
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -c 16
#SBATCH --mem=32G
#SBATCH -t 60
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
cd "$SLURM_SUBMIT_DIR"
unset VIRTUAL_ENV
echo "host $(hostname), commit $(git rev-parse --short HEAD), dir $PWD"
# Do not exec uv: Slurm starts the batch shell with SIGCHLD blocked, and exec passes that on.
"$HOME/.local/bin/uv" run --locked python -m scorista.reader.deepscores_strips convert \
    --workers "$SLURM_CPUS_PER_TASK" "$@"
du -sh "$SCORISTA_DATA/derived/deepscores_strips_v0"
