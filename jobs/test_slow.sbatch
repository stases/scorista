#!/bin/bash
# The slow generator tests: the full label check over all test scores and fonts.
# Submit from the repository root:
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/test_slow.sbatch
#SBATCH -J scorista-test-slow
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:0
#SBATCH -c 4
#SBATCH --mem=8G
#SBATCH -t 45
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
cd "$SLURM_SUBMIT_DIR"
test -f pyproject.toml || { echo "submit from the repository root" >&2; exit 2; }
unset VIRTUAL_ENV
# Do not exec uv: Slurm starts the batch shell with SIGCHLD blocked, and exec passes that on.
"$HOME/.local/bin/uv" run --locked python tests/generator/fetch_scores.py
"$HOME/.local/bin/uv" run --locked pytest tests/generator -m slow -q
