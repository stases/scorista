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

- `pipeline.read.tiled_boxes`: when the whole-page pass shows the model less than 8.5 px per staff space, the page is read again in overlapping tiles (at most 1920 px a side at 9 px per staff space, 12 staff spaces of overlap). Systems, brackets and braces come from the whole-page pass, staves, bars, barlines and text from the tiles. A page the model sees at 8.5 px or more is read as before (all quartet and song pages measured here).
- `pipeline.layout.missed_staves`: five-line staves without a staff box are searched in the gaps between the staves found (five evenly spaced lines at one height in at least 60% of 12 strips across the page), fitted like the model's, and kept with `by` "rule".
- `pipeline.layout.same_ends`: a staff fitted more than a staff space short of its system's ends (lines faded near the margin) is fitted again over the system's x range, so that every barline of the system crosses it.
- `pipeline.layout.form_systems`: staves are grouped into systems pair by pair, with the model's system boxes as the first evidence, checked against the line that joins a system's staves at its left edge (or a bracket or brace) and against the barline positions, which agree on all staves of a system. The rules are in docs/formats.md (System); every contradiction, every staff found without a box, and every staff box with no five-line staff in it (a one-line percussion staff) is written into the system's `flags`, which the checks raise as a `layout` flag.

## Measured

Pages: `$SCORISTA_DATA/tmp/orch/rendered/` (61 pages: 52 orchestral of 6 scores with 9 to 25 staves, one and two systems per page, with and without hidden staves; 9 song pages; clean at A4 size and at 30 px per staff space, and with `engraved_inked_full`). Before: main 698e87d (run `before`); after: this branch (run `final2`). Each page alone through the whole pipeline (ONNX, CPU), exported to MusicXML, and compared (`scorista.eval.compare_musicxml`) with the same downstream run on the page's true layout and events.

| | Orchestral, before | Orchestral, after | Songs, before | Songs, after |
|---|---|---|---|---|
| Pages with every system right (same staves in each) | 9 of 52 | 52 of 52 | 9 of 9 | 9 of 9 |
| Pages with every staff found | 15 of 52 | 52 of 52 | 9 of 9 | 9 of 9 |
| Exported parts = true parts | 16 of 52 | 52 of 52 | 9 of 9 | 9 of 9 |
| Staff rows with the true number of bars | 751 of 972 | 921 of 972 | 72 of 72 | 72 of 72 |
| Notes F1, mean over pages | 0.539 | 0.935 | 0.920 | 0.918 |
| Pages flagged `layout` | 0 | 20 | 0 | 0 |

The owner's page, rebuilt (`mozart_like11`, page 3, clean A4): before, the model's one system box ran over the first system and most of the second, the last six staves became one-staff systems and three staves of the first system were lost; the export had 13 parts and 36 bars where the page has 11 parts and 10 bars, with the strings' music laid after everything else (notes F1 0.036). After: two systems of 11 staves, 11 parts, 10 bars, notes F1 0.965, both systems flagged (the model's box joined them).

The 51 staff rows still off by a bar: a key change with a forward repeat in the middle of a system, whose short stretch between the double bar and the repeat sign becomes a cell (Haydn page 3, three versions; the format's exception covers this only at a system's start), an extra barline on one damaged page, and one staff of one damaged page whose fit starts late.

Quartets. The 70 real validation pages (ONNX, CPU): the layout is identical to main on 61 pages; on the 9 others the lines of a staff that ended early are fitted to the system's ends, which closes 7 of 280 systems whose staves had different numbers of bars on main (one staff with 3 or 5 cells beside 5 or 10). On main these pages give notes F1 0.888 and 4,604 of 6,336 part-bars exact (stored run of 2026-12-06; its MusicXML equals main's rerun on all 70 pages). The comparison with the LEGATO MusicXML could not be rerun on this branch: `real_to_musicxml.py compare` stops at the sealed-access guard (`realguard.read_real` admits the scans only, not their MusicXML), at main as well. Rendered quartet pages (`m1-quartets-v2`, every fifth `render_validation` page, 119 pages, layout step only): systems right on 117 before and 119 after, staff rows with the true number of bars 1,684 and 1,688 of 1,696, 2 pages flagged after.

Cost on the CPU (ONNX, 8 threads, the rebuilt Mozart page): the whole page read in 7.4 s with a peak of 0.68 GB on main, 11.1 s and 1.24 GB here (the whole-page pass plus four tiles of at most 1920 px a side, 0.7 s each; the staves found). Earlier measurements of the app: 1.31 GB peak over 70 quartet pages. Pages read at 8.5 px or more (all quartet and song pages here) take no tiles.

## What is not shown

- No real orchestral scan. Every orchestral page here is rendered by Verovio: straight, clean or printed with simulated damage. Skew, page curve, a broken or faint left line, staves of unequal size, cue staves, 24 to 30 staves on a page are not measured.
- The owner's page itself: not on the cluster. The rebuilt page has the same layout (11 staves, two systems per page, about 11 px per staff space, barlines through groups, no brackets) but other music, and Verovio's divider strokes between the systems are switched off (the generator has no class for them).
- The real-scan note and part-bar scores on this branch (see Quartets).
- One-line percussion staves: flagged, not read. Version 1 of the format has no staff of one line.
- Mapping rows to parts (systems with fewer staves, two staves of one instrument) is the score step's; the parts counted above are the exporter's, on these pages, with the stitcher of main.
- The flag texts are for the editor; the app shows the kind `layout` with the text in the details (its label table has no entry for the kind).
