# 02 - The published layout detector, measured on our pages

Date: 2026-12-04. Checkpoint: omr-layout-analysis `ola-v1.0` (YOLOv8m), run on CPU in Slurm jobs on `delta`, at the input size it was trained with (`imgsz` 640) unless stated.

## Conclusion first

1. At `imgsz` 640 the checkpoint already gets the page structure of real quartet scans almost right: on the 70 validation scans, 69 of 70 pages have the right number of systems, and with two cheap post-processing steps 99% of systems have the right staves and bars (table below).
2. Usable as they are (plus a stricter NMS and merging of staff fragments): stave measures (our cells), staves, system measures and systems. Not usable: `grand_staff` on ensembles, and any input size other than 640 (1472 fragments everything; 2x upscaling to 2944 detects nothing).
3. What a box cannot give: the five staff-line positions and staff tilt. On real scans the staff boxes sit about 0.2 to 0.26 staff spaces outside the outer lines. Within one staff, line height differs by up to 0.8 staff spaces between its left and right thirds (90th percentile 0.27).
4. Recommendation: keep a box detector for the hierarchy (system, staff, cell) and fine-tune it on generator pages, so that it follows our conventions and runs above 640 px. Get the staff lines and barline x positions from a line-fitting or segmentation stage that starts from the boxes. A short row-profile fit, started from the detector's staff box, already finds the true lines within 0.05 staff spaces on 300 dpi renders (median bias 0.07 at 1024 px).
5. Correction to the shared facts: the low out-of-domain score (staff-measure mAP50-95 0.249) belongs to a model trained without OpenScore Lieder renders. This released checkpoint was trained with them, and on our renders and scans its measure boxes are good.

## The numbers in one table

Measured on the 70 validation scans (Haydn Op. 76 No. 2 and Dvořák Op. 51; 276 systems, 1,104 staff rows, median staff space 7.1 px), at `imgsz` 640. "+ NMS 0.5" means one extra per-class non-maximum suppression at IoU 0.5 on the stored boxes. "Merged" means staff boxes with the same vertical centre counted as one staff.

| Count compared with the MusicXML | Raw output | + NMS 0.5 | Merged fragments |
|---|---|---|---|
| Systems per page exactly right | 69/70 | 69/70 | 69/70 |
| Staves per system exactly right | 234/276 (84.8%) | 272/276 (98.6%) | 274/276 (99.3%) |
| Bars per system, from system measures | 271/276 (98.2%) | 274/276 (99.3%) | n/a |
| Bars per staff row, from stave measures | 1,090/1,104 (98.7%) | 1,097/1,105 (99.3%) | n/a |
| Same, at `imgsz` 1472 / 2x upscaled at 2944 | 34/1,072 / no detections | n/a | n/a |

Terms used throughout:
- Staff: the five horizontal lines one instrument plays on. Staff space: the distance between two neighbouring lines (7 px on our scans).
- System: all staves played together, joined at the left by a bracket. A quartet system has 4 staves.
- Bar (measure): the stretch between two barlines (vertical lines across the staff). Stave measure: one staff in one bar, which is our cell. System measure: one bar across all staves of a system.
- Grand staff: two staves joined by a curly brace, as in piano music. A bracket is the straight version that groups the staves of a quartet.
- Clef, key signature: the symbols at the start of every staff line. Courtesy signature: a key or time signature printed after the last barline of a system to announce a change.
- Multi-bar rest: one wide bar with a number, standing for several silent bars.

## What I ran

| Set | Pages | Ground truth | Variants |
|---|---|---|---|
| 1. AudioLabs v2 (in training data) | 100, random, seed 20261204 | boxes, 72 duplicate stave-measure boxes removed; systems derived from rows | 640 |
| 2. Rendered quartets | 39 pages from 10 OpenScore quartets not among the seven scanned works | exact, from `scorista.generator` (main) | 300 dpi and 1024 px wide, each at 640 and 1472; 1024 px upscaled 2x at 2944 |
| 3. Real quartet scans | 70 validation pages, plus their clean MuseScore renders | counts from MusicXML: parts, measures, `new-system` breaks | 640, 1472, 2x upscaled at 2944 |
| 4. OLiMPiC piano pages | 20, random | piano grand-staff boxes | 640, 1472 |
| Extra: synthetic quartet | 1 page, 4 systems, 23 bars | exact | 640 |

The 10 rendered works (chosen by fixed seed): Zemlinsky No. 3, Mozart K. 458, K. 590 and K. 169, Arriaga No. 2, Haydn Op. 20 No. 5, Brahms Op. 51 No. 2, Fauré Op. 121, Dvořák Echo of Songs, Busoni No. 1. Rendering used Leland, `spacingStaff` 8, as in the bundle exporter. Staff space is 21.3 px at 300 dpi and 8.8 px at 1024 px.

The inference call follows the upstream `app/Predictions` script: `YOLO(weights).predict(image)`, which uses the checkpoint's `imgsz` 640, confidence 0.25 and NMS IoU 0.7. I stored every box at confidence 0.05 or more and scored at 0.25. Speed on the delta CPU node with 16 cores: 0.09 s per page at 640, 0.37 s at 1472, 1.5 s at 2944.

Scans have no boxes. To measure box tightness on them anyway, I fitted the five staff lines inside each predicted staff box with a row-darkness profile, and found the barline next to each stave-measure edge with a column profile. I checked both fits against the exact renders first (appendix A3). The staff-line fit is within 0.05 staff spaces of the true lines at 300 dpi; at 1024 px it has a median bias of 0.07 staff spaces. The barline finder is within 0.07 staff spaces of the true edges.

## Results per set

### 1. AudioLabs v2 (sanity check, in domain)

Precision and recall are 0.995 to 1.000 for every class, at IoU 0.5 and at IoU 0.75. Median edge error is at most 0.12 staff spaces. The overlays show the boxes on top of the annotations. The model has seen these pages (the authors used a 90/10 random split), so this only shows that the checkpoint, the input call and my scoring work.

### 2. Rendered quartets (exact ground truth; 132 systems, 528 staves, 706 bars, 2,824 cells)

| Class (1024 px page, `imgsz` 640) | Precision@0.5 | Recall@0.5 | Recall@0.75 | Median edge error L/T/R/B (staff spaces) |
|---|---|---|---|---|
| Stave measures | 0.996 | 1.000 | 0.994 | 0.09 / 0.05 / 0.17 / 0.08 |
| Staves | 0.974 (0.998 with NMS 0.5) | 0.998 | 0.983 | 0.08 / 0.04 / 0.25 / 0.08 |
| System measures | 0.894 (0.908) | 0.928 | 0.911 | 0.09 / 0.07 / 0.17 / 0.09 |
| Systems | 0.871 (0.897) | 0.924 | 0.917 | 0.12 / 0.06 / 0.15 / 0.12 |

At 300 dpi the numbers are within 0.03 of these (appendix A1). The 1024 px page and the 300 dpi page give nearly the same result, because YOLO shrinks both to 640 px on the long side.

Vertical staff edges against the true outer staff lines (1024 px, `imgsz` 640, 527 matched staves): the median absolute error is 0.03 staff spaces at the top and 0.045 at the bottom. The 90th percentile is 0.11 and 0.09, and the maximum 0.41. 98.3% of staves have both edges within 0.25 staff spaces.

Stave-measure edges against the barlines found in the image: median 0.07 staff spaces, 90th percentile 0.19, 94.8% within 0.25.

`imgsz` 1472 breaks staves into overlapping pieces (precision 0.41) and systems into partial boxes (precision 0.19). At 2944 every class scores near 0.

### 3. Real quartet scans (counts; see the first table)

Raw, 15% of systems have the wrong number of staff boxes. Almost all of these are one staff split into overlapping pieces, so grouping boxes by vertical centre fixes 40 of the 42. The wrong bar counts are duplicate system measures, which an extra NMS at IoU 0.5 removes.

The clean MuseScore renders of the same 70 pages score slightly lower than the scans: bars right in 266/280 systems raw and 274/280 with NMS 0.5. So scan noise is not what limits counts.

Tightness on scans, from the line and barline fits:

| Quantity (scans, `imgsz` 640) | Scan | Clean render of the same page |
|---|---|---|
| Staff box top minus fitted top line, median | -0.26 sp (box above the line) | +0.03 sp |
| Staff box bottom minus fitted bottom line, median | +0.18 sp | +0.03 sp |
| Same, spread after removing the median (90th pct) | 0.15 / 0.11 sp | n/a |
| Line height, right third minus left third (abs, median / 90th pct / max) | 0.09 / 0.27 / 0.83 sp | 0.008 sp median |
| Stave-measure edge to nearest barline (abs, median / 90th pct) | 0.33 / 0.60 sp | 0.08 / 0.19 sp |

Most of the scan error is a constant offset. Right edges of stave measures stop 0.51 staff spaces before the barline (median), and the spread around that offset is small (90th percentile 0.19). A constant shift would correct most of it, but the tilt cannot be corrected inside an axis-aligned box.

### 4. OLiMPiC piano pages (20 pages, 74 piano grand staves)

The OLiMPiC boxes enclose only the piano's two staves, not the voice staff above them, so they correspond to the detector's `grand_staff` class. At 640, `grand_staff` has precision 1.000 and recall 0.946, both at IoU 0.5 and 0.75. Mean IoU is 0.965 and median edge error at most 0.19 staff spaces. The `systems` boxes correctly include the voice staff, so they do not match the piano-only boxes at IoU 0.75 (0.03). At 1472, `grand_staff` recall falls to 0.41.

## Failure patterns seen in the overlays

All overlays are in `~/.cache/scorista-agents/layout/baseline/overlays/`, copied off `/nvmestore`. Green boxes are ground truth. Staves are translucent blue, so duplicates look darker. System measures alternate red and blue fills, so merges and splits show. Stave measures are magenta outlines and systems orange. Each page has `__structure.png`, `__measures.png` and per-system zooms `__cropS<k>.png` and `__cropM<k>.png`.

| Pattern | Where it shows (file prefix) | Fixed by fine-tuning on generator pages? |
|---|---|---|
| Staff box split into 2 to 3 overlapping pieces, or shortened, where a staff has whole-bar rests | `scans__000009__scan_native_at_640__cropS1` (viola) | Yes. Upstream labels exclude staves and bars "without music", and our labels include them |
| Staff missing under dense chords and tremolos, or under notes far above the staff | `scans__000067__scan_native_at_640__cropS4`, `scans__000138__scan_native_at_640__structure` | Likely, with dense renders |
| Duplicate system measures in wide or dense bars, sometimes covering only some staves | `scans__000067__...__cropM4`, `scans__000037__...__cropM4` | Yes, and NMS 0.5 already removes most |
| Thin sliver stave measures on barlines when bars are very wide | `rendered__sq7353137_p022__300dpi_at_640__measures` | Yes |
| A false bar for the clef and key area when a barline follows the key signature at the start of a system | `scans__000150__scan_native_at_640__cropM2` | Yes, a convention the generator labels exactly |
| Systems split or merged when the gap inside a system is as large as the gap between systems (start of a movement) | `rendered__sq8807040_p013__300dpi_at_640__structure` | Yes, with varied spacing in training |
| Without a bracket, evenly spaced systems merge, and system measures run through three systems | `rendered__mrest_p001__300dpi_at_640__measures` | Yes |
| The last bar of a system ends at the barline, leaving out the courtesy signature; the generator's box includes it | `rendered__sq8807040_p013__300dpi_at_640__cropM1` | A convention to settle; the detector's cut is the one the reader wants |
| Boxes 0.2 to 0.26 staff spaces outside the outer lines on scans, and tilted staves | line-fit numbers above | Partly (the offset). The tilt and the five line positions need another output |
| Upscaled input: fragments at 1472, nothing at 2944 | `rendered__sq26846629_p003__1024_at_1472__cropS2`, `scans__000009__scan_x2_at_2944__structure` | Yes, by training at that size |

Two things work as wanted:
- A multi-bar rest is one bar, as drawn (synthetic page, all 92 cells found). The ten rendered works and the validation MusicXML contain no multi-bar rests, so this is one synthetic page only.
- The first bar of a system starts at the left end of the staff and includes the clef and key signature. That matches both upstream and generator conventions, apart from the barline-after-key case above.

`grand_staff` fires about once per quartet system: 296 boxes on 70 scans, almost always around two of the four staves. Quartets have no brace, so the class has no meaning there.

## Judgement: what to keep, what to change

My judgement, from the measurements above:

- Keep the box detector for the hierarchy. On scans it counts systems, staves and bars at about 99% after trivial post-processing. On renders it places stave-measure edges within 0.25 staff spaces 95% of the time. Fine-tuning on generator pages fixes the convention gaps and duplicates, and lets it run at a larger input. That larger input is needed for orchestral pages: at 640 px a quartet staff space is already only 3 network pixels, and one network pixel is 0.32 staff spaces.
- Do not ask a box for staff-line positions. A box has two y values per staff. The reader needs five line heights, and on scans those change along the staff (tilt up to 0.8 staff spaces). Pose staff geometry as line fitting seeded by the staff box (classical fit, validated here) or as a staff-line segmentation or keypoint head. Pose barline x the same way: snap each measure edge to the barline column.
- `grand_staff` should be replaced by explicit bracket and brace boxes, which the generator can label.

## What I could not verify

- Barline positions on scans are checked only by my own column-profile finder. It is validated on renders (0.07 staff spaces), not against hand labels on scans.
- The scan staff-line fit has no ground truth. Its validation is on renders, where lines are clean.
- Bar counts on scans assume that the MusicXML `new-system` breaks match the scan, as the dataset states. I did not check each page by eye; I looked at overlays of 7 of the 70.
- Multi-bar rests: one synthetic page only.
- Orchestral pages (15 to 25 staves) were not tested. They are where the 640 px input limit will bite.
- AudioLabs pages in my sample may be training pages; the in-domain result says nothing about generalisation.

## First experiment I would run

Fine-tune this YOLOv8m (or YOLO26, as for the reader) on about 3,000 generator pages: quartets and orchestral scores with varied staff spacing, scan-style degradation, and labels for systems, staves, stave measures, system measures, brackets and braces. Train at `imgsz` 1024 and 1280. Then add the staff-line and barline snap stage from this study on top. Score with the scripts here: exact metrics on held-out renders, including orchestral ones, and counts plus line and barline offsets on the 70 validation scans. The bar to beat is the table at the top.

Cost: about 3 GPU-hours on one RTX 6000 Ada, about 1.5 CPU-hours of rendering (5 minutes on 32 cores), and about 4 agent-hours.

## Appendix

### A1. Rendered pages, all variants (precision / recall at IoU 0.5)

| Variant | Systems | Staves | System measures | Stave measures |
|---|---|---|---|---|
| 300 dpi, 640 | 0.887 / 0.955 | 0.969 / 0.994 | 0.906 / 0.959 | 0.987 / 0.995 |
| 1024 px, 640 | 0.871 / 0.924 | 0.974 / 0.998 | 0.894 / 0.928 | 0.996 / 1.000 |
| 300 dpi, 1472 | 0.168 / 0.455 | 0.409 / 0.998 | 0.292 / 0.650 | 0.957 / 0.997 |
| 1024 px, 1472 | 0.190 / 0.508 | 0.415 / 0.998 | 0.330 / 0.693 | 0.971 / 0.999 |
| 1024 px x2, 2944 | 0.000 / 0.000 | 0.000 / 0.000 | 0.032 / 0.034 | 0.001 / 0.000 |

Staff edges at 300 dpi and 640: top median absolute error 0.026, bottom 0.043 staff spaces. 96.4% of staves have both edges within 0.25 (max 1.41, from one fragment).

### A2. Scans, other variants (counts exactly right)

| Variant | Systems/page | Staves/system raw / merged | Bars/system | Bars per staff row |
|---|---|---|---|---|
| Scan, 640 | 69/70 | 234 / 274 of 276 | 271/276 | 1,090/1,104 |
| Clean render, 640 | 70/70 | 231 / 275 of 280 | 266/280 | 1,096/1,120 |
| Scan, 1472 | 67/70 | 56 / 268 of 268 | 9/268 | 34/1,072 |
| Clean render, 1472 | 69/70 | 3 / 271 of 276 | 9/276 | 23/1,104 |
| Scan, 2x at 2944 | 0/70 | none | none | none |

At 1472 the bar count is almost always one or two short.

### A3. Validation of the line and barline fits (rendered pages, exact truth)

| Fit | 300 dpi page | 1024 px page |
|---|---|---|
| Staff-line fit, top line error (median / max abs) | 0.031 / 0.05 sp | 0.067 / 1.16 sp (98.9% within 0.25) |
| Staff-line fit, success | 524/525 | 527/527 |
| Barline finder, true edge to found barline (median / 90th pct) | 0.071 / 0.081 sp | 0.071 / 0.094 sp |

### A4. Files

- Scripts: `~/.cache/scorista-agents/layout/baseline/scripts/`. `lb.py` chooses and renders pages, writes ground truth and runs the detector. `evaluate.py` scores, `overlay.py` draws, `linecheck.py` with `lineeval.py` and `spread.py` fit staff lines, `barcheck.py` with `bareval.py` find barlines, `nms_check.py` applies the extra NMS, `mrest.py` builds the synthetic page.
- Results: `~/.cache/scorista-agents/layout/baseline/results/` holds ground truth, predictions at confidence 0.05 or more, and per-page scan counts in `eval/scans_*_pages.json`.
- Environment: `$SCORISTA_DATA/envs/layout-baseline` (uv, Python 3.12, torch 2.15.0, ultralytics 8.4.226, the generator's pinned packages). Rendered images: `$SCORISTA_DATA/tmp/layout-baseline/`.
- Jobs: 313093 (environment), 313134 (prepare), 313137 (predict), 313159/313167/313179 (overlays), 313161/313169 (line fit), 313178 (multi-bar rest), 313182 (barlines). All CPU-only on `delta`.
- Only the 70 validation pages of `legato_quartets` were read. Pages were filtered through `works.tsv` before any file was opened.
