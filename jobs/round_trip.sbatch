#!/bin/bash
# The round trip over a rendered set (scorista.eval.round_trip): run the stages of one mode on
# ground truth and compare with the source. Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/round_trip.sbatch <set> <mode> [options]
# <set> is a folder under $SCORISTA_DATA/rendered; <mode> is events-to-musicxml,
# marks-to-events, marks-to-musicxml or predicted-to-musicxml; options go to the runner, for
# example --split render_train, --stand-in identity, --damage delete=0.05, --omr-ned. The
# report goes to $SCORISTA_DATA/derived/round_trip/<set>/<split>/<mode>... unless --out says.
#SBATCH -J round_trip
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -n 1
#SBATCH -c 4
#SBATCH --mem=16G
#SBATCH -t 2:00:00
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
cd "$SLURM_SUBMIT_DIR"
set_name=${1:?set} mode=${2:?mode}
shift 2
echo "host $(hostname), job $SLURM_JOB_ID, commit $(git rev-parse --short HEAD), $set_name $mode $*"
unset VIRTUAL_ENV
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
flock uv.lock "$HOME/.local/bin/uv" sync --locked --quiet
# musicdiff (OMR-NED) lives in its own environment, so that `make test` does not remove it
if [[ " $* " == *" --omr-ned "* ]]; then
  UV_PROJECT_ENVIRONMENT=.venv-eval flock uv.lock "$HOME/.local/bin/uv" sync --locked --quiet \
    --group musicdiff
fi
# The Python runs directly in the background (no uv in between, no exec).
.venv/bin/python -m scorista.eval.round_trip "$SCORISTA_DATA/rendered/$set_name" --mode "$mode" \
  --workers 4 "$@" &
wait $!
