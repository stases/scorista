# Slurm job scripts

Everything heavier than editing, locking the light environment and running the small test suite goes through a script in this folder and `sbatch`, never on the login node. The cluster itself is described in `docs/cluster.md`; re-check it before a large job, since node states and free space change.

CPU work (downloads, rendering, tests, running other OMR tools) uses `-p all -A basusers --gres=gpu:0`. Small GPU experiments and inference use the 24 GB cards on `all` with `-A basusers`. Detector training at 1280 px or more uses `delta` (`-A deltausers`) or `all6000` (`-A all6000users`), which have the 48 GB cards. `delta` is shared with the owner's other projects, so count the owner's running delta jobs first and stay within 8 GPUs in total; long training runs go to `all6000`, at most 2 GPUs.

Every script sets `-t`, because the default time limit on every partition is 15 minutes. Request only the CPUs and memory the job uses; on `delta` and `all6000` the fair share is 16 CPUs per GPU, and less when the job uses less. Node `/tmp` is RAM-backed and counts against the job's memory.

Logs go to `$SCORISTA_DATA/logs/`, named `%x-%j.out` (job name and job ID). Slurm does not expand environment variables in `#SBATCH` lines, so scripts write the cluster value `/home/thadziv/data/scorista/logs/` there; the folder must exist before submission, or the job fails without a log.

Scripts are submitted from the repository root and start with `cd "$SLURM_SUBMIT_DIR"`. `uv` lives in `~/.local/bin`, which scripts add to `PATH`. `jobs/test.sbatch` is the smallest working example: it builds the environment and runs the tests on a CPU node with 2 CPUs and 4 GB for at most 15 minutes.
