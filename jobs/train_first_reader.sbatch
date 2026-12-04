#!/bin/bash
# Fine-tune YOLO26 on one strip label set (scorista.reader.train) on one delta GPU.
# Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/train_first_reader.sbatch <label set> <run name> [options]
# <label set> is `classes` or `positions` of $SCORISTA_DATA/derived/deepscores_strips_v0, or the
# path of a label-set folder; [options] go to scorista.reader.train (--epochs, --batch,
# --max-steps, --model). Submitting again with the same run name resumes the run and its W&B run.
# 15 minutes before the time limit the job stops training at the next step, keeps last.pt
# resumable and requeues itself; the requeued job resumes the same way.
#SBATCH -J train_first_reader
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:1
#SBATCH -c 8
#SBATCH --mem=48G
#SBATCH -t 12:00:00
#SBATCH --requeue
#SBATCH --open-mode=append
#SBATCH --signal=B:USR1@900
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
cd "$SLURM_SUBMIT_DIR"

label_set=${1:?label set: classes, positions or a label-set folder}
run_name=${2:?run name}
shift 2
if [[ -d $label_set ]]; then
  data=$label_set
else
  data=$SCORISTA_DATA/derived/deepscores_strips_v0/$label_set
fi

nvidia-smi --query-gpu=name,memory.total --format=csv
echo "host $(hostname), job $SLURM_JOB_ID, restart ${SLURM_RESTART_COUNT:-0}," \
  "commit $(git rev-parse --short HEAD), data $data, run $run_name, options: $*"

# The training environment and the uv cache live on /nvmestore, one environment per checkout,
# so that `make test` in the checkout never touches it.
unset VIRTUAL_ENV
export UV_PROJECT_ENVIRONMENT="$SCORISTA_DATA/envs/train-$(basename "$PWD")"
export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv"
"$HOME/.local/bin/uv" sync --locked --group train

# Do not exec uv: Slurm starts the batch shell with SIGCHLD blocked, and exec passes that on.
# uv runs Python as its child and does not forward SIGUSR1, so the trap signals the child.
"$HOME/.local/bin/uv" run --locked --group train python -m scorista.reader.train \
  --data "$data" --run-name "$run_name" "$@" &
uv_pid=$!
requeue=0
on_usr1() {
  echo "time limit near: asking training to stop and keep last.pt resumable"
  requeue=1
  pkill -USR1 -P "$uv_pid" || true
}
trap on_usr1 USR1
while true; do
  status=0
  wait "$uv_pid" || status=$?
  kill -0 "$uv_pid" 2>/dev/null || break # still running: wait was cut short by the trap
done
echo "training exited with status $status"
if [[ $requeue == 1 && $status == 0 ]]; then
  echo "requeueing job $SLURM_JOB_ID"
  scontrol requeue "$SLURM_JOB_ID"
fi
exit "$status"
