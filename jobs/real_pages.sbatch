#!/bin/bash
# Full-resolution pages of the scanned quartet works (scripts/real_pages/real_pages.py).
# Submit from the repository root. Validation works, with pictures for looking:
#   mkdir -p "$SCORISTA_LOGS/m1-real-pages"
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/real_pages.sbatch
# The sealed test works run only after the owner approves it; that run makes no pictures and its
# log holds only counts:
#   SEALED=1 sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/real_pages.sbatch
#SBATCH -J real_pages
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -n 1
#SBATCH -c 4
#SBATCH --mem=16G
#SBATCH -t 60
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
: "${SCORISTA_LOGS:?export SCORISTA_LOGS before sbatch}"
cd "$SLURM_SUBMIT_DIR"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
UV="$HOME/.local/bin/uv"
SCRIPT=scripts/real_pages/real_pages.py
# Build the script's environment first and call its Python; uv itself must not run the job.
"$UV" sync --script "$SCRIPT"
PY=$("$UV" python find --script "$SCRIPT")
if [[ "${SEALED:-0}" == 1 ]]; then
    "$PY" "$SCRIPT" --sealed-run --jobs 4 \
        --works IMSLP17231 IMSLP79337 IMSLP04047 IMSLP04755 IMSLP04771
else
    "$PY" "$SCRIPT" --jobs 4 --works IMSLP28078 IMSLP407265 --look "$SCORISTA_LOGS/m1-real-pages"
fi
