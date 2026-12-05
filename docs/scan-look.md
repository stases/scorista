# Scan look: making rendered pages look like the real scans

Date: 2026-12-04 (second round the same day, after an independent review and an inspection by eye). Milestone M1. Everything below was measured on the 70 real validation pages (Haydn Op. 76 No. 2, Dvořák Op. 51), on their 1024 px LEGATO versions, and on 30 rendered quartet pages from split `render_train`. No sealed work and no LEGATO page of another work was opened; since the second round every real page is opened only through `scripts/scan_look/realguard.py` (below). Code: `scripts/scan_look/`, `src/scorista/engraving.py`, `src/scorista/generator/pagesettings.py` (the `engraving` entry), `src/scorista/damage/`; job: `jobs/scan_look.sbatch`.

## Summary

The real scans are bilevel pages of heavily engraved editions: staff lines about 0.27 staff spaces thick, stems 0.21, slurs as thick as staff lines in the middle and tapering to 0.21 at their ends, ragged edges, line thickness varying by about 14% along a line. Clean renders draw lines four times thinner. The renderer now carries the drawing's weight (`scorista.engraving`, sampled with every page in `pagesettings`): staff lines 0.17-0.24 spaces (Verovio's option up to its cap of 0.15, the rest set in the SVG), heavier stems, barlines, ledger lines, slurs and ties, and slightly thicker beams. The damage library prints and scans the page (presets `engraved_full` and `engraved_low`): blur and noise before a threshold, ink spread and thinning in patches (so strokes thicken and thin along their length rather than all growing alike), holes and specks, one geometric map with a fan of staff angles and bends that differ from staff to staff, then a bilevel threshold or a reduction to grey.

With both, staff lines, stems, barlines, beams, slurs (middle and ends), black share, line-thickness variation, skew, fan and bend all land within the real ranges. Small counters (a flat's hole, a half notehead's inside) survive the damage (129% of the undamaged page's count: closed gaps add new small enclosures). A small classifier that tells real patches from rendered ones is given below with its uncertainty. Beams stacked in a group remain too close together, which no Verovio option changes.

The presets `engraved_inked_full` and `engraved_inked_low` add three print effects found later by the failure study: regional inking, joint fill and edge bumps (section "The inked presets").

The damage runs on a fast path (`apply_fast`): OpenCV on uint8, one remap for all geometry, and any region of a page computed on its own; it matches the reference path within a stated tolerance (`tests/damage/test_fast.py`).

## Terms

A staff space ("sp") is the distance between two staff lines; all lengths are in staff spaces unless given in pixels. A clean render is a generator page with Verovio's default drawing. "Renderer only" is the heavier engraving without damage; "damage only" is the new preset on a clean render; "new: both" is the new preset on the heavier engraving. The old presets `scan_full` and `scan_low` were written before any real page was looked at.

## How the look is measured

`scripts/scan_look/measure.py` uses no labels, so it measures renders and scans the same way. Staff lines are the anchor: `staffgeom.measure` (from `scripts/real_pages`) finds the staves from vertical run lengths and fits each line. Everything else comes from run lengths and connected components near the lines:

| quantity | method | trust |
|---|---|---|
| staff-line thickness | vertical ink run through each fitted line centre, per column, where it is shorter than 0.6 sp | good |
| edge raggedness | rms of a clean line's top and bottom edge around a running median one staff space long (residuals over 0.15 sp dropped) | good for short-scale roughness; misses slow waviness |
| stem, barline | components of ink in vertical runs of 2.8 sp or more (lines removed); median row width; a stem has a notehead near an end, a barline spans a staff | fair: some clef and bracket strokes leak in |
| beam thickness, gap | runs of 0.3-1.3 sp opened by a horizontal line 1.5 sp long, in components that touch two stems; thickness only from runs with no line centre inside | fair |
| beam merged with a line | a line centre within 0.75 line thicknesses of a beam run's top or bottom, among beam runs inside a staff | rough: depends on where beams sit |
| filled notehead size | components after an opening with an ellipse 0.65 sp across, filtered by size, shape and fill | fair: the opening trims tips; beam ends and clef blobs leak in |
| black share | ink pixels in bands one staff space around each staff, and on the page | good, but depends on content density |
| specks, holes | ink components under 0.03 sp^2; enclosed white components under 0.05 sp^2 | rough: holes include white slivers closed in by thick strokes |
| small counters | compact enclosed white components of 0.02-0.4 sp^2, at most 0.8 sp across (a flat's hole, a half notehead's inside), per filled notehead; on renders also as the share kept after damage on the same pages | fair: also counts small white pockets between stems and lines; per notehead depends on content |
| slurs and ties | wide, flat, sparse components of the lines-removed ink with one run in most columns; middle = 80th percentile of their vertical runs, ends = 10th percentile | fair: checked by eye on a Dvořák page, the components found are slurs and ties; vertical runs overstate thickness where a curve is steep |
| line variation, breaks | coefficient of variation of a line's thickness averaged over one-space windows, along stretches without symbols; gaps with no ink within one pixel of the fitted centre | fair |
| skew, fan, bend | per staff from the line fits; fan is the spread of staff angles on a page | good (same code as `pages.tsv`) |
| grey pages | share of pure white (>= 250) and pure black (<= 5) pixels, grey among non-white pixels, mean darkness in staff bands, darkness summed across each line | good |

Checked by eye on overlays of what was found on a Haydn and a Dvořák page (`$SCORISTA_LOGS/m1-scan-look/found/`): lines, stems and filled noteheads sit in place, with a clef blob or two taken for a notehead. The beam search finds only part of the beams in dense Dvořák groups, where beams, stems and lines run together into one dark block, so the beam figures come from the cleaner beams and are the weakest in the table.

## The comparison

Pooled samples: median [10th-90th percentile]; per-page numbers: median [lowest-highest page]. Renders: 30 pages, the engraved presets on the fast path.

### Bilevel pages at 29-34 px per staff space

| quantity | real Haydn (26 p.) | real Dvořák (44 p.) | real (70 p.) | clean (30 p.) | renderer only (30 p.) | old scan_full (30 p.) | damage only (30 p.) | new: both (30 p.) |
|---|---|---|---|---|---|---|---|---|
| staff space (px) | 33.56 [33.41-33.74] | 29.19 [28.99-29.39] | 29.28 [28.99-33.74] | 32.19 [29.37-33.88] | 32.19 [29.37-33.87] | 25.00 [18.11-32.84] | 31.34 [29.02-34.09] | 31.37 [29.09-34.08] |
| black share in staff bands (%) | 31.42 [25.13-38.25] | 29.84 [26.08-34.90] | 30.45 [25.13-38.25] | 11.50 [9.25-17.51] | 22.73 [18.48-27.67] | 10.36 [4.14-20.66] | 20.03 [13.34-29.85] | 31.73 [23.13-39.76] |
| black share of page (%) | 14.24 [11.74-17.27] | 14.13 [12.12-17.21] | 14.13 [11.74-17.27] | 5.48 [3.56-9.02] | 9.62 [6.15-13.65] | 5.06 [2.31-9.59] | 8.80 [5.62-13.51] | 12.96 [8.77-18.51] |
| edge raggedness, rms (px) | 0.57 [0.49-0.62] | 0.59 [0.53-0.69] | 0.58 [0.49-0.69] | 0.00 [0.00-0.00] | 0.02 [0.00-0.05] | 0.09 [0.00-0.19] | 0.43 [0.28-0.55] | 0.43 [0.29-0.55] |
| edge raggedness, rms (sp x 100) | 1.69 [1.45-1.83] | 2.02 [1.83-2.35] | 1.94 [1.45-2.35] | 0.00 [0.00-0.00] | 0.06 [0.00-0.17] | 0.33 [0.00-0.66] | 1.38 [0.91-1.73] | 1.34 [0.90-1.67] |
| beam runs merged with a staff line at an edge (%) | 23.41 [6.39-67.50] | 65.49 [29.76-81.44] | 52.32 [6.39-81.44] | 37.18 [0.00-99.52] | 59.01 [0.00-100.00] | 34.76 [0.00-100.00] | 49.43 [0.00-91.67] | 71.71 [6.31-100.00] |
| specks per 1000 sp^2 of page | 0.14 [0.00-0.88] | 1.08 [0.17-8.21] | 0.68 [0.00-8.21] | 0.00 [0.00-0.03] | 0.00 [0.00-0.04] | 49.07 [21.64-212.04] | 3.15 [0.28-23.43] | 1.12 [0.16-3.17] |
| holes per 1000 sp^2 of ink | 154.78 [24.71-611.67] | 37.25 [25.54-53.98] | 38.82 [24.71-611.67] | 61.17 [20.84-133.71] | 10.06 [0.34-36.81] | 7.06 [0.00-32.28] | 55.19 [18.96-140.00] | 56.37 [15.63-128.16] |
| small counters (flat holes etc.) per filled notehead | 1.34 [0.57-2.46] | 0.83 [0.44-1.53] | 0.98 [0.44-2.46] | 0.77 [0.37-3.20] | 1.14 [0.57-3.76] | 0.72 [0.17-3.39] | 0.91 [0.43-3.36] | 2.31 [0.94-7.29] |
| staff-line breaks per 100 sp of line | 0.50 [0.16-4.74] | 0.71 [0.13-12.18] | 0.64 [0.13-12.18] | 0.00 [0.00-0.87] | 0.00 [0.00-0.87] | 2.66 [0.20-68.32] | 2.97 [0.14-48.19] | 0.03 [0.00-0.78] |
| skew per page (deg) | 0.01 [-0.12-0.15] | -0.01 [-0.11-0.11] | -0.00 [-0.12-0.15] | 0.00 [-0.00-0.00] | 0.00 [-0.00-0.00] | 0.00 [-1.83-1.81] | -0.01 [-0.17-0.19] | 0.01 [-0.19-0.19] |
| spread of staff angles per page (deg) | 0.51 [0.28-0.79] | 0.24 [0.13-0.56] | 0.31 [0.13-0.79] | 0.00 [0.00-0.00] | 0.00 [0.00-0.00] | 0.16 [0.00-0.44] | 0.30 [0.05-0.70] | 0.29 [0.05-0.69] |
| staff-line thickness (sp) | 0.27 [0.21-0.33] | 0.27 [0.17-0.31] | 0.27 [0.17-0.33] | 0.06 [0.06-0.09] | 0.20 [0.18-0.24] | 0.07 [0.04-0.11] | 0.16 [0.07-0.24] | 0.29 [0.21-0.39] |
| stem thickness (sp) | 0.24 [0.18-0.33] | 0.17 [0.10-0.27] | 0.21 [0.10-0.28] | 0.10 [0.09-0.13] | 0.17 [0.15-0.20] | 0.08 [0.04-0.11] | 0.13 [0.06-0.22] | 0.19 [0.13-0.30] |
| barline thickness (sp) | 0.30 [0.21-0.42] | 0.27 [0.17-0.44] | 0.27 [0.17-0.42] | 0.16 [0.13-0.50] | 0.25 [0.16-0.48] | 0.16 [0.11-0.21] | 0.19 [0.12-0.44] | 0.27 [0.16-0.38] |
| beam thickness (sp) | 0.69 [0.45-0.81] | 0.61 [0.48-0.69] | 0.62 [0.48-0.74] | 0.51 [0.50-0.53] | 0.56 [0.53-0.60] | 0.51 [0.50-0.55] | 0.59 [0.52-0.68] | 0.62 [0.41-0.73] |
| gap between beams (sp) | 0.30 [0.21-0.54] | 0.34 [0.24-0.45] | 0.34 [0.24-0.45] | 0.24 [0.22-0.25] | 0.19 [0.17-0.22] | 0.22 [0.17-0.25] | 0.15 [0.06-0.24] | 0.14 [0.06-0.59] |
| filled notehead width (sp) | 1.31 [1.01-1.50] | 1.37 [1.17-1.47] | 1.34 [1.09-1.47] | 1.25 [1.16-1.30] | 1.24 [1.13-1.30] | 1.26 [1.17-1.32] | 1.32 [1.19-1.44] | 1.29 [1.13-1.44] |
| filled notehead height (sp) | 1.17 [0.80-1.26] | 1.17 [0.86-1.30] | 1.17 [0.83-1.29] | 1.07 [1.01-1.10] | 1.08 [1.00-1.20] | 1.08 [1.02-1.12] | 1.15 [1.00-1.25] | 1.14 [0.84-1.27] |
| bend per staff (sp) | 0.07 [0.03-0.13] | 0.05 [0.02-0.12] | 0.06 [0.02-0.12] | 0.00 [0.00-0.00] | 0.00 [0.00-0.00] | 0.16 [0.00-0.41] | 0.07 [0.02-0.15] | 0.07 [0.02-0.15] |
| slur and tie thickness, middle (sp) | 0.36 [0.30-0.48] | 0.34 [0.27-0.41] | 0.34 [0.27-0.45] | 0.29 [0.25-0.31] | 0.28 [0.24-0.31] | 0.31 [0.24-0.36] | 0.40 [0.32-0.47] | 0.38 [0.27-0.45] |
| slur and tie thickness, ends (sp) | 0.21 [0.15-0.33] | 0.21 [0.17-0.27] | 0.21 [0.16-0.30] | 0.12 [0.09-0.16] | 0.15 [0.12-0.18] | 0.16 [0.11-0.19] | 0.21 [0.14-0.29] | 0.22 [0.13-0.29] |
| slur middle over staff-line thickness | 1.44 [1.14-1.88] | 1.38 [1.12-1.83] | 1.38 [1.12-1.83] | 4.50 [4.00-5.00] | 1.33 [1.14-1.50] | 3.50 [1.75-7.00] | 2.40 [1.88-3.00] | 1.25 [0.86-1.50] |
| staff-line thickness variation along a line (%) | 10.92 [7.93-15.40] | 15.70 [11.24-20.06] | 14.14 [9.06-18.92] | 0.11 [0.00-1.81] | 2.83 [0.36-6.89] | 8.96 [2.38-26.18] | 24.01 [18.93-32.22] | 16.03 [11.34-21.36] |
| speck area (sp^2 x 1000) | 1.78 [0.89-23.25] | 10.56 [2.35-24.64] | 10.51 [2.32-24.56] | 1.13 [1.13-1.13] | 1.15 [1.15-1.15] | 1.65 [1.12-8.96] | 7.58 [1.05-23.35] | 3.78 [0.93-12.07] |
| hole area (sp^2 x 1000) | 1.77 [0.89-13.20] | 18.80 [4.72-41.22] | 1.79 [0.89-29.51] | 1.89 [0.94-7.88] | 17.43 [1.82-45.23] | 34.35 [3.40-47.55] | 9.33 [1.04-41.31] | 9.14 [1.04-39.08] |
| small counters kept after damage (same pages) | - | - | - | - | - | 96% of 5644 | 118% of 5644 | 129% of 6587 |

### Grey pages at about 7 px per staff space

| quantity | real (LEGATO) (70 p.) | clean (27 p.) | renderer only (30 p.) | old scan_low (30 p.) | damage only (30 p.) | new: both (30 p.) |
|---|---|---|---|---|---|---|
| staff space (px) | 7.14 [7.04-7.21] | 7.50 [6.74-7.75] | 7.45 [6.74-7.75] | 8.39 [6.98-9.95] | 7.16 [6.59-7.81] | 7.16 [6.63-7.77] |
| pure white pixels (%) | 76.23 [72.27-80.66] | 83.87 [79.48-89.15] | 79.84 [74.21-86.39] | 46.02 [0.01-94.52] | 84.12 [78.03-88.82] | 79.70 [73.55-85.90] |
| pure black pixels (%) | 5.23 [3.37-8.36] | 0.82 [0.38-1.38] | 0.97 [0.46-2.59] | 0.85 [0.14-10.01] | 2.54 [1.06-5.65] | 5.59 [2.08-10.05] |
| grey among non-white pixels (%) | 77.96 [65.04-85.21] | 95.42 [91.23-97.36] | 95.44 [88.69-97.64] | 98.70 [0.00-99.86] | 83.98 [73.47-93.94] | 73.34 [57.30-91.17] |
| mean darkness in staff bands (%) | 30.20 [25.21-37.92] | 11.08 [8.98-13.85] | 22.27 [17.92-27.73] | 15.32 [10.64-23.21] | 19.21 [12.24-29.20] | 31.25 [22.81-39.07] |
| staff-line ink width (sp) | 0.26 [0.19-0.31] | 0.07 [0.07-0.08] | 0.20 [0.18-0.22] | 0.10 [0.07-0.13] | 0.15 [0.06-0.24] | 0.29 [0.21-0.38] |

The old `scan_full` preset draws its staff space from 18-33 px, so its column mixes scales.

## Thin strokes and small holes

The first round thickened every stroke by the same dilation: ties became sausages, flats lost their holes, a natural sign became a blob (inspection by eye). Measured on the real pages, slurs and ties are as thick as staff lines in their middle (0.34 sp, 1.38 times the page's staff-line thickness) and taper to 0.21 sp at their ends; stems (0.21) are thinner than staff lines (0.27). So the second round moves the staff-line weight into the renderer (0.17-0.24 sp, against Verovio's cap of 0.15) and gives the damage only a light print: blur 0.03-0.06 sp, a threshold at 150-195, ink spread of 0.04-0.09 sp in 40-80% of the page and thinning of one pixel in 5-20%, in patches 0.4-1 sp across. On the renders this gives staff lines 0.29, stems 0.19, slurs 0.38 in the middle and 0.22 at the ends (ratio to staff lines 1.25), line-thickness variation 16% (real 14%), and small counters that survive (129% of the undamaged count; the first round's uniform dilation closed them). The six pairs below show flats with their holes and readable accidentals.

## The rule for labels under ink spread

Each label now has two targets (`Recipe.map_label`): `box`, the clean box carried by the single map and clipped to the page, which keeps the symbol's centre and axes; and `envelope`, that box grown by `Recipe.ink_margin`, which covers the label's damaged ink. A flag `cut` marks labels partly off the page, and the render export records the ink pixels in each box, so a dot that vanished (no pixel darker than 128) can be dropped or flagged.

`ink_margin` is now a bound that holds however many labels surround a pixel. Blurs since the last threshold form one discrete kernel; a pixel whose non-white sources all lie beyond distance D receives at most 255 times the kernel's weight beyond D, so with FieldNoise clipped at three sigma a threshold can turn it black only within the radius where that tail first exceeds what the threshold allows. Spread adds its radius, a non-white clean pixel lies within one pixel of its box, the map adds its band-limit filter and bilinear reach and is multiplied by its largest stretch (measured on the map). The first round used a half-plane bound, which a white gap between four labels escaped by 0.57 px; that case is now a test (`test_neighbours_darkening_a_gap_stay_covered`, 40 seeds each preset), with a test that every pixel outside all envelopes comes from specks (`test_ink_outside_every_envelope_is_specks`) and a page test that covers only symbol labels and single staff lines, not system or measure boxes.

The price is a wider envelope: 0.20-0.33 sp per side for `engraved_full`, 0.27-0.43 for `engraved_low` (20 seeds each on pages and strips of four sizes). The largest excess actually measured, shape by shape over six seeds, is 2.9-4.6 px for `engraved_full` (margins 7.6-9.4 px at 30 px per input space) and 0.9-1.2 px for `engraved_low` (margins 2.4-2.8 px) (`test_each_label_envelope_holds_its_ink`): the bound is about twice what occurs. Specks are ink of no label; a speck touching a symbol extends that symbol's visible ink beyond its envelope. The detector should train on `box`; `envelope` is the guarantee for checks that need all ink.

## Warp

`Warp` moves points only vertically, so it folds nowhere while 1 + d(displacement)/dy stays positive. `Warp.slope_bound` bounds |d(displacement)/dy| over the canvas; `compile_geometry` refuses a warp whose bound reaches 0.5, the preset shrinks a sampled warp until its bound is at most 0.25 (on a short strip the same bends would fold the map: seed 275 on a 1280 x 100 strip did, with a 24 px round-trip error), bend coefficients are clipped at three standard deviations, and the inverse iterates to 1e-6 px or raises. Tests: the Jacobian over the whole canvas for 59 seeds on strips and pages of four shapes, the inverse round trip, a fan-only test that measures the slope difference between two rows, and a refusal of a folding warp.

## Speed

The print stage was measured at 3 to 31 seconds per page, too slow for a data loader. Its steps now run on uint8 with OpenCV (an exact discrete Gaussian, kernel radius 4 sigma), FieldNoise comes from a cached periodic noise texture per scale (rounded to 0.25 px) shifted by the step's key and combined with the threshold through one lookup table, Blots are placed per 128 px tile from a hash of the key and the tile, Spread uses `cv2.erode` with its small kernel, and all geometry is one `cv2.remap` whose map is the exact inverse evaluated every 8 or 16 output pixels and interpolated bilinearly. Randomness depends only on the key and the absolute position, so `apply_fast(image, recipe, rng, region)` computes any output region on its own, reading only the source window it needs plus the padding the steps need; a region equals the same window of the whole page exactly. The reference `apply_recipe` runs the same print-stage functions and the exact per-pixel geometry; the fast path matches it within the tolerance stated in `tests/damage/test_fast.py`: at most 0.2% of ink pixels flip on the bilevel preset, grey levels differ by at most 16 and by 0.5 on average on the grey preset; measured on four seeds, 0.003-0.022% of ink pixels flipped on the bilevel preset; on the grey one 0.10-0.58% changed side of 128, with grey levels at most 6 apart and 0.02-0.05 apart on average.

Milliseconds on one CPU core (ivi-cn005, one Slurm CPU, `OMP_NUM_THREADS=1`), seed 7, the stress test page (2480 x 3508) and a 1280 x 400 strip of it, median of 3-5 runs, file input/output excluded. "Before" is the first-round code (commit ea9f03a), the same node and job.

| preset, input px per space | page before | page after, reference | page after, fast | strip before | strip after, fast | 1280 x 400 region of the page, fast |
|---|---|---|---|---|---|---|
| `engraved_full`, 21 (output 3819 x 5351) | 25,690 | 14,629 | 321 | 1,479 | 29 | 21 |
| `engraved_full`, 30 (output 2673 x 3745) | 13,321 | 7,010 | 224 | 590 | 20 | 26 |
| `engraved_low`, 21 (output 875 x 1224) | 3,165 | 763 | 110 | 185 | 9 | 48 |
| `engraved_low`, 30 (output 612 x 857) | 2,674 | 513 | 136 | 174 | 11 | 70 |

The strip and region targets (under 30 ms) are met. The page target (under 150 ms) is met for the grey preset and missed for the bilevel one: at 30 px per space the page takes 224 ms on this node (143 ms on another node of the same partition earlier in the day, before the patchy spread was added), of which the remap and the dense map take about two thirds. At 21 px per space the output has twice the pixels because the page is scaled up by half; rendering near the final staff space avoids that.

## Sealed works

`realguard.manifest` reads `real_pages/validation/pages.tsv` and the LEGATO index and returns one entry per (work, page) of IMSLP28078 and IMSLP407265; a row of any other work, an image path that is not that work's validation page, or a LEGATO page of another work stops it with `SealedAccess` (an exception, not an `assert`, so `python -O` keeps it). Every real image is opened through `read_real`, which resolves the path (following links) and refuses anything not in the manifest. Measurement inputs given on the command line must be PNGs inside the derived render folder; a measurement cache that names any other real file is refused by `realism.py` and `table.py`. `tests/scan_look/test_realguard.py` tries each bypass: a sealed row, a validation row pointing at a sealed image, a LEGATO page of another work, a link inside a validation folder to a sealed page, a path with `..`, a stale cache, the measurement command with a sealed path, and the guard under `python -O`.

## Realism test

A small network (four convolution layers) and a logistic regression on run-length and tone statistics learn to tell real patches from rendered ones. Every page is first brought to one staff space (30 px at full scale, 7 px at 1024 px; bilevel pages thresholded again after resizing), so scale is no cue; `clean+bilevel` is the tone control (the clean render without antialiasing). Patches are 128 px (about four staff spaces) and 40 px, cut where at least three rows are mostly ink, at positions drawn from a generator seeded by the page, so the variants of one page are sampled at the same places. One split serves both scales: real pages alternate within each work by page number (35 test pages: 13 Haydn, 22 Dvořák), renders alternate by score (14 test pages of seven scores). The network is trained with three seeds; the interval is a bootstrap over test pages (not patches) for the first seed. Accuracy near 50% means the two are hard to tell apart.

| render variant | network, mean ± sd over 3 seeds | 95% interval over pages (seed 1) | network within ink-share bins (seed 1) | logistic regression |
|---|---|---|---|---|
| bilevel, clean (antialiased) | 99.8 ± 0.1% | 99.6-99.8% | 99.5% | 99.4% |
| bilevel, clean thresholded (tone control) | 97.2 ± 0.1% | 96.7-97.9% | 96.8% | 97.7% |
| bilevel, renderer only | 93.1 ± 8.7% | 79.3-82.2% | 75.7% | 99.7% |
| bilevel, old `scan_full` | 97.8 ± 0.1% | 96.9-98.9% | 97.5% | 98.0% |
| bilevel, renderer + old `scan_full` | 93.4 ± 0.4% | 85.7-100% | 91.9% | 93.9% |
| bilevel, damage only (`engraved_full` on clean) | 88.0 ± 0.4% | 83.4-91.4% | 85.6% | 85.4% |
| bilevel, new: both | 64.9 ± 0.7% | 57.0-70.9% | 64.1% | 75.5% |
| grey, clean reduced | 98.1 ± 0.3% | 97.0-98.2% | 95.8% | 98.3% |
| grey, renderer only reduced | 89.0 ± 0.9% | 86.7-92.9% | 86.7% | 87.6% |
| grey, old `scan_low` | 98.9 ± 0.6% | 99.1-99.6% | 99.1% | 94.3% |
| grey, damage only (`engraved_low` on clean) | 87.5 ± 1.4% | 85.1-91.3% | 86.2% | 86.7% |
| grey, new: both | 66.5 ± 0.8% | 59.1-73.3% | 65.6% | 68.8% |

The renderer-only network is unstable across seeds (80.7%, 99.9%, 98.5%). The new presets on the heavier engraving are the hardest to tell from the scans at both scales (64.9% and 66.5%), against 97.2% for the tone-matched clean render; this is not 50%. The test patches the network is surest are rendered (`$SCORISTA_LOGS/m1-scan-look/realism/heavy_engraved_full_surest_rendered.png`) are empty stretches of staff whose lines are smoothly rough; the ones it is surest are real show spurs and swellings where stems cross staff lines, notches along the lines, and black areas full of fine scanner pinholes (Haydn). Those junction swellings and the pinhole texture are what the damage still lacks. Patches are correlated within a page; with 14 rendered test pages from seven scores the page bootstrap is the honest uncertainty. These numbers do not predict reader accuracy.

## By eye

Six pairs in `$SCORISTA_LOGS/m1-scan-look/` (`full_*.png`, `low_*.png`; left real, middle damaged render, right the same with its tight label boxes). What still differs:

- Real slurs are longer and their taper is finer; the rendered ones are shorter, with blunter ends.
- Real glyphs are blotchier: clefs fill in, noteheads run into stems. The renders' glyph shapes stay those of a modern font, and their noteheads are slightly smaller (1.29 x 1.14 sp against 1.34 x 1.17).
- Beams in a stack sit about one staff space apart in the scans; Verovio packs them at 0.75, so the beams nearly touch (gap 0.14 sp against 0.34).
- Text is in a different face (Times italic against the editions' engraved italics).
- Staff lines now vary in thickness, but break less often than the real ones (0.03 against 0.64 breaks per 100 sp).
- The renders hold more empty staff per page than the dense Eulenburg miniature score.

## The inked presets

Added 2026-12-05. The failure study (`docs/failures/03-new-degradations.md`) found three print effects that the engraved presets lack and that moved rendered patches measurably closer to the scans: ink squeezed into the corners where strokes meet, regions printed pale or heavy, and bumpy stroke edges at a medium scale. They are three new steps of the damage library and two new presets, `engraved_inked_full` and `engraved_inked_low`. Each is its engraved preset with the same draws (so a seed gives the same base recipe, and `engraved_full` and `engraved_low` are unchanged bit for bit; checked by hashing the outputs of both presets, reference and fast path, before and after the change), plus regional inking on a page with probability 0.6, joint fill with 0.7 and edge bumps with 0.5, the probabilities of the study's training recipe. Line wobble, pinholes, coarse-grid aliasing, hairs, line breaks and glyph jitter are not ported: the study measured them as harmful or of no value.

Regional inking (`RegionalInk`) multiplies the ink darkness of the clean page (255 minus grey) by exp(sigma z), where z is a smooth field of unit standard deviation clipped at three, before the print blur and threshold. Paper stays white and nothing gets darker than black, so at the threshold a pale region loses thin strokes and the edges of thick ones, and a heavy region swells. Sigma is drawn from 0.15-0.35 and the correlation length from the study's 3-15 staff spaces. The study drew sigma up to 0.5, but a cross-review found that this erases staff lines over whole bars: on a staff line 2 px thick at 30 px per space, the print stage with regional inking at the study's range left a stretch of eight staff spaces or more without ink on 3 of 50 seeds (7 of 50 at sigma 0.5, none without regional inking). With sigma capped at 0.35 it is 1 of 50 (longest 9.2 spaces), and a gap of two spaces or more remains on 14 of 50 (2 of 50 without regional inking).

Joint fill (`JointFill`) runs after the print threshold and the ink spread, before the holes and specks. It finds horizontal strokes and vertical strokes (openings with lines 1.2 staff spaces long) and blobs (an opening with a disc 0.22 spaces in radius, minus the strokes), and keeps a closing with a disc of the drawn radius only where two different kinds lie within that radius, in a share of the page drawn from 0.6-1.0 (patches 1-4 spaces across in the study's units). No ink is added within the radius of the box of a dot, a detached component at most 0.6 spaces across: without this rule joint fill joined staccato dots to their noteheads on 21 of 30 prints in the review. The radius is drawn from 0.10-0.25 staff spaces. Edge bumps (`EdgeBumps`) follow it: every edge moves out or in by sigma z through the distance to the edge, with sigma 0.01-0.025 staff spaces and correlation 0.15-0.4 spaces. The study measured the stronger version (0.02-0.05 spaces) as harmful, so the range is fixed in `INKED` and a test keeps every sampled value within it. Edges move by whole pixels, so edge bumps need three sigma of at least one pixel, which these strengths reach only at 13-33 px per staff space and above; below that the step returns the page unchanged.

The study's smooth fields were cubic interpolations of normals on a lattice; the library's field (`smooth_noise`, the field-noise texture read on a coarse grid for large scales) is white noise blurred by a Gaussian. A Gaussian scale of 0.39 times the lattice spacing has the same distance at which the correlation falls to one half (measured on 20 and 8 fields), so the study's lengths are multiplied by `LATTICE` = 0.39. Four choices differ from the study's prototype: the dot rule and the sigma cap above, and two more. Blobs exclude the strokes: at 30 px per staff space a beam 0.5 spaces thick passes the blob opening, so in the prototype every beam met itself and joint fill closed every gap between stacked beams and between a beam and a staff line, against the study's own rule that two parallel beams away from a stem stay apart. And the test for "within the radius of two kinds" uses a square rather than a disc (the closing itself keeps the disc), which halves the cost. None of the four was measured with the study's realism or reader probes.

Labels do not move: the steps act on pixels only, and every label maps to the same box as without them (tested). For the envelope, regional inking adds nothing to `Recipe.ink_margin` (darkness stays between paper and black, and paper stays white, which is all the tail bound uses), joint fill adds its radius (a closing adds ink only within its radius of ink) and edge bumps add three sigma (the clip of the field); all three are bounded only where no blur or noise is pending, which is where the presets put them, and the margin is infinite elsewhere. The envelopes widen accordingly: over 20 seeds with all three steps on, 0.39-0.59 staff spaces per side on a page and 0.42-0.66 on a strip for `engraved_inked_full` (0.18-0.34 for the same seeds without the steps), 0.48-0.71 for `engraved_inked_low` (0.27-0.43). Tests in `tests/damage/test_inked.py` check that each shape's damaged ink lies in its envelope, that all ink of a drawing with meeting shapes lies in some envelope (20 seeds, and the strongest strengths), and the same on the rendered stress page; that the fast path stays within the tolerance above; and that a region equals that window of the whole page exactly.

Milliseconds on one CPU core (ivi-cn001, one Slurm CPU, `OMP_NUM_THREADS=1`), median of 9 runs (5 for whole pages with the fast path), noise textures warm, each step alone on the input it gets in the preset (`scripts/scan_look/time_inked.py`). The page is a quartet page of a validation score rendered with the heavy engraving at 30 px per staff space (4315 x 6023, 13% ink); the strip is its 400 x 1280 band with the most ink (26% ink). Middle strengths unless given:

| | strip | page |
|---|---|---|
| regional inking | 1.3 | 133 |
| joint fill, radius 0.175 sp | 8.4 | 564 |
| joint fill, radius 0.25 sp | 10.3 | 637 |
| edge bumps, sigma 0.0175 sp | 3.7 | 357 |
| `engraved_full` / `engraved_inked_full`, all three steps on, fast path | 17.9 / 30.0 | 445 / 1490 |
| `engraved_low` / `engraved_inked_low`, all three steps on, fast path | 8.9 / 25.3 | 261 / 1312 |

Joint fill at its largest radius is just over the 10 ms target per strip; its dot rule (a connected-component pass) costs about 2-3 ms of that. The whole-page time of the inked presets is about three times that of the engraved ones; joint fill and edge bumps are morphology on the whole page at its input resolution, so they scale with pixels. A noise texture not yet in the cache costs tens of milliseconds once per scale. (The strip of the earlier table and of `time_damage.py`, rows 900-1300 of the stress page, holds no ink.)

By eye (six regions of three validation scores next to real crops, `$SCORISTA_LOGS/m1-damage-new/`): joint fill gives the white windows between ledger lines, stems and beams the rounded corners of the scans and fuses ledger lines into combs as in `H17b_ledger_lines`; it fills clefs where they cross the lines. What did not look right: it glued a staccato dot to its notehead when the dot sat within the radius of the stem's end (now prevented by the dot rule); between stacked beams that Verovio sets 0.14 spaces apart it fills the narrow windows next to stems into slabs (the beams are too close in the renders, an open point below); and at its strongest regional inking made whole stretches of staff lines vanish for a bar or two (sigma 0.42, one page of six), stronger than the dashed pale regions of the scans (now capped at 0.35, see above). Edge bumps are barely visible at these strengths: at 31 px per space three sigma is 0.9-2.3 px, so they move edges by one or two pixels in places.

## Reproduce

From the repository root, with `SCORISTA_DATA` and `SCORISTA_LOGS` exported, one step at a time: `sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/scan_look.sbatch real`, then `render`, `measure`, `look`, `realism`. Outputs go to `$SCORISTA_DATA/derived/scan_look_m1/` and `$SCORISTA_LOGS/m1-scan-look/`. Timings: `scripts/scan_look/time_damage.py` on one core.

## Open points

- Beam spacing needs a Verovio change or an SVG edit that moves secondary beams and lengthens stems.
- The fast path reaches its page target only when the page is rendered near its final staff space; rendering at 300 dpi and scaling up by half doubles the output pixels.
- The renders' content density is a layout matter (`pagesettings`), not a look matter.
- Closed 2026-12-05: the layout loader could not use the engraved or inked presets (no OpenCV version of their keyed print steps, training pages stored at 12 px per space or less). The print is now made offline at 30 px per space and stored as versions of each page; the loader draws only the geometry (`docs/layout/versions.md`).
