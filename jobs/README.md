# Slurm job scripts

Everything heavier than editing, locking the light environment and running the small test suite goes through a script in this folder and `sbatch`, never on the login node. The cluster itself is described in `docs/cluster.md`; re-check it before a large job, since node states and free space change.

Work that touches no data (tests, lint) uses `-p all -A basusers --gres=gpu:0`. All data lives on `/nvmestore`, which only the `delta` node can see, so every job that reads or writes `$SCORISTA_DATA` uses `-p delta -A deltausers`, with `--gres=gpu:0` when it needs no GPU. `delta` is shared with the owner's other projects and allows 8 GPUs and 8 running jobs per user, so count the owner's running delta jobs first.

Every script sets `-t`, because the default time limit on every partition is 15 minutes. Request only the CPUs and memory the job uses; on `delta` and `all6000` the fair share is 16 CPUs per GPU, and less when the job uses less. Node `/tmp` is RAM-backed and counts against the job's memory.

Logs go to `$SCORISTA_LOGS` (`$HOME/scorista-logs` on the cluster), which is in the home directory so that the login node can read it, and are named `%x-%j.out` (job name and job ID). Slurm does not expand environment variables in `#SBATCH` lines, so scripts carry no output line; pass it at submission instead: `sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/<script>.sbatch`. The folder must exist before submission, or the job fails without a log.

Scripts are submitted from the repository root and start with `cd "$SLURM_SUBMIT_DIR"`. `uv` lives in `~/.local/bin`, which scripts add to `PATH`. `jobs/test.sbatch` is the smallest working example: it builds the environment and runs the tests on a CPU node with 2 CPUs and 4 GB for at most 15 minutes.

The slow generator tests (`pytest -m slow`) read five test scores under `$SCORISTA_DATA/test_scores/`, so they run only on `delta`: `sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/test_slow.sbatch`. The fast tests of `make test` need no data and run anywhere.

`jobs/render_scores.sbatch` renders a list of quartet scores into `$SCORISTA_DATA/rendered/<set>/` as score folders of stage files (`scorista.generator.batch`); its header has the submission line. It runs two array tasks of 8 CPUs, so it stays within 16 CPUs and two of the user's running jobs on `delta`. Sealed-test and excluded scores are always refused, real-validation scores only with `REAL_VALIDATION=1` and into a set of their own.

`jobs/predict_reader.sbatch <module> [arguments]` runs the models' inference (`scorista.reader.predict`, `scorista.layout.predict`, `scorista.viewer.samples`) on one `delta` GPU in the training environment of the checkout. Checkpoints of a live training run are copied to `$SCORISTA_DATA/weights/` first and read from there.

`jobs/train_reader_v2.sbatch <run name> <sets> [mix] [options]` trains the second symbol reader (`scorista.reader.train_v2`) on one `delta` GPU with 16 CPUs: staff strips cut on the fly from rendered sets under `$SCORISTA_DATA/rendered/`, scan damage drawn per strip in the loader. It is requeue-safe like the first reader's job; its header has the submission line, the options and the measured loader throughput.

`jobs/real_check.sbatch <checkpoint> <W&B run id or -> [epoch]` measures a symbol-reader checkpoint on the 70 real validation pages against their MusicXML (`scripts/real_check/`) on one `delta` GPU: notehead positions by edit distance on the reliable bars, count ratios for the other groups, written to `$SCORISTA_DATA/derived/real_check/results/` and, with a run id, to a file under `derived/real_check/to_log/<run id>/` that the training run logs itself under `real/` (`scorista.reader.real_results`); a second process writing to a live W&B run replaced its metric definitions and emptied its summary in a test on the forge host. The training of the second reader submits it every 10 epochs. The staves and bars it uses were fixed once with `jobs/real_check.sbatch build`.

`jobs/service.sbatch <project folder> [port]` runs the editor's service (`python -m scorista.service`) with both models on one `delta` GPU and 4 CPUs for at most 8 hours; its log names the node and port, and `docs/editor/running.md` has the SSH tunnel from the Mac.

`jobs/pipeline_check.sbatch cuda` (or `cpu 8` with `--gres=gpu:0 -c 8`) measures read time and accuracy of the page pipeline on 5 rendered and 5 real validation pages (`scripts/pipeline_check/measure.py`); stage files go to `$SCORISTA_DATA/derived/pipeline_check/`, overlays to `$SCORISTA_LOGS/m2-service/`.

`jobs/geometry_check.sbatch [assembly checkout]` measures how the geometry of predicted strokes and curves changes assembly: the reader on the true staves of 40 rendered validation pages, its marks with geometry from the box alone and from the pixels, cells and notes compared with the true events (`scripts/pipeline_check/geometry.py`; detections cached under `$SCORISTA_DATA/derived/pipeline_check/geometry/`).
