# Layout run 2 decision

## Review of the page-side repairs

Measured. An independent rerun reproduced all three result tables byte for byte. Straightened geometry lands on the ink of the page the user sees. The app's smoke reference still matches byte for byte.

| Check | Items | Result |
|---|---:|---|
| Layout counts rerun (jobs `layout_repair_counts` cache and fit) | 1,270 views | `run2-repair-counts.tsv` identical |
| MusicXML rerun (job `layout_repairs` before and after; every page reread, where the author's last refresh reread 14) | 966 + 70 pages | `run2-repair-musicxml.tsv` and `run2-repair-real.tsv` identical |
| Straightening on clean renders (all of `layout_pages_v1` train and val) | 3,284 pages | 0 triggered |
| Pages rotated by known angles and read with the e033 models | 5 pages, 43 straightened readings | lines within 1.0 px (one reading 4.0 px), crossings within 0.6 px |
| Smoke reference of the Mac app (engine built from the branch) | 4 inputs | MusicXML identical bytes, all marks matched |

Measured, geometry. Five pages (two smoke inputs, one validation song, quartet and orchestral page) were rotated by PIL with known angles and read through `fit_page_layout`. Where straightening triggered, the angle was found to within 0.03° with the right sign. Staff lines and barline crossings matched the upright reading, mapped forward, within 1.0 px and 0.6 px. The one exception was the orchestral smoke page at −4°: one crossing of 110 missing and one staff 4 px off its upright position. Every sampled staff-line point and crossing lay on ink in all 43 readings. Overlays: `$SCORISTA_LOGS/night/l2-layout-review/rotation/`.

Measured, limits found. At ±4° the angle was not found on 2 of 5 pages (smoke page, song). The page was then read unstraightened and lost its barlines, as on main. At ±0.1° and ±0.2° (below the trigger) three of four pages lost one barline column, on main and on the branch alike. At ±0.3° the branch straightened and kept them where main lost them. No page read worse than main at any small angle.

Measured, triggers. On the 1,200 study views straightening triggered on 183 of 300 generic scans and on 37 of 600 inked views. The inked prints carry a fan warp of up to 0.5° and a skew of up to 0.15° (`scorista.damage.ENGRAVED`), so these are real tilts. Clean views and the 70 real pages: 0.

My reading, in-sample share. Every threshold of the five repairs was set while looking at failures of the same 1,200 views and 70 real pages on which the gains are reported. The gains are in-sample. Only the trigger test on 2,984 training renders and the rotation test above are outside that set.

Fixed. `tests/service/test_robust.py::test_large_uploads_are_received_one_at_a_time` failed under load on main too (1 of 4 runs of `tests/service`). The server gives the semaphore back in the request's `finally`, after the reply is sent; the test checked before that. It now waits up to 5 s. A slowed release reproduced the failure every time before the change. Full CPU suite after the change: 1,308 passed, 6 skipped.

## Second round · page-side repairs

Measured. The five repairs raised exact bar counts from 13,916 to 16,005 of 17,140 rendered staff rows (81.2% to 93.4%). Generic simulated scans rose from 51.7% to 93.4%. On 70 guarded real quartet pages, exact rows rose from 1,094 to 1,114 of 1,120. No real page lost a previously correct row at any step.

Measured. Through MusicXML, songs gained 180 matched notes and 48 exact part-bars. The real scans gained one exact part-bar. Quartet and orchestral totals held.

| MusicXML panel | Pages | Notes F1 before → after | Exact part-bars before → after | Expected part-bars |
|---|---:|---:|---:|---:|
| Rendered quartets | 595 | 0.91760 → 0.91760 | 41,265 → 41,265 | 47,196 |
| Rendered songs | 56 | 0.83934 → 0.85029 | 1,616 → 1,664 | 2,123 |
| Rendered orchestra | 315 | 0.59343 → 0.59343 | 23,677 → 23,677 | 35,600 |
| Guarded real quartets | 70 | 0.88849 → 0.88849 | 4,615 → 4,616 | 6,336 |

Notes F1 pools matches on sounding pitch, onset, duration and grace status. An exact part-bar is one part in one measure with no scored differences. No guarded page regressed on either measure. [MusicXML totals](run2-repair-musicxml.tsv) · [Per-repair table and changed files](#second-round-reproduction-and-changed-files) · [Every guarded page](run2-repair-real.tsv)

My reading. Continue to defer a second layout training. Pixel-based straightening recovered the most rows. Voice–piano grouping added 469 correct song rows. The strict metric charges the entire system when its unreadable percussion row is omitted. All 40 such rows were flagged. Their five-line peers retained 827 of 828 correct bar counts.

Not tested. The end-to-end renders are clean. Neither these 966 pages nor the 70 real scans triggered straightening. MusicXML under rotation, real songs and real orchestras remain open. Both real quartet works were previously tuned. Perspective needs a projective fit across the page. Bends need local warping along staff tracks. Both need an inverse map to the original pixels.

## Why orchestral notes F1 is 0.593 here and 0.93 in orchestra.md

Measured. The two numbers measure different things. On the same 315 orchestral pages, the orchestra.md measure gives 0.917. The page reading is not the main loss.

| Measure on the 315 pages of the 7 orchestral validation scores | Notes F1 |
|---|---:|
| Each predicted page alone against its true page through the same downstream (orchestra.md measure), mean over pages | 0.917 |
| The same, pooled over all notes | 0.885 |
| True pages (true layout, symbols, events) assembled into the score, against the OpenScore MusicXML | 0.804 |
| Predicted pages assembled into the score, against the OpenScore MusicXML (this file's measure) | 0.593 |

Definitions. Downstream = assembly, stitcher and MusicXML writer. Notes F1 = 2 × matched notes / (expected notes + found notes).

Three causes, in order of size. The numbers are measured; that each causes the loss is my reading of them, not an ablation:

1. Part identity across pages. The true layouts carry each staff's part id (`P3`, `P7`, ...); the predicted ones carry none. On pages that hide resting staves the stitcher must guess which parts a page shows. Beethoven Op. 21/3 pages read at 0.998 alone, but the assembled score scores 0.664 (true pages: 0.845). Brahms Op. 98/2: 0.576 alone, 0.126 assembled (true pages: 0.780).
2. The reference. Against the OpenScore file, even the true pages lose 20% (0.804). The differences are keys, octaves, pitches and transpositions of the transposing parts (clarinets, horns, trumpets: 3 to 8 parts per score). orchestra.md compares with the same downstream on the true page, so these cancel out there.
3. Pages with many staves. Pages with 21 or more staves (41 pages, Brahms Op. 98/2 and 98/4, up to 31 staves) score 0.723 alone; pages with 13 to 20 staves (269 pages) score 0.945. The 52 pages of orchestra.md have at most 25 staves.

| Score | Pages | Staves per page | Alone vs true page | Assembled, true pages vs source | Assembled, predicted vs source |
|---|---:|---|---:|---:|---:|
| Beethoven Op. 21/1 | 65 | 18 | 0.982 | 0.866 | 0.848 |
| Beethoven Op. 21/2 | 22 | 18 | 0.967 | 0.853 | 0.824 |
| Beethoven Op. 21/3 | 17 | 7–20 | 0.998 | 0.845 | 0.664 |
| Beethoven Op. 21/4 | 33 | 9–23 | 0.911 | 0.858 | 0.736 |
| Brahms Op. 98/1 | 105 | 20 | 0.938 | 0.743 | 0.684 |
| Brahms Op. 98/2 | 17 | 15–31 | 0.576 | 0.780 | 0.126 |
| Brahms Op. 98/4 | 56 | 9–29 | 0.864 | 0.787 | 0.302 |

Damage is not a cause: both sets are clean renders here (orchestra.md also had damaged px30 pages). The page predictions are those of the repaired branch (the orchestral totals are the same before and after the repairs).

My reading. A second layout training would not move the 0.593 much. The cross-page part identity of pages with hidden staves and the transposing parts in the writer are where the orchestral loss is. Code: `orch_puzzle.py` in the review's log folder (`$SCORISTA_LOGS/night/l2-layout-review/`), CPU, evaluator of `1e59dff5`.

## First-round study

My reading. Defer training. Straightening pages using their pixels raised exact bar counts from 51.7% to 91.3% on generic simulated scans with the existing weights. Giving the fitter labelled boxes and nominal staff spacing raised them to 56.7%.

| Kind | Validation pages | Clean | Inked full | Inked low | Generic scan | Generic scan straightened |
|---|---:|---:|---:|---:|---:|---:|
| Quartet | 150 | 98.5% | 98.5% | 98.4% | 54.5% | 98.3% |
| Song | 75 | 85.1% | 83.0% | 78.6% | 52.4% | 80.4% |
| Orchestra | 75 | 83.1% | 86.2% | 83.0% | 46.8% | 86.1% |

Measured. Exact bars means the correct count per staff row. A wrong system count invalidates the page. A wrong staff count invalidates that system.

Measured. On the same 4,285 generic-scan rows, the original fit scored 2,215, labelled boxes scored 2,429, and undoing the recorded rotation scored 3,834. Estimating the angle from pixels scored 3,912. One page lacked an angle and stayed as supplied. Fit exceptions fell from 39 pages to zero.

Measured. The guarded real check reproduced 1,114/1,120 exact bar counts (99.5%), 280/280 staff counts and 70/70 system counts. With full-resolution fitting, 1,094 rows were exact before straightening and 1,093 afterwards. Both kept every system and staff count.

## Where the errors come from

Measured. Across 1,200 views, detector precision/recall was 99.6/99.2% for bars, 99.9/98.5% for staves and 99.0/98.6% for systems. The fitted layout scored 13,916/17,140 staff rows. Labelled boxes and nominal spacing yielded 14,344, a net 2.5 points. This control also changes box confidence and scale.

Below seven input pixels per staff space, 28.1% of bar counts were exact. The next two bands, 7–<8.5 and 8.5–<10 pixels, scored 87.6% and 88.9%. Of 130 generic views below seven, 129 had a second scale pass and one triggered tiling. This pass estimates spacing from staff-box height, which slant inflates. Nine or more bars per system scored 65.5%. Thirteen or more staves scored 73.8%.

On 65 clean orchestral pages with five-line staves, 1,111/1,147 rows were exact. On ten pages containing short staves, 22/217 were exact. Clean song box counts scored 98.4% before fitting and 85.1% afterwards.

My reading, from 40 failures sampled across kinds, views and symptoms. Seven showed one-line percussion against a five-line fit, three split a voice from its piano, and five counted repeat signs as extra cells. Five lost staff crossings, four raised fit exceptions and three lost rows under skew. Nine detector count errors disappeared after fitting. Broader text examples could help two role mistakes. Two others exposed ambiguous source roles, including “in Tempo” labelled expression. [Picture index, grouped by cause](run2-inspection.tsv)

## How much music v1 used

Measured. V1 sampled individual pages under different engravings. Generator totals count whole scores at one engraving.

| Kind | V1 train pages / scores | V1 validation pages / scores | Full-score generator pages / written scores | Written scores also in v1 |
|---|---:|---:|---:|---:|
| Quartet | 1,500 / 167 | 150 / 19 | 6,585 / 181 of 188 | 179 |
| Song | 746 / 374 | 75 / 38 | 1,408 / 389 of 400 sampled from 1,317 eligible | 120 |
| Orchestra | 738 / 84 | 75 / 8 | 3,390 / 82 of 86 eligible | 78 |

V1 training included 89 pages from ten subsequently sealed orchestral movements and 86 pages from ten now assigned to validation. Song training had zero overlaps. Thirty original validation songs now belong to reader training. All 300 v1 validation pages cleared the ID check. No sealed score or page was opened. [Overlap IDs](run2-overlap.tsv)

## What would justify another run

My reading. Test when to straighten and how to map the fit back onto the original page. Handle empty staff-fit windows and fix voice–piano grouping. One-line percussion needs explicit geometry. Keep inference tiles for genuinely small staves. An earlier scale sweep found 116/141 staves at 6.5 pixels and 141/141 at eight. [Prior scale experiment](orchestra.md)

Only reconsider training if a detector deficit persists after those repairs. A comparison would use fresh YOLO26s weights from generic pretraining, 1,500 training pages and 150 validation pages per kind. Rotate through eligible scores. Admit only pinned training IDs. Reserve validation works and the original validation songs. Keep 1,920-pixel whole pages, four offline prints and the 20/50/20/10 clean/full/low/generic mix.

Estimate. Allow 3–4 GPU-hours for 60 epochs on one 48 GB GPU with 16 CPUs, plus 1–2 hours for the build. V1 took 2.24 GPU-hours. These estimates scale by page count. The run inventory contained v0 and v1.

Proposed threshold. Require three percentage points more exact bars averaged equally across kinds and views, under identical preprocessing. Allow at most one point loss per kind. Retain all real system and staff counts. Require at least 1,114/1,120 real detector bar counts and 1,094/1,120 fitted counts.

Not tested. Real songs, real orchestras, training on tiles, barline positions and MusicXML accuracy after straightening remain open. The real quartet works were previously tuned. V1 exposure precludes a full-pipeline sealed claim on the affected orchestral works.

## Measurement details

Measured `layout-pages-v1-inked-yolo26s` from the e033 ONNX bundle on CPU at `2f8189e`. Split tables came from `97028dc`. Detector scores include the app's scale selection and tile merging. Detections match by descending confidence ≥0.25 and same-class intersection over union ≥0.5. Empty rates have zero denominator. Difficulty uses each page's largest system, busiest staff row and nominal spacing after whole-page resizing.

Box counts use view labels. Fitted counts use the clean score structure before symbol reading. Staff recall pairs fitted centre lines within 1.5 fitted spaces of labelled centres, covering half the labelled width. Fit exceptions score zero. The real check reproduces four-page padding and nine-pixel spacing. Real MusicXML supplies structural counts without reference boxes. [Counts and difficulty strata](run2-counts.tsv) · [Precision and recall for every class](run2-detector.tsv) · [CPU study job](../../jobs/study_layout.sbatch)

## Second-round reproduction and changed files

Measured. Each column adds one repair to the previous column. Entries count staff rows with the correct number of bars. A wrong system count invalidates the page. A wrong staff count invalidates that system. The 300 rendered pages each appear under four views. The results list every view whose correct-row total fell at any step. [Full counts, fit errors, warnings and denominators](run2-repair-counts.tsv)

| Kind and view | Rows | Before | Straighten and scale | Fit windows | Voice and piano | Repeats | Percussion |
|---|---:|---:|---:|---:|---:|---:|---:|
| Quartet · clean | 2,164 | 2,132 | 2,132 | 2,132 | 2,132 | 2,152 | 2,152 |
| Quartet · inked full | 2,164 | 2,132 | 2,132 | 2,132 | 2,132 | 2,156 | 2,156 |
| Quartet · inked low | 2,164 | 2,129 | 2,129 | 2,129 | 2,129 | 2,153 | 2,153 |
| Quartet · generic scan | 2,164 | 1,179 | 2,125 | 2,125 | 2,125 | 2,149 | 2,149 |
| Song · clean | 757 | 644 | 644 | 644 | 736 | 742 | 742 |
| Song · inked full | 757 | 628 | 628 | 628 | 736 | 742 | 742 |
| Song · inked low | 757 | 595 | 595 | 595 | 739 | 745 | 745 |
| Song · generic scan | 757 | 397 | 613 | 613 | 738 | 744 | 744 |
| Orchestra · clean | 1,364 | 1,133 | 1,133 | 1,155 | 1,155 | 1,155 | 1,111 |
| Orchestra · inked full | 1,364 | 1,176 | 1,176 | 1,176 | 1,176 | 1,176 | 1,112 |
| Orchestra · inked low | 1,364 | 1,132 | 1,132 | 1,132 | 1,132 | 1,132 | 1,088 |
| Orchestra · generic scan | 1,364 | 639 | 1,133 | 1,133 | 1,133 | 1,133 | 1,111 |
| All rendered | 17,140 | 13,916 | 15,572 | 15,594 | 16,063 | 16,179 | 16,005 |
| Guarded quartet scans | 1,120 | 1,094 | 1,094 | 1,094 | 1,094 | 1,114 | 1,114 |

Measured. Five real pages gained four exact staff-row counts each. They were Dvořák Op. 51 page 1 and Haydn Op. 76 No. 2 pages 1, 16, 18 and 19. Only Dvořák page 1 changed in MusicXML, gaining one exact part-bar. Two pre-existing off-staff crossings persisted on Dvořák pages 17 and 39. [All 70 pages, including individual row losses](run2-repair-real.tsv)

Measured. Long five-line tracks determine when to rotate. The detector and fitter run on the level image. The reader and app use the original pixels. Staff lines, bar crossings, ink spans, group boxes and text boxes map back before symbol reading. A conflicting box height triggers a local measurement of the actual line spacing. Tests check both rotation directions against original pixels and validate the symbol anchors.

Measured. Empty measurement windows use the supported part of the staff. Unreadable proposals and doubtful fits produce a warning. Lyrics above a braced piano kept all three inspected vocal systems together. Forward-repeat dots and bar boxes removed three inspected sign-only cells. Two mid-measure double strokes still look like genuine boundaries. Removing them would also risk deleting music.

Measured. The rule rotated 220 views. Every fit that passed coordinate validation before rotation back to the original passed afterwards. The final validator still reported layout problems on 31 rendered views and the two real pages above. Rendered fit exceptions fell from 41 to three after straightening, then to zero after the window repair. Three generic song views lost strict rows after rotation and recovered them after grouping. One Beethoven view, `Op.21_2_k1_p011`, retained 11 of its former 12 correct rows. All 44 final views with fewer staves than labelled carried a staff-specific warning. Beyond percussion, one low-confidence quartet row remained unread in all four views of `sq8853405_k7_p035`.

Measured. The percussion rule flagged all 40 labelled one-line rows with no extra one-line flags on the 1,270 views. Omitting the unreadable row cost 174 strict row credits across eight views. Readable peers scored 827/828 before and after the rule. The remaining error was on the low-ink Brahms third-movement page 6, engraving 4. Version 1 requires five lines per staff. Exporting percussion requires a line count, the actual line, reference spacing and unpitched reader support. This change stops at the warning.

The layout job first caches detector passes. Its second pass applies the five changes cumulatively, keeping the same detections for the four downstream comparisons. The baseline uses `91658bb`. The repaired arm uses the same e033 ONNX weights on CPU.

The MusicXML job reads all pages of each complete validation score in order. A failed page stays in the reference denominator. The 45 score identities, engravings and clean evaluator come from reader commit `1e59dff5`. Its published 0.960/0.577/0.450 predates the orchestral changes. Both measured arms here include those changes. The guarded real comparison evaluates each printed page as a one-page score with the checkout's standard comparator. After refining the inverse map and percussion check, the measured angle was zero on all 1,036 end-to-end inputs. All 14 pages with earlier one-line or unreadable-staff proposals were reread. The other page predictions were identical by construction. All 45 full scores and 70 real pages went through assembly and MusicXML comparison again.

| Files changed | Purpose |
|---|---|
| [straighten.py](../../src/scorista/pipeline/straighten.py), [line_tracks.py](../../src/scorista/pipeline/line_tracks.py), [staffgeom.py](../../scripts/real_pages/staffgeom.py) | Pixel angle, inverse coordinate map and shared line tracking |
| [read.py](../../src/scorista/pipeline/read.py), [staves.py](../../src/scorista/pipeline/staves.py), [layout.py](../../src/scorista/pipeline/layout.py) | Page reading, scale, fitting, grouping, repeat cells and unreadable rows |
| [test_systems.py](../../tests/pipeline/test_systems.py), [test_cells.py](../../tests/pipeline/test_cells.py), [test_run2_study.py](../../tests/layout/test_run2_study.py) | Repair and measurement tests |
| [layout_repair_counts.sbatch](../../jobs/layout_repair_counts.sbatch), [repair_counts.py](../../scripts/layout_study/repair_counts.py) | Six matched layout comparisons |
| [layout_repairs.sbatch](../../jobs/layout_repairs.sbatch), [repair_chain.py](../../scripts/layout_study/repair_chain.py), [repair_report.py](../../scripts/layout_study/repair_report.py) | Full-score and real-page evaluation, paired reports |
| [run2.md](run2.md), [counts](run2-repair-counts.tsv), [MusicXML](run2-repair-musicxml.tsv), [real pages](run2-repair-real.tsv) | Decision, denominators and page-level audit |
