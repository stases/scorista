#!/bin/bash
# Scan look of rendered pages against the real validation scans (docs/scan-look.md).
# Submit from the repository root, one step at a time:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/scan_look.sbatch real      # measure the scans
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/scan_look.sbatch render    # render + damage pages
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/scan_look.sbatch measure   # measure the renders
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/scan_look.sbatch look      # table and image pairs
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/scan_look.sbatch realism    # CPU, small CNN
#SBATCH -J scan_look
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -n 1
#SBATCH -c 8
#SBATCH --mem=48G
#SBATCH -t 45
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
: "${SCORISTA_LOGS:?export SCORISTA_LOGS before sbatch}"
cd "$SLURM_SUBMIT_DIR"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
unset VIRTUAL_ENV
UV="$HOME/.local/bin/uv"
OUT="$SCORISTA_DATA/derived/scan_look_m1"
LOOK="$SCORISTA_LOGS/m1-scan-look"
mkdir -p "$OUT" "$LOOK"
echo "host $(hostname), job ${SLURM_JOB_ID:-}, commit $(git rev-parse --short HEAD), step $1"
# Build each environment first and call its Python; uv itself must not run the job.
script_python() {
    "$UV" sync --script "$1" >&2
    "$UV" python find --script "$1"
}
VARIANTS=(${VARIANTS:-clean heavy scan_full scan_low engraved_full engraved_low
          heavy+engraved_full heavy+engraved_low heavy+scan_full clean+downscale heavy+downscale})
case "$1" in
real)
    PY=$(script_python scripts/scan_look/measure.py)
    "$PY" scripts/scan_look/measure.py "$OUT/real_full.npy" --real "$SCORISTA_DATA" \
        --debug "$LOOK/found" --jobs 8
    "$PY" scripts/scan_look/measure.py "$OUT/real_low.npy" --real "$SCORISTA_DATA" --low --jobs 8
    ;;
render)
    "$UV" sync --locked
    rm -rf "$OUT/pages"  # a fresh set; names depend on the number of pages
    .venv/bin/python scripts/scan_look/render_pages.py "$OUT/pages" --pages "${PAGES:-30}" \
        --jobs 8 --variants "${VARIANTS[@]}"
    ;;
measure)
    PY=$(script_python scripts/scan_look/measure.py)
    for v in "${VARIANTS[@]}"; do
        low=()
        [[ "$v" == *low || "$v" == *downscale ]] && low=(--low)
        "$PY" scripts/scan_look/measure.py "$OUT/render_${v//+/_}.npy" "${low[@]}" --jobs 8 \
            "$OUT/pages/$v"/*.png
    done
    "$PY" scripts/scan_look/table.py "$OUT" | tee "$LOOK/table.md"
    ;;
look)
    PY=$(script_python scripts/scan_look/look.py)
    "$PY" scripts/scan_look/look.py "$OUT" "$LOOK"
    "$PY" scripts/scan_look/table.py "$OUT" | tee "$LOOK/table.md"
    ;;
table)
    PY=$(script_python scripts/scan_look/measure.py)
    "$PY" scripts/scan_look/table.py "$OUT" | tee "$LOOK/table.md"
    ;;
realism)
    # torch comes from the uv cache on /nvmestore that the reader training already filled
    export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv"
    PY=$(script_python scripts/scan_look/realism.py)
    "$PY" scripts/scan_look/realism.py "$OUT" "$LOOK/realism"
    ;;
*)
    echo "unknown step $1" >&2
    exit 2
    ;;
esac
