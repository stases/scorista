# Correcting a score, one staff and bar at a time

My reading. Keep the printed system on screen. Select a bar across the ensemble, then bracket the staff being corrected. Engrave that staff’s reading directly below.

| In the mockup | What to look for |
|---|---|
| Haydn, scan page 2, bar 2 | A dotted quarter in the current reading. A stricter re-read drops its dot. Re-read is a later step, not in the first version. |
| Mozart, render page 1, bar 14 | The second staff reads an eighth short in 3/4. The other three staves remain visible. |

Open [the offline mockup](mockup/index.html). Switch excerpts at the top. Use the state selector at the foot of the window to visit all nine views.

## On the desk

My reading. The paper owns the centre. Above it sit the work, page, system and zoom. At its right sits one inspector. Its heading always names the bar and part. “Part 1” is the stitcher’s unnamed first part. The repertoire titles identify the examples.

At rest, a neutral bracket picks out the active staff. Neighbouring bars retain 35% of their ink. Nothing covers the ink inside the active column. A doubtful staff gets a light amber wash and a reason beside it. Opening “Show marks” enlarges that staff and outlines one mark. Previous and Next step along the same part. “Next doubtful” skips checked cells. A cell is one staff in one bar.

The preview already pairs the scan and engraving by system and bar. Its two page panes work for surveying an entire piece. For correction, an enlarged single-staff reading below the source leaves more horizontal space for the ensemble. Each pane names the same bar. The engraving repeats the active clef, key and meter for orientation. The crop keeps the original print intact. See `DocumentView` and `Score` in the renderer’s `flow` directory and `Engraving` in `edit/Engraving.tsx`.

## Decisions

My reading. Each colour has one meaning. Focus and navigation use ink, outlines and spacing. Meaning survives conversion to grey.

| Meaning | On light / on dark chrome | Cue independent of colour |
|---|---|---|
| Model mark | Blue `#275DB3` / `#96BCFF` | One continuous outline and “Model mark” |
| User edit | Plum `#883475` / `#F0A8D7` | Dashed mark outline or solid boundary with square handles, plus a draft label |
| Doubtful | Ochre `#885600` / `#F0C271` | Warning triangle, “Doubtful” and the musical reason |
| Checked | Green `#176447` / `#86D3AD` | Check and the word “Checked”, set by the musician |

Measured. Contrast against the inspector surface ranges from 6.22:1 to 7.51:1 in light mode and 8.70:1 to 10.08:1 in dark mode. These ratios use linearised sRGB luminance. Paper stays light in both themes. Blue and plum outlines use their deeper ink colours on either paper. The two outlines exceed 5.6:1 against both paper colours. Shapes and words carry status over printed ink, where a contrast ratio against blank paper cannot guarantee visibility.

My reading. Reject a hue for every symbol family. A blue stem and orange head make a single note look like two tasks. Reject red for doubt and green for an unflagged bar. Checked records a human decision. The 73% figure comes from a controlled mark-damage test. Its authors measured much lower recall for accidentals and articulations. Keep ordinary stepping available even when the doubtful queue is empty. See the damage test in [the milestone report](../../gates/M1.md).

| Decision | Recommended behaviour | Rejected and why |
|---|---|---|
| Amount at rest | One system excerpt, one bracket, one part-bar engraving. Reveal an individual box only during inspection. | All mark boxes hide dots and beam joins precisely where the musician needs to look. |
| Dense targets | Step buttons are 32 CSS pixels. Give a mark 14 screen pixels of pick tolerance beyond its ink. Resolve direct hits before near misses, then smaller boxes. | Enlarging visible boxes until they touch obscures the difference between a head, its stem and an adjacent dot. |
| Zoom and pan | Fit the context first. Inspect and Draw fit the active staff-bar. Zoom in half steps to 300% of fit. Scroll or space-drag the enlarged source. | Two independently zoomed full pages lose the shared location. Moving the tool with each note also defeats repeated corrections. |
| Control placement | A 48-pixel document toolbar, a fixed inspector on the right, and navigation at its top. Keep the draft and its controls together. | Floating palettes cover neighbouring notes. A permanent page strip costs score width during bar review. Return to the app’s preview for page overview. |
| Light and dark | Keep the renderer’s system font, cool desk, hairlines and six-pixel control corners. Multiply scan white onto the same paper as the engraving. | Inverting print changes the appearance of weak ink. Bright white scan paper beside cream engraving makes comparison tiring. |

The renderer defines these surfaces in `app/src/renderer/styles.css`, under `.t-light`, `.t-dark`, `.toolbar` and `.page.scan img`. The prototype uses its system font stack and monospace counters. The app’s Mac title bar reserves 84 pixels for window controls. The browser mockup has no native title bar.

## What changes on the page

My reading. The selection identifies a place. A check records a review. They can coincide with a doubtful machine reading. Reopening a checked bar reveals its reasons again. In the mockup “Next doubtful” wraps once within the excerpt. The production editor does not wrap: at the end it shows the remaining count, as in `01-flow.md`. Previous and Next stop at the excerpt ends. The production editor should continue into the next system of the same part. The existing `neighbourCell` in `app/src/renderer/edit/hit.ts` already defines that move.

| Action | Visible response |
|---|---|
| Select or step | The other columns fade, the bracket moves, and the reading and part-bar heading change together. |
| Inspect a mark | Show the selected ink in context. A notehead gets its written pitch and assembled note value. Class choices use names such as “Open notehead”, “Natural” and “Staccato”. |
| Draw a mark | Select a musical name and drag over the source. A dashed box and square endpoints show the proposed extent. Mozart’s example places a head at the end of the orphan stem. Haydn’s restores the omitted dot. |
| Redraw a boundary | Keep a dotted outline at the original crossings. Drag the proposed line by its handles, or nudge it. Both neighbouring bars share this boundary. |
| Review doubt | Explain the discrepancy in note values. “The music runs a sixteenth note over the bar” identifies what to listen or count for. |
| Check a reading | The inspector shows a check, preserves the location and offers “Reopen bar”. Checked cells leave the doubtful queue. |
| Re-read | Keep the committed engraving visible during staff reading. Then show Before and After at a common staff size with the omitted marks and resulting checks. “Keep current” is the default choice; “Use re-read” applies the proposal. |

A mark is one printed item, such as a stem or an augmentation dot. An event is an assembled note, chord or rest. A filled head can belong to a quarter or a sixteenth. Offer separate controls for the mark’s identity and the event’s value. The event’s `marks` and the note’s `head` link the two. The stage stores one predicted class, box, owner, position and score per mark. It has no ranked alternatives. The picker offers vocabulary choices. Its order makes no probability claim. See [the symbol and event contracts](../../formats.md).

During a boundary correction, reassign affected marks and reassemble. Moving a staff line changes the reader input and requires another staff read. A changed note value needs stitching. Preserve an earlier engraving while work is pending and label it by version. The service already distinguishes these paths in `Service.put_layout`, `put_symbols` and `put_events`. Its `right` method accepts a cell ID. A whole ensemble column would need several review records.

## Where the examples come from

Measured. Two full pages passed through `pipeline.read.read_page` on CPU with layout `layout-pages-v1-inked-yolo26s-best` and reader `reader-v2-a-e033-best`. The first run returned 1,555 marks on Haydn and 789 on Mozart. `pipeline.edit.reassemble` produced events and flags. `rescore` stitched those events and wrote MusicXML. Only small source crops and engravings accompany the mockup.

| Source | Cropped page rectangle, original pixels (left, top, width, height) | Embedded evidence |
|---|---|---|
| Haydn Op. 76 No. 2, IMSLP28078, validation page 2 | 469, 511, 3241, 1389 | System 1, first staff, cells c1–c3, 81 marks. Bar numbers count from the start of this page. The stitcher assumed 4/4. |
| Mozart K. 158, validation render page 1 | 529, 1698, 1149, 787 | System 3, second staff, cells c56–c58, 45 marks. The pickup counts as bar 0, giving bars 13–15 here. |

The scan was opened by `scripts/scan_look/realguard.py` through `manifest` and `read_real`. The render was the first page identified by `app/sample/rendered-val/bundle.json`. Both examples use fresh predictions. The crop transform, staff space, barline crossings, selected cell boxes and mark boxes retain page coordinates. The two source PNGs use 32 grey levels. The Haydn crop is also downsampled to 1,600 pixels wide. SVG applies one transform to the raster and its overlays. “Page bar” distinguishes Haydn’s page-local count from the printed bar numbers.

Each engraving is a Verovio rendering of the selected part-measure from predicted MusicXML, including inherited attributes. No reference engraving supplies the result. For the proposed reading, the same ONNX reader processed one whole staff per excerpt at a detection threshold of 0.80. The baseline was 0.10. Only the candidate marks belonging to the selected cell replaced model marks before reassembly and stitching. Unchanged boxes kept their old IDs for this comparison.

On Haydn bar 2 the omitted augmentation dot scored 0.777. The candidate lasts 7/8 of a whole note. On Mozart bar 14 the candidate omits two stems and the assembler assumes a triplet. Neither change establishes the correct reading. The 0.80 threshold only illustrates the comparison view. The joined design proposes the bar crop of `03-engine.md` for a bar re-read; the stricter threshold was not measured on the 280-bar sample. The comparison offers “Keep before” even when a check disappears. Other bars in the excerpt can return identical readings.

## Visual checks

Measured. Headless Chromium opened the local HTML with networking disabled. Playwright captured nine states on both excerpts, in both themes, at 1250 × 840. A separate capture checked the app’s minimum window of 900 × 560. Inspection revealed a white patch on dark paper and a clipped engraving at minimum height. Compositing the complete scan overlay onto the paper fixed the patch. Reserving vertical space for the engraving kept the staff visible.

The browser checks exercised stepping, doubtful navigation, check/reopen, changing mark class and note value, drawing, nudging a boundary, accepting a re-read and zoom. A separate data check matched all 126 embedded mark IDs, classes and boxes to their source stage files. These checks cover six part-bars. They measure interface behaviour and data provenance.

## First release and decisions

My reading. Ship selection, bar stepping, next doubtful, a named mark or note-value correction, bar engraving, check/reopen and Undo together. That is enough to find a wrong event and verify its repair without leaving the score. The joined first version (`README.md`) also takes drawn marks and shared barline handles, because both reuse existing service calls without the reader. Follow with cancellable, scoped re-read proposals. An exact boundary can move ownership on both sides. A candidate read needs protection for hand edits and a way to discard it before committing.

The service currently commits a whole-staff re-read. Its public call accepts staff IDs and a replacement policy. It lacks per-request sensitivity, preview and cell-only acceptance. `pipeline.edit.reread_staff` already preserves person marks and suppressions by default. Per-mark scores exist today. A probability-ranked picker would need additional model output. The static mockup exercises drafts, checks and precomputed comparisons in memory. It does not write an edit record. Its progress delay illustrates the pending state.

Not tested. Dense orchestral pages, native Mac window controls, Retina scaling, actual edit-to-engraving latency and recognition accuracy after hand correction need separate checks. The packaged benchmark timed full pages on a virtual M1. It cannot supply a latency estimate for this proposed bar interaction. See [the Mac measurements](../mac-numbers.md).

| Owner decision | Recommendation | Other option |
|---|---|---|
| What does Checked cover? | The named staff in this bar. Move to the next part explicitly. | A separate “Check all parts in bar” command after the whole column has been reviewed. |
| Where should stepping go next? | Stay with one part across systems. This preserves melodic and rhythmic context. | Visit every part top to bottom before moving to the next bar. |
| When should a re-read replace the current reading? | Require “Use re-read”. The stricter Haydn candidate loses a printed dot. | Apply immediately and rely on Undo. |
