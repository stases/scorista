#!/bin/bash
# Fine-tune YOLO26 on one strip label set (scorista.reader.train) on one delta GPU.
# Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/train_first_reader.sbatch <label set> <run name> [options]
# <label set> is `classes` or `positions` of $SCORISTA_DATA/derived/deepscores_strips_v1, or the
# path of a label-set folder; [options] go to scorista.reader.train (--epochs, --batch,
# --max-steps, --model, --optimizer, --lr0, --momentum, --warmup-bias-lr, --restart).
# Submitting again with the same run name resumes the run and its W&B run.
#
# Stopping: Slurm sends USR1 15 minutes before the time limit; the trap (installed before any
# setup) creates the run's stop file, training finishes its epoch, publishes a resumable last.pt
# and exits with status 75, and only then the job requeues itself. To stop a run by hand without
# requeueing, create the file yourself: touch "$SCORISTA_DATA/runs/first-reader/<run name>/STOP".
#
# Resources from measured use (job 313038: 2.6 CPU cores on average, 17 GiB peak host memory):
# 6 CPUs and 32G; training uses CPUs // 3 loader workers, validation twice as many.
#SBATCH -J train_first_reader
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:1
#SBATCH -c 6
#SBATCH --mem=32G
#SBATCH -t 12:00:00
#SBATCH --requeue
#SBATCH --open-mode=append
#SBATCH --signal=B:USR1@900
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"

label_set=${1:?label set: classes, positions or a label-set folder}
run_name=${2:?run name}
shift 2
if [[ ! $run_name =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then
  echo "run name must be one path component of letters, digits, '.', '_', '-'" >&2
  exit 2
fi
run_dir=$SCORISTA_DATA/runs/first-reader/$run_name
requeue=0
on_usr1() {
  echo "time limit near: asking training to stop after this epoch ($run_dir/STOP)"
  requeue=1
  mkdir -p "$run_dir"
  touch "$run_dir/STOP"
}
trap on_usr1 USR1 # before any setup, so that an early signal is not lost

cd "$SLURM_SUBMIT_DIR"
if [[ -d $label_set ]]; then
  data=$label_set
else
  data=$SCORISTA_DATA/derived/deepscores_strips_v1/$label_set
fi

nvidia-smi --query-gpu=name,memory.total --format=csv
echo "host $(hostname), job $SLURM_JOB_ID, restart ${SLURM_RESTART_COUNT:-0}," \
  "commit $(git rev-parse --short HEAD), data $data, run $run_name, options: $*"

# The training environment and the uv cache live on /nvmestore, one environment per checkout,
# so that `make test` in the checkout never touches it.
unset VIRTUAL_ENV
export UV_PROJECT_ENVIRONMENT="$SCORISTA_DATA/envs/train-$(basename "$PWD")"
export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv"
export PYTHONDONTWRITEBYTECODE=1
"$HOME/.local/bin/uv" sync --locked --group train

# The environment's Python runs directly in the background (no uv in between, no exec: Slurm
# starts the batch shell with SIGCHLD blocked, and exec would pass that on).
"$UV_PROJECT_ENVIRONMENT/bin/python" -m scorista.reader.train \
  --data "$data" --run-name "$run_name" "$@" &
pid=$!
while true; do
  status=0
  wait "$pid" || status=$?
  kill -0 "$pid" 2>/dev/null || break # still running: wait was cut short by the trap
done
echo "training exited with status $status"
if [[ $status == 75 ]]; then # stopped with a resumable last.pt, confirmed by the trainer
  if [[ $requeue == 1 ]]; then
    echo "requeueing job $SLURM_JOB_ID"
    scontrol requeue "$SLURM_JOB_ID"
  fi
  exit 0
fi
exit "$status"
