# Layout pages with print damage: visual inspection

Verdict: labels are right, start the training run.
No box is shifted, scaled or rotated against its ink on any of the 48 images.
There is no new label error that must be fixed first.
The print damage is on average a little heavier than the real pages, and on a few pages much heavier. That is a tuning remark, not a blocker.

Date: 2026-12-05. Inspected: the 40-page sample build `layout_pages_v1_sample40`, pictures in `$HOME/scorista-logs/m1-layout-damage/`.

How to read the marks: "seen" = seen in the named image. "counted" = counted or measured, with the number inspected. "judgement" = my opinion.

Image names: `overlays/NN_...` and `sheets/...` are in `$HOME/scorista-logs/m1-layout-damage/`. `crops/...` are my enlargements in `$HOME/scorista-logs/inspection/layout-damage/crops/`.

Terms, defined once:

- Staff: five parallel lines for one instrument.
- Staff space: the distance between two neighbouring staff lines.
- System: all staves that sound together, joined at the left by a line.
- Bar: one time unit of one staff, between two barlines.
- Barline: a vertical line that divides a staff into bars.
- Repeat barline: a thick and a thin barline with two dots.
- Final barline: a thin and a thick barline at the end of a piece.
- Bracket, brace: the square or curly sign that groups staves at the left.
- Beam: the thick bar that joins the stems of short notes.
- Enclosing box: the smallest upright rectangle around a tilted or bent object.

## Table of findings

| # | Finding | Kind | How often | Example image |
|---|---|---|---|---|
| 1 | Staff boxes sit on the first and fifth line. Offset at the touching corner: median 0 px, 90% between -1.6 and +2.0 px. | label, good | counted: 596 staff boxes on 48 images, 0 shifted | `crops/X_three_staves.png` |
| 2 | Barline boxes contain their line. No drawn line lies beside its box. | label, good | counted: 1,499 barline boxes inside systems, 0 shifted | `crops/25_X_sys1.png` |
| 3 | No box and no dark ink within 3 px of a page border. Smallest margin 36 px. | label, good, but untested case | counted: 48 of 48 images | all overlays |
| 4 | Staff boxes are enclosing boxes, so they are taller than the staff. Old issue (number 4 of `layout-labels.md`). New: it is now on every sample except unwarped ones, also on "clean". Median +3 px (4.25 staff spaces instead of 4.0). On `scan_low` with rotation: median +16 px, up to 8.5 staff spaces. | label definition, old | counted: 396 staff boxes with print geometry, 38 with `scan_low` | `crops/18_X_sys3bar.png` (3 px), `crops/29_A_sysstart.png` (double height) |
| 5 | A barline through several staves is cut into 2 to 4 boxes where a word crosses it. Old issue (number 2). Dashes no longer cut it. | label, old | seen on 3 of 36 training pages (11, 15, 24) | `crops/15_X_dblbar.png`, `crops/small/24_F_text.png` |
| 6 | A repeat barline with dots on both sides is two boxes side by side. One-sided repeat, double and final barlines are one box, dots included. | label, remark | seen on 2 pages (16, validation quartet `sq35524196`) | `crops/16_E_dense.png`, `crops/35_X_sys2start.png` |
| 7 | Verse numbers ("1.", "2.") before the lyrics are labelled as instrument names. | label, small, new | seen on 3 of 9 song pages (31, 34, 35) | `crops/35_X_sys2start.png` |
| 8 | The one-line staff ("Tri") now has a staff box, 4 staff spaces high around one line. It had none before (old issue 5). | label, changed | seen on 3 of 3 views of the one page with such a staff | `overlays/val_inked_full_orchestra_Brahms_Op.98_3_k0_p020.png` |
| 9 | Thin barlines whose ink cannot be seen in the overlay, because two bar-box edges are drawn on top. Erased or only hidden: unknown. | could not judge | counted: 11 of 1,499 | `crops/X_weak_barlines.png` |
| 10 | No staff has lost so much ink that a human would not see a staff. Pale patches erase the lines of one staff over 8 to 12 staff spaces; the staff, bar and barline boxes stay, which is right. | label, good | seen: patches on 5 of 27 inked training pages (01, 05, 12, 24, 33) and on the inked validation views | `crops/33_X_palepatch.png`, `crops/12_D_lowright.png` |
| 11 | One print is far heavier than any real page: staff lines about half a staff space thick, clefs are black blobs, barlines hard to find. | realism, stronger, about 2x | seen on 1 of 27 inked training pages (01); 13 and 24 are heavy but readable | `crops/01_A_sysstart.png`, `crops/small/01_E_dense.png` |
| 12 | Staff lines of the prints are thicker than real: 0.29 against 0.26 staff spaces (+13%). Thickest tenth: 0.39 against 0.31. | realism, slightly stronger | counted: 6 real panels, 6 rendered panels, 27 inked overlays, one method | `crops/sheet3_real.png` against `crops/sheet3_full.png` |
| 13 | Stacked beams fill into one black slab. On the real pages they stay separate. | realism, stronger | seen on 4 of 6 sheets and on most inked overlays | `crops/sheet3_full.png`, `overlays/12_...` |
| 14 | Stroke edges are rougher, staff lines have short gaps and pale stretches. Real lines are even. | realism, stronger | seen on 6 of 6 sheets | `crops/sheet4_full.png` against `crops/sheet4_real.png` |
| 15 | `engraved_inked_low` looks the same as `engraved_inked_full`. Line thickness 0.296 against 0.297. | realism, remark | counted: 6 sheets | `sheets/real9_0.png` |
| 16 | Old text issues are unchanged: empty parentheses with a box, tempo marks without the note sign, text kinds. | label, old | seen: 01 (parentheses), 09 (tempo) | `crops/01_A_sysstart.png`, `crops/small/09_B_sysend.png` |

## What I inspected

- All 36 training overlays and all 12 validation views, opened whole (counted: 48 of 48).
- All 9 sheets (counted: 9 of 9).
- Of the author's 36 zoom files I opened 1. I made my own enlargements instead.
- My enlargements: 6 regions for each of the 48 images (288 files), plus 25 hand-placed crops at 3x to 6x.
- Four or more regions looked at on 20 pages:
  - 5 pages at 800 x 500 px, enlarged 2x: 01, 02, 05, 09, 13.
  - 15 pages as sheets of 4 regions, each 400 x 250 px, enlarged 2x (`crops/four/`): 11, 12, 15, 16, 18, 19, 20, 22, 24, 25, 26, 29, 30, 32, 34.
  - The regions: system start with bracket, right end of the lowest system, the place with most barlines, the place with most text.
- Two measurements over all 48 images, made on the overlay pictures (not on the label files).

## Boxes against ink

### Staff boxes (counted)

Method: I found each staff box by its colour. At 11 places along the staff I fitted the five lines and measured the gap between the box edge and the first and fifth line.

- 596 staff boxes measured.
- On a tilted staff the top gap grows along the staff and the bottom gap shrinks. The sum stays constant. So the box touches the staff at two opposite corners. That is an exact enclosing box.
- Gap at the touching corner: median 0 px, 5% to 95% from -1.6 to +2.0 px. My method is exact to about 1 px.
- 39 boxes fell outside -2 to +3 px. I traced them: two neighbouring staves read as one (20 cases), fits one line off, short staves. I checked 3 by eye and all 3 sit on their lines (seen: `crops/X_three_staves.png`).
- Result: 0 staff boxes shifted, scaled or rotated.

Extra height of the box, by version:

| Version | Staff boxes | Median extra height | Largest box height |
|---|---|---|---|
| clean (with print geometry) | 72 | 3.0 px | about 4.7 staff spaces |
| engraved_inked_full | 222 | 3.0 px | 4.7 staff spaces |
| engraved_inked_low | 102 | 3.3 px | 4.9 staff spaces |
| scan_low (rotation up to 2 degrees) | 38 | 15.6 px | 8.5 staff spaces |

Judgement: this is the old issue 4, not a new error. The target is consistent. Know that the model will learn staff boxes about 6% taller than the staff, and about 50% taller on rotated pages.

### Barline boxes (counted)

Method: for each barline box I counted the rows with dark ink inside the box, and the same just left and right of it.

- Boxes are 8 to 10 px wide for a line of 2 to 3 px.
- 1,499 boxes inside systems could be judged. Ink inside: median 100% of the rows.
- 0 boxes with ink beside the box and none inside.
- 11 boxes show no ink. In all 11 the two bar-box edges cover the middle 2 px (seen: `crops/X_weak_barlines.png`). I cannot tell erased from hidden.
- The barlines at the left and right end of a system are covered by the staff and system box edges. I could not measure them. By eye they are right on all 20 pages I enlarged.
- Slanted barlines on rotated pages get an enclosing box, about 13 px wide (seen: `crops/19_A_sysstart.png`).

### Other classes (seen)

- Bar boxes: tight on the staff lines, first bar includes the clef. After a repeat barline at the start of a system the clef part is not a bar (seen: `crops/35_X_sys2start.png`).
- System boxes: top line of the top staff to bottom line of the bottom staff, on all 48 images.
- Brackets and braces: on their ink (seen: `crops/05_X_brackets.png`, `crops/05_C_lowleft.png`, `crops/00_X_all.png`).
- Text boxes: on their words, also for pale words (seen: `crops/02_D_lowright.png`, `crops/small/30_D_lowright.png`). A pale word that is only a smear keeps its box ("mp" in `crops/15_X_dblbar.png`). Judgement: acceptable.

### Strong warp, borders, lowest system

- Strongest geometry in the sample: `scan_low` pages 19 and 29 and the validation view `val_scan_low_quartet_sq35524196`. All boxes enclose their ink (seen: `crops/19_A_sysstart.png`, `crops/19_D_lowright.png`, `crops/29_A_sysstart.png`, `crops/29_D_lowright.png`).
- Lowest system: checked on 20 pages, no offset (seen, example `crops/12_C_lowleft.png`).
- Page borders: no page in the sample has content near a border after the crop. See "could not judge".

## Barlines at this scale

- Thin barlines are visible in the prints as lines of 2 to 3 px (seen: all 9 sheets, rendered panels).
- In the clean version they are grey lines of 1 to 2 px, still visible (seen: `sheets/real9_0.png`, clean panel).
- On page 01 the barlines sink into the merged staff lines (seen: `crops/small/01_F_text.png`). Judgement: a human finds them only by the gap in the notes.
- Final barline: one box (seen: `crops/00_X_all.png`). Double barline with time change: one box (seen: `crops/05_B_sysend.png`). Repeat barline: one box with dots (seen: `crops/35_X_sys2start.png`). Two-sided repeat: two boxes (finding 6).

## Versions

- clean: not broken. Lines thinner than real (0.21 to 0.22 against 0.26 staff spaces).
- engraved_inked_full: not broken as a version. One page of 20 is too heavy (01).
- engraved_inked_low: not broken. It differs from "full" only by a small contrast change. Judgement: the name promises a weaker version that does not exist at this scale.
- scan_low: not broken. Grey paper, specks, rotation. Boxes follow.
- Validation views: `val_inked_full` and `val_inked_low` of a page share their geometry and differ in the print. In `val_inked_low_orchestra_Brahms` the clefs are black blobs (seen in that overlay). The same view has pale staves (seen: `crops/X_val_pale_and_heavy.png`).

## Realism against the real pages

| Property | Render against real | By how much | Image |
|---|---|---|---|
| Darkness of the page | like | ink share 0.185 against 0.181 (counted, 9 sheets) | `sheets/real9_0.png` |
| Staff line thickness | slightly stronger | +13% on average; about 2x on page 01 (judgement) | `crops/sheet3_full.png`, `crops/01_A_sysstart.png` |
| Edge roughness | stronger | real edges are smooth at this scale; the render has bumps and gaps on every line (judgement) | `crops/sheet4_full.png` |
| Pale patches | stronger | none on the 6 real panels; on 5 of 27 inked training pages a patch erases 8 to 12 staff spaces of one staff | `crops/33_X_palepatch.png` |
| Black slabs in beams | stronger | real beams stay separate; rendered double beams are one block (known open point) | `crops/sheet3_real.png`, `crops/sheet3_full.png` |
| Text | like to slightly weaker legibility | bold words fill in ("Moderato" on page 34), italic words lose strokes ("cresc." on 06, 11) | `crops/four/34_ADEF.png`, `crops/11_E_dense.png` |
| Clean version | weaker | lines 20% thinner than real, no roughness | `sheets/real9_1.png` |

Judgement: the mix is 70% heavy print, 20% clean, 10% scan. The real pages lie between "clean" and "print". Nothing in between is in the mix.

## Label errors and realism remarks, separated

Label errors that must be fixed before the run: none found.

Label issues that are old and still there (fix when convenient):

1. Barlines cut into pieces by a crossing word (`crops/15_X_dblbar.png`, system 2, both barlines; `crops/small/24_F_text.png`, third barline; `crops/four/11_ADEF.png`, first tile).
2. Verse numbers labelled as instrument names (`crops/35_X_sys2start.png`).
3. Two-sided repeat barline as two boxes (`crops/16_E_dense.png`, lower right).

Realism remarks (may tune, most useful first):

1. Cap the ink spread so that no print looks like page 01 (`crops/01_A_sysstart.png`).
2. Make `engraved_inked_low` really weaker, or add a light print, so the mix has a step between clean and heavy.
3. Make pale patches smaller or rarer (`crops/33_X_palepatch.png`).
4. Beam spacing: known open point (`crops/sheet3_full.png`).

## What I could not judge

- Boxes at page borders after the crop. No page in this sample has content within 36 px of a border.
- Whether 11 thin barlines are erased or only hidden under the overlay (`crops/X_weak_barlines.png`).
- Barlines at the two ends of each system by measurement. The overlay covers them. I judged them by eye only.
- The 25% rule itself. The sample has 1 dropped label in about 24,000 (the builder's number, not checked by me). I saw no box that should have been dropped.
- Rare layouts. 36 training pages and 4 validation pages, one random draw of version and geometry each.
- Label files and class ids. I read colours in pictures. Two box colours are close (instrument name and staff), so finding 7 rests on the thin line width.
- Whether the realism differences hurt the model on real scans. Only a run with the real validation pages can show that.
- My two measurements are my own scripts on the overlay pictures. They are exact to about 1 px and were not cross-checked by a second person.

## Recheck of findings 5, 6 and 7

The same 40 pages were rendered again with the settings of the finished training set.
The comparison used its clean images and label files.

On three quartet pages, 15 barline boxes became six. The overlays show a line across
“largamente” on page 53 of sq11738245, a repeat start interrupted twice by “scherzando”
on page 1 of sq26052745, and four pieces at “poco animato e cresc.” on page 11 of
sq8944152. Each corrected box spans the joined staves. Rows with independent barlines
keep separate boxes. The generator keeps the gaps in its record of the printed ink.

Seven instrument labels on three song pages became lyric labels. The MEI puts each number
in a label inside a verse on the sung note. That parent determines the role, even if an
instrument has the same printed name. The overlays show numbers 2 through 4 on page 3
of lc6079502 and numbers 1 and 2 in two renderings of page 1 of lc6605890.

The stored labels settle finding 6. Page 4 of sq27571393 and page 5 of sq35524196 each
already have one barline box around all three strokes and both columns of dots. The
generator records both as `repeat_both`. Neither page needed a label change. A rendered
test also checks a two-sided repeat interrupted by a word between joined staves.
