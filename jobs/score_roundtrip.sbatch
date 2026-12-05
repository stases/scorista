#!/bin/bash
# Round trip of the stitcher and the MusicXML writer on a rendered set: ground-truth input,
# MusicXML out, compared with each score's original MusicXML (scripts/score/roundtrip.py).
# Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/score_roundtrip.sbatch [split] [--blind] [--no-symbols]
# The report goes to $SCORISTA_DATA/derived/score_roundtrip/<set>-<split>[-blind][-no-symbols].json.
#SBATCH -J scorista-score-roundtrip
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -c 1
#SBATCH --mem=8G
#SBATCH -t 120
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
cd "$SLURM_SUBMIT_DIR"
test -f pyproject.toml || { echo "submit from the repository root" >&2; exit 2; }
unset VIRTUAL_ENV
export PYTHONDONTWRITEBYTECODE=1
SET=m1-quartets-v2
SPLIT=${1:-render_validation}
shift || true
OUT="$SCORISTA_DATA/derived/score_roundtrip"
mkdir -p "$OUT"
NAME="$SET-$SPLIT$(echo "$@" | tr -d ' ' | sed 's/--/-/g')"
echo "host $(hostname), commit $(git rev-parse --short HEAD)"
"$HOME/.local/bin/uv" run --locked python scripts/score/roundtrip.py \
  "$SCORISTA_DATA/rendered/$SET" --split "$SPLIT" --json "$OUT/$NAME.json" "$@" 2> "$OUT/$NAME.stderr"
