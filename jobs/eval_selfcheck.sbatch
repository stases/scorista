#!/bin/bash
# Self-check of the MusicXML comparison (scorista.eval.selfcheck) on the source MusicXML of the
# first <n> scores of a split in a rendered set (default 24 of render_train in m1-quartets-v2):
# each file against itself, against rewrites the comparison must ignore, against one injected
# error of every kind (3 places each), against a music21 re-export, and musicdiff's OMR-NED with
# its run time. Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/eval_selfcheck.sbatch [set] [split] [n]
# The report goes to $SCORISTA_DATA/derived/eval_selfcheck/<set>-<split>.json.
#SBATCH -J eval_selfcheck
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
set_name=${1:-m1-quartets-v2} split=${2:-render_train} n=${3:-24}
echo "host $(hostname), job $SLURM_JOB_ID, commit $(git rev-parse --short HEAD), $set_name $split $n"
unset VIRTUAL_ENV
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
UV_PROJECT_ENVIRONMENT=.venv-eval flock uv.lock "$HOME/.local/bin/uv" sync --locked --quiet \
  --group musicdiff
mapfile -t files < <(awk -F'\t' -v s="$split" '$2 == s {print $1}' splits/quartets.tsv | sort |
  while read -r sid; do
    f="$SCORISTA_DATA/rendered/$set_name/$sid/$sid.mxl"
    [[ -f $f ]] && echo "$f"
  done | head -n "$n")
out="$SCORISTA_DATA/derived/eval_selfcheck"
mkdir -p "$out"
.venv-eval/bin/python -m scorista.eval.selfcheck "${files[@]}" --second-writer --omr-ned \
  --workers 4 --json "$out/$set_name-$split.json" &
wait $!
