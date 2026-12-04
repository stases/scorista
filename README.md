# scorista

Optical music recognition: sheet music as raster images (scans, rasterised PDFs, later phone photos) in, MusicXML out. The models are trained by us; no hosted OMR service is used.

The design reads a score one cell at a time, where a cell is one staff in one bar. Nothing after the layout stage depends on how many instruments the score has.

Status: planning is done and approved; no pipeline code exists yet. Three small experiments are in `spikes/`.

| File | What it is |
|---|---|
| [HANDOFF.md](HANDOFF.md) | Everything decided and found so far, and how to resume work on the cluster. Read this first. |
| [PLAN.md](PLAN.md) | Milestones, tasks, who does what, and what counts as done. |
| [docs/ideas/](docs/ideas/README.md) | Conclusions on training with generated data: endless random scores, and data aimed at where a model is weak; with the two studies behind them. |
| [research/](research/) | Fifteen reports: datasets, literature, tools, detector choice, IMSLP, and three hands-on experiments. |
| [spikes/](spikes/) | Code for the experiments: label extraction from renders, bar detection by a general vision model, and an unfinished baseline evaluation. |
| [CLAUDE.md](CLAUDE.md), [AGENTS.md](AGENTS.md) | Standing instructions loaded automatically by Claude Code and by `codex`. |

## Setup

The prerequisites are `make` and [uv](https://docs.astral.sh/uv/). From a fresh clone, `make test` builds the environment in `.venv/` from `uv.lock` (uv fetches Python 3.12 itself if needed) and runs the tests. `make setup` only builds the environment, and `make lint` runs `ruff check` and `ruff format --check`. The base install is light: it holds no training or GPU dependencies, because the planned viewer has to install on a laptop as well as on the cluster.

Datasets and model weights never go into the repository. They live under the directory named by `SCORISTA_DATA`, and each one is listed in [docs/data-manifest.md](docs/data-manifest.md). On the cluster this is

```
export SCORISTA_DATA=/nvmestore/$USER/scorista
export SCORISTA_LOGS=$HOME/scorista-logs
```

The data directory is visible only from the `delta` partition, so jobs that touch data run there.

On the cluster, anything heavier than the test suite runs through Slurm; see [jobs/README.md](jobs/README.md) and [docs/cluster.md](docs/cluster.md).
