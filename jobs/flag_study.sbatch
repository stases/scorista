#!/bin/bash
#SBATCH -J bar-flags
#SBATCH -n 1
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -c 8
#SBATCH --mem=16G
#SBATCH -t 60
set -euo pipefail
cd "$SLURM_SUBMIT_DIR"
export PYTHONPATH="$PWD/src"
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
export SCORISTA_PROVIDER=cpu
py=${FLAG_PYTHON:-$SCORISTA_DATA/envs/export-sa-models/bin/python}
out="$SCORISTA_DATA/tmp/night/side-flags"
pictures=${FLAG_PICTURES:-${SCORISTA_LOGS:-$HOME/scorista-logs}/night/side-flags}
models="$SCORISTA_DATA/models/layout-v1-reader-v2-a-e033"
mkdir -p "$pictures"
case "$1" in
    real-read)
        "$py" scripts/pipeline_check/real_to_musicxml.py read --models "$models" --out "$out/real"
        ;;
    render-read)
        "$py" scripts/pipeline_check/flag_renders.py --models "$models" --out "$out/render"
        ;;
    compare)
        "$py" scripts/pipeline_check/real_to_musicxml.py compare --out "$out/real"
        ;;
    near)
        "$py" scripts/pipeline_check/flag_near_misses.py --models "$models" --run "$out/real" --out "$pictures/near.jsonl"
        ;;
    verify)
        for dataset in real render; do
            "$py" scripts/pipeline_check/flag_study.py "$dataset" --run "$out/$dataset" \
                --out "$pictures/verify" --no-pictures
        done
        ;;
    real|render)
        "$py" scripts/pipeline_check/flag_study.py "$1" --run "$out/$1" --out "$pictures"
        ;;
    *) echo "choose real-read, render-read, real, render, compare, near or verify" >&2; exit 2 ;;
esac
