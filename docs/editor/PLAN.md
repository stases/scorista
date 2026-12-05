# From a scan to MusicXML, with an editor in between

Date: 2026-12-05. Owner's request of that day: build the editor in which the model's output is accepted or changed and then turned into MusicXML, with an optional re-read when the layout is changed. This file is the contract between the five tasks that build it. It covers milestone M2 of `PLAN.md` (round trip with perfect symbols) and the editor.

## The flow

```
scan or PDF page
   │  layout model  (systems, staves, bars, barlines, text)
   ▼
layout.json ──► staff lines fitted, cells (one staff in one bar)
   │  symbol reader, one strip per staff
   ▼
symbols.json (each mark with a score)
   │  assembly: marks of one cell ──► notes and rests with durations     [task assembly]
   ▼
events.json
   │  staff state (clef, key, time), pitch, ties and slurs across cells   [task score]
   ▼
score.json ──► MusicXML                                                  [task score]

The editor shows every level and lets the user change it. A change re-runs only what depends on it:
   staff or staff-line change  ──► read that staff again, then assemble, then score
   barline or bar change       ──► assemble again (no model runs: the reader works on whole staves)
   symbol change               ──► assemble again
   event change                ──► score again
```

## Parts and their owners in this round

| Part | Code | Owner task |
|---|---|---|
| Assembly: marks of a cell to events, and the checks that flag a doubtful cell | `src/scorista/assemble/`, `src/scorista/checks/` | assembly |
| Staff state, pitch, stitching across cells, score model, MusicXML writer | `src/scorista/stitch/`, `src/scorista/export/` | score |
| Evaluation: comparison of events and of MusicXML, round-trip runner, tests with deliberately damaged symbols | `src/scorista/eval/` | evaluate |
| Pipeline and service: page in, stage files out; partial re-runs; a local HTTP service | `src/scorista/pipeline/`, `src/scorista/service/` | service |
| Editor in the app | `app/` | editor |

File formats (`src/scorista/formats/`, `docs/formats.md`): in this round each task may make additive changes to the file it produces, and only to that file: assembly owns `events.json`, score owns `score.json`, service owns the prediction fields of `layout.json` and `symbols.json` (scores, origin) and the new `edits.json`. Every change is written into `docs/formats.md` in the same commit, with the fixture and tests updated. No task changes another task's file; it writes what it needs into its report.

## Interfaces in code

- `scorista.assemble.assemble_page(layout, symbols) -> events` (the `events.json` content of a page) and `scorista.checks.flags(layout, symbols, events) -> list` (per cell: what is doubtful and why).
- `scorista.stitch.build_score(pages) -> score` where `pages` is the ordered list of (layout, events, text) of a document; `scorista.export.musicxml(score) -> str`.
- `scorista.eval.compare_events(expected, got) -> report`, `scorista.eval.compare_musicxml(expected, got) -> report` (note-level precision, recall and F1, share of bars that match exactly, with a stated list of what is ignored).
- `scorista.pipeline.read_page(image, models) -> stage files`; `scorista.pipeline.reread_staff(...)`; `scorista.pipeline.reassemble(...)`.

Ground truth for all of it exists: the generator writes `layout.json`, `symbols.json`, `events.json` and `score.json` for every rendered page (`$SCORISTA_DATA/rendered/m1-quartets-v2`, 164 scores; fixture `tests/data/fixtures/trio`). Assembly is developed against perfect symbols first (truth symbols in, truth events expected), then measured on the reader's predictions.

## The service (the editor talks only to it)

A local HTTP service, `python -m scorista.service --project <folder> [--port 8765] [--fake]`. It runs where the models can run: on the cluster behind an SSH tunnel today, on the Mac later. A project is a folder on disk in the stage file formats, one sub-folder per page, so everything the editor shows can be inspected as files.

| Call | Meaning |
|---|---|
| `GET /project` | pages, their state (read, edited, accepted), counts of flags |
| `POST /pages` (image or PDF) | add pages; reads them with the models; returns page ids |
| `GET /pages/{id}/image`, `/layout`, `/symbols`, `/events`, `/flags` | the page image and the current stage files |
| `PUT /pages/{id}/layout` | the edited layout; the service fits staff lines, reads again every staff whose geometry changed, assembles again; returns what changed |
| `PUT /pages/{id}/symbols` | edited marks; assembles again |
| `PUT /pages/{id}/events` | edited events; nothing is re-run below |
| `POST /pages/{id}/reread` (optional list of staves) | read again on request |
| `POST /pages/{id}/accept` | mark the page as accepted |
| `GET /musicxml` | the MusicXML of the document from the current state |
| `GET /history`, `POST /undo` | the log of edits (`edits.json`) |

Rules: every user change is kept in `edits.json` with what it replaced; a re-read never overwrites a mark the user added or changed in a staff unless the user asks for it; a mark carries its origin (`model` or `user`) and, from the model, a score. `--fake` serves a rendered fixture with its ground truth in place of model output and applies edits and re-assembly for real, so the editor and the tests need no GPU.

## The editor

The app's existing page view (Truth, Prediction, Compare, layers) gains an edit mode: select, move, resize, delete and add boxes of the layout (staff, barline, bar, text) and of symbols (class and, for noteheads, staff position); cells with flags are highlighted and can be stepped through; a panel shows the notes the current bar would export; accept per page; export MusicXML. Look: as the owner asked for the viewer: simple, light by default with a dark mode, no filler text.

## Order

All five tasks start together. Assembly and score work against ground truth; evaluate builds the comparison and the runner and reports mismatch categories to the other two; service works with the fixture and stub calls until assembly and score land; the editor works against `--fake`. Integration follows when the parts are merged.
