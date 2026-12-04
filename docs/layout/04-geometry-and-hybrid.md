# 04 - How much of layout can geometry do, and what is the smallest learned part?

Date: 2026-12-04. Everything below was measured with a prototype written for this study (numpy, scipy, OpenCV; no training). Path in section 8.

## Conclusion first

1. **Geometry already does staves, staff lines and systems on our quartet pages.** On the 70 real validation scans it found the right number of systems on 69 of 70 pages and 1,126 staves where there are 1,120. On renders, staff-line rows are off by 0.07 staff spaces on average at 1024 px. No detector is needed for this part on quartets.
2. **The weak part is the barline decision on real scans.** Bars per system are right on 83% of real systems (232 of 280), against 96% on a clean render of the same pages and 98-99% barline recall on clean renders. Almost every error is a missed barline, not an extra one.
3. **The smallest learned part that fixes this is a barline-candidate classifier:** a crop around each full-height vertical stroke in, "barline or not, and which type" out. A few hundred thousand parameters, trained on generator renders, tens of milliseconds per page on a laptop CPU (estimate).
4. **Recommendation: build geometry first, then the candidate classifier; add staff-line segmentation only when dense-beam pages demand it; keep a system/staff detector as a fallback for piano and orchestra.** This inverts the plan's order ("detector, then fit lines"): on quartets the lines come first and the detector is optional.
5. The hybrid gives the reader exact staff-line rows and gives the owner few, structural things to drag (five-line staves and barline positions). An end-to-end box model gives neither directly.

## Results at a glance

Terms: a **staff** is the five horizontal lines one instrument writes on; the **staff space** is the gap between two of its lines (about 7 px on our 1024 px scans). A **system** is all staves played together, joined at the left by a line or bracket. A **barline** is the vertical line that ends a **bar**. A **cell** is one staff in one bar.

| Data (pages) | Staff recall / precision | Systems grouped right | Barlines right (precision / recall) | Cell grid exactly right (systems / pages) |
|---|---|---|---|---|
| Renders, 300 dpi, clean (39) | 100% / 99.8% | 99% | 98.6% / 99.5% | 90% / 77% |
| Renders, 1024 px, clean (39) | 99.8% / 100% | 99% | 98.6% / 99.3% | 90% / 77% |
| Renders, 1024 px, all damage (39) | 99.8% / 100% | 99% | 98.6% / 95.7% | 77% / 54% |
| Renders, 7 px space, all damage (39) | 100% / 100% | 97% | 97.3% / 92.9% | 74% / 51% |
| Real scans, counts only (70) | 1,126 found, 1,120 true | 69/70 pages right count | bars per system right on 84% | 83% / 53% |
| Clean render of the same 70 pages | 1,120 found, 1,120 true | 70/70 pages | bars per system right on 96% | 96% / 83% |

All 8 false barlines on clean renders come from one convention clash, not from wrong ink (section 3.1). Without them, precision on clean renders is 100%.

## 1. What I built

The prototype runs in five stages on a grey page image. Figure, top to bottom:

```
page ──► darkness map (ink relative to local paper)
     ──► staff space + line thickness from vertical run lengths
     ──► staff lines: in vertical strips 6 staff spaces wide, a five-tooth comb on the row profile;
         candidates linked across strips (slope-predicted); robust fit per staff:
         top line = cubic in x, spacing = linear in x, one offset per line; ends found by walking the lines
     ──► systems: staves joined by the start line or bracket at the left, by barlines that cross the gap,
         or by matching barline positions
     ──► barlines: each staff resampled along its own lines (so skew and curvature vanish);
         full-height thin strokes scored for stem-likeness, glyph mass, straightness;
         a system barline needs agreement across its staves, or must cross every gap
     ──► cells: (staff k, between barline j and j+1), drawn as four-corner polygons on the fitted lines
```

Output per staff: five polylines. Output per system: its staves, left and right end, and each barline's x on every staff's middle line, with a flag for "runs through the whole system".

## 2. How it was measured

- **Rendered pages.** 10 OpenScore quartets, none of the seven LEGATO works, picked with a fixed seed, one composer each, five Verovio fonts, page 1 plus three random pages: 39 pages, 115 systems, 460 staves, 575 visible barlines. Truth comes from the generator on `main` (commit 62700cf): five line positions per staff per bar, bar boundaries, barline glyph boxes.
- **Damage with known geometry.** Rotation 1-2 degrees; page sag of 0.6-1.2 staff spaces growing down the page; blur, grey paper with a gradient, noise, JPEG 30-60. The warp has an exact inverse, so truth moves with the image.
- **Resolutions.** 300 dpi (2480 px wide, 21 px staff space), 1024 px (8.7 px), and 830 px (7.0 px, the real-scan staff space). The generator's `scale` option does not change the staff space in pixels, because the page is re-zoomed to 2480 px; I downscaled instead.
- **Real pages.** The 70 validation pages (Haydn Op. 76 No. 2, Dvořák Op. 51), filtered through `works.tsv` before any file was opened. Truth is counts from the page's MusicXML. A Verovio render of each page's MusicXML with its own system breaks agreed with the MusicXML bar counts on 70 of 70 pages. There is no position truth on scans.
- **Development set, kept apart.** Tuning used 3 other quartets (12 pages) and, after a first frozen run, 3 validation scans. Both the frozen and the tuned numbers are reported (section 4).
- **Runtime.** CPU time of one process with one thread, on an AMD EPYC 9354 core.

## 3. Rendered pages, full table

Line error and barline position error are in staff spaces. "Interior" leaves out the barline that ends each system, which the prototype adds anyway.

| Condition | Line error mean / p95 | Barline P / R (interior) | Position error median / p95 | Grid right: systems / pages |
|---|---|---|---|---|
| 300 dpi clean | 0.03 / 0.04 | 0.983 / 0.994 | 0.03 / 0.14 | 0.90 / 0.77 |
| 1024 clean | 0.07 / 0.10 | 0.983 / 0.991 | 0.07 / 0.25 | 0.90 / 0.77 |
| 1024 rotation | 0.07 / 0.09 | 0.981 / 0.985 | 0.06 / 0.21 | 0.88 / 0.72 |
| 1024 curvature | 0.07 / 0.09 | 0.983 / 0.981 | 0.12 / 0.38 | 0.89 / 0.74 |
| 1024 blur, noise, JPEG | 0.07 / 0.10 | 0.978 / 0.972 | 0.06 / 0.35 | 0.82 / 0.62 |
| 1024 all damage | 0.08 / 0.11 | 0.982 / 0.947 | 0.10 / 0.33 | 0.77 / 0.54 |
| 300 dpi all damage | 0.04 / 0.05 | 0.981 / 0.974 | 0.08 / 0.32 | 0.85 / 0.67 |
| 7 px clean | 0.07 / 0.11 | 0.975 / 0.981 | 0.08 / 0.27 | 0.86 / 0.67 |
| 7 px all damage | 0.08 / 0.18 | 0.973 / 0.917 | 0.11 / 0.35 | 0.74 / 0.51 |

Other measures, all conditions: staff recall 99.6-100%, staff precision 99.8-100%; "runs through the whole system" right on 87-94% of matched barlines; CPU 0.24-0.31 s per 1024 px page and 0.43-0.59 s per 300 dpi page.

### 3.1 The 8 false barlines are a convention clash

At the end of some systems the score prints a **courtesy time signature** (the next system's new metre, repeated after the last barline). Verovio extends the last bar's staff lines over it, so the generator puts the bar boundary after the courtesy sign. The prototype puts it on the printed barline. All 8 false positives on clean renders (Bartók and Janáček pages) are this case; I checked two by eye. The layout format must decide where that boundary is; I suggest the printed barline, with the courtesy sign as a non-bar tail.

## 4. Real validation scans

| Measure (70 pages, 280 systems) | Frozen before seeing scans | After tuning on 3 scans |
|---|---|---|
| Pages with the right number of systems | 70 | 69 |
| Staves found (true 1,120) | 1,094 | 1,126 |
| Systems with 4 staves and the right bar count | 151 (54%) | 232 (83%) |
| Pages exactly right (systems, staves, bars) | 11 | 37 |
| Same, on the clean render of each page | 46% of systems | 96% of systems, 58 pages |
| Bar count error per system (tuned) | | -2: 4, -1: 31, 0: 235, +1: 6 |
| CPU per page | 0.55 s mean, 0.94 s max | same |

Three changes moved these numbers, each a fix of something seen on one scan: staff-line rows judged with the measured line thickness (scan lines are 2-3 px thick); keeping full-width staves whose lines are hidden by dense beams; accepting any stroke that crosses every gap of a system as a barline (these editions draw barlines through the whole system). The rendered results did not change.

By work, after tuning: Dvořák 145 of 176 systems right, Haydn 87 of 104.

## 5. What I saw (LOOK)

I drew staff polylines, systems, barlines and cells on 8 evaluation pages in 9 conditions, 12 development pages, 70 scans and 70 clean renders. I opened about 15 of them by eye (renders clean and damaged, 7 px, scans) plus crop sheets of every barline error on the development pages. Failure patterns:

**What fools the barline finder.**
- **Stems** (the vertical stroke of a note) that span the staff: rejected by looking for a notehead touching the stroke. This works on renders. On blurred 7 px pages a notehead 0.3 staff spaces after a barline touches it, and the barline is lost.
- **Time signatures** (the stacked digits, e.g. 3 over 4) and **key signatures** (stacked flats): the stacked glyphs form a full-height column. Rejected by "ink on both sides" and "stroke fills its own width". At 7 px with blur, a barline followed by a time signature merges into one wide blob and is rejected too.
- **Repeat signs** (thick plus thin line with two dots): the dots looked like noteheads and the thick line like a neighbour. Fixed by ignoring neighbouring full-height strokes. Under blur they are still the most-missed type.
- **Brackets** at the left: never mistaken for barlines, because everything within 0.75 staff spaces of the system start is ignored. The bracket is the main cue for grouping systems.
- **Real scans**: barlines are 1 px wide, broken, and touched by notes, so straightness checks fail. What saves them is that these editions draw barlines through the gaps between staves, which no stem does.

**At 7 px staff spaces.** Staff lines are still found (precision and recall 100%). Barline recall drops to 92% under damage. The cubic line fit can drift on a curved, dense staff where strips are missing (one Janáček cello staff bent through its notes).

**Under skew and curvature.** Skew of 2 degrees costs nothing once candidates are linked with a predicted slope; before that fix, rotated pages produced duplicate staves one line off. Curvature doubles the barline position error (median 0.12 against 0.06), because the barline is no longer perpendicular to a straight fit.

**Ledger lines** (short extra lines for notes above or below the staff). A row of ledger lines under a staff can pull the comb one line down. Fixed by checking which five of seven candidate rows carry long lines. The same check, done carelessly, shifted dense staves the wrong way; it now shifts only when the gained line is long and the dropped line is not.

**Dense beams** (thick bars joining note stems). Beams parallel to the lines make the comb lock onto wrong rows of a staff full of beamed sixteenths. On one Dvořák page this split a system into 5 + 3 + 2 staves; on another it added a phantom staff between second violin and viola. Both scans with a wrong staff count that I traced (of five) came from this. It is the clearest case for a learned staff-line mask.

**Text.** Titles, tempo marks, "cresc.", page numbers and the publisher's plate number produced no false staves on the pages I opened; the comb needs five evenly spaced long lines, which text never forms. The prototype does not find text at all.

## 6. The learned parts, smallest first

| Sub-decision | Needed now? | Input → output | Size, training data | Cost on a Mac CPU (estimate) |
|---|---|---|---|---|
| Barline candidate classifier | Yes: 84% → target 98% of systems | Crop around one stroke, resampled along the staff: 8 × 7 staff spaces at 8 px per space → barline yes/no; type (single, double, final, repeat start/end/both); crosses gap above/below | Small CNN, 0.05-0.3 M parameters. Candidates mined by this prototype on damaged renders; label from the generator's barline boxes and bar boundaries | 200-600 crops per page, about 10-30 ms |
| Staff-line segmentation | Not for these scans; yes for dense beams, phone photos | Page at 1024 px → per-pixel staff-line mask, fed to the same comb | Small U-Net, 0.3-1 M parameters. Masks rasterised from the generator's line geometry on damaged renders | 0.1-0.4 s per page |
| System and staff region detector | No for quartets; yes for piano braces, orchestra with hidden staves, ossia | Page → system and staff boxes, used to seed and check the geometry | YOLO26-n. Generator boxes, plus AudioLabs v2 real scans | 50-150 ms per page |
| Text and non-music regions | Yes for text, not for layout | Page → text boxes with role (title, tempo, dynamic, instrument name, rehearsal mark, page number) | YOLO26-n. Generator text labels | 50-150 ms per page |

Why the classifier is the right cut. Geometry already proposes every true barline as a candidate on most pages; the misses are decisions, not detections. A classifier sees the same crop a human does and learns the scan's look. The cross-staff vote and the "crosses every gap" rule stay geometric. The real scans can then test it, because their bar counts per system are known. AudioLabs v2 measure boxes give real-scan barline positions for training (mostly piano).

## 7. Hybrid against an end-to-end layout model

| Question | Geometry + small classifier | End-to-end detector (staves, measures as boxes) |
|---|---|---|
| Staff-line rows for the reader | Exact: 0.03 staff spaces at 300 dpi, 0.07 at 1024 px (measured) | Not given; needs an extra keypoint or mask head that must beat 0.1 space (0.7 px) |
| Barline positions | Median 0.03-0.12, p95 0.14-0.38 staff spaces (measured); meets the plan's "within half a space" | Measure boxes transfer badly to new layouts: mAP50-95 0.249 on held-out renders (self-reported in the source paper) |
| Where it is better | Clean and mildly damaged engraving, any number of staves, no training | Odd ink: dense beams on lines, broken lines, strong warps; improves with data |
| Owner correction in the app | Drag a staff (five lines move together), drag, add or delete a barline; cells follow | Drag many cell boxes; cross-staff alignment must be enforced afterwards |
| Runtime | 0.25-0.6 s per page on one core (measured) | About 0.8 s per page on an old CPU for YOLOv8m (self-reported) |

My judgement: build the hybrid first. It already meets the position target and gives the reader its rows. The learned budget goes to the one decision that fails. An end-to-end model is worth adding later as a second opinion: where it disagrees with geometry, the app flags the system.

## 8. Prototype and drawings

- Code: `~/.cache/scorista-agents/layout/geometry/` (the scratch folder; not in the repository). `layout_geo.py` (586 lines, `analyse(gray) -> dict`), `evaluate.py`, `damage.py`, `real_eval.py`, `make_rendered.py`, `draw.py`, `summ.py`, `summ_real.py`, `crops.py`. Frozen copies: `frozen_v1/` (before scans), `frozen_v3/` (reported).
- Drawings: `look/eval_v3/` (8 pages × 7 conditions), `look/eval_v3b/` (7 px), `look/real_v3/` (70 scans and 70 clean renders), crop sheets `look/sheet_dev*.png`.
- Pages and results on `delta`: `/nvmestore/$USER/scratch/layout-geometry/`.
- Run through Slurm on `delta`, one CPU, one job at a time.

## 9. What I could not verify

- Barline positions and line errors on real scans: no position truth exists; only counts were checked.
- Whether MusicXML bars equal printed bars everywhere (pickup bars, bars split at system breaks); Verovio agreed on 70 of 70 pages, which is not independent proof.
- Mac runtime: measured on an EPYC core; the Mac figures in section 6 are estimates.
- Other engravers, piano, orchestra, phone photos: not tested. Two printed editions and two renderers only.
- Tuning: 12 development renders and 3 validation scans were used, so the validation numbers after tuning are slightly optimistic. The frozen numbers are in section 4.
- The classifier sizes and costs in section 6 are my judgement; nothing was trained.

## 10. The first experiment

Train the barline candidate classifier and plug it into the system vote. Render about 2,000 training-split quartet pages with damage at 7-9 px staff spaces, mine candidates with this prototype (0.5 s per page), label them from the generator, train a 0.1 M-parameter CNN, and score bar counts per system on the 70 validation scans and position error on renders. Success: at least 95% of real systems right, on the way to the plan's 98%.

Cost: about 0.5 GPU-hour (or a few CPU-hours), about 2 CPU-hours for rendering and mining, and 3-4 agent-hours.

## Appendix A. Prototype details

- **Staff space and thickness**: vertical run lengths on a low threshold (half of Otsu), because blurred thin lines fall below the Otsu threshold; with the normal threshold, thickness came out as 5 px on blurred pages.
- **Comb**: 13 spacings from 0.85 to 1.15 of the page staff space, score = the weakest of the five teeth; local maxima within 0.6 staff spaces, so a one-line-off candidate survives and linking can choose.
- **Line threshold**: 0.45 × the median darkness measured on the fitted line rows, capped at 0.6 × Otsu.
- **Staff filter**: line coverage at least 0.5, or the comb found it in at least 60% of the best staff's strips; duplicates overlapping by more than half a space are dropped.
- **Barline features per staff**: coverage of the staff height at least 0.85; width at most 1.5 spaces; notehead touching the stroke (density in 0.2 spaces next to it); glyph mass on both sides (0.9 spaces); straightness (row widths stay at the stroke width); solidity (the stroke fills its own width); dots in the two middle spaces (repeat sign); extension above or below the staff.
- **System rule**: accept a cluster when all but one staff show a barline-shaped stroke and pass the context tests, or when the stroke crosses every gap of a system of three or more staves.

## Appendix B. Version history on the validation scans

| Version | Change | Systems right on scans |
|---|---|---|
| v1 (frozen) | After 12 development renders only | 54% |
| v2 | Line rows from measured thickness; dense staves kept; solidity on the unwidened stroke | 61% |
| v3 | Strokes crossing every gap accepted | 83% |
