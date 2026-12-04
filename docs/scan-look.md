# Scan look: making rendered pages look like the real scans

Date: 2026-12-04. Milestone M1. Everything below was measured on the 70 real validation pages (Haydn Op. 76 No. 2, Dvořák Op. 51), on their 1024 px LEGATO versions, and on 30 rendered quartet pages from split `render_train`. No sealed work and no LEGATO page of another work was opened. Code: `scripts/scan_look/`, `src/scorista/engraving.py`, `src/scorista/damage/`; job: `jobs/scan_look.sbatch`.

## Summary

The real scans are bilevel pages of heavily engraved editions: staff lines a quarter of a staff space thick, stems a fifth, ragged edges, gaps closed. Clean renders draw lines four times thinner. Two changes close most of the measured gap. The renderer draws heavier (`scorista.engraving`): staff lines at Verovio's maximum of 0.12 to 0.15 staff spaces, heavier stems, barlines, ledger lines, slurs and ties, and slightly thicker beams. The damage library prints and scans the page (presets `engraved_full` and `engraved_low`): blur and noise before a threshold, ink spread, holes and specks, then one geometric map with a fan of staff angles and bends that differ from staff to staff, then a bilevel threshold or a reduction to grey.

With both, every thickness in the table below lands within the real range, and a small classifier that tells real patches from rendered ones drops from 97% accuracy on clean renders to 63% (bilevel) and from 93% to 80% (grey, 1024 px). It does not reach 50%. What it still uses: renders have long empty stretches of staff with evenly thick lines, and their text, clefs and slurs are shaped differently from the old engravings. Beams stacked in a group remain too close together, which no Verovio option changes.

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
| skew, fan, bend | per staff from the line fits; fan is the spread of staff angles on a page | good (same code as `pages.tsv`) |
| grey pages | share of pure white (>= 250) and pure black (<= 5) pixels, grey among non-white pixels, mean darkness in staff bands, darkness summed across each line | good |

Checked by eye on overlays of what was found on a Haydn and a Dvořák page (`$SCORISTA_LOGS/m1-scan-look/found/`): lines, stems and filled noteheads sit in place, with a clef blob or two taken for a notehead. The beam search finds only part of the beams in dense Dvořák groups, where beams, stems and lines run together into one dark block, so the beam figures come from the cleaner beams and are the weakest in the table.

## The comparison

Pooled samples: median [10th-90th percentile]; per-page numbers: median [lowest-highest page]. A few damaged renders lost their staff fit (27 of 30 pages for "damage only"); they drop out of the table.

### Bilevel pages at 29-34 px per staff space

| quantity | real Haydn (26 p.) | real Dvořák (44 p.) | real (70 p.) | clean (30 p.) | renderer only (30 p.) | old scan_full (30 p.) | damage only (27 p.) | new: both (30 p.) |
|---|---|---|---|---|---|---|---|---|
| staff space (px) | 33.56 [33.41-33.74] | 29.19 [28.99-29.39] | 29.28 [28.99-33.74] | 32.19 [29.37-33.88] | 32.19 [29.25-33.87] | 25.00 [18.10-32.84] | 31.31 [29.01-34.09] | 31.35 [29.04-34.04] |
| black share in staff bands (%) | 31.42 [25.13-38.25] | 29.84 [26.08-34.90] | 30.45 [25.13-38.25] | 11.50 [9.25-17.51] | 16.79 [14.65-22.90] | 10.15 [3.97-20.83] | 20.70 [13.33-30.98] | 28.10 [21.61-38.29] |
| black share of page (%) | 14.24 [11.74-17.27] | 14.13 [12.12-17.21] | 14.13 [11.74-17.27] | 5.48 [3.56-9.02] | 7.75 [5.06-11.45] | 5.01 [2.27-9.56] | 9.31 [6.24-16.26] | 12.11 [7.54-19.74] |
| edge raggedness, rms (px) | 0.57 [0.49-0.62] | 0.59 [0.53-0.69] | 0.58 [0.49-0.69] | 0.00 [0.00-0.00] | 0.00 [0.00-0.02] | 0.04 [0.00-0.17] | 0.54 [0.34-0.66] | 0.46 [0.32-0.57] |
| beam runs merged with a staff line at an edge (%) | 23.41 [6.39-67.50] | 65.49 [29.76-81.44] | 52.32 [6.39-81.44] | 37.18 [0.00-99.52] | 44.24 [0.00-100.00] | 30.89 [0.00-100.00] | 44.39 [15.40-86.28] | 58.45 [28.96-99.09] |
| specks per 1000 sp^2 of page | 0.14 [0.00-0.88] | 1.08 [0.17-8.21] | 0.68 [0.00-8.21] | 0.00 [0.00-0.03] | 0.00 [0.00-0.00] | 55.80 [19.13-292.30] | 2.39 [0.19-128.56] | 0.94 [0.08-1.68] |
| holes per 1000 sp^2 of ink | 154.78 [24.71-611.67] | 37.25 [25.54-53.98] | 38.82 [24.71-611.67] | 61.17 [20.84-133.71] | 8.00 [0.53-50.25] | 6.40 [0.00-33.56] | 49.45 [14.90-103.70] | 51.17 [15.25-169.41] |
| skew per page (deg) | 0.01 [-0.12-0.15] | -0.01 [-0.11-0.11] | -0.00 [-0.12-0.15] | 0.00 [-0.00-0.00] | 0.00 [-0.00-0.00] | 0.00 [-1.86-1.86] | -0.00 [-0.17-0.18] | -0.00 [-0.18-0.18] |
| spread of staff angles per page (deg) | 0.51 [0.28-0.79] | 0.24 [0.13-0.56] | 0.31 [0.13-0.79] | 0.00 [0.00-0.00] | 0.00 [0.00-0.00] | 0.16 [0.00-0.45] | 0.28 [0.02-0.65] | 0.30 [0.10-0.64] |
| staff-line thickness (sp) | 0.27 [0.21-0.33] | 0.27 [0.17-0.31] | 0.27 [0.17-0.33] | 0.06 [0.06-0.09] | 0.13 [0.12-0.16] | 0.07 [0.04-0.12] | 0.18 [0.10-0.24] | 0.26 [0.19-0.31] |
| stem thickness (sp) | 0.24 [0.18-0.33] | 0.17 [0.10-0.27] | 0.21 [0.10-0.28] | 0.10 [0.09-0.13] | 0.13 [0.12-0.16] | 0.08 [0.04-0.12] | 0.17 [0.09-0.24] | 0.21 [0.13-0.28] |
| barline thickness (sp) | 0.30 [0.21-0.42] | 0.27 [0.17-0.44] | 0.27 [0.17-0.42] | 0.16 [0.13-0.50] | 0.21 [0.15-0.50] | 0.16 [0.11-0.21] | 0.24 [0.16-0.33] | 0.26 [0.18-0.39] |
| beam thickness (sp) | 0.69 [0.45-0.81] | 0.61 [0.48-0.69] | 0.62 [0.48-0.74] | 0.51 [0.50-0.53] | 0.54 [0.52-0.57] | 0.52 [0.50-0.55] | 0.63 [0.55-0.69] | 0.65 [0.58-0.72] |
| gap between beams (sp) | 0.30 [0.21-0.54] | 0.34 [0.24-0.45] | 0.34 [0.24-0.45] | 0.24 [0.22-0.25] | 0.21 [0.18-0.24] | 0.22 [0.17-0.25] | 0.12 [0.07-0.16] | 0.09 [0.06-0.13] |
| filled notehead width (sp) | 1.31 [1.01-1.50] | 1.37 [1.17-1.47] | 1.34 [1.09-1.47] | 1.25 [1.16-1.30] | 1.26 [1.17-1.30] | 1.26 [1.16-1.33] | 1.35 [1.24-1.46] | 1.34 [1.20-1.47] |
| filled notehead height (sp) | 1.17 [0.80-1.26] | 1.17 [0.86-1.30] | 1.17 [0.83-1.29] | 1.07 [1.01-1.10] | 1.09 [1.01-1.14] | 1.08 [1.02-1.11] | 1.19 [1.01-1.26] | 1.19 [0.94-1.29] |
| bend per staff (sp) | 0.07 [0.03-0.13] | 0.05 [0.02-0.12] | 0.06 [0.02-0.12] | 0.00 [0.00-0.00] | 0.00 [0.00-0.00] | 0.15 [0.00-0.41] | 0.07 [0.02-0.15] | 0.07 [0.02-0.14] |
| speck area (sp^2 x 1000) | 1.78 [0.89-23.25] | 10.56 [2.35-24.64] | 10.51 [2.32-24.56] | 1.13 [1.13-1.13] | - | 1.67 [1.12-10.00] | 14.51 [3.84-26.59] | 7.58 [3.88-16.63] |
| hole area (sp^2 x 1000) | 1.77 [0.89-13.20] | 18.80 [4.72-41.22] | 1.79 [0.89-29.51] | 1.89 [0.94-7.88] | 17.85 [2.63-38.17] | 33.41 [3.46-46.50] | 16.34 [2.11-41.30] | 13.18 [2.11-40.11] |

The old `scan_full` preset draws its staff space from 18-33 px, so its column mixes scales; its thicknesses are those of a clean render, slightly thinned.

### Grey pages at about 7 px per staff space

| quantity | real (LEGATO) (70 p.) | clean (27 p.) | renderer only (30 p.) | old scan_low (29 p.) | damage only (25 p.) | new: both (30 p.) |
|---|---|---|---|---|---|---|
| staff space (px) | 7.14 [7.04-7.21] | 7.49 [6.75-7.75] | 7.41 [6.62-7.75] | 8.43 [7.25-9.96] | 7.19 [6.61-7.82] | 7.16 [6.60-7.82] |
| pure white pixels (%) | 76.23 [72.27-80.66] | 83.90 [79.48-89.16] | 81.96 [75.85-87.50] | 50.29 [0.01-94.76] | 84.05 [75.49-88.86] | 81.45 [72.33-87.61] |
| pure black pixels (%) | 5.23 [3.37-8.36] | 0.82 [0.38-1.42] | 0.97 [0.46-2.82] | 0.74 [0.11-10.05] | 2.91 [1.59-7.41] | 5.53 [2.08-11.53] |
| grey among non-white pixels (%) | 77.96 [65.04-85.21] | 95.29 [91.05-97.31] | 94.93 [88.33-97.38] | 98.89 [0.00-99.89] | 79.05 [64.06-88.44] | 70.05 [53.17-83.24] |
| mean darkness in staff bands (%) | 30.20 [25.21-37.92] | 11.07 [8.99-14.58] | 16.28 [14.33-22.44] | 15.55 [10.62-23.52] | 20.10 [13.50-30.09] | 27.84 [20.92-37.64] |
| staff-line ink width (sp) | 0.26 [0.19-0.31] | 0.07 [0.07-0.08] | 0.14 [0.13-0.15] | 0.10 [0.07-0.13] | 0.17 [0.08-0.23] | 0.26 [0.19-0.31] |

## What each part carries

The renderer carries the drawing's own weight, which a printed page cannot change: staff lines from 0.06 to 0.13 sp, stems from 0.10 to 0.13, barlines from 0.16 to 0.21, beams from 0.51 to 0.54. Staff lines can go no heavier in Verovio 6.4.1 (its maximum is 0.15 sp). The music font is left to `pagesettings`; filled noteheads of the clean renders (four fonts pooled) measure 1.25 by 1.07 sp, against 1.34 by 1.17 on the scans, and the damage closes that.

The damage carries what printing and a bilevel scan add on top: 0.07 to 0.13 sp of extra width on every stroke, more on thin ones (blur and threshold, then ink spread), ragged edges, closed gaps, specks and holes, and the geometry (fan, per-staff bends, skew). On its own it gets staff lines to 0.18 sp; together with the renderer to 0.26 against 0.27 on the scans. The black share in staff bands rises from 11.5% (clean) to 16.8% (renderer) and 20.7% (damage), and to 28.1% with both, against 30.5% real.

For the grey version the same print is reduced to about 7 px per space by the library's single map (its band-limiting filter turns the bilevel page grey), followed by a contrast stretch about mid-grey that gives the share of pure black of the LEGATO pages (5.5% against 5.2%).

## The rule for labels under ink spread

Label boxes are the clean boxes carried by the single geometric map and grown on every side by `Recipe.ink_margin`, a bound derived from the recipe. Outside a label's box, all of that label's ink lies beyond one box edge, in a half-plane; after blurs of total variance s^2, a threshold at level L with noise bounded by A turns a pixel at distance d from that half-plane black only if d < s Phi^-1((L + A) / 255). Spread adds its radius; the map scales the bound (plus one pixel for anti-aliased clean edges, and 5% for warp stretch) and adds one pixel for resampling. The presets cap the print threshold at 230 minus three noise sigmas, so no pixel far from ink turns black. Stroke centre lines (staff-line rows, stem axes) do not move: the spread is symmetric up to the irregular structuring element.

Measured: the margin of `engraved_full` is 2.9-7.1 px at 29-34 px per space (0.09-0.22 sp), and the largest distance by which a shape's damaged ink actually left its mapped box was 1.4-4.3 px over six seeds (`tests/damage/test_engraved.py`). For `engraved_low` the margin is 1.4-2.4 px at 7 px per space and the largest excess 0.6-1.3 px. On a full rendered page (the stress test page), every damaged ink pixel except specks lies inside some grown label box, for both presets and two seeds (`tests/damage/test_page.py`). Specks are new ink that belongs to no label. Ink in a gap that the print closed between two labels is covered by the nearer label's grown box.

The rule makes boxes looser by up to a fifth of a staff space on each side. If the reader needs tight boxes, the alternative is to keep the mapped clean boxes and accept that ink can spill by the measured excess; the recipe records both.

## Realism test

A small network (four convolution layers) and a logistic regression on run-length and tone statistics learn to tell real patches from rendered ones. Patches are 128 px (about four staff spaces) at full scale and 40 px at the grey scale, cut where at least three rows are mostly ink, so both sides show notation on a staff. Real pages are split by page (alternate pages of each work), renders by score; half trains, half tests (4,480 test patches at full scale, from 35 real and 14 rendered pages). Accuracy near 50% means the two are hard to tell apart.

| render variant | network | network, within ink-share bins | logistic regression |
|---|---|---|---|
| bilevel, clean | 97.5% | 96.3% | 99.8% |
| bilevel, renderer only | 97.1% | 96.1% | 99.6% |
| bilevel, old `scan_full` | 97.6% | 94.9% | 98.4% |
| bilevel, renderer + old `scan_full` | 94.2% | 90.9% | 94.8% |
| bilevel, damage only (`engraved_full`) | 78.3% | 74.3% | 82.6% |
| bilevel, new: both | 63.3% | 62.4% | 79.9% |
| grey, clean reduced | 93.4% | 86.9% | 98.3% |
| grey, renderer only reduced | 94.3% | 90.4% | 97.6% |
| grey, old `scan_low` | 98.9% | 99.0% | 96.7% |
| grey, damage only (`engraved_low`) | 91.4% | 89.3% | 90.1% |
| grey, new: both | 79.5% | 78.9% | 86.7% |

The patches the network is surest are rendered (`$SCORISTA_LOGS/m1-scan-look/realism/heavy_engraved_full_surest_rendered.png`) are almost all empty stretches of staff: plain heavy lines, no notes, edges finely rough but even. The ones it is surest are real are dense: notes, beams, "cresc." in the editions' type, blotchy clefs, and black areas full of fine scanner pinholes (Haydn). Holding the ink share fixed changes the accuracy little (62.4% against 63.3%), so the cue is not how much ink a patch holds but what kind of thing it shows and how its strokes are shaped: long empty staff is common in the renders and rare in the crowded miniature scores, and its lines are more even than real ones. The grey version is easier to tell apart (79.5%); its surest rendered patches are again sparse ones with thin-looking stems. The logistic regression on run lengths stays at 80-87%, mainly from run-length statistics of content. Patches are correlated within a page, so with 14 rendered test pages the uncertainty is larger than the patch count suggests; each number is one training run with one seed.

## By eye

Six pairs in `$SCORISTA_LOGS/m1-scan-look/` (`full_*.png`, `low_*.png`; left real, middle damaged render, right the same with its label boxes). What still differs:

- Real staff lines vary in thickness and wander slowly along their length; rendered lines are evenly thick with only fine roughness.
- Real glyphs are blotchier: clefs, sharps and flats fill in, noteheads run into stems as blobs. The renders' glyph shapes stay recognisably those of a modern font.
- Beams in a stack sit about one staff space apart in the scans; Verovio packs them at 0.75, so the thickened beams nearly touch (gap 0.09 sp against 0.34).
- Text (dynamics, "cresc.", tempo) is in a different face: Times italic against the bold engraved italics of the editions.
- The renders hold more empty staff per page than the dense Eulenburg miniature score.
- At 1024 px the two look closest; the scans have slightly more light grey around strokes.

## Reproduce

From the repository root, with `SCORISTA_DATA` and `SCORISTA_LOGS` exported, one step at a time: `sbatch -o "$SCORISTA_LOGS/%x-%j.out" jobs/scan_look.sbatch real`, then `render`, `measure`, `look`, `realism`. Outputs go to `$SCORISTA_DATA/derived/scan_look_m1/` and `$SCORISTA_LOGS/m1-scan-look/`. On 2026-12-04: render 8 min, measure 2 min, look 1 min, realism 5 min, each on 8 CPUs of the delta node.

## Open points

- `engraving.render_page` lays a page out with `pagesettings` and then loads the score again with the heavier options, because Verovio's layout is stale when options change afterwards. The generator could take an `engraving` entry in its settings and pass its options in `pagesettings.vrv_options`; that is a change to `src/scorista/generator/` for its owner.
- Beam spacing needs a Verovio change or an SVG edit that moves secondary beams and lengthens stems.
- Slow waviness of line thickness and blotchy glyphs would need a second, coarser noise field before the threshold; it was not added.
- The renders' content density is a layout matter (`pagesettings`), not a look matter.
