# Orchestral pages: staves, systems and the layout model's scale

Measured on 2026-12-06 on the branch `fix/orch-pipeline` (from main 698e87d), with the models the app ships (`$SCORISTA_DATA/models/layout-v1-reader-v2-a-e033/`, ONNX on the CPU). Code: `scripts/pipeline_check/orch.py` and `jobs/orch_check.sbatch`; rendered pages and their truth in `$SCORISTA_DATA/tmp/orch/rendered/` (its README says what is there); runs in `$SCORISTA_DATA/tmp/orch/runs/`; overlays in `$SCORISTA_LOGS/orch/pipeline/<run>/` (left the prediction, right the truth; one colour per system, the layout model's system boxes dashed). The visual inspection of the same question is `docs/inspection/orchestra-layout.md`.

## What went wrong

Two faults, both on the page side, both silent:

1. Staves were lost. The layout model sees a page at 9 px per staff space, but never with a long side above 1920 px (`layout.predict.MAX_SIDE`). A tall page of small staves, such as an orchestral score on A4 at 300 dpi (11 to 14 px per staff space), is then shown to the model at 6 to 7.5 px per staff space, below what it was trained on (7 to 12, and about 8 for orchestral training pages), and it gives some staves no staff box at or above 0.5. The pipeline dropped them without a word, so the rows of the system no longer matched the parts.
2. Staves left a system. The model's system box of a tall system often stops above the last staves; every staff outside a box became a system of its own (the old rule "a staff in no system box is a system of its own"). The stitcher lays systems one after another in time, so such a staff plays alone while all other parts rest: the owner's symptom.

Scale experiment (`exp_scale`: the layout model alone at a fixed working scale, staves with a staff box of score 0.5 or more and IoU 0.5 with the truth; system boxes with IoU 0.8):

| Working scale (px per staff space) | 6.5 | 7.3 | 8 | 9 | 10 | 11 |
|---|---|---|---|---|---|---|
| Staves found, of 141 | 116 | 132 | 141 | 141 | 141 | 141 |
| System boxes right, of 10 | 10 | 10 | 10 | 5 | 2 | 0 |

8 clean pages of the `a4` set (Beethoven Op. 21/1 with and without hidden staves, Bach BWV 1049/1), the cap lifted for the experiment. The pipeline showed these pages to the model at 6.9 to 7.3 px. Staves need 8 px or more; system boxes of tall systems break above 8 px (the box is then taller than any the model was trained on, on pages at most 1920 px long). So the staves are read at 9 px in tiles and the systems kept from the whole-page pass.

## What the pipeline now does

- `pipeline.read.tiled_boxes`: when the whole-page pass shows the model less than 8.5 px per staff space, the page is read again in overlapping tiles (at most 1920 px a side at 9 px per staff space, 12 staff spaces of overlap, at most 24 tiles; a page that needs more is flagged). Systems, brackets, braces and text come from the whole-page pass, staves, bars and barlines from the tiles; the tiles' pieces of one staff are joined (heights overlapping by 60%, so a seam a few pixels off still joins), take the extent of the whole page's box of that staff, and a whole-page staff box no tile saw is kept. A page the model sees at 8.5 px or more is read as before (all quartet and song pages measured here). A second pass runs only at a staff space within half to twice the first.
- `pipeline.layout.missed_staves`: five-line staves without a staff box are searched in the gaps between the staves found, or over a page without any at its measured staff space: all five lines at one height in at least 60% of 12 strips across the page. One is kept when the left line joins it to a neighbouring staff (on a page without other staves: when a system or staff box of the model lies there); five lines without that (a ruled table) are named in the page's `flags` and not read.
- `pipeline.layout.same_ends`: a staff fitted more than a staff space short of its system's rightmost end (lines faded near the margin) is fitted again up to it (left ends stay: the start line begins the first bar), so that every barline of the system crosses it. A system whose staves still end with different numbers of cells is flagged, and so is a barline the model boxes and strokes confirm on too few staves for the vote.
- `pipeline.layout.form_systems`: staves are grouped into systems pair by pair, with the model's system boxes as the first evidence, checked against the line that joins a system's staves at its left edge (or a bracket or brace), the slanted divider strokes between systems, the gap, and the barline positions (docs/formats.md, System). Inside one box, where the left line stops between two staves and starts again, they are two systems when a divider stands between them, their barlines do not align or their gap is wider than every gap the line joins; otherwise one system with an `unresolved` flag. Every contradiction, every staff found without a box, and every staff box with no five-line staff in it (a one-line percussion staff) is written into the system's `flags`, or the page's when no system stands there; the checks raise them as `layout` flags. Each system carries `left_line` (does a line join its staves, does it run on above or below), which the stitcher uses to keep two systems apart that each have their own line.
- `pipeline.read.open_system_repeats`: a forward repeat after a key change inside a system opens the next bar, as at a system's start, when the stretch before it holds signs and no notes and is at most 10 staff spaces long; without the signs it stays a cell, flagged.

## Measured

Pages: `$SCORISTA_DATA/tmp/orch/rendered/` (61 pages: 52 orchestral of 6 scores with 9 to 25 staves, one and two systems per page, with and without hidden staves; 9 song pages; clean at A4 size and at 30 px per staff space, and with `engraved_inked_full`). Before: main 698e87d (run `before`); first fix: 5a1ee24 (run `final2`); after the cross-review fixes, with the score side's fix round merged (8cd987e): run `final5`. Each page alone through the whole pipeline (ONNX, CPU), exported to MusicXML, and compared (`scorista.eval.compare_musicxml`) with the same downstream run on the page's true layout and events. In `final4` the stitcher writes a piano as one part on two staves; the songs' truth is then exported the same way (its staves' parts left to the stitcher), or their parts would not pair.

| | Orchestral, main | 5a1ee24 | Fix round | Songs, main | Fix round |
|---|---|---|---|---|---|
| Pages with every system right (same staves in each) | 9 of 52 | 52 of 52 | 52 of 52 | 9 of 9 | 9 of 9 |
| Pages with every staff found | 15 of 52 | 52 of 52 | 52 of 52 | 9 of 9 | 9 of 9 |
| Exported parts = true parts | 16 of 52 | 52 of 52 | 52 of 52 | 9 of 9 | 9 of 9 |
| Staff rows with the true number of bars | 751 of 972 | 921 of 972 | 945 of 972 | 72 of 72 | 72 of 72 |
| Notes F1, mean over pages | 0.539 | 0.935 | 0.931 | 0.920 | 0.920 |
| Part-bars exact | 2,041 of 5,100 | 2,812 | 2,929 | | |
| Pages flagged `layout` | 0 | 20 | 26 | 0 | 0 |

The owner's page rebuilt a second time with the bars of both systems at the same x (`mozart_like11_aligned`: page 2 with its first system copied over its second), with and without two slanted divider strokes drawn at both margins of the gap: on 5a1ee24 both came out right only because the model's boxes happened to split them (the cross-review's synthetic version came out as one unflagged system of 22); now both are two systems of 11, flagged: by the divider, and without it by the left line that stops at a gap wider than inside the systems.

The owner's page, rebuilt (`mozart_like11`, page 3, clean A4): before, the model's one system box ran over the first system and most of the second, the last six staves became one-staff systems and three staves of the first system were lost; the export had 13 parts and 36 bars where the page has 11 parts and 10 bars, with the strings' music laid after everything else (notes F1 0.036). After: two systems of 11 staves, 11 parts, 10 bars, notes F1 0.965, both systems flagged (the model's box joined them).

The 27 staff rows still off by a bar: a damaged Haydn page whose key change and repeat inside a system keep their short stretch as a cell (the clean versions now drop it), a damaged Mozart page with an extra barline, and two damaged Beethoven pages where one staff's fit starts late (flagged: different numbers of bars).

Quartets. The 70 real validation pages (ONNX, CPU): the systems, staves and cells are identical to main on 63 pages, and the MusicXML (same downstream on both) on 65. The 5 changed pages are the systems where one staff's lines ended early on main, so that it lost its last bars (3 or 5 cells beside 5 to 10): the staff is now fitted to the system's right end. Main's and the branch's MusicXML of those 5 pages, compared with each other (`compare_musicxml`, main as expected): of main's 1,699 notes 8 differ, the branch adds 38 notes, 16 of 448 part-bars differ; on the scan the added bars are there in every case (violas and violins whose last bars main dropped; on Haydn page 6 the added bar is smudged in the scan, so its notes are doubtful). Two more systems where a staff's fit starts late on the left (Dvořák pages 17 and 39, a cello read one line low) keep main's reading and are now flagged. An earlier version that also moved left ends was worse on Dvořák page 1 (it pulled viola and cello into the instrument names) and was dropped. Main's scores against the LEGATO MusicXML: notes F1 0.888, 4,604 of 6,336 part-bars exact (stored run of 2026-12-06); `real_to_musicxml.py compare` stops at the sealed-access guard on this branch as on main, so the branch's own score against the reference is not measured. Crops: `$SCORISTA_LOGS/orch/pipeline/real-diff/`. Rendered quartet pages (`m1-quartets-v2`, every fifth `render_validation` page, 119 pages, layout step only): systems right on 117 on main and 119 now, staff rows with the true number of bars 1,684 and 1,688 of 1,696, 2 pages flagged (a system box missing).

Cost on the CPU (ONNX, peak memory of the process), three tall A4 pages read twice each, on main and with the fix:

| Page | 8 threads, main | 8 threads, now | 3 threads, main | 3 threads, now |
|---|---|---|---|---|
| Mozart rebuild p3 (22 staves, 4 tiles) | 10.5 s, 0.66 GB | 15.0 s, 1.27 GB | 15.8 s, 0.70 GB | 23.5 s, 1.25 GB |
| Beethoven 1, p1 (18 staves) | 7.6 s, 0.68 GB | 8.9 s, 1.01 GB | 11.7 s, 0.69 GB | 14.2 s, 0.89 GB |
| Bruckner 5, p7 (25 staves; 15 read on main) | 8.2 s, 0.69 GB | 16.6 s, 1.15 GB | 12.8 s, 0.69 GB | 26.4 s, 1.15 GB |

Part of the extra time is reading the staves main lost. The delta node was shared with other jobs. The app's measured peak over 70 quartet pages was 1.31 GB; the Mac test machine has 3 cores and 7 GB. Pages read at 8.5 px or more take no tiles.

## What is not shown

- No real orchestral scan. Every orchestral page here is rendered by Verovio: straight, clean or printed with simulated damage. Skew, page curve, a broken or faint left line, staves of unequal size, cue staves, 24 to 30 staves on a page are not measured.
- The owner's page itself: not on the cluster. The rebuilt page has the same layout (11 staves, two systems per page, about 11 px per staff space, barlines through groups, no brackets) but other music; Verovio's divider strokes are switched off (the generator has no class for them) and drawn into the aligned rebuild by hand, a shape like Verovio's, not the owner's edition's.
- The real-scan note and part-bar scores on this branch (see Quartets).
- One-line percussion staves: flagged, not read. Version 1 of the format has no staff of one line.
- Mapping rows to parts (systems with fewer staves, two staves of one instrument) is the score step's (docs/stitch-parts.md); the parts counted above are the exporter's on these pages.
- The divider detector and the gap rule were tested on Verovio's strokes and on one drawn shape; real editions print other dividers, and some none.
- The flag texts are for the editor; the app shows the kind `layout` with the text in the details (its label table has no entry for the kind).
