# 05 - How to pose the layout task, and how to score it

Date: 2026-12-04. Part of the layout model study. This report covers what the layout stage must output and how every candidate is scored. It does not pick a network.

## Conclusion

Pose layout as a grid per system, not as a bag of boxes. The output is: staves as centre curves with a line spacing, and bar separators shared by all staves of a system. Build it first as a staged pipeline: a detector finds systems and staves coarsely, a fit gives the staff-line rows, and barlines are found afterwards in straightened staff strips, with a vote across the staves of the system. Boxes from a detector cannot give the line rows: the accuracy the reader needs equals a box overlap (IoU) of 0.95 or more, and box mAP barely sees that range. The one thing to settle by experiment is where barlines are found: on the page at 7 px per staff space, or in the straightened strip at 20 px.

Terms, one line each. A staff is a set of five parallel lines. A staff space (ss) is the distance between two neighbouring lines; real test pages have about 7 px per staff space. A system is a group of staves played at the same time. A barline is a vertical line that ends a bar. A cell is one staff in one bar. The reader is the symbol detector that runs after layout.

## The proposed output, in one picture

```
page
 ├─ text boxes            plain boxes with a coarse role          tolerance about 1 ss
 └─ systems, top to bottom
     ├─ group marks       brace or bracket, with the staves it spans
     ├─ staves, top to bottom      (the rows of the grid)
     │    centre curve  y(x) at a few knots      → skew and page curvature
     │    spacing       s (one number, or per knot) → staves of different size
     │    extent        x_start, x_end           → a short extra staff
     └─ separators, left to right  (the column borders of the grid)
          position      x on every staff it crosses
          ink span      first staff to last staff where ink is drawn
          kind          single, double, final, repeat

 cell (i, j) = staff i between separator j and separator j+1     ← derived, never predicted
 five line rows of staff i at x = y(x) + (k − 2)·s,  k = 0..4     ← derived
```

Every item is one object with a few numbers. The app can draw each one and let the owner drag it. Dragging one separator moves the border of every cell in that bar column.

## 1. What the later stages need, and how accurate it must be

| Output | Who needs it | Required accuracy | Basis |
|---|---|---|---|
| Staff-line rows | reader input, measured note position | 95% of samples within 0.10 ss (0.7 px); never beyond 0.25 ss (1.75 px) | derived below |
| Staff spacing | same, for notes far from the staff | within 2% (0.56 px on a 28 px staff) | derived below |
| Separator position | cell cutting, symbol ownership | 95% within 0.5 ss (3.5 px) | measured on 3 pages, below |
| Separator and staff count | assembly, stitching, bar numbering | at most 3 errors per 1,000 barlines; staff count exact | derived from the plan's target |
| Row order, group marks, text boxes | mapping rows to instruments | exact order; boxes within about 1 ss | judgement |

### Vertical: the staff-line rows

A note's staff position is an integer that counts half staff spaces from the middle line. The pipeline gets it twice: the reader predicts it as a class, and the code measures it from the notehead centre and the line rows (`geometric_position` in `src/scorista/generator/staffpos.py`). The measured value is rounded. It changes by one step when the line rows are off by more than a quarter staff space. That is 1.75 px on the real pages.

The budget is shared with the reader's own error in the notehead centre. If both errors are normal and the total standard deviation is 0.097 ss, 1% of notes flip; at 0.076 ss, 0.1% flip. I propose a line-row target of 0.05 ss standard deviation, which is 0.10 ss at the 95th percentile. That leaves the reader 0.08 ss (1.7 px in its 20 px strips) for a 1% flip rate. The split between the two is my judgement; the reader's centre error on real scans is not measured.

Measured here, on the sample bundle (three rendered pages of one quartet, 676 noteheads): rendered notehead centres sit within 0.02 steps of the ideal position. So on renders the ink adds nothing to the budget. Real engraving is less exact; not measured.

Three consequences follow by arithmetic.

- Spacing. A relative error e in the staff spacing moves a note that is p steps from the middle line by p·e steps. A note on the third extra line above the staff has p = 10. A 5% spacing error flips it. A 2% target keeps it at 0.2 steps.
- Skew. An upright box around a whole staff describes the lines as horizontal. A staff is about 128 ss wide (900 px at 7 px). At the ends, the row error passes 0.10 ss at a page rotation of 0.09 degrees, and 0.25 ss at 0.22 degrees. For one cell of 21 ss (median in the sample) the limits are 0.55 and 1.4 degrees. The skew of the real scans is not known to me.
- Box overlap. Shift a staff box that is 4 ss tall by d. The overlap is (4 − d)/(4 + d). For d = 0.10 ss it is 0.951; for d = 0.25 ss it is 0.882. The usual mAP50-95 averages thresholds from 0.50 to 0.95. Almost all of that range accepts boxes that flip notes.

The class route is more forgiving. The reader sees the real lines in its crop, so a small offset of the crop should not change the class. This is my expectation, not a measurement. Layout accuracy matters most for the measured route and for the flag that fires when the two routes disagree.

### Horizontal: the separators

Measured on the same sample (2,112 symbols that belong to a cell, 216 cells, one score, one font, generator output at 21 px per staff space):

| Distance from symbol centre to nearest cell border | Share of symbols |
|---|---|
| under 0.5 ss | 0 |
| under 0.75 ss | 0.09% |
| under 1.0 ss | 0.24% |
| under 1.5 ss | 4.5% |

So a separator error up to 0.5 ss moved no symbol into the neighbour cell in this sample. An error of 1.5 ss moves a few percent. The plan's target of half a staff space is right. The nearest ink is closer than the nearest centre: 0.25 ss for the short extra lines of high and low notes, 0.45 ss for noteheads. So a crop must keep at least 1 ss of horizontal margin, and ownership must go by symbol centre. Caveat: one renderer and one score. Old engravings pack symbols tighter.

Position errors are the mild case. A missed barline merges two bars, and a false one splits a bar. Either one shifts the bar numbering for the rest of the system. The plan asks for the right bar count on 98% of systems. The sample has 4 to 6 bars per system. With 6 barlines per system and independent errors, each barline must be right 99.7% of the time. Independence is an assumption.

### Identity across systems

Stitching carries clef and key along one instrument from system to system. It needs the staves of each system in order, the count, the group marks and the names printed at the left. A missed or extra staff shifts every row below it. Which row is which instrument is then decided from clefs, names and counts; that is a stitching decision, and layout only supplies its inputs. A system that hides resting instruments has fewer rows; the grid allows a different row count per system.

### The app

The owner drags systems, bars and cells. This asks for few objects, each with few numbers, and for errors that stay local: one wrong barline should cost one drag, not eight box edges. A pixel mask cannot be dragged. Sixty independent cell boxes can, but one barline error then shows up in up to eight boxes.

## 2. Ways to pose the task

| Way of posing | Can represent | Line rows at 7 px | Extra work; how errors look | Closest evidence |
|---|---|---|---|---|
| Upright boxes for system, staff, bar | sizes, partial barlines; no skew, no curvature | no: needs IoU above 0.95 | grid must be rebuilt from boxes; one error touches many boxes | bar boxes fall from 0.930 to 0.249 mAP on new layouts [D] |
| Rotated boxes | adds one angle; no curvature | no: angle must be right to 0.09 degrees | same as above | none found for music |
| Staves as curves, barlines as segments, regressed | all geometry; no grid by itself | unproven: neighbours score at loose tolerances | grouping into a grid; errors are single objects | separator regression beat masks, F1 95.2 against 83.8 [T] |
| Pixel masks, then geometry | anything local | plausible after 2 to 3 times upscaling | heaviest; errors are fragments | text baselines F 0.978 and 0.922 with under 50 pages [A] |
| Rows and separators per system | the grid itself; no short extra staff, no skew unless strips are straightened | no, it is a container | least; errors are one drag | exact tables 81% while partial scores read 98% [P] |
| Staged: coarse boxes, line fit, barline step | everything, through the container above | yes if the fit works on real scans | several small steps; errors per stage | Audiveris and homr are built this way [G][H] |
| Transformer that emits the grid | whatever its output grammar has | weakest evidence | none; errors can be regular and wrong | box AP50 82.1 from logical output, 94.8 after a fix [V] |

Letters refer to the source list in the appendix. All numbers from papers are self-reported.

### What the hard notation cases do to each

Six cases decide what the representation must hold. A hidden staff is an instrument that rests and is left out of a system. A multi-bar rest is one cell that stands for several bars; a number is printed over it. An ossia is a short, small extra staff over a few bars. First and second endings are brackets over the staff with a number. A cross-staff beam joins notes on two staves, so stems cross the gap between them. Barlines in large scores are often drawn through one instrument family and broken between families.

- Broken barlines. The bar border still holds for every staff of the system. Only the ink is broken. A separator with an ink span holds both facts. Box and segment formulations see two or three unrelated objects and must merge them later.
- Hidden staves. Each system has its own row list. Every formulation can hold this. None can say which instrument is missing; that needs clefs and names.
- Multi-bar rest. It is one cell for layout. The bar count comes from the printed number, which the reader or the text step reads.
- Ossia. A strict grid has no partial row. The proposed output handles it with a start and end per staff. Rare in quartets.
- Endings. They are symbols over cells, not grid parts. Their short vertical hooks are a hazard for any barline finder.
- Cross-staff beams. Stems that cross the gap look like a barline that connects two staves. Classical finders use exactly that connection as proof of a barline [G]. Mostly a piano problem.

### Notes on the evidence

Table recognition is the nearest solved neighbour. PubTables-1M poses rows and columns as boxes that span the whole table and derives cells from their crossings [P]. With a detection transformer it reports AP 0.912 and a topology score of 0.9845, but only 81.4% of tables fully right. A second detector had a topology score of 0.86 and 10.4% of tables fully right. Partial-credit scores hide grid errors. We must report exact grids.

TSRFormer regresses each separator as 15 points at fixed positions along it, instead of a mask [T]. The authors blame the mask route's "heuristic mask-to-line module, which struggles with some low-quality separator masks". On their own distorted tables the regression reaches F1 95.2 against 83.8. This supports curves over masks under distortion. It does not show sub-pixel accuracy.

Lane detection chooses, for each fixed image row, one of 100 to 150 horizontal bins [U]. Its authors note that a coarse bin "is too large to represent precise location". Its benchmark counts a lane as found when a 30 px wide band overlaps the truth by half. Line-segment detection with a transformer reports accuracy at endpoint distances of 10 and 15, and needed a second, fine decoding stage on high-resolution features [L]. None of these fields scores at our tolerance. That learned curves can reach 0.10 ss is therefore unproven, in either direction.

Text-line detection shows the mask-then-geometry route with little data [A]. A network labels pixels as baseline, separator or other, on images downscaled 2 to 4 times. A clustering step builds the lines. Curved lines score as well as straight ones. For us the resolution runs the other way: lines are one pixel thick, so the page must be upscaled first. Audiveris, the main classical tool, expects about 20 px per staff space and complains at 9 (from `research/09`, not opened by me).

Audiveris builds the grid classically in the staged order [G]: long thin runs become staff lines, lines cluster into staves, peaks in each staff's column sums become barline candidates, and candidates that line up across staves and are joined by ink become system barlines. Its documentation says "some false barlines may persist". homr uses masks, then per-staff spacing and straightening [H]. Neither publishes layout accuracy.

One study of layout for old manuscripts found that mAP did not pick the model with the best transcription [C]. It also found that higher overlap went with lower transcription error. This supports an end-to-end metric next to geometry metrics.

For the grid transformer, the evidence is from tables. Models that emit the logical structure "usually produce less accurate physical structures" [V]. Our own vision-model spike saw a related failure: an evenly spaced grid of barlines instead of the real ones (`research/15`). Whether a trained grid transformer would do the same is my guess.

### Labels

The generator gives exact labels for every formulation: boxes, line rows per bar, barlines, masks. So label cost does not separate the candidates. Two things do. First, damage must warp the labels as curves, not as boxes; a rotated box turned into an upright one is larger than the ink (`research/15` saw this inflate scores). Second, real box labels are coarse. The AudioLabs bar boxes are inset by about 4 px. They can teach and test coarse detection. They cannot teach or test row accuracy.

## 3. Metrics

All distances are in staff spaces of the true staff. Report counts with every rate.

| Metric | Definition | Rendered and damaged | Real pages with MusicXML only |
|---|---|---|---|
| Staff recall and precision | a predicted staff matches when its centre curve is within 1 ss of the truth over 80% of the true length | yes | counts only |
| Line-row error | sample each matched staff every 1 ss; error of each of the five rows; median, 95th percentile, share above 0.25 ss | yes | no |
| Spacing error | relative error of the staff spacing; median and 95th percentile | yes | no |
| Barline precision and recall | one-to-one match along each staff within 0.5 ss, also at 1.0 ss; position error of matches | yes | no |
| Bar count per system | predicted count equals true count | yes | yes |
| Exact grid per system, per page | right number of staves and separators, every separator matched within 0.5 ss, ink spans right | yes | counts only |
| Row identity | share of cells given the right instrument; also share of systems with all rows right | yes | yes, with a caveat |
| Edits per page | fewest add, delete and move actions on staves and separators that turn the prediction into the truth | yes | counts only |
| Symbol ownership | share of true symbols whose centre falls in the wrong predicted cell | yes | no |
| Change in reader accuracy | notes right on type and position per true notehead, true layout minus predicted layout, same reader, same pages | yes | per bar, once assembly exists |
| Line contrast | mean ink on the predicted rows minus mean ink halfway between them, in the straightened strip | yes | yes, no labels needed |
| Box mAP | as published | yes | no |

Notes on the table.

- Real pages. The brief states that each real scan and its clean render share the same system breaks. So the render gives systems per page, staves per system and bars per system for the 70 validation pages. That makes every count metric computable there. Positions are not computable without a mapping from render to scan.
- Row identity caveat. The MusicXML tells which instruments play. It may not tell whether the scan prints an empty staff or hides it.
- Line contrast is my proposal and is untested. A half-space offset should drive it to zero or below. It needs a calibration on renders against the true row error before anyone trusts it.
- The change in reader accuracy is the number that decides. Report notes outside the staff separately, since spacing errors hurt them first.
- Edits per page speaks to the owner directly. It is the count of drags and clicks a page costs.
- Box mAP stays only for the coarse detector and for comparison with published work.
- On damaged renders, score against curves warped with the same transform as the image.

## 4. Recommendation

Build first: the staged pipeline that fills the grid output above.

1. A detector finds systems, staves, group marks and text as plain boxes. Published results say system and staff boxes carry over to new layouts; bar boxes do not [D].
2. A fit inside each staff box gives the centre curve and the spacing. Thousands of line pixels vote for a few numbers, which is how sub-pixel accuracy becomes possible. Another agent measures whether this holds on real scans.
3. Each staff is straightened to the reader's strip format, with the lines on fixed rows at 20 px per staff space. The reader needs this strip anyway.
4. Barlines are found in the strip. Candidates from all staves of a system are merged into separators by a vote. A barline at 20 px per staff space is 2 to 3 px wide and 80 px tall, instead of 1 px by 28 px.
5. Cells are derived. Checks compare the bar count with the vision model's count.

Fallback for the line rows: if the fit fails on faint or broken lines, replace step 2 by a small network on the upscaled staff crop. It regresses the row offsets at fixed columns, in the style of lane detection and TSRFormer. The output format does not change. Fallback for barlines: a page-level detector trained on generated pages, with separators taken from its bar boxes.

Not first: the grid transformer. It has the weakest evidence on precision and no music result. Revisit it once the staged pipeline can label real pages for it.

### The decision for an experiment

The question: are barlines found on the page at 7 px per staff space, or in the straightened strip at 20 px, with a vote across staves?

Arguments point both ways. The page view shows a barline crossing the whole system, which is the strongest cue. But box detectors are poor on thin shapes (`research/06`), and bar boxes carried over badly. The strip view has the resolution, but stems look like barlines, and it sees one staff at a time. The vote should repair single misses, but errors across staves may be correlated. No source compares the two.

Design.

- Part 0, tolerance curves. Take the current reader and its validation strips. Shift the lines by 0 to 0.5 ss, change the spacing by 0 to 5%, tilt by 0 to 1 degree, and record class accuracy and measured-position accuracy. This replaces my derived tolerances with measured ones. About 0.5 GPU-hours.
- Data. About 3,000 quartet pages from the generator, split by work, with no sealed or validation work. Downscale to 7 px per staff space. Add simple damage: rotation up to 1 degree, blur, noise, JPEG. About 1.5 CPU-hours of rendering at the measured 0.56 pages per second.
- Variant "page". One detector on the page with classes system, staff and bar.
- Variant "strip". Staves from true layout, perturbed by the errors from part 0's safe range. One detector on strips with a barline class. A vote across the staves of each system. The converter for the current reader strips never mentions barlines, so this needs strips from our generator.
- Score. Barline precision and recall at 0.5 ss, exact grid per system and per page, edits per page. On the 70 real validation pages: bar count per system against the render of the MusicXML.
- Decide. The variant with more exact grids on damaged renders wins, if the real-page bar counts agree. If they disagree, real pages decide.

Cost: about 6 GPU-hours and about 8 agent-hours in two rounds. The GPU figure assumes about 2 hours per training run. I did not measure it.

## What I could not verify

- The skew and curvature of the real scans. Every skew limit above is arithmetic.
- The reader's tolerance to line offset, spacing error and tilt. Part 0 measures it.
- Symbol distances to barlines in real engravings. My numbers come from three rendered pages of one score in one font.
- Whether errors on neighbouring barlines are independent. The 99.7% figure assumes it.
- Whether any learned curve regression reaches 0.10 ss. No source I opened scores that finely.
- The line contrast metric. It is a proposal.
- The 4 px inset of the AudioLabs boxes in staff spaces. I did not measure the resolution of those pages.
- Whether DeepScoresV2 has a barline class. I checked only the converter, not the data.
- Numbers marked [D] and the Audiveris resolution limit come from `research/09`. I did not open those sources.
- One web search for music layout posed with rotated boxes, key points or curves found nothing. That is weak evidence of absence.

## First experiment

The barline experiment above, starting with part 0. Part 0 alone costs about 0.5 GPU-hours and 2 agent-hours and should run before any layout model is trained. The full experiment costs about 6 GPU-hours and 8 agent-hours.

## Appendix

### A. What I measured, and how

Input: the sample bundle `app/sample/haydn-op64-6` on branch `app/bundle` (three generated pages, 2480 by 3507 px, 21.25 px per staff space, 11 systems, 216 cells, 3,273 symbols of which 2,112 belong to a cell and are not ledger lines). I read the three label files with a short script on the login node. No job was run.

| Class | Count | Smallest centre distance to a cell border (ss) | Smallest ink distance (ss) |
|---|---|---|---|
| notehead | 676 | 0.94 | 0.45 |
| stem | 648 | 0.74 | 0.69 |
| articulation | 212 | 1.33 | 1.17 |
| ledger line | 150 | 0.93 | 0.25 |
| accidental | 105 | 1.30 | 0.96 |
| rest | 101 | 1.49 | 0.98 |
| clef | 44 | 1.91 | 0.65 |

Cell width: 12.9 to 40.1 ss, median 21.2. Bars per system: 4 to 6. Notehead centre against ideal position: median 0.005 steps, largest 0.020 steps (676 noteheads). The cell border is the end of the staff lines of that bar as the renderer draws them.

### B. Derivations

- Flip threshold. Position = (bottom line − notehead centre) / (half a staff space), rounded. A row offset d changes the value by d / 0.5 ss. Rounding flips at 0.5, so d = 0.25 ss.
- Flip rate. For a normal error with standard deviation σ, the flip rate is P(|e| > 0.25 ss): 1% at σ = 0.097 ss, 0.1% at σ = 0.076 ss.
- Skew. Row error at the end of a horizontal model of length W under rotation θ is (W / 2)·tan θ.
- Overlap. Two equal boxes of height h, shifted vertically by d: IoU = (h − d) / (h + d).
- Barline rate. 0.98 to the power 1/6 is 0.9966.

### C. Sources

Opened in this session unless marked.

- [P] PubTables-1M and the Table Transformer: https://arxiv.org/abs/2110.00061 (full text through ar5iv). Table metrics paper (GriTS): https://arxiv.org/abs/2203.12555.
- [T] TSRFormer: https://arxiv.org/abs/2208.04921 (full text through ar5iv).
- [V] VAST: https://arxiv.org/abs/2303.06949 (full text through ar5iv).
- [U] Ultra Fast Structure-aware Deep Lane Detection: https://arxiv.org/abs/2004.11757 (full text through ar5iv). The tolerance of its second benchmark was not in the text I read.
- [L] Line segment detection with transformers (LETR): https://arxiv.org/abs/2101.01909 (full text through ar5iv). I did not confirm the image scale at which its distance thresholds apply.
- [A] ARU-Net text baseline detection: https://arxiv.org/abs/1802.03345 (first 100,000 characters through ar5iv; the numeric tolerance of its metric was not in that part).
- [G] Audiveris, grid step: https://audiveris.github.io/audiveris/_pages/explanation/steps/grid/.
- [H] homr README: https://github.com/liebharc/homr.
- [C] Region-based layout analysis of music score images: https://arxiv.org/abs/2201.04214 (through ar5iv).
- [D] Staff layout analysis with YOLO, inside https://arxiv.org/pdf/2411.15741. Not opened by me; numbers taken from `research/09`.
- YOLO26 model page, for the list of supported tasks only: https://docs.ultralytics.com/models/yolo26/.

Project files read: `HANDOFF.md`, `PLAN.md`, `TODO.md`, `docs/critiques/RESPONSE.md`, `docs/ideas/README.md`, `docs/viewer-design.md`, `research/09`, `research/15` (first 140 lines), `src/scorista/generator/staffpos.py`, the outline of `src/scorista/generator/svglabels.py`, `docs/bundle-format.md` on branch `app/bundle`, and the header of the strip converter on branch `m3/first-reader`. Not read: `docs/cluster.md`, `docs/data-manifest.md`, `research/08`.
