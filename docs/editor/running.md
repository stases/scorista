# Running the service

The editor talks to one local HTTP service (`python -m scorista.service`, calls in `service.md`). Today it runs on the cluster, where the models have a GPU, and the Mac reaches it through an SSH tunnel. It binds to 127.0.0.1 on the node, so nothing else on the network can reach it.

## The steps, in short

On the cluster, from the checkout that holds this code (until it is merged into main, the integration worktree `~/GitHub/scorista-wt/m2-integration`), with a project folder (the demo projects are `demo-haydn` and `demo-op96`):

```
cd ~/GitHub/scorista-wt/m2-integration
export SCORISTA_DATA=/nvmestore/$USER/scorista SCORISTA_LOGS=$HOME/scorista-logs
sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/service.sbatch "$SCORISTA_DATA/projects/demo-haydn" 8765
squeue -u $USER -n scorista_service
```

When the job runs, its log starts with the node and the port; wait for the line `scorista service on`:

```
cat "$SCORISTA_LOGS"/scorista_service-*.out
```

On the Mac, in one Terminal window, with your ssh name of the login node in place of `<login>`; leave it open:

```
ssh -N -L 8765:127.0.0.1:8765 -J <login> ivi-cn033
```

On the Mac, in a second window, update and start the app (the branch to pull is the one that holds this code: main once it is merged):

```
cd ~/Documents/scorista
git pull
cd app
npm install
npm run app
```

In the app: File > Open Project (Shift-Command-O). The app reaches `http://127.0.0.1:8765`, shows the project's pages and their flags, and saves every change through the service. Export… in the left column writes the MusicXML of the whole project. When done, stop the service on the cluster:

```
scancel -n scorista_service
```

Checked on the cluster on 2026-12-05: the service job (on a test project), the `ssh -L` hop from the login node to the node with another local port, and `GET /project` through that tunnel (curl); a request with a foreign `Origin` through it was refused. The editor in a browser was checked against the same service and project (two screenshots in `~/scorista-logs/m2-integration/`). Never tried on a Mac: the tunnel from the Mac, the app's Open Project against the real service, Export, and the update steps above on `~/Documents/scorista`.

## On the cluster, with the models

From the repository root on the login node:

```
export SCORISTA_DATA=/nvmestore/$USER/scorista SCORISTA_LOGS=$HOME/scorista-logs
sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/service.sbatch "$SCORISTA_DATA/projects/<name>" 8765
head -3 "$SCORISTA_LOGS"/scorista_service-<job id>.out
```

The job takes one `delta` GPU and 4 CPUs for at most 8 hours (`-t` in the script; override with `sbatch -t`). The first lines of its log name the node (today always `ivi-cn033`, the only `delta` node) and the port; the line `scorista service on ...` appears when the models are loaded. The project folder is created when it does not exist; projects live on `/nvmestore` with the data. Stop the service with `scancel <job id>`; every edit is already on disk.

Weights: the job reads copies under `$SCORISTA_DATA/weights/` (layout `layout-v1/layout-pages-v1-inked-yolo26s-best.pt`, reader `reader-v2/service/reader-v2-a-last-20261205.pt`, a copy of the second reader taken during its training). Set `LAYOUT_WEIGHTS` or `READER_WEIGHTS` before `sbatch` to use others, for example the reader's final weights once its run has finished (copy them first; never read a live run's folder).

## From the Mac

The tunnel goes through the login node to the compute node; ssh to a compute node is allowed while one of your jobs runs there.

```
ssh -N -L 8765:127.0.0.1:8765 -J <login> ivi-cn033
```

The Electron app's main process makes the requests and needs nothing more. The editor's development page in a browser needs its origin allowed: start the service with `--allow-origin http://127.0.0.1:*` (any port of that host) or the exact origin; other web pages are refused (`service.md`, "Who may call").

`<login>` is how the Mac reaches the cluster's login node (`ivi-h1`), for example the alias in `~/.ssh/config`. Leave it running; the editor then uses `http://127.0.0.1:8765`. Check it with `curl http://127.0.0.1:8765/project`. If port 8765 is taken on the node (another service), submit with another port and use it on both sides of `-L`.

## Fake mode, without models

For building and testing the editor: the fixture page with its ground truth served as model output (`service.md`, "Fake mode"). It needs only the light environment, no torch and no GPU, and runs on the Mac as well:

```
uv sync
uv run python -m scorista.service --project ~/scorista-fake --fake
```

The project folder is made from the fixture the first time; later starts serve it with its edits. Delete the folder to start again. On the cluster, run it in a short CPU job (`srun -n 1 -p all -A basusers --gres=gpu:0 -c 2 --mem=4G -t 120 .venv/bin/python -m scorista.service --project ... --fake`) and tunnel to that node as above.

## A local run on the Mac with the models (not built)

What it would need, measured or read from the files on 2026-12-05:

- A Python 3.12 environment with the `train` group's packages (torch 2.15, torchvision, ultralytics 8.4.226, opencv, pymupdf): `uv sync --group train`. The lock file is cross-platform, but the macOS wheels of this torch version have not been installed or tried; wandb in that group is not needed for serving.
- The two weight files, 20.7 MB (layout, `layout-pages-v1-inked-yolo26s-best.pt`) and 61.3 MB (reader, the 2026-12-05 copy), copied from `$SCORISTA_DATA/weights/`.
- Start it with `--device mps` (Apple GPU) or `--device cpu`. Ultralytics models usually run on MPS, but neither model has been run on a Mac. Measured on the cluster (`jobs/pipeline_check.sbatch`, 10 validation pages of 4183 to 5164 px width): one page took 1.5 to 2.6 s on one RTX 6000 Ada with 4 CPUs, and 4.2 to 7.3 s on 8 CPU cores without a GPU. How an Apple CPU or MPS compares was not measured.
- `--project` a folder on the Mac; no tunnel.
