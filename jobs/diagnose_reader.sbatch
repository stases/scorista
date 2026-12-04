#!/bin/bash
# Run a detector checkpoint over one split and report confusions, misses and spurious boxes
# (scorista.reader.diagnose) on one delta GPU.
# Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/diagnose_reader.sbatch <label set> <checkpoint> [options]
# <label set> is `classes` or `positions` of $SCORISTA_DATA/derived/deepscores_strips_v1, or the
# path of a label-set folder; [options] go to scorista.reader.diagnose (--split, --workers,
# --wandb-run-name). The checkpoint must belong to that label set (same class names). It is
# first copied to $SCORISTA_DATA/tmp/, since a live training run replaces its last.pt; the
# trainer publishes checkpoints with one rename, so the copy is always a complete file.
# Resources from measured use (job 313074: 1 core on average, 1.25 GiB peak memory).
#SBATCH -J diagnose_reader
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:1
#SBATCH -c 4
#SBATCH --mem=8G
#SBATCH -t 10
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
cd "$SLURM_SUBMIT_DIR"

label_set=${1:?label set: classes, positions or a label-set folder}
checkpoint=${2:?checkpoint .pt}
shift 2
if [[ -d $label_set ]]; then
  data=$label_set
else
  data=$SCORISTA_DATA/derived/deepscores_strips_v1/$label_set
fi
mkdir -p "$SCORISTA_DATA/tmp"
weights=$SCORISTA_DATA/tmp/diagnose-$SLURM_JOB_ID.pt
cp "$checkpoint" "$weights"

nvidia-smi --query-gpu=name,memory.total --format=csv
echo "host $(hostname), job $SLURM_JOB_ID, commit $(git rev-parse --short HEAD)," \
  "data $data, checkpoint $checkpoint (copied to $weights), options: $*"

# Same environment layout as jobs/train_first_reader.sbatch: one training environment per
# checkout on /nvmestore. Do not exec uv (Slurm starts the batch shell with SIGCHLD blocked).
unset VIRTUAL_ENV
export UV_PROJECT_ENVIRONMENT="$SCORISTA_DATA/envs/train-$(basename "$PWD")"
export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv"
export PYTHONDONTWRITEBYTECODE=1
"$HOME/.local/bin/uv" sync --locked --group train
"$HOME/.local/bin/uv" run --locked --group train python -m scorista.reader.diagnose \
  --data "$data" --weights "$weights" "$@"
