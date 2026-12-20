# The correcting editor, joined design

The [December review and change log](REVIEW-020.md) separates the published 0.2.0-beta.1 from development work on rhythm suggestions, duplicate notes, tremolos, fermatas, the review queue and manual system boundaries. The design below describes the original plan.

The first version is a notes pass. The musician steps bar by bar, fixes notes in musical terms, hears the bar, checks it and exports at any time. It runs no re-read.

A cell is one staff in one bar. A part-bar is one part in one bar; for most parts it is one cell. A re-read runs the symbol reader again on pixels that it has already read.

```text
 Haydn · Op. 76 No. 2 · Page 2 · System 1          [−] Fit [+]  │ Violin I · bar 9          [<] [>]
┌─ Printed scan ─────────────────────────────────────────────┐ │ ⚠ Doubtful
│ bar 8 (faint)  ┌[ bar 9, bracketed staff ]┐  bar 10 (faint) │ │ 3½ of 4 beats; voice 1 lacks an eighth
│                └──────────────────────────┘                 │ │ [Next doubtful →]
├─ Current reading (engraved, this part) ────────────────────┤ │ Selected: A5, eighth
│ 𝄞♭ 4/4  D5  G5  [A5]  B5  C6                                │ │ Pitch ▲▼  Value 1 2 3 4  Dot  Staccato  Tie
│ voice 1: quarter eighth [eighth] sixteenth quarter          │ │ [Play] [With previous]
└────────────────────────────────────────────────────────────┘ │ Show marks · Redraw barline · Re-read (later)
 32 of 68 checked (notes)                                       │ [Check and next ↵]
```

The table names the smallest first version worth shipping, the notes pass, and what each layer must add for it.

| Layer | What the notes pass needs | Exists today |
|---|---|---|
| App (renderer) | Editing view as in the sketch; stepping by part or system; keys; Show marks; barline drag; play bar; export sheet | Mockup, M2 editor parts (`edit/bar.ts`, `hit.ts`), Verovio |
| Service | One command per gesture with base revision; grouped undo; review record per cell; preview of a range edit | Whole-stage PUTs, journal, undo (`service/app.py`, `project.py`) |
| Pipeline | Note field edits keyed on the head mark; voice reflow; clef, key, time and part name from a bar on; tie choice over curve geometry; voice totals as numbers | Partial re-runs (`pipeline/edit.py`), checks, stitcher |
| Formats | Project sidecar for commands, reviews and score overrides; stage v1 files unchanged | `edits.json` v1, strict v1 stages |

My reading. Estimate for the notes pass: about seven worker rounds, two or three at a time, so about four rounds in sequence. That is roughly 15 to 25 agent-hours and under 2 CPU-hours of tests on delta. One owner session on the M3 measures latency and time per fix.

## The first version in detail

My reading. Each item below names its source document.

- The view shows one system of the scan with the selected staff bracketed and the neighbouring bars faint. The engraved bar of that part and a rhythm row per voice sit below it (`04-visual.md`, `01-flow.md`).
- Left and Right step to the next or previous bar of the same part. One control switches to the system order. D jumps to the next doubtful cell. There is no automatic wrap (`01-flow.md`).
- A note edit happens on the selected note, with no dialog. Up and Down step the pitch, digits set the value, period toggles a dot, S sets staccato, T toggles a tie, N adds a note, Delete removes it. A duration change shifts later onsets in that voice only (`01-flow.md`, `02-edit-model.md`).
- The bar total shows in beats and in words. A bar may stay too long or too short; the app keeps every note (`01-flow.md`, user study).
- Clef, key and time change "for this staff from here", with a preview of the bars it reaches. A part gets a typed name (`01-flow.md`).
- Show marks reveals the boxes. The user can relabel, move, delete or draw a mark with a named class. This serves missing heads and the owner's training data (`03-engine.md`, `04-visual.md`).
- Redraw barline drags a shared barline across the system column. Option-drag moves one staff only. No reader runs (`02-edit-model.md`, `03-engine.md`).
- Play sounds the bar of this part, the bar with the bar before it, or all parts. One plain sound (`01-flow.md`).
- Return checks the cell and moves on; C checks in place. A check covers the notes of one cell and expires when those notes change (`01-flow.md`, `02-edit-model.md`).
- Every gesture is one undo step and is saved before the app says Saved. Export is always possible and lists unchecked cells (`01-flow.md`, `02-edit-model.md`).

Without a re-read, mark IDs do not change. So a note correction can key on its head mark ID. The full identity matcher of `02-edit-model.md` waits for the re-read step. Projects of version 0.1.3 hold no corrections, because the standalone app ships without editing. Only projects of the M2 editor need the migration of `02-edit-model.md`.

## Original plan for later steps

1. Staff lines and a staff re-read. Redraw the five lines exactly, re-read that staff, show Before and After, default Keep current. Needs the anchor matcher, stable project IDs and conflict records (`02-edit-model.md`, `03-engine.md`).
2. Suggestions. Duration fits for an overfull or short bar, class alternatives for a mark, and "try another reading" from a cropped bar, always as a proposal. The By doubt order joins here (`03-engine.md`).
3. Orchestral needs. Copy a rhythm to parallel parts, change all similar marks, assign staves to parts over a range, sounding transposition in the writer, part-only export (`01-flow.md`).
4. Structure and voices. Split and merge bars, second voices, tuplets, repeats and endings in score v2 (`02-edit-model.md`).
5. Verified labels for training, only from eligible works with consent, never from the validation or sealed works (`02-edit-model.md`).

## Measured facts the design rests on

| Fact | Value | Scope | Source |
|---|---|---|---|
| Wrong part-bars before editing | 1,535 of 6,332 | 70 scan pages, two validation quartets | `03-engine.md` |
| Flags that catch damaged cells | 73.0% | Synthetic damage on rendered pages | `docs/gates/M1.md` |
| Rhythm flags on one real page | 5 of 18 wrong part-bars | Haydn page 1 | `01-flow.md`, job 319496 |
| Cropped bar re-read | 28 of 280 wrong repaired, 13 of 280 right broken | Same 70 pages | `03-engine.md`, job 319555 |
| Same-settings staff re-read | 0 repaired, 0 broken | Same 560 bars | `03-engine.md` |

| Fact | Value | Scope | Source |
|---|---|---|---|
| Saved edit of one notehead | 673 ms median | 6 pages, 8-core compute CPU | `03-engine.md`, job 319527 |
| Barline move; line refit with staff read | 592 ms; 1,100 ms median | Same 6 pages | `03-engine.md` |
| MusicXML export, 40 pages | 5.30 s median | 3 runs, compute CPU | `03-engine.md`, job 319512 |
| First duration fit exact | 22 of 68 bars | Bars with a printed meter, 70 pages | `03-engine.md` |
| A staff re-read erased a corrected pitch; the cell stayed checked | 1 of 1 | Trio fixture | `02-edit-model.md`, job 319439 |

The 28 against 13 decides the re-read design. On a wrong bar the crop helps one time in ten. On a right bar it breaks one time in twenty. So a re-read is never automatic and never the default choice.

## What is unproven

- Not tested: the time per fix with a real musician. The target is 30 seconds. The input counts in `01-flow.md` are paper walks.
- Not tested: any latency on the owner's M3. All timings come from a compute CPU or a three-core virtual M1.
- Not tested: whether the saved edit gets from 673 ms to the 500 ms target. Sharing the page reading between assembly and checks is the proposed fix.
- Not tested: the matcher thresholds of `02-edit-model.md` on real re-reads.
- Not tested: the crop re-read on bars that users choose. The 280 + 280 sample was balanced by design.
- Not tested: a third work, song scans, orchestral scans, and Retina rendering of the mockup.

## Decisions for the owner

Most important first. Each has my recommendation.

1. Who is the first user? Options: a player who wants right notes and playback / the owner, making training labels / an engraver who wants every sign. I recommend the player, with checks stored per cell from day one.
2. Does the first version play sound? Options: one plain sound for the bar, with the bar before, and for all parts / no sound. I recommend sound; it is the only quick check for a wrong pitch.
3. Is there a re-read in the first version? Options: none; a cropped re-read later as a Before/After proposal / a staff re-read with the same settings / a lower threshold. I recommend none now and the crop later, because it broke 13 right bars for 28 repaired.
4. When does the stopwatch trial run? Options: on the first version, before the re-read step / before any building, on the M2 editor and the mockup. I recommend the first version, with the 30-second target.
5. Where do Left and Right go? Options: the next bar of the same part / every staff of the bar, top to bottom / the next doubtful cell. I recommend the same part, with one switch to the system order.
6. How far does a bar-edge drag reach? Options: the whole system column, Option for one staff / one staff, a separate tool for the column. I recommend the column; the layout has one barline per system column.
7. Can the first version draw and relabel marks? Options: yes, in Show marks / later. I recommend yes; it reuses `apply_symbols_edit` and serves missing heads.
8. Where does the review summary go on export? Options: the export sheet and a field inside the MusicXML / the export sheet only. I recommend both; other programs may drop the field, so the project keeps a copy.
9. How much orchestral support comes first? Options: typed part names now, transposition and staff assignment in the orchestral step / all of it now. I recommend part names now.
10. When do corrections become training data? Options: store checks per layer now, export later from eligible works only / neither now. I recommend storing now.

## Map of the four documents

| Document | Question it answers | Read it for |
|---|---|---|
| [01-flow.md](01-flow.md) | How a musician corrects a score | Review orders, checks, playback, keys, three measured walks |
| [02-edit-model.md](02-edit-model.md) | What an edit is and how it survives | Commands, anchors, undo, conflicts, migration, training labels |
| [03-engine.md](03-engine.md) | What the engine must offer and how fast | Re-read measurements, service routes, latency targets, code changes |
| [04-visual.md](04-visual.md) | How the editing view looks | Colours, layout, states, the [offline mockup](mockup/index.html) |

The [second mockup](mockup/README.md) now includes the notes pass, playback, range edits, the export sheet and an 18-staff orchestral page. Its later-step comparison preserves the first mockup’s recorded re-read at threshold 0.80.

### Decisions taken while joining

| Conflict | Decision | Reason |
|---|---|---|
| Default step order: by system (`01-flow.md`) or same part (`04-visual.md`) | Same part; system order on a switch | Melodic context, a player's goal, and the mockup already works so |
| Bar-edge drag: one staff (`03-engine.md`) or system column (`02-edit-model.md`, mockup) | System column; Option-drag for one staff | One barline object per system column in `docs/formats.md` |
| Re-read in the first release (`02-edit-model.md`) | Not in the first version | 13 of 280 right bars broken; no anchor matcher yet |
| Re-read variant: whole staff (`02-edit-model.md`), stricter threshold (mockup), crop (`03-engine.md`) | Crop for a bar; whole staff only after a line change | Same settings gave 0 changes; the stricter threshold was not measured |
| Action names | Show marks, Next doubtful, Check / Check and next, Keep current / Use re-read | One name per action in all documents and the mockup |

Two more decisions. A check covers the notes layer of one cell (`notes`; later `notation` and `labels`). Colours keep the four meanings of `04-visual.md`; a re-read proposal gets no fifth colour. "Next doubtful" does not wrap in the product.
