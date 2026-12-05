#!/bin/bash
# Measure the assembler on the rendered validation pages (scorista.assemble.measure): truth
# symbols in, truth events expected; then the same pages with marks deleted, shifted or
# relabelled at 1%, 3% and 10%. One folder per run under OUT, each with summary.json,
# cells.jsonl and crops of example cells per error category.
# Submit from the repository root:
#   OUT=$HOME/scorista-logs/m2-assembly/validation sbatch -o "$SCORISTA_LOGS/%x-%j.out" \
#     jobs/assembly_measure.sbatch
# Measured on 595 pages: about 2 minutes per run with 12 workers.
#SBATCH -J assembly_measure
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -n 1
#SBATCH -c 12
#SBATCH --mem=24G
#SBATCH -t 1:30:00
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
: "${OUT:?OUT: the folder for the results}"
SET=${SET:-m1-quartets-v2}
SPLIT=${SPLIT:-render_validation}
cd "$SLURM_SUBMIT_DIR"
# bytecode stays on the node: the shared home caches file times, so compiled files written
# here can shadow a newer source on the next run
export PYTHONPYCACHEPREFIX=/tmp/pyc-$SLURM_JOB_ID OMP_NUM_THREADS=1
flock uv.lock "$HOME/.local/bin/uv" sync --locked --quiet
echo "host $(hostname), commit $(git rev-parse --short HEAD), set $SET, split $SPLIT"
run() {
  .venv/bin/python -m scorista.assemble.measure --set "$SET" --split "$SPLIT" \
    --workers 12 --out "$OUT/$1" "${@:2}" > "$OUT/$1.log"
  echo "$1 done"
}
mkdir -p "$OUT"
run clean
for kind in delete shift relabel; do
  for rate in 0.01 0.03 0.1; do
    run "$kind-$rate" --damage "$kind" --rate "$rate"
  done
done
