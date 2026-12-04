#!/bin/bash
# Build the environment and run the test suite on a CPU node.
# Submit from the repository root: sbatch jobs/test.sbatch
#SBATCH -J scorista-test
#SBATCH -p all
#SBATCH -A basusers
#SBATCH --gres=gpu:0
#SBATCH -c 2
#SBATCH --mem=4G
#SBATCH -t 15
#SBATCH -o /home/thadziv/data/scorista/logs/%x-%j.out

set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
unset VIRTUAL_ENV

cd "$SLURM_SUBMIT_DIR"
echo "host $(hostname), commit $(git rev-parse --short HEAD), dir $PWD"
time make test
