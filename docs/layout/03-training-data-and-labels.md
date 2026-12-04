# Layout model: training data and labels

Study `data`, 2026-12-04. Part 3 of the six-part layout study.

**Conclusion.** No real ensemble page with layout boxes exists on disk. The generator is the only source of exact labels for quartet and orchestral layouts. Real sets give low-resolution piano boxes (AudioLabs), staff boxes on renders (DeepScoresV2), and counts (LEGATO, OLiMPiC).

**Recommendation.** Pose layout so that its labels survive scan damage exactly: staff-line polylines (or oriented boxes) plus barline x positions per system, from which boxes and the grid of cells follow. Axis-aligned boxes are fine as a first baseline, but a 1° skew already makes a staff box up to twice as tall.

**Before any training, the generator needs four fixes** (about 250 lines in total): fit orchestral systems on the page; barlines drawn through the staff group, as in real quartet editions; one label per barline segment; and a damage step that moves the labels with the pixels. Use the 70 validation pages as a count test (systems, staves and bars per system are known exactly), not as training data.

---

## 1. What each source gives

Terms used here:
- **System**: all staves played together, read left to right.
- **Staff**: five horizontal lines.
- **Staff space**: the distance between two neighbouring staff lines.
- **Bar** (measure): the stretch between two barlines.
- **Barline**: a vertical line that ends a bar.
- **Brace** `{` and **bracket** `[`: they group staves at the system's left edge.
- **Grand staff**: two staves joined by a brace, as for piano.

| Entity | AudioLabs v2 (real scans) | DeepScoresV2 dense (renders) | OLiMPiC (real scans) | Our generator (renders) |
|---|---|---|---|---|
| System | derivable by grouping staves (5,377 systems) | no | piano grand staff only; the voice staff is left out | exact: line box and full-ink box |
| Staff as a box | yes, 11,143; about 2 px above the top line and 1 px below the bottom line | yes, 18,360; top line to bottom line, but 32–37 % of pages have staves without a box | no | exact, per bar |
| Staff as 5 line positions | no (a pixel fit worked on 93 % of the staves sampled) | interpolate from the box, plus a staff-line pixel mask | no | exact, per bar |
| Bar | system bars (24,186) and staff bars (50,064 unique), ±1–2 px | no | count per system only (from MusicXML) | exact |
| Barline | implied by bar edges: 89 % within 2 px of the ink | no box class (mask only, see §A2) | no | one box per bar per system (segments merged) |
| Brace or bracket | no | brace only (3,604) | no | yes (`grpSym`), including nested groups |
| Text block | no | no | no | yes, by role class |
| Part or instrument name | no | no | no | yes (`label`, `labelAbbr`) |
| Pages | 919 with boxes | 1,714 | 790 with boxes | unlimited (0.91 s per page per core) |

All numbers were measured in this study from the data on disk, unless the text says otherwise. Sample sizes are given in the appendix.

## 2. Findings that change the plan

1. **Our real test domain has no box labels anywhere.**
   - AudioLabs is 90 % one Wagner edition, and 93 % of its systems have 2 staves.
   - Its pages are about 600 px wide, with a 5 px staff space (median over 1,383 staves).
   - OLiMPiC boxes only the piano and leaves the voice staff unlabelled on the same page.
   - So the quartet layout must be learned from renders and checked on real pages by counts.
2. **Generator barlines do not look like real quartet barlines.**
   - Verovio draws a quartet barline as four separate segments, one per staff. I measured 0 % ink in all 36 gaps between staves (12 barlines).
   - The Dvořák validation scan draws them through the whole bracket group (checked by eye on one page).
   - In MEI (the score format Verovio renders from), the attribute `staffGrp@bar.thru` controls this. Changing it is about 15 lines.
3. **Orchestral pages overflow.**
   - On A4 at the generator's default scale, a 20-staff system ends at y = 4,464 px on a 3,507 px page. A 24-staff system ends at 5,307 px.
   - The labels then fall off the image.
   - The same pages also leave 4 to 14 text elements unmeasured, so the bundle exporter refuses them.
4. **The generator merges what the layout model needs to separate.**
   - A barline's segments become one box from the top staff to the bottom staff.
   - The whole title block becomes one box.
   - The system's full-ink box is computed but not exported.
5. **Hidden empty staves come only from the score.**
   - A condensed score hides staves that rest for a whole system.
   - Verovio's `condense: auto` hid nothing on 16 pages of two symphonies.
   - Staves that the score itself marks as hidden are dropped correctly (Bruckner, page 2: systems of 6 and 7 of 24 staves).
   - Only 17 of the 1,754 OpenScore scores encode hidden staves.
6. **Notation size differs from the real pages.**
   - The generator puts 117 staff spaces across the page width.
   - The LEGATO quartet scans have about 146 (128 to 171).
   - Variety in Verovio's `scale` must cover that range.

## 3. The generator as a source of layout labels

Checked by rendering 16 pages and opening every overlay:
- a quartet (Brahms Op. 51/1) in three settings;
- two orchestral movements (Brahms Symphony 1/ii with 20 staves; Bruckner 5/ii with 24 staves);
- a song with piano (Schumann, *Mondnacht*).

| Entity | Returned today? | Evidence | Work to add |
|---|---|---|---|
| Staff line positions per bar | yes, exact | line centres within 1 px of the ink (5 lines checked numerically); red overlay on every staff of the 16 pages | none |
| Bar boxes | yes | the line extents of neighbouring bars meet with a 0.0 px gap on all pages | none |
| System, line extent | yes (exported) | yellow box on every system | none |
| System including all ink | computed (`systems[i]["ink"]`), not exported | it reaches 21–340 px further left (bracket and names) and 29–127 px further up or down | about 5 lines |
| Staff as one polyline across the system | no | each bar is a separate staff piece | about 20 lines (join pieces by staff number) |
| Barline | one `barline` label per bar per system | centre 1.54 px left of the bar's right end on all 120 barlines; the box spans all staves | segments per staff and which gaps they cross: about 30 lines |
| A bar's left and right barline | right end = barline; left end = previous barline or the system's start line | consistent on 16 pages | explicit left and right x per cell: about 10 lines |
| Braces and brackets | yes (`other:grpSym`), one per group | Bruckner: 10 nested groups on page 1 | none |
| Text by role | yes: `label`, `labelAbbr`, `tempo`, `dir`, `dynam`, `syl`, `mNum`, `reh`, `pgHead` | orange boxes sit on the ink | split the title block per text line: about 15 lines |
| Instrument name tied to its staff | role yes; staff link no (`cell` is null) | names line up with their staves by y | about 20 lines |
| Multi-bar rest (one drawn bar that stands for several bars) | drawn as one bar; the bar count is not recorded | 0 in the 70 validation pages; 6 of 1,754 OpenScore scores have one | record the count: about 15 lines; create them from rests: about 80 lines |
| Hidden empty staves | only when the score encodes them | see finding 5 | about 100 lines of MEI rewriting (not verified that Verovio accepts it) |
| Barline through the staff group | no | finding 2 | about 15 lines |
| Orchestral page fit | no | finding 3 | about 20 lines (choose `scale` so the tallest system fits) |
| Page numbers, plate numbers, footers | off (`footer: none`) | none drawn | 1 option, plus about 10 lines for role labels |

Two more defects:
- Some text is left unlabelled, and the cause on fitting pages is not found (2 and 4 elements on the two quartet pages with encoded breaks).
- The system-divider mark between orchestral systems has no label (2 shapes on the Bruckner page).

The red annotation lyrics of the Orchestra corpus appear as `syl` text and must be removed first, as the manifest already says.

## 4. Layout variety

### 4.1 Verovio options that change the layout

| Option | Default | Realistic range | Why |
|---|---|---|---|
| `scale` together with `pageWidth`, `pageHeight` | 100, 2100 × 2970 | about 100 to 180 staff spaces per page width; page aspect 1.29 to 1.45 | real pages: LEGATO about 146, AudioLabs about 120 |
| `pageMargin*` | 50 | 0 to 500 (option bounds); real margins are about 3–12 % of the width (judgement) | — |
| `spacingStaff` / `spacingSystem` | 12 / 4 | 4–20 / 3–10 | ranges from a published generator (self-reported) |
| `justifyVertically` | off | on for most pages | real engraved pages are filled; the first quartet render left about 20 % of the page empty |
| `breaks` | auto | auto or encoded | encoded marks exist in 196/196 quartets, 112/1,462 songs and 17/96 orchestral scores |
| `systemMaxPerPage` | 0 | 1–6 | the validation pages have 4 systems each |
| `font` | Leipzig | 5 fonts | — |
| `staffLineWidth`, `barLineWidth`, `bracketThickness` | 0.15, 0.3, 1.0 | option bounds | — |
| Instrument names | from the score | full, abbreviated or none | 68 of the 70 validation pages print no names |
| Staff count and grouping | from the score | — | see §4.2 |
| Barline through the group | per staff | both | finding 2 |
| Hidden staves | from the score | — | finding 5 |

### 4.2 How many distinct layouts the 1,754 scores give

The table counts distinct configurations of staff count, staves per part and group symbols:

| Corpus | Scores | Distinct configurations | Most common |
|---|---|---|---|
| Lieder | 1,462 | 27 | voice + piano, 3 staves (1,324 scores) |
| String quartets | 196 | 3 | 4 staves with a bracket (194) |
| Orchestra | 96 full scores (plus 96 one-staff melody extracts) | 51 | 18 staves (17 scores); range 3 to 44 staves |

About 80 structural layouts exist. Two of them make up 87 % of the scores.

Fonts, sizes, spacing and breaks multiply the page appearance without limit. They do not add structures. Orchestral variety (15 to 44 staves, nested groups, hidden staves) rests on 96 movements from about 25 works.

### 4.3 Scan damage a layout model must see, and how labels stay exact

Rule for every damage below: apply one geometric map to the image and to label points (staff-line points, barline endpoints, box corners) or masks. Then derive boxes from the moved points. `research/04` found that Augraphy's spatial augmentations carry boxes only "under certain criteria", and that ocrodeg carries none. So the map must be ours.

| Damage | Kind | Exact under the map? | Note |
|---|---|---|---|
| Skew 0–3° | affine | polylines, oriented boxes and masks: yes. Axis-aligned boxes: they grow | 1° over a 2,400 px staff moves it 42 px vertically. An 85 px staff box becomes about 127 px tall and overlaps its neighbours |
| Page curvature near the binding | smooth warp | polylines (densely sampled) and masks: yes. Boxes: only loose | the main reason to prefer lines over boxes |
| Perspective (photos, later) | homography | points: yes | — |
| Cropped margins, partial staves | crop | yes, with a rule for cut staves (label them or ignore them) | the rule must be fixed once |
| Two pages on one scan | two renders side by side | yes (translation) | add a gutter shadow |
| Low resolution (5–8 px per staff space) | resample | yes, in float coordinates | 1 px staff lines: masks need anti-aliased or area labels |
| Bleed-through, show-through | pixels only | yes; a mirrored ghost page carries no labels | teaches the model to ignore ghost staves |
| Handwritten marks (bowings, circled bars, fingerings) | pixels only | yes | stroke source needed; MUSCIMA++ licence not checked |
| Ink loss, broken lines, binarisation, JPEG | pixels only | yes | — |

## 5. Real pages with weak labels

**What is known exactly from the MusicXML of the 70 validation pages** (Haydn Op. 76/2: 26 pages; Dvořák Op. 51: 44 pages):
- 4 systems on every page (3 `new-system` marks per page);
- 4 staves per system, with no hidden staves;
- bars per system from 2 to 11: 1,584 bars in 280 systems;
- 0 multi-bar rests;
- 20 repeats, 20 endings, and 18 bars split for a repeat or a pickup (MusicXML `implicit`).

I checked one page by eye: the scan's system breaks and bar counts per system match the render (5, 6, 7 and 8 bars).

**OLiMPiC adds:**
- 2,931 piano systems whose bar count is known (1 to 11, median 4);
- a system box for each of them, on 780 pages.

**LEGATO Lieder adds** 64 pages with piano counts. The voice staff on them is masked white.

**What counts allow:**
- *A test that needs no boxes.* Per page and per system, the exact-match rate of the numbers of systems, staves and bars. It is cheap and objective, and it catches merged or split systems and missed barlines.
- *A filter for self-training.* Keep a real page's predicted layout as a training label only if every count matches and geometric checks pass: five evenly spaced lines per staff, and barlines at the same x in every staff (within 0.5 staff space). Then fine-tune. Matching counts are necessary, not sufficient.
- *A training loss, only for heatmap or mask formulations.* For example, the integral of a barline heatmap along a system should equal its bar count. A box detector has no differentiable count. I would not rely on this: it is untested.

**What counts do not allow:**
- No coordinates, so no box regression on these pages.
- Errors that keep the count are invisible. An example is a bar boundary placed on a stem next to the true barline. Another is one bar split while its neighbour is merged.
- Only two editions (two engraving styles), with no hidden staves and no multi-bar rests, are covered.
- The `implicit` bars (18) are where MusicXML bars and drawn bars may differ. The count check must allow for them.
- Text boxes and roles: none. The MusicXML holds the strings, but not where they are.
- Re-rendering the MusicXML does not transfer boxes. Horizontal spacing inside a system differs between engravers.

**Recommendation:** use the 70 pages as the layout validation set, scored by counts. Add box-level ground truth for 20 of them by correcting predicted layouts in the review app.

## 6. Label formats per formulation

Formulation (a) is boxes for systems, staves and bars. Formulation (b) is oriented boxes. Formulation (c) is staff-line polylines or endpoints. Formulation (d) is per-pixel masks for staff lines, barlines and text. Formulation (e) is a grid of rows (staves) and columns (bars), as in table-structure recognition.

| Formulation | Label format | Generator today | Real sets today | Conversion effort |
|---|---|---|---|---|
| (a) | YOLO or COCO boxes: system (line or ink), staff per system, bar column, cell | data present; writer missing | AudioLabs: staves, staff bars and system bars, after dedup. DeepScoresV2: staves on 1,145 complete pages. OLiMPiC: grand staff only | generator about 60 lines; AudioLabs about 50; DeepScoresV2 about 40; OLiMPiC about 30, but its voice staves are unlabelled ink |
| (b) | 4 corners per box (Ultralytics OBB) | yes, once the damage step moves the corners | axis-aligned only; an angle would need a staff-line fit | about 30 lines in the damage step; about 80 for an angle on real sets |
| (c) | per staff: 5 lines × K points, or endpoints plus spacing (keypoints with a fixed K fit Ultralytics pose) | yes per bar; joining across the system about 20 lines | DeepScoresV2: from the box plus the mask. AudioLabs: pixel fit, 93 % success | generator about 25 lines plus point warping; real sets 20–80 lines, weak |
| (d) | one PNG per class (staff line, barline, bracket or brace, text) | no; render class-filtered copies of the SVG | DeepScoresV2: staff-line mask yes, barline partial, text no | about 80 lines; 3–4 extra rasterisations per page (cost not measured) |
| (e) | per system: row y-intervals, column x-boundaries, cells, rare spanning cells (multi-bar rest) | data present (bars meet with no gap; rows are staves) | AudioLabs: rows = staves, columns = system bars, ±2 px | generator about 40 lines; AudioLabs about 60 |

My judgement: (c) and (e) carry the information the pipeline needs, the five line positions and the barline x. Both stay exact under every geometric damage in §4.3.

(a) is the fastest baseline, because YOLO26 trains on it today. Its boxes are a lossy summary of (c) and (e). Boxes from the generator are derived from points, so one exporter can write all five formats.

## 7. Proposed fixed split for layout

The project splits by work. Movements of one work stay in one split.

| Source | Train | Validation | Sealed test |
|---|---|---|---|
| LEGATO quartet scans | 0 | 70 pages (Haydn 26, Dvořák 44), counts plus about 20 hand-corrected | 182 pages, 5 works, scored once |
| OpenScore quartets (renders) | 169 scores | 10 scores, plus the 2 validation works | 10 scores, plus the 5 sealed works |
| OpenScore orchestra (renders) | about 86 movements | 1 symphony (about 4–5 movements) | 1 symphony |
| OpenScore Lieder (renders) | about 1,260 | 100 scores | 100 scores |
| AudioLabs v2 | Wagner A–D and Chorissimo: 834 pages with boxes | Schubert D 911 and Beethoven: 85 pages (other editions) | — |
| OLiMPiC | dev: 374 pages | test: 406 pages | — |
| LEGATO Lieder | 0 | 64 pages (counts) | — |
| DeepScoresV2 | re-split by source piece (its own test split leaks: 197 of 209 test pieces are also in train); optional auxiliary staff boxes | by piece | — |

Notes:
- **Exclusions.** All 7 LEGATO quartet works stay out of training renders. The Lieder scores behind the 9 LEGATO Lieder files also stay out. All 6 overlapping OLiMPiC PDFs are in OLiMPiC test, so that part is consistent already.
- **Render volume.** Render pages per epoch are set by the seed list, not by a fixed count. One pass over the quartet training scores is about 8,000 pages (the manifest's 8,249 pages for 195 scores, scaled). Lieder and orchestra page totals were not measured; I estimate about 3,700 and 2,900.
- **Licence.** The 80 Carus pages of AudioLabs (Schubert and Chorissimo) carry a narrower reuse note. That is fine for personal use.

## 8. What I could not verify

- The "4 px inset" of AudioLabs system bars. Against the stave boxes, the inset is 2 px at the median (top) and 4 px at the 95th percentile. Against the fitted staff lines, the box top sits 1 px above the line at the median. I could not reproduce a 4 px median.
- The class name behind value 3 in the DeepScoresV2 semantic masks, which marks barline pixels inside staves. I checked one page only.
- Why some text is unmeasured on quartet pages that fit, and why `condense: auto` hides nothing.
- Whether Verovio accepts MEI rewrites for hidden staves and for barlines through the group.
- Total page counts for Lieder and orchestra renders. The cost of mask rendering.
- How the barlines of the five sealed works are drawn (not opened, by the rule).
- The MUSCIMA++ licence for handwritten marks.

## 9. First experiment

Build the generator layout exporter and run a count test on real pages:
1. Write the exporter (systems, staff polylines, barline segments, text roles) with the four fixes and a point-carrying damage step (skew, curvature, crop, resolution, bleed-through).
2. Render 3,000 pages at 128–171 staff spaces per width: quartets 50 %, orchestra 20 %, Lieder 30 %.
3. Train YOLO26s on boxes derived from these labels.
4. Score system, staff and bar count exact-match on the 70 validation pages, and boxes on AudioLabs validation.

This tests label quality and domain gap at once, before choosing a formulation.

Cost: about 2 GPU-hours on one RTX 6000 Ada, about 1 CPU-hour of rendering, and about 6 agent-hours (about 400 lines plus tests and overlay checks).

---

## Appendix

### A1. AudioLabs v2

- **Pages.** 940 pages: Wagner 843 (WWV 86A 147, B 214, C 237, D 245), Schubert D 911 68, Beethoven 17, Chorissimo 12. 21 Wagner pages carry no boxes (title and front matter).
- **Page size.** Width 593–792 px (median 598).
- **Staff space.** Pixel fit on 111 sampled pages (3 per work folder): median 5.0 px (5th to 95th percentile 4.5–6.5). 99 of 1,482 staves gave no clean five-line fit.
- **Staves per system.** 5,377 systems: 1 staff 4, 2 staves 5,010, 3 staves 338, 4 staves 20, 5 staves 5. The 3-staff systems are Schubert voice and piano; all Wagner systems are 2-staff piano reductions.
- **Stave boxes against the fitted lines (1,383 staves).** Top: 2 px above the line (median; 5th to 95th percentile 4 to 1 px). Bottom: 1 px below (0 to 4 px).
- **System bars against the stave boxes (all 24,186).** Top inset: median 2 px (95th percentile 4, maximum 9). Bottom inset: median 1 px (95th percentile 4, maximum 11). About 1 % stick out by up to 12–13 px.
- **System bars against the fitted lines (2,505 on the sampled pages).** Top: median −1 px. Bottom: median 0 px (interquartile range −1 to 1). The tails come from failed fits.
- **Barlines.** The darkest column near the shared bar edge (866 edges): median +1 px, 5th to 95th percentile 0.5–3 px; 89 % within 2 px.
- **Duplicates.** 587 staff-bar boxes have duplicate geometry on 10 pages (Chorissimo 079, 081, 105 and Schubert D 911-01). The CSV indices differ, so dedupe by geometry.
- The CSVs use `SystemIndex` for staves but `SystemRowIndex` for system bars. Join them by overlap, not by index.
- Overlays of three Beethoven pages were checked by eye.

### A2. DeepScoresV2 dense

- **Pages.** 1,714 (1,362 train, 352 test); 1,281 of them are 1,960 × 2,772 px.
- **Staff boxes.** 14,496 train and 3,864 test, one per staff per system across its whole width, 67 px tall (staff space 16.75 px).
- **Completeness test:** every clef centre must lie inside a staff box. Pages that pass: train 922 (68 %), test 223 (63 %). Pages with no staff box: 18 and 6. Zero-height boxes: 33 and 15. Clefs outside any box: 1,608 of 16,686 and 480 of 4,494.
- **Layout classes.** `brace` 2,879 and 725. There is no barline, bracket, system or text class. Text, the "Pno." labels, bar numbers and "8va" are unlabelled, as seen on one overlay.
- **Semantic mask** (one page, checked by eye and by pixel values):
  - Staff lines are value 165.
  - Barline pixels inside staves are value 3. Between staves, and on the system's start line, they are 0.
  - Text is 0.

### A3. OLiMPiC

- **Boxes.** 121 YAML files with 2,961 system boxes on 790 pages. Systems per page: 3 on 233 pages, 4 on 499, 5 on 50.
- **What a box covers.** The piano grand staff from its top line to its bottom line, without the brace and without the voice staff. Four pages were drawn and two were opened.
- **Bars.** The released per-system MusicXML gives 1 to 11 bars (median 4), all of 1 part with 2 staves.
- **Page width.** 705–5,885 px (median 3,328).
- **Splits.** Dev: 374 pages from 74 PDFs. Test: 406 pages from 46 PDFs. No PDF is in both.

### A4. LEGATO pages

- **Quartets** (validation pages only; the 182 sealed pages were not opened):
  - 70 pages with 4 parts, 1,024 px wide;
  - 4 systems per page, 1,584 bars;
  - names printed (per the MusicXML) on 2 pages;
  - 780 `words` directions.
- **Lieder:** 64 pages with 1 part (the piano), 5–38 bars per page and 3–5 systems per page.

### A5. Generator checks

- **Rendered.** 16 pages in 7 settings: quartet in default, varied and encoded breaks; orchestra in default and `condense: auto`; Bruckner; song.
- **Timing.** 0.91 s per page for render, labels and rasterising (10 quartet pages, one core).
- **Overlays.** I opened the overlays of the quartet (pages 1 and 2, varied), Bruckner page 2, Brahms orchestra page 1 and the song page 1. I also opened a zoomed crop of the quartet's left edge and a song barline.

### A6. Method

- Everything ran as `delta` CPU jobs, at most one at a time, with 2 CPUs and at most 24 GB.
- The scripts and outputs are in this study's scratch folder, outside the repository.
- The sealed quartet works were filtered out by `works.tsv` before any file was opened.
