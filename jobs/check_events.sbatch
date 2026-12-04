#!/bin/bash
# Check a rendered set against its sources: the independent comparison of every score.json
# with the score's MusicXML (scorista.eval.musicxml_events) and the ink and position audit of
# every page (scorista.generator.audit). Reports go next to the set.
# Submit from the repository root:
#   SET=m1-first-v2 sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/check_events.sbatch
#SBATCH -J check_events
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -n 1
#SBATCH -c 4
#SBATCH --mem=8G
#SBATCH -t 2:00:00
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
: "${SET:?SET: the name of the rendered set}"
cd "$SLURM_SUBMIT_DIR"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
flock uv.lock "$HOME/.local/bin/uv" sync --locked --quiet
DIR="$SCORISTA_DATA/rendered/$SET"
echo "host $(hostname), commit $(git rev-parse --short HEAD), set $SET"
.venv/bin/python -m scorista.eval.musicxml_events "$DIR" --json "$DIR/events_check.json" &
.venv/bin/python -m scorista.generator.audit "$DIR" --workers 3 --json "$DIR/audit.json"
wait
