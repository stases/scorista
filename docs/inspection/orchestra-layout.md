# Orchestral pages: what the layout model and the pipeline make of them

Inspection of 2026-12-06. Code: the main checkout at 99ee626 (`scorista.pipeline.read_page`). Models: `$SCORISTA_DATA/models/layout-v1-reader-v2-a-e033/` (ONNX, CPU). Pictures: `$HOME/scorista-logs/orch/visual/` (78 files, 26 pages).

Each statement below is marked: (seen: picture) = looked at in that picture; (counted) = counted by a program or from the run log; (judgement) = my reading.

## Verdict

The pipeline does not make one system per staff on these pages. It does two other things wrong, and both come from the layout model's boxes on tall, dense systems.

1. Bottom staves fall out of the system. The model's system box stops short at the bottom on tall systems. Every staff below the box becomes a system of its own (the rule in `pipeline/layout.py`: "a staff in no system box is a system of its own"). On 7 of 23 orchestral pages I looked at, 1 to 5 staves at the bottom came out as one-staff systems (seen: `05`, `07`, `11`, `12`, `18`, `r01`, `r04`, pictures `_b_pipeline`). On the 75 orchestral validation pages of the layout dataset this happens on 28 pages (counted, layout only, no reader).
2. Staves vanish without a flag. On dense pages the model gives no staff box above the 0.5 threshold for some staves, and the pipeline drops them. On 9 of the 23 pages 1 to 10 staves are missing from the system (seen: `07`, `09`, `10`, `11`, `17`, `r02`, `r06`, `r07`; `07` loses a one-line percussion staff). On the 75 validation pages: 14 pages (counted against the labels).

10 of the 23 orchestral pages and all 3 song pages came out right.

The owner's report (every instrument alone, all others resting) is the first defect in its full form: a page on which no staff lies in a system box. I did not see such a page here; the most I saw is 5 one-staff systems on one page (`18`). On rendered pages the model always gave at least one system box (counted: 0 of 101 pages without one). That the owner's real page had no usable system box is judgement, not seen.

Terms, each used with one meaning. System = the staves that sound together, joined at the left by one line. Bracket and brace = the marks at the left that group staves inside a system. Staff space = the distance between two neighbouring lines of a staff. Barline = the vertical stroke that ends a bar. Staff box, system box = the rectangles the layout model predicts for a staff and for a system.

## What was run

- Pages `01`–`08`: orchestral validation pages of `derived/layout_pages_v1` (works the model did not train on). The validation split holds only two symphonies (Beethoven Op. 21, Brahms Op. 98; 8 movements), so 12 different unseen works do not exist (counted).
- Pages `09`–`12`, `16`–`19`: orchestral training pages (the model has seen them), picked for other composers, staff counts and several systems per page. The whole orchestral part of the dataset has 8 composer names (counted).
- Pages `13`–`15`: song validation pages (voice and piano).
- Pages `r01`–`r07`: the other agent's rendered pages of Beethoven Op. 21, first movement, under `$SCORISTA_DATA/tmp/orch/rendered/` (`a4`, `px30`, and the variant `beethoven21_1h` in which the staff count changes from page to page).
- Scale fed: every page as stored, not enlarged. Dataset pages have 5.8 to 10.7 px per staff space. The pipeline scales a page so that the layout model sees 9 px per staff space, but never above 1920 px on the long side. So the model saw 9.0 px on small scores and less on dense ones: 8.2–8.9 px on most Beethoven and Brahms pages, 7.1–7.5 px on the A4 pages (stored at 12.7–13.4 px and at 30 px: same result, seen: `r01` against `r04`), 6.3–6.6 px on `10` and `17`, 5.8 px on `09` (counted from the log; each picture's title line says it).
- The repository's `.venv` has no ONNX Runtime. I used the python of `$SCORISTA_DATA/envs/export-sa-models` with `PYTHONPATH` on the main checkout's `src`. `read_page` ran on all 26 pages without error.
- Three pictures per page: `_a_raw.png` = the model's raw boxes by class (system red, staff blue, bar green, barline magenta, bracket orange, brace cyan, text grey; score at least 0.25, system boxes from 0.1 with their score); `_b_pipeline.png` = the pipeline's layout (one colour per system, staves numbered system.staff, coloured strokes where a barline crosses a staff, a black stroke beside them for the measured ink, a thick black line for the left line the pipeline found); `_c_truth.png` = the dataset's labels, or the renderer's layout for `r` pages.
- I opened all 52 `_a` and `_b` pictures. Of the `_c` pictures I opened one (`12`).

## The table

Staves and systems are my own count on the picture. "5+12" means two systems of 5 and 12 staves.

| Page | Staves | Systems by eye | Model system boxes | Pipeline systems | Verdict |
|---|---|---|---|---|---|
| `01` Beethoven 21/1 | 18 | 1 | 1, whole system | 18 | right |
| `02` Beethoven 21/2 | 12 | 1 | 1, whole system, bottom edge far too low | 12 | right |
| `03` Beethoven 21/3 | 18 | 1 | 1, whole system | 18 | right |
| `04` Beethoven 21/4 | 16 | 2 (11+5) | 3: both systems, and a third (score 0.54) on the bracketed strings of system 1 | 11+5 | right, by luck |
| `05` Brahms 98/1 | 20 | 1 | 1, ends above the last 2 staves | 18+1+1 | bottom staves split per staff |
| `06` Brahms 98/2 | 15 | 1 | 1, whole system | 15 | right |
| `07` Brahms 98/3 | 23 (one has a single line) | 1 | 1, ends above the last 2 staves | 20+1+1 | bottom staves split per staff; one-line staff lost |
| `08` Brahms 98/4 | 24 | 1 | 1, bottom edge inside the last staff | 24 | right, by luck |
| `09` D'un matin (train) | 31 (one has a single line) | 1 | 1, whole height | 20 | 10 staves and the one-line staff lost |
| `10` Beach 32/3 (train) | 27 | 1 | 1, whole system | 26 | 1 staff lost, 3 staves cut short |
| `11` Beach 32/1 (train) | 25 | 1 | 1, ends above the last 2 staves | 22+1+1 | bottom staves split per staff; 1 staff lost |
| `12` Beach 32/4 (train) | 22 | 1 | 1, ends above the last 3 staves | 19+1+1+1 | bottom staves split per staff |
| `13` song | 18 | 6 (3 each) | 6, right | 3+3+3+3+3+3 | right |
| `14` song | 15 | 5 (3 each) | 5, right | 3+3+3+3+3 | right |
| `15` song | 15 | 5 (3 each) | 5, right | 3+3+3+3+3 | right |
| `16` Bach 232 (train) | 18 | 6 (3 each) | 6, right | 3+3+3+3+3+3 | right |
| `17` Bruckner 5 (train) | 24 | 4 (6 each) | 4, one per system | 5+4+4+6 | systems right; 5 staves lost |
| `18` Schubert 485 (train) | 17 | 2 (5+12) | 3: one over system 1 and the top 7 staves of system 2, one inside it, one over system 2 without its last 2 staves | 12+1+1+1+1+1 | merged, and bottom staves split per staff |
| `19` Haydn 104 (train) | 13 | 1 | 1, whole system | 13 | right |
| `r01` a4 page 1 | 18 | 1 | 1, ends above the last staff | 17+1 | last staff split off |
| `r02` a4 page 2 | 18 | 1 | 1, whole system | 16 | 2 staves lost |
| `r03` a4 page 5 | 18 | 1 | 1, whole system | 18 | right |
| `r04` px30 page 1 (= `r01` larger) | 18 | 1 | 1, ends above the last staff | 17+1 | last staff split off |
| `r05` a4 hidden-staves page 2 | 18 | 1 | 1, whole system | 18 | right |
| `r06` a4 hidden-staves page 3 | 18 | 1 | 1, whole system | 16 | 2 staves lost |
| `r07` a4 hidden-staves page 6 | 15 | 1 | 1, whole system | 9 | 6 staves lost |

Counted over the 23 orchestral pages: right 10; bottom staves split per staff 7 (2 of them also lose a staff, 1 also merges); staves lost only 6. Never: one system per staff for the whole page. Never: a split at an instrument-group gap.

## Per page, what the pictures show

System boxes.
- On songs and on small systems (3 to 6 staves) the system box fits the system (seen: `13_a`, `14_a`, `15_a`, `16_a`).
- On tall systems the box's top and sides fit but the bottom edge is loose. It is too high by 1 to 3 staves on `05_a`, `07_a`, `11_a`, `12_a`, `r01_a`, `r04_a`. It ends inside the last staff on `08_a` and `17_a`. It is far too low on `02_a` and `06_a` (no harm). This is so on training pages too (`11`, `12`), and the labels are right there (seen: `12_c_truth`). So it is the model, not the labels (judgement).
- The pipeline accepts a staff into a box when the staff's middle line is inside the box or within one staff space of it. `08` and `04` are right only through that margin (seen: `08_a`, `04_a`).
- The box is not always one per system. On `04_a` a third box (0.54) covers only the bracketed strings of the first system: the model reads the string group as a system of its own, as in a quartet. On `18_a` the best box (0.83) covers the first system and seven staves of the second. The pipeline takes the first box from the top that holds a staff, so `04` came out right and `18` came out merged.
- On `11_a` the box also starts too far right; this did no harm.

Where the splits are.
- Always at the bottom of a box, never at a group gap. On `05_b` the cut runs through the middle of the string bracket (viola in the system, cello and bass alone). On `07_b`, `11_b`, `12_b`, `r01_b` the same.
- On `18_b` the five strings of the second system are five systems: on that page the exported score would hold the strings one after another with everything else resting. This is the owner's symptom on one page.

Staves.
- The staff boxes fit the staves they find (seen: all `_a`). Where a staff is missing in `_b`, the `_a` picture has no blue box on it, or only a bar-box outline: its staff box scored below 0.5 or was not predicted at all (seen: `09_a`, `r07_a`, `r02_a`).
- Loss grows as the model sees smaller staves: none lost at 8.5–9.0 px on the pages I looked at except the one-line staff of `07`; 1 to 6 lost at 7.1–7.5 px (`r02`, `r06`, `r07`, `11`); 5 at 6.3 px (`17`); 10 at 5.8 px (`09`). But `r03` and `r05` at 7.1–7.5 px lost none. Counted on the 75 validation pages: staves lost on 3 of 46 pages at 8.5 px or more, 5 of 23 at 7.5–8.5 px, 6 of 6 below 7.5 px.
- A one-line percussion staff is boxed by the model on `07_a` and `09_a` (thin blue box) but is not a five-line staff; the pipeline drops it. That part is lost from the score with no flag (seen: `07_b`, `09_b`).
- Three staves on `10_b` (1.9, 1.15, 1.19) and one on `15_b` (2.2) are fitted over only part of their width.
- When staves are lost inside a system, its rows no longer match the score's parts. On `17_b` the four systems of the same six instruments have 5, 4, 4 and 6 staves. The stitcher's rule for systems with fewer staves (written for hidden resting instruments) will then give music to the wrong parts (judgement; I did not run the stitcher).

Brackets and braces.
- Found on every page that has them, in the right place (seen: all `_a`; counted from the log: brackets 1/1 on the Beethoven and Brahms pages, 4/4 on `12`, 11/11 on `18`, braces 6/6, 5/5, 5/5 on the songs, 8/8 on `11` and `12`; on `09` 11 of 12 above 0.5).
- In these pages a bracket never spans the system. The Beethoven and Brahms pages have one bracket, on the 5 strings out of 12 to 24 staves. The Beach, Schubert and Haydn pages have brackets per family and smaller marks per instrument pair. The songs have a brace on the piano's 2 of 3 staves.
- The pipeline's groups carry wrong staff counts wherever staves are split off or lost ("bracket 3 st" for five strings on `05_b`, "brace 1 st" on `11_b`).

Barlines.
- The model boxes a barline on every staff, or one tall box over a group where the stroke is drawn through (seen: all `_a`).
- Drawn through all staves of the system: on no page. Through the bracketed strings only, single staves elsewhere: Beethoven, Brahms, the `r` pages (seen: black strokes in `03_b`, `05_b`, `06_b`, `08_b`, `r03_b`). Through each family group: Beach (`12_b`). Staff by staff only: Bach (`16_b`), Bruckner's timpani (`17_b`). Through the piano's two staves, voice alone: songs (`14_b`).
- The pipeline's bar grid is nevertheless one grid for all staves of a system on every page I looked at: the same number of bars on each staff, also over the group gaps (seen: all `_b`; I did not check every cell). The vote across staves works when strokes join only within groups. So barlines within groups are not the cause of the splits here.
- A one-staff system gets its own bar grid, equal to its neighbours' (counted from the log: `05` 6, 5, 5 barlines; `12` 6, 6, 6, 6).

The line at the left edge of a system.
- Printed on every system of every page, songs included, from the top staff to the bottom staff (seen: all pictures).
- The pipeline looks for it only after it has formed a system, to place the first barline. It reported the line on the Beethoven, Brahms, Bach, Bruckner, Schubert, Haydn and `r` pages. It reported none on `09`–`12` and on the three songs, where a brace or bracket stands directly against the line (counted from the log; the line is visible in `12_b`, `14_b`).

## Counted on more pages

Layout model and `build_layout` only, compared with the dataset's labels (system and staff counts per system). The job was killed by a signal after 101 of 225 planned pages; I did not find out why and did not repeat it.

| Set | Pages | Right | With one-staff systems | With staves lost | No system box at all |
|---|---|---|---|---|---|
| orchestra, validation (unseen works) | 75 | 41 | 28 | 14 | 0 |
| orchestra, training (random) | 26 | 15 | 8 | 2 | 0 |

- One-staff systems per page on the 75: none on 47, one on 19, two on 7, three on 1, four on 1.
- One-system pages with 16 or more staves: one-staff systems on 25 of 58. With fewer than 16 staves: 2 of 15.
- A model system box holds exactly the staves of a true system for 36 of 77 systems. The pipeline is right more often than that only through its one-staff-space margin.

## What on the page would let a program form systems, and where it fails

1. The line at the left edge. It is the definition of a system and it was on all 44 systems I looked at. It is the only evidence that works on a page with one system, across group gaps, and when the staff count changes. A rule of the form "staves whose left ends are joined by one unbroken vertical stroke are one system" would have been right on all 26 pages (judgement from the pictures; not run). Where it fails: a part with one staff per system has no line (none here). A staff the model lost still lies under the line, so the line shows that a staff is missing (ink of a five-line staff between two found staves) but does not find it. Brackets and braces lie against the line or replace its look (`09`–`12`, songs: the present detector misses it there). In a real scan the line can be broken, faint, bent by the page's curve, or doubled by the shadow of the binding at the left edge.
2. The pair of slanted strokes between systems (seen: `04`, `17`, `18`, at the left between the systems). An explicit mark that two systems follow each other on the page. Where it fails: only orchestral scores print it, and only between systems of one page; the Bach page with 6 systems (`16`) and the songs have none. The model has no class for it. On `18` it would have prevented the merge.
3. Brackets and braces. They say "these staves belong together": a lower bound. Used as a system they split by group: one bracket on 5 of 18 staves on every Beethoven and Brahms page, a brace on 2 of 3 staves in every song system. The model's stray system box on `04` is this mistake. They can never join a system, only forbid a cut through a group: that alone would have kept cello and bass with the strings on `05`, `07`, `11`, `12`, `r01` (but not joined the strings to the winds on `18`).
4. Barline strokes drawn through. Same kind of evidence as brackets, same limit: through groups only on every orchestral page here, and through nothing on `16`.
5. Aligned barlines. All staves of a system have their barlines at the same x; two systems of one page have them at different x (seen: `04_b`, `16_b`, `17_b`, `18_b`). This separates systems on a page with several, without any stroke joining them. A staff the box left out but whose barlines stand exactly under the system's is the same system: true for every split-off staff in the table. Where it fails: a page with one system gives no contrast (not needed there, but then it also cannot tell one system from two that happen to align); systems with equal bar widths (repeated patterns, `17` is close); a staff with a long rest printed across several bars; first and second endings.
6. Vertical gaps relative to the staff space. Weak on these pages. Inside an orchestral system the gaps differ by a factor of two to three (between families, above staves with high notes: `07`, `09`, `12`), and the gap between two systems on `04`, `17`, `18` is about as large as the largest gap inside a system (by eye, not measured). In songs the lyrics make the gap between voice and piano nearly as large as the gap between systems (`13`, `15`). A fixed threshold would split by group or merge systems. Usable only as a tie-breaker.
7. Instrument names at the left. The model boxes them as text (seen: grey boxes in `01_a`, `r01_a`). They are the only evidence on the page for which part a row is when staves are hidden: on the hidden-staves pages the count goes from 18 to 15 with nothing else to show which three are gone (`r05`–`r07`). Where it fails: names are abbreviated after the first page, often absent in older editions, and need the text reader.

What does not need the page: a staff the pipeline could not place should be flagged, not made a system. A one-staff system between or below staves that share its barlines and its left line is almost never real in a score whose other systems have many staves (judgement).

## Reading of the cause

The layout model's system box is not reliable for tall systems: its bottom edge stops short, and now and then it nests or merges; the pipeline then turns every staff outside a box into a system of its own, and laid one after another in time these are the owner's "one instrument plays, all others rest". A second, separate defect makes roles wrong even when the systems are right: an orchestral page is so tall that the 1920 px cap shows the model 5.8–7.5 px per staff space instead of 9, staff boxes fall below the threshold, and rows drop out of the system without a flag. Barlines joined only within groups, and the gaps between groups, are not the cause on these pages: the bar grid was formed across the whole system and no split fell on a group gap.

## What I could not judge

- Real scans. Every page here is rendered by one engraver (Verovio), clean, straight, black on white. A real scan may add: skew and page curve (a rectangle fits a tall system worse still), a left line that is broken or runs into the binding's shadow, hand-engraved brackets of other shapes, faint or broken staff lines (more staves below the threshold), 24 to 30 staves on a page as a rule (5–6 px per staff space at the cap, where `09` lost a third of its staves), cue-size staves, staves of unequal size, headers and rehearsal marks between systems, show-through from the back of the sheet. Whether a real page gets no system box at all, as the owner's report suggests, I could not see.
- The owner's own file: not on the cluster.
- The stitcher. I did not export MusicXML. That one-staff systems become one-part stretches with rests, and that lost staves shift parts, I conclude from the brief and the layout, not from an output file.
- The reader's marks on these pages: not looked at.
- The bar grid cell by cell: I checked that the grid looks the same on all staves, not every barline.
- Gaps: by eye only.
- Unseen works: only two symphonies. Pages `09`–`12` and `16`–`19` were in training, so the model may look better on them than it is.
- The count of lost staves on the 101 pages rests on the labels, with one-line staves told apart by box height; I checked it by eye only on the pages in the table.
- Why the counting job was killed after 101 pages.

Scripts used (not in the repository): the agents' cache folder, `orch/visual-work/` (`run.py` for the pictures, `count.py` for the count, logs beside them).
