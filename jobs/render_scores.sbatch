#!/bin/bash
# Render a list of quartet scores into $SCORISTA_DATA/rendered/<set>/ as score folders of stage
# files (scorista.generator.batch). Array task I of N renders every N-th score of the list; a
# failed score is recorded in its record.json and the others go on; re-running skips variants
# that are complete. The manifest ($SCORISTA_DATA/rendered/<set>/manifest.jsonl) is rebuilt
# at the end of every task.
#
# Submit from the repository root; two tasks of 8 CPUs, one score per CPU, stay within 16 CPUs
# and two of the 8 running jobs a user may have on delta:
#   export SCORISTA_DATA=/nvmestore/$USER/scorista SCORISTA_LOGS=$HOME/scorista-logs
#   .venv/bin/python -m scorista.generator.batch select --seed 2026 --train 20 --validation 4 \
#       > "$SCORISTA_LOGS/m1-first.tsv"    # or any list of "<score id>\t<split>" lines
#   LIST="$SCORISTA_LOGS/m1-first.tsv" SET=m1-first BASE_SEED=2026 SAMPLES=1 \
#       sbatch --array=0-1 -o "$SCORISTA_LOGS/%x-%A_%a.out" jobs/render_scores.sbatch
# DAMAGE takes damage presets ("scan_full scan_low"); PX_PER_SPACE=30 rasterises pages at 30 px
# per staff space (default 2480 px wide; one resolution per set); REAL_VALIDATION=1 allows
# real_validation scores, into a set of their own. The sealed test and excluded scores are always refused.
#SBATCH -J render_scores
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -n 1
#SBATCH -c 8
#SBATCH --mem=8G
#SBATCH -t 4:00:00
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
: "${LIST:?LIST: a file of score ids and splits}"
: "${SET:?SET: the name of the rendered set}"
: "${BASE_SEED:?BASE_SEED: the base seed of the layout samples}"
cd "$SLURM_SUBMIT_DIR"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
# Build the environment once (one task builds, the others wait on the lock), then call its
# Python; uv itself must not run the job.
flock uv.lock "$HOME/.local/bin/uv" sync --locked --quiet
EXTRA=()
[[ -n "${DAMAGE:-}" ]] && EXTRA+=(--damage $DAMAGE)
[[ -n "${PX_PER_SPACE:-}" ]] && EXTRA+=(--px-per-space "$PX_PER_SPACE")
[[ "${REAL_VALIDATION:-0}" == 1 ]] && EXTRA+=(--real-validation)
echo "host $(hostname), commit $(git rev-parse --short HEAD), task ${SLURM_ARRAY_TASK_ID:-0}"
.venv/bin/python -m scorista.generator.batch render "$LIST" --set "$SET" \
    --base-seed "$BASE_SEED" --samples "${SAMPLES:-1}" "${EXTRA[@]}" \
    --workers "$SLURM_CPUS_PER_TASK" \
    --task "${SLURM_ARRAY_TASK_ID:-0}" --tasks "${SLURM_ARRAY_TASK_COUNT:-1}"
