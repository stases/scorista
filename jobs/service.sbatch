#!/bin/bash
# The editor's service (python -m scorista.service) with both models on one delta GPU.
# Submit from the repository root with the project folder (made when it does not exist):
#   sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/service.sbatch "$SCORISTA_DATA/projects/<name>" [port]
# The log's first lines name the node and port; docs/editor/running.md has the SSH tunnel from
# the Mac. The service binds to 127.0.0.1 on the node only. Stop it with scancel.
# Weights: copies under $SCORISTA_DATA/weights/; override with LAYOUT_WEIGHTS, READER_WEIGHTS.
#SBATCH -J scorista_service
#SBATCH -p delta
#SBATCH -A deltausers
#SBATCH --gres=gpu:1
#SBATCH -n 1
#SBATCH -c 4
#SBATCH --mem=24G
#SBATCH -t 480
set -euo pipefail
: "${SCORISTA_DATA:?export SCORISTA_DATA before sbatch}"
cd "$SLURM_SUBMIT_DIR"
project=${1:?project folder}
port=${2:-8765}
LAYOUT_WEIGHTS=${LAYOUT_WEIGHTS:-$SCORISTA_DATA/weights/layout-v1/layout-pages-v1-inked-yolo26s-best.pt}
READER_WEIGHTS=${READER_WEIGHTS:-$SCORISTA_DATA/weights/reader-v2/service/reader-v2-a-last-integration.pt}
echo "node $(hostname) port $port job $SLURM_JOB_ID commit $(git rev-parse --short HEAD)"
echo "tunnel from the Mac: ssh -N -L $port:127.0.0.1:$port -J <login> $(hostname)"

unset VIRTUAL_ENV
export UV_PROJECT_ENVIRONMENT="$SCORISTA_DATA/envs/train-$(basename "$PWD")"
export UV_CACHE_DIR="$SCORISTA_DATA/cache/uv"
export PYTHONDONTWRITEBYTECODE=1
"$HOME/.local/bin/uv" sync --locked --group train
"$UV_PROJECT_ENVIRONMENT/bin/python" -m scorista.service --project "$project" --port "$port" \
    --layout-weights "$LAYOUT_WEIGHTS" --reader-weights "$READER_WEIGHTS" &
wait $!
