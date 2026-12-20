# scorista

Optical music recognition: sheet music as raster images (scans, rasterised PDFs, later phone photos) in, MusicXML out. The models are trained by us; no hosted OMR service is used.

The design reads a score one cell at a time, where a cell is one staff in one bar. Nothing after the layout stage depends on how many instruments the score has. The first target is ensemble scores with one staff per instrument, such as string quartets.

## Editor development

**0.2.1-beta.2** adds suggested corrections, tremolo and fermata controls, and a way to split or join systems. You can now click the center of a hollow note in Reading. See the [five-minute tour](docs/app/editor-v2/TRIAL-021.md) before trying the [Mac pre-release](https://github.com/stases/scorista/releases/tag/app-v0.2.1-beta.2). Use a fresh import because new edits can prevent older versions from reopening a project.

The [December review and change log](docs/app/editor-v2/REVIEW-020.md) compares the new editor with [0.2.0-beta.1](https://github.com/stases/scorista/releases/tag/app-v0.2.0-beta.1). The historical measurements below describe earlier builds.

## What the repository holds

The generator renders MusicXML scores to page images with Verovio and takes every label from the rendering: systems, staves, bars, barlines, text boxes, every drawn mark with its staff position, the cell that owns it, and the notes, durations and voices behind the page. It writes them in the stage file formats of `docs/formats.md`. The training set `m1-quartets-v2` holds 164 OpenScore string quartets rendered this way.

Two models are trained on these renders, both YOLO26 detectors fine-tuned with Ultralytics. The layout model (`layout-pages-v1-inked-yolo26s`, 14 classes) finds systems, staves, bars, barlines, brackets, braces and text blocks on a whole page. The symbol reader (`reader-v2-a`, 232 classes, 40 epochs) reads one staff strip at a time and names each mark, with the staff position of a notehead as part of its class. Neither model has seen a real scan in training. Scan damage stands in for it: the reader's loader draws it fresh for every strip (clean 20%, black-and-white scan 50%, grey low-resolution scan 20%, a generic scan 10%), and the layout model gets four printed versions of each page made offline, with paper geometry drawn fresh in the loader. The damage was fitted to the look of the real validation scans (`docs/scan-look.md`, `docs/layout/versions.md`).

The chain from a page to MusicXML runs after the models. The staff lines are fitted on the pixels, barlines are confirmed across the staves of a system, assembly turns the marks of each cell into notes, rests and chords with durations, checks flag cells whose rhythm does not add up, the stitcher carries clef, key and time along each staff and joins ties and slurs across bars, and a writer produces MusicXML. The evaluation code compares MusicXML with MusicXML note by note and bar by bar (`docs/eval.md`). A local service runs the chain on uploaded pages and keeps the stage files of a project.

The Mac app, Scorista 0.1.1, carries the chain and both models. It runs the models as ONNX files on the CPU, without PyTorch, reads PDFs and images, shows what it read and exports MusicXML. Nothing leaves the Mac. The install guide is [docs/app/INSTALL.md](docs/app/INSTALL.md); how the app is built is in [docs/app/STANDALONE.md](docs/app/STANDALONE.md). The app of version 0.1.1 carries the reader as it was after 20 of its 40 epochs.

## How well it works

The real-scan numbers come from the 70 pages of the two validation works, Haydn Op. 76 No. 2 and Dvořák Op. 51, compared with their LEGATO MusicXML. These two works were also used to fit the scan damage and to tune the assembly rules, so the numbers are not held out. The five sealed test works have not been opened.

The symbol reader puts 97% of the noteheads at the right staff position on these scans (21,049 notes in 5,304 bars that the check can align, at the end of training; W&B run `atqlmbs5`). The layout model finds the right number of bars on 99.5% of the staff rows and the right number of systems and staves on every page (W&B run `ap8tfsvn`). This counts bars; where the barlines lie is not part of the number.

The whole chain, each page read alone, gives notes F1 0.87 and 72% of part-bars exact (4,569 of 6,336) with the reader after 20 epochs in ONNX Runtime ([docs/app/models.md](docs/app/models.md)). A part-bar is exact when every note, rest and sign of one part in one bar matches. The comparison ignores slurs, dynamics, text, beams as drawn, repeats and endings. Where the remaining errors come from is in [docs/editor/real-rhythm.md](docs/editor/real-rhythm.md): mostly two beams read as one, articulations, and ties.

On clean renders of the 18 validation scores the whole chain gives notes F1 0.955 and 93.2% of part-bars exact, with the reader at about epoch 13 ([docs/editor/end-to-end.md](docs/editor/end-to-end.md)).

## Where things are

| File | What it is |
|---|---|
| [HANDOFF.md](HANDOFF.md) | Everything decided and found in the session that designed the project, and how to resume work on the cluster. |
| [PLAN.md](PLAN.md) | Milestones, tasks, who does what, and what counts as done. |
| [docs/gates/](docs/gates/) | The report at the end of each milestone. |
| [docs/decisions.md](docs/decisions.md) | The owner's decisions, by date, and the points still open. |
| [TODO.md](TODO.md) | Work decided in principle and parked. |
| [src/scorista/](src/scorista/) | The Python package: `generator/`, `damage/` and `scanaug.py` (scan damage), `formats/` (stage files), `layout/` and `reader/` (training and inference), `infer/` (ONNX inference), `pipeline/`, `assemble/`, `checks/`, `stitch/`, `export/` (MusicXML), `eval/`, `service/`, `viewer/` (bundles for the app). |
| [app/](app/) | The Mac app (Electron). |
| [packaging/](packaging/) | The app's engine bundle, the Mac build, its smoke test and the release notes. |
| [scripts/](scripts/) | Measurement and data scripts, among them the real-scan check of the reader and the end-to-end checks. |
| [docs/](docs/) | Formats, cluster notes, the data manifest, inspections, failure studies and measurements. |
| [jobs/](jobs/) | Slurm job scripts. |
| [research/](research/), [spikes/](spikes/) | Reports and experiment code from the planning session. |
| [tests/](tests/) | The test suite. |
| [CLAUDE.md](CLAUDE.md), [AGENTS.md](AGENTS.md) | Standing instructions for the coding agents. |

## Setup

The prerequisites are `make` and [uv](https://docs.astral.sh/uv/). From a fresh clone, `make test` builds the environment in `.venv/` from `uv.lock` (uv fetches Python 3.12 itself if needed) and runs the tests. `make setup` only builds the environment, and `make lint` runs `ruff check` and `ruff format --check`. The base install is light: training needs the `train` group of `pyproject.toml`, which is installed only in Slurm jobs.

Datasets and model weights never go into the repository. They live under the directory named by `SCORISTA_DATA`, and each dataset is listed in [docs/data-manifest.md](docs/data-manifest.md). On the cluster this is

```
export SCORISTA_DATA=/nvmestore/$USER/scorista
export SCORISTA_LOGS=$HOME/scorista-logs
```

The data directory is visible only from the `delta` partition, so jobs that touch data run there.

On the cluster, anything heavier than the test suite runs through Slurm; see [jobs/README.md](jobs/README.md) and [docs/cluster.md](docs/cluster.md).
