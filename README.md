# scorista

Optical music recognition: sheet music as raster images (scans, rasterised PDFs, later phone photos) in, MusicXML out. The models are trained by us; no hosted OMR service is used.

The design reads a score one cell at a time, where a cell is one staff in one bar. Nothing after the layout stage depends on how many instruments the score has.

Status: milestone M1 is under way. The repository holds the generator, which renders scores to page images with perfect labels, the exporter that turns its output into bundles for the viewer, and the viewer app for the Mac. Trained models and training scripts come later.

| File | What it is |
|---|---|
| [HANDOFF.md](HANDOFF.md) | Everything decided and found so far, and how to resume work on the cluster. Read this first. |
| [PLAN.md](PLAN.md) | Milestones, tasks, who does what, and what counts as done. |
| [research/](research/) | Fifteen reports: datasets, literature, tools, detector choice, IMSLP, and three hands-on experiments. |
| [spikes/](spikes/) | Code for the experiments: label extraction from renders, bar detection by a general vision model, and an unfinished baseline evaluation. |
| [src/scorista/](src/scorista/) | The Python package: the generator in `generator/`, the bundle exporter in `viewer/`, and empty packages for the later pipeline stages. |
| [app/](app/) | The viewer app for the Mac, with a sample bundle in `app/sample/`. |
| [docs/](docs/) | Cluster notes, the data manifest, the viewer's design requirements, the bundle format and the app's installation guide. |
| [jobs/](jobs/) | Slurm job scripts. |
| [tests/](tests/) | The test suite. |
| [CLAUDE.md](CLAUDE.md), [AGENTS.md](AGENTS.md) | Standing instructions loaded automatically by Claude Code and by `codex`. |

## Viewer app

The viewer shows rendered pages with their labels on the owner's Mac. [docs/app-install.md](docs/app-install.md) explains how to install it, how to make a bundle of pages on the cluster and how to open it in the app. The bundle format is specified in [docs/bundle-format.md](docs/bundle-format.md).

## Setup

The prerequisites are `make` and [uv](https://docs.astral.sh/uv/). From a fresh clone, `make test` builds the environment in `.venv/` from `uv.lock` (uv fetches Python 3.12 itself if needed) and runs the tests. `make setup` only builds the environment, and `make lint` runs `ruff check` and `ruff format --check`. The generator's dependencies are not in that environment yet: commands and tests that render scores run with `uv run --with-requirements requirements-generator.txt`, for example `uv run --with-requirements requirements-generator.txt pytest`. The base install is light: it holds no training or GPU dependencies, because the planned viewer has to install on a laptop as well as on the cluster.

Datasets and model weights never go into the repository. They live under the directory named by `SCORISTA_DATA`, and each one is listed in [docs/data-manifest.md](docs/data-manifest.md). On the cluster this is

```
export SCORISTA_DATA=/nvmestore/$USER/scorista
export SCORISTA_LOGS=$HOME/scorista-logs
```

The data directory is visible only from the `delta` partition, so jobs that touch data run there.

On the cluster, anything heavier than the test suite runs through Slurm; see [jobs/README.md](jobs/README.md) and [docs/cluster.md](docs/cluster.md).
