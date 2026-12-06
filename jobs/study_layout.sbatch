#!/bin/bash
# CPU measurements for docs/layout/run2.md. Submit from the study checkout.
#SBATCH -J layout-study
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -n 1
#SBATCH -c 16
#SBATCH --mem=48G
#SBATCH -t 02:00:00
set -euo pipefail
cd "$SLURM_SUBMIT_DIR"
: "${SCORISTA_DATA:?export SCORISTA_DATA}"
python=${SCORISTA_PYTHON:-$SCORISTA_DATA/envs/engine-orch-stitch/bin/python}
out=${1:-$HOME/scorista-logs/night/l2-layout}
export PYTHONPATH="$PWD/src" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
study=scripts/layout_study
mkdir -p "$out"
"$python" "$study/measure_layout.py" --out "$out" --inventory
"$python" "$study/measure_layout.py" --out "$out"
"$python" "$study/summarize.py" "$out" "$out"
"$python" "$study/real_check.py" --out "$out/real.json"
"$python" "$study/oracle.py" "$out/oracle.tsv" --workers 12
"$python" "$study/deskew.py" "$out/deskew.tsv"
"$python" "$study/deskew.py" "$out/angle.tsv" --estimate
"$python" "$study/real_fit.py" "$out/real-fit.json"
"$python" "$study/pictures.py" "$out" "$out/pictures/by-cause"
