# scorista build plan

Approved by the owner on 2026-12-04 ("approve for now"). Background and evidence are in `HANDOFF.md`; this file says what gets built, in what order, by whom, and what counts as done.

Numeric targets below are proposals by the planning session, not measured expectations. The owner can change them at any gate.

## 1. Decisions the plan rests on

| Topic | Decision |
|---|---|
| First target | Ensemble staves: single-line instrument rows as in string quartet and orchestral scores. Piano is the next target after M5. |
| Unit of work | A cell: one staff in one bar. Everything after layout is independent of the number of instruments. |
| Where | Everything on the cluster (SLURM, internet on all nodes). GPU type and count not yet known. |
| Detector | Ultralytics YOLO26; AGPL-3.0 accepted. |
| Inputs | Flatbed scans and rasterised PDFs first. Phone photos are a later milestone. |
| Agents | Up to 5 Opus 5.5 (high) and 10 Astra 6.2 (high) at once. |
| Check-ins | Stop for the owner's approval at the end of each milestone. |
| Viewer runs on the owner's Mac | Added by the owner on 2026-12-04. The viewer, and later the review tool, must be something the owner can download and run locally on a Mac, to judge the ground-truth overlays, the detections and the interface itself. It therefore reads exported stage files from a local folder and needs no cluster, GPU or training dependencies. |
| Order of construction | Build the whole pipeline on perfect, generated ground truth first; then replace one perfect stage at a time with a trained model. |

## 2. Pipeline being built

```
   PDF / PNG / phone photo
             │
             ▼
┌───────────────────────────────────────────────────────────────┐
│ 0. PAGE PREP     rasterise, deskew, flatten page curvature    │
└───────────────────────────────────────────────────────────────┘
             │ page image
             ▼
┌───────────────────────────────────────────────────────────────┐
│ 1. LAYOUT        model A (small detector) + staff-line fit    │
│    finds systems, staves, braces/brackets, barlines, text     │
│                                    [Claude: count the bars]   │
└───────────────────────────────────────────────────────────────┘
      │ grid of cells                         │ text boxes
      ▼                                       ▼
┌────────────────────────────┐   ┌─────────────────────────────┐
│ 2. CELL READER   model B   │   │ 3. TEXT READER   OCR        │
│    one cell in, symbols    │   │    title, tempo, instrument │
│    with line/space out     │   │    names, lyrics, "cresc."  │
│                            │   │    [Claude: what role is    │
│                            │   │     each string?]           │
└────────────────────────────┘   └─────────────────────────────┘
      │ symbol list per cell                  │ strings + roles
      ▼                                       │
┌────────────────────────────┐                │
│ 4. CELL ASSEMBLER model C  │                │
│    symbols -> notes, rests,│                │
│    durations, chords,      │                │
│    voices                  │                │
└────────────────────────────┘                │
      │ events per cell                       │
      ▼                                       ▼
┌───────────────────────────────────────────────────────────────┐
│ 5. STITCH        carry clef/key/time along each staff; join   │
│    ties and slurs across barlines; map rows to instruments    │
│                         [Claude: which row is which part?]    │
└───────────────────────────────────────────────────────────────┘
             │ whole-score model
             ▼
┌───────────────────────────────────────────────────────────────┐
│ 6. CHECK + EXPORT   every bar adds up? all rows in a column   │
│    the same length? predicted position = measured position?   │
│    flagged cells -> review        clean cells -> MusicXML     │
└───────────────────────────────────────────────────────────────┘
```

Conventions fixed now so that all agents agree:

- **Staff position:** an integer per notehead, 0 on the middle staff line, +1 per line-or-space step upwards, continuing through ledger lines. This is the DeepScoresV2 convention. The label-extraction prototype in `spikes/` counts from the bottom line; subtract 4 to convert.
- **Cell normalisation:** each cell is rescaled so the five staff lines land on fixed pixel rows, with margin above and below for ledger lines, dynamics and articulations. The exact size is set in M1 and revisited in M3.
- **Position is obtained twice:** predicted by the detector as part of the class, and measured from the staff lines. A disagreement flags the note.
- **Uncertainty comes from checks, not model confidence:** bar durations not adding up, rows in one column disagreeing on length, predicted versus measured position, bar-count audit disagreeing with the detector.

## 3. Roles

| Who | Role | Typical tasks |
|---|---|---|
| Orchestrating session | Breaks milestones into tasks, writes briefs, merges, reports at gates | Also owns `docs/` gate reports |
| Opus 5.5 high, up to 5 | Design, and anything that needs looking at images | Stage file formats (one owner), generator, assembly logic, evaluation harness, error analysis on overlays, review of Astra's work |
| Astra 6.2 high, up to 10 | Well-specified implementation with tests as the contract | Dataset fetchers and converters, SLURM and training scripts, image damage pipeline, MusicXML writer, checks, viewer, command-line tools, review of Opus's work |

This split is a judgement, not a measurement. After M1, look at which agents' work needed the most rework and shift tasks accordingly.

## 4. Working rules

1. Each agent works in its own git worktree and branch; only the orchestrating session merges to `main`.
2. Opus reviews Astra's code and Astra reviews Opus's before merging.
3. The stage file formats have one owner. Others request changes.
4. Heavy work runs through `sbatch`. Job scripts live in `jobs/`.
5. Data lives under `$SCORISTA_DATA`, outside the repo, and is listed in `docs/data-manifest.md` with source, checksum, licence and date.
6. IMSLP is not scraped.
7. Anything that labels or draws on images is checked by opening the overlay.
8. Every result states its sample size and what was not verified.

## 5. Repository layout (target)

```
scorista/
  PLAN.md  HANDOFF.md  CLAUDE.md  AGENTS.md  README.md
  research/          reports 01-13 and 15 from the planning session
  spikes/            experiment code from the planning session (reference only)
  src/scorista/
    formats/         stage file formats and validators        (one owner)
    generator/       score -> rendered page + perfect stage files
    cells/           cutting and normalising cells
    layout/          model A, staff-line fit, barline snapping
    reader/          model B training and inference
    text/            OCR and text roles
    assemble/        symbols -> events within a cell
    stitch/          staff state, ties and slurs across cells, parts
    export/          score model -> MusicXML
    checks/          consistency checks and flags
    eval/            metrics and round-trip runner
    viewer/          web viewer, later editable
  tests/
  jobs/              SLURM scripts
  docs/              cluster.md, data-manifest.md, gate reports
```

## 6. Milestones

### M0. Cluster setup and data

Purpose: a working environment, the data on disk, and both agent types proven to run.

| Task | Who |
|---|---|
| Inspect the cluster: GPUs, partitions, time limits, storage quotas, module system. Write `docs/cluster.md`. | Orchestrator |
| Smoke-test the Astra command line in `CLAUDE.md` (model, effort, stdin brief, `workspace-write`). | Orchestrator |
| Repo skeleton: package layout, Python 3.12+ environment built by one command, test runner, lint. Python 3.12 is required by the evaluation libraries. | Opus 1 |
| Port the label-extraction prototype into `src/scorista/generator/` unchanged in behaviour, with its pixel check as a test. | Opus 2 |
| Fetch DeepScoresV2 dense (742 MB, CC BY 4.0), with checksum and manifest entry. | Astra 1 |
| Fetch the OpenScore corpora (String Quartets, Lieder, Orchestra; CC0) and count the files actually present. | Astra 2 |
| Fetch the real-scan sets with MusicXML: the two LEGATO sets on Hugging Face (252 quartet pages, 64 Lieder pages; gated, needs the owner's Hugging Face login) and the OLiMPiC tarball (1.59 GB). | Astra 3 |
| Fetch the AudioLabs v2 measure annotations and the MIT layout detector weights (`v-dvorak/omr-layout-analysis`). Record their licences; AudioLabs' was not confirmed. | Astra 4 |
| Read `HANDOFF.md`, `PLAN.md` and the reports, and attack the plan: what is most likely to fail, what is missing, what is in the wrong order. Read-only. | Astra 5 and 6 |

Done when: a fresh clone builds its environment and passes tests with one command; every dataset above is on disk with a manifest line; the Astra smoke test passes; the two critiques are summarised for the owner with the orchestrator's response to each point.

PDMX (14.4 GB) is fetched in M3, not here.

### M1. File formats, generator, viewer

Purpose: perfect ground truth for every stage, in the formats the real stages will later write, and a way to look at it.

| Task | Who |
|---|---|
| Define the stage file formats: page, layout (systems, staves, groups, barlines, text boxes), cell, symbols per cell (type, box, position, ownership, open ties and slurs leaving the cell), text (string, box, role), events per cell, score model. Schemas plus validators. | Opus 1, format owner |
| Extend the generator to write all those files for a rendered score, including which staff and bar owns each symbol and which symbols in a cell's margin belong to a neighbour. | Opus 2 |
| Symbol vocabulary for ensemble staves: list of classes, which carry a position, the position range and how the far ledger range is clamped. Based on DeepScoresV2's 136 classes and `research/06`. | Opus 3 |
| Cell cutter and normaliser: page plus layout file in, normalised cell images plus transformed symbol boxes out. | Astra 1 |
| "Every drawn mark has a label" check and the two-way position check (measured versus pitch-plus-clef) as automated tests over the whole generated set. | Astra 2 |
| Batch rendering as a SLURM array job, five fonts, with a manifest of what was rendered. | Astra 3 |
| Read-only web viewer: page with layout, cells, symbols, positions and text roles drawn on it; click a cell to see its crop and symbol list. Before writing it, spend a short time checking whether Label Studio or CVAT could serve instead, and report. It must run locally on the owner's Mac from a downloaded bundle (the app plus a folder of pages and stage files), with one documented command to build that bundle on the cluster and one to start it on the Mac. | Astra 4 |
| Review of all the above; open overlays for at least 20 varied pages and report what looks wrong. | Opus 4 |

Done when (proposed): about 100 OpenScore quartet scores render to pages with complete stage files that validate; no drawn mark is unlabelled; measured and pitch-derived positions agree on every notehead or each disagreement is explained; the viewer opens any of them.

### M2. Round trip with perfect symbols

Purpose: prove that the symbols we plan to detect are enough to rebuild the score, and build the hardest logic before any model exists.

```
 MusicXML ──► render ──► perfect layout, symbols, text
     │                          │
     │          ASSEMBLE ──► STITCH ──► EXPORT ──► MusicXML'
     │                                                │
     └──────────────── same as the original? ◄────────┘
```

| Task | Who |
|---|---|
| Assembler version zero, rule-based: noteheads, stems, beams, flags, dots, rests and accidentals in one cell into notes and rests with durations and chords. Single voice first, then two voices on a staff. | Opus 1 |
| Evaluation harness: normalisation of MusicXML before comparison, note-level precision, recall and F1, share of bars matching exactly, OMR-NED through `musicdiff`. States exactly what each metric ignores. | Opus 2 |
| Staff state and pitch: clef, key and time signature carried along each staff and across systems; accidentals within a bar; ties across barlines; octave lines; transposing instruments. | Astra 1 |
| Stitching: join ties, slurs and hairpins that leave one cell and enter the next; multi-bar rests; repeats and voltas. | Astra 2 |
| Score model to MusicXML writer, validated against the schema and by re-rendering. | Astra 3 |
| Checks and flags: bar durations, column agreement across rows, position agreement. | Astra 4 |
| Round-trip runner over the M1 set as a SLURM job, with every mismatch sorted into a category. | Astra 5 |
| Damage test: delete, shift or relabel perfect symbols at known rates and measure how often the flags fire and how accuracy degrades. | Astra 6 |
| Review; read the mismatch categories and decide which need new symbol classes, which need generator fixes and which need better logic. | Opus 3 |

Done when (proposed): at least 99% of bars on single-voice staves round-trip exactly, every remaining mismatch has a category and an owner, and the flags fire on at least 95% of deliberately damaged cells. If the round trip shows the symbol vocabulary is incomplete, fix M1's formats before going on.

### M3. Cell reader (model B)

Purpose: replace perfect symbols with a trained detector and measure what that costs.

- Convert DeepScoresV2 into cells and train YOLO26 as a quick first proof.
- Compare single-bar cells against whole-staff strips on the same data. No published work has made this comparison.
- Fetch PDMX (use the no-licence-conflict subset) and render at scale with the generator: five fonts, layout variation, scan-like damage (shift, rotation, blur, paper texture, bleed-through, JPEG). When using Augraphy, set the paper overlay so the ink is not washed out (`research/04`).
- Train on our renders at high resolution; small symbols depend on pixels more than on model size (`research/08`).
- Handle thin shapes (stems, beams, slurs) separately; box detection is poor on them (`research/06`).
- Report symbol detection accuracy and, through the M2 logic, note-level accuracy, with ledger-line notes reported separately.

Indicative split: Opus on class design, error analysis from overlays, and the thin-shape approach; Astra on converters, training and SLURM scripts, the damage pipeline, rendering at scale, and the cells-versus-strips experiment. Task table and targets to be written at the M2 gate, when the cluster's GPUs are known.

### M4. Layout (model A) and text

Purpose: replace perfect layout with a detector plus geometry, and read the text.

- Baseline: the existing MIT layout detector. Its measure boxes transfer badly to unseen layouts, so detect systems and staves, fit the staff lines, and find barlines along them.
- Train YOLO26 for layout on AudioLabs real scans plus our renders.
- OCR for text boxes; a Claude Haiku call per page to audit the bar count per system and to assign text roles (title, tempo, instrument name, expression, lyric). Haiku supplies no coordinates.
- Map rows to instruments across systems, including scores that hide resting instruments.

Proposed target: right bar count on at least 98% of systems on held-out real scans, and barline positions within half a staff space.

### M5. Real scans

Purpose: the number that matters, and the comparison with existing tools.

- Run the full pipeline on the 252 real quartet pages and score it with the M2 harness.
- Run `homr`, copisteria and Audiveris on the same pages as SLURM jobs. This is the baseline experiment that was not completed in the planning session; `spikes/baseline_eval/` has its evaluation scripts.
- Pseudo-label loop: keep cells whose reading matches the known MusicXML for that bar as trusted real-scan labels, fine-tune, repeat. This loop is the planning session's proposal; no published OMR work was found doing it.

Proposed target: lower error than the best baseline as measured by us on these pages.

### M6. Later

Editable review tool (layout first, then flagged cells), a small learned assembler to replace the hardest rules, piano, phone photos. Planned in detail after M5.

## 7. Accuracy ladder

Each row replaces one perfect stage with a model; the drop between rows shows what that stage costs.

```
 layout     symbols     assembly      what the score tells us
 ───────    ────────    ─────────     ─────────────────────────────
 perfect    perfect     ours          how good the logic is (M2)
 perfect    model B     ours          what the cell reader costs (M3)
 model A    model B     ours          what layout costs (M4)
 real scan, all models                the number that matters (M5)
```

## 8. Known risks

| Risk | Where it shows | Response |
|---|---|---|
| Symbol vocabulary cannot express the score (voices, tuplets) | M2 round trip | Extend formats before training anything |
| Rare position classes starve (far ledger lines) | M3 | Clamp the class range; rely on measured position beyond it; oversample in the generator |
| Synthetic-to-real gap | M3, M5 | Damage pipeline; fine-tune on real cells; published results show under 100 real pages already help |
| Rule-based assembly brittle on poor input | M2 damage test, M5 | Replace the hardest rules with a small learned model (M6) |
| Only one renderer, so narrow engraving style | M5 | Add a second renderer (MuseScore or LilyPond) if real-scan errors point to style |
| Cutting at barlines loses context | M3 comparison | Fall back to whole-staff strips if they win |
| Licences on evaluation data | Any release | Keep the manifest current; several sets are share-alike or have no stated licence |
