# scorista

Optical music recognition: sheet music as raster images (scans, rasterised PDFs, later phone photos) in, MusicXML out. The models are trained by us; no hosted OMR service is used.

The design reads a score one cell at a time, where a cell is one staff in one bar. Nothing after the layout stage depends on how many instruments the score has.

Status: planning is done and approved; no pipeline code exists yet. Three small experiments are in `spikes/`.

| File | What it is |
|---|---|
| [HANDOFF.md](HANDOFF.md) | Everything decided and found so far, and how to resume work on the cluster. Read this first. |
| [PLAN.md](PLAN.md) | Milestones, tasks, who does what, and what counts as done. |
| [research/](research/) | Fourteen reports: datasets, literature, tools, detector choice, IMSLP, and three hands-on experiments. |
| [spikes/](spikes/) | Code for the experiments: label extraction from renders, bar detection by a general vision model, and an unfinished baseline evaluation. |
| [CLAUDE.md](CLAUDE.md), [AGENTS.md](AGENTS.md) | Standing instructions loaded automatically by Claude Code and by `codex`. |
