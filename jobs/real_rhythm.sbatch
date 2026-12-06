#!/bin/bash
# Re-measure the real validation pages from stored predictions (CPU): copy each page's layout,
# marks and page record from SRC into OUT, assemble, stitch, write and compare with the page's
# MusicXML (scripts/pipeline_check/real_to_musicxml.py compare), then attribute every part-bar
# that is not exact to its first cause (scripts/pipeline_check/real_attribution.py).
# Submit from the repository root:
#   SRC=$SCORISTA_DATA/derived/integration/real3-robust OUT=$SCORISTA_DATA/derived/real_rhythm/NAME \
#     sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/real_rhythm.sbatch
#SBATCH -J real_rhythm
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -n 1
#SBATCH -c 2
#SBATCH --mem=12G
#SBATCH -t 1:00:00
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
: "${SRC:?SRC: the stored predictions}"
: "${OUT:?OUT: the folder for this measurement}"
cd "$SLURM_SUBMIT_DIR"
# bytecode stays on the node: the shared home caches file times
export PYTHONPYCACHEPREFIX=/tmp/pyc-$SLURM_JOB_ID OMP_NUM_THREADS=1
echo "host $(hostname), commit $(git rev-parse --short HEAD), src $SRC"
for d in "$SRC"/*/; do
  name=$(basename "$d")
  [[ -f $d/symbols.json ]] || continue
  mkdir -p "$OUT/$name"
  cp "$d"/layout.json "$d"/symbols.json "$d"/page.json "$OUT/$name/"
done
.venv/bin/python scripts/pipeline_check/real_to_musicxml.py compare --out "$OUT" > "$OUT/compare.log"
tail -40 "$OUT/compare.log"
.venv/bin/python scripts/pipeline_check/real_attribution.py --run "$OUT" --out "$OUT/attribution" \
  > "$OUT/attribution.log"
head -40 "$OUT/attribution/causes.json"
