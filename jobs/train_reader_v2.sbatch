#!/bin/bash
# Train the second symbol reader (scorista.reader.train_v2) on one delta GPU: staff strips cut
# on the fly from rendered score sets, with scan damage drawn fresh per strip.
# Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/train_reader_v2.sbatch <run name> <sets> [mix] [options]
# <sets> is one or more rendered sets under $SCORISTA_DATA/rendered with optional weights,
# comma-separated: `m1-quartets-v2` or `m1-quartets-v2:3,other-set:1`. [mix] is the damage
# mix, `-` for the default (clean=0.2,engraved_inked_full=0.5,engraved_inked_low=0.2,
# scan_low=0.1). [options] go to scorista.reader.train_v2 (--epochs, --batch, --max-steps,
# --model, --sample-every, --restart, ...). Submitting again with the same run name resumes the
# run and its W&B run (entity ai_ecg, project scorista).
#
# Stopping: Slurm sends USR1 15 minutes before the time limit; the trap (installed before any
# setup) creates the run's stop file, training finishes its epoch, publishes a resumable last.pt
# and exits with status 75, and only then the job requeues itself. To stop a run by hand without
# requeueing: touch "$SCORISTA_DATA/runs/reader-v2/<run name>/STOP".
#
# Resources: the loader makes every strip on the CPU; a GPU job gets at most 16 CPUs. Measured on
# delta with m1-quartets-v2 (30 px per staff space, default mix) in a 16-CPU allocation: 169
# strips/s with 15 workers (157 with 11); the GPU trains about 195 strips/s at batch 32, so it
# waits about 13% of the time. Most of a strip's cost is the print stage of
# engraved_inked_full at 30 px (about 100 ms on one core); page decoding is about 11 ms per
# strip (runs of 8 strips per page). Validation loaders add 2 x workers (clean) and 3 x 4
# (damaged) processes; host memory is sized for them and for the per-worker page caches.
#SBATCH -J train_reader_v2
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:1
#SBATCH -c 16
#SBATCH --mem=96G
#SBATCH -t 24:00:00
#SBATCH --requeue
#SBATCH --open-mode=append
#SBATCH --signal=B:USR1@900
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"

run_name=${1:?run name}
sets=${2:?rendered sets, comma-separated, each name[:weight]}
mix=${3:--}
shift $(($# < 3 ? $# : 3))
if [[ ! $run_name =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then
  echo "run name must be one path component of letters, digits, '.', '_', '-'" >&2
  exit 2
fi
run_dir=$SCORISTA_DATA/runs/reader-v2/$run_name
requeue=0
on_usr1() {
  echo "time limit near: asking training to stop after this epoch ($run_dir/STOP)"
  requeue=1
  mkdir -p "$run_dir"
  touch "$run_dir/STOP"
}
trap on_usr1 USR1 # before any setup, so that an early signal is not lost

cd "$SLURM_SUBMIT_DIR"
args=(--run-name "$run_name" --sets ${sets//,/ } --workers $((SLURM_CPUS_PER_TASK - 1)))
[[ $mix != - ]] && args+=(--mix "$mix")

nvidia-smi --query-gpu=name,memory.total --format=csv
echo "host $(hostname), job $SLURM_JOB_ID, restart ${SLURM_RESTART_COUNT:-0}," \
  "commit $(git rev-parse --short HEAD), ${args[*]} $*"

# The training environment and the uv cache live on /nvmestore, one environment per checkout.
unset VIRTUAL_ENV
export UV_PROJECT_ENVIRONMENT="$SCORISTA_DATA/envs/train-$(basename "$PWD")"
export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv"
export PYTHONDONTWRITEBYTECODE=1
export OMP_NUM_THREADS=1 # loader workers are processes; OpenCV and numpy stay single-threaded
"$HOME/.local/bin/uv" sync --locked --group train

# The environment's Python runs directly in the background (no uv in between, no exec: Slurm
# starts the batch shell with SIGCHLD blocked, and exec would pass that on).
"$UV_PROJECT_ENVIRONMENT/bin/python" -m scorista.reader.train_v2 "${args[@]}" "$@" &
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
