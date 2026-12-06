# Correcting a score, one staff and bar at a time

My reading. Keep the ensemble visible while enlarging one printed staff-bar. Directly below it, the musician can edit and hear the same notes.

| Excerpt | A correction to try |
|---|---|
| Mozart K. 158, render page 1 | Violin II, bar 14 is an eighth short. Insert the missing C4 before the first F4. The rhythm row gains an event and the bar fills. |
| Haydn Op. 76 No. 2, scan page 2 | Change the dotted F5 in page bar 2. Compare its new duration with the unchanged print. Play it with the preceding bar. |
| Beethoven Op. 21, render page 1 | Select a tone of the violin chord. Open Other parts and hear the flutes in the same bar. All 18 staves stay in view. |

Open [the offline editor](mockup/index.html). Its footer switches excerpts and demonstration states. The [opening guide](mockup/README.md) lists keys, real edits and staged operations.

## On the desk

My reading. The upper paper shows the system at left and the selected staff at right. A neutral outline relates the two scales. The full orchestral page takes the system’s place for Beethoven. Other parts offers a named list at normal control size. Choosing a row keeps the bar fixed.

The lower paper shows the effective clef, key and meter with the current notes. A head’s source box, engraved outline and rhythm button select the same event. Each voice has its own rhythm row. The inspector keeps pitch, written value, augmentation dot, staccato and tie within one click. More note tools replaces that palette for insertion, deletion, triplets and voice changes.

Play sits beside the reading. Stop names the playing scope during a lead-in or ensemble audition. Edits and bar changes stop playback. Check and next stays at the inspector’s foot. Score and part counts stay visible during correction. Export is available from the document toolbar throughout the pass.

The original preview pairs full pages for surveying a piece. The editor uses a magnified staff for decisions about a single head. See `DocumentView` and `Score` in the renderer’s `flow` directory and `Engraving` in `edit/Engraving.tsx`.

## Decisions

My reading. Each colour has one meaning. Focus and navigation use ink, outlines and spacing. Meaning survives conversion to grey.

| Meaning | On light / on dark chrome | Cue independent of colour |
|---|---|---|
| Model mark | Blue `#275DB3` / `#96BCFF` | One continuous outline and “Model mark” |
| User edit | Plum `#883475` / `#F0A8D7` | Dashed mark outline or solid boundary with square handles, plus the musical class name |
| Doubtful | Ochre `#885600` / `#F0C271` | Warning triangle, “Doubtful” and the musical reason |
| Checked | Green `#176447` / `#86D3AD` | Check and the word “Checked”, set by the musician |

Measured. Contrast against the inspector surface ranges from 6.22:1 to 7.51:1 in light mode and 8.70:1 to 10.08:1 in dark mode. These ratios use linearised sRGB luminance. Paper stays light in both themes. Blue and plum outlines use their deeper ink colours on either paper. The two outlines exceed 5.6:1 against both paper colours. Shapes and words carry status over printed ink, where a contrast ratio against blank paper cannot guarantee visibility.

My reading. Reject a hue for every symbol family. A blue stem and orange head make a single note look like two tasks. Reject red for doubt and green for an unflagged bar. Checked records a human decision. The 73% figure comes from a controlled mark-damage test. Its authors measured much lower recall for accidentals and articulations. Keep ordinary stepping available even when the doubtful queue is empty. See the damage test in [the milestone report](../../gates/M1.md).

| Decision | Recommended behaviour | Rejected and why |
|---|---|---|
| Amount at rest | One system excerpt, one bracket, one part-bar engraving. Reveal an individual box only during inspection. | All mark boxes hide dots and beam joins precisely where the musician needs to look. |
| Dense targets | Step buttons are 32 CSS pixels. Use the rhythm row for tightly spaced heads. Give a mark 14 screen pixels of pick tolerance beyond its ink. Resolve direct hits before near misses, then smaller boxes. | Enlarging visible boxes until they touch obscures the difference between a head, its stem and an adjacent dot. |
| Zoom and pan | Fit the context first. Inspect and Draw fit the active staff-bar. Zoom in half steps to 300% of fit. Scroll or space-drag the enlarged source. | Two independently zoomed full pages lose the shared location. Moving the tool with each note also defeats repeated corrections. |
| Control placement | A 50-pixel document toolbar, a fixed inspector on the right, and navigation at its top. Keep the draft and its controls together. | Floating palettes cover neighbouring notes. A permanent page strip costs score width during bar review. Return to the app’s preview for page overview. |
| Light and dark | Keep the renderer’s system font, cool desk, hairlines and six-pixel control corners. Multiply scan white onto the same paper as the engraving. | Inverting print changes the appearance of weak ink. Bright white scan paper beside cream engraving makes comparison tiring. |

The renderer defines these surfaces in `app/src/renderer/styles.css`, under `.t-light`, `.t-dark`, `.toolbar` and `.page.scan img`. The prototype uses its system font stack and monospace counters. The app’s Mac title bar reserves 84 pixels for window controls. The browser mockup has no native title bar.

## What changes on the page

My reading. Selection identifies a place. A check records a review of its notes. The musician may check an intentional pickup while keeping its rhythm warning visible. Next doubtful skips checked bars and stops at the end. Ordinary stepping follows one part. By system visits the staves in each column before advancing.

The inspector states the beat total and the discrepancy in note values. Reasons use the preview codes in the side-flags study. These include uncertain heads and beams, missing attachments, a guessed tuplet and a beat that disagrees with other staves. The export sheet retains reasons on checked and unchecked bars. It counts every readable part-bar in the excerpt.

| Action | Visible response |
|---|---|
| Select or step | The other columns fade, the bracket moves, and the reading and part-bar heading change together. |
| Correct a note | Re-engrave the selected pitch or value. Preserve later notes and reflow their onsets within this voice. Reflect the result in playback and export. |
| Apply a signature | Show the old and new signatures, part, first and last bar, and checks to reopen. One Undo restores the whole range. |
| Inspect a mark | Show the selected ink in context. A notehead gets its written pitch and assembled note value. Class choices use names such as “Open notehead”, “Natural” and “Staccato”. |
| Draw a mark | Select a musical name and drag over the source. A dashed box and square endpoints show the proposed extent. Mozart’s example places a head at the end of the orphan stem. Haydn’s restores the omitted dot. |
| Redraw a boundary | Keep a dotted outline at the original crossings. Drag the proposed line by its handles, or nudge it. Both neighbouring bars share this boundary. |
| Review doubt | Explain the discrepancy in note values. “The music runs a sixteenth note over the bar” identifies what to listen or count for. |
| Check a reading | The inspector shows a check, preserves the location and offers “Reopen bar”. Checked cells leave the doubtful queue. |
| Re-read, later step | Open a recorded pair of readings from Show marks. Keep current returns to the notes pass. |

A mark is one printed item, such as a stem or an augmentation dot. An event is an assembled note, chord or rest. A filled head can belong to a quarter or a sixteenth. Offer separate controls for the mark’s identity and the event’s value. The event’s `marks` and the note’s `head` link the two. The stage stores one predicted class, box, owner, position and score per mark. It has no ranked alternatives. The picker offers vocabulary choices. Its order makes no probability claim. See [the symbol and event contracts](../../formats.md).

During a boundary correction, reassign affected marks and reassemble. Moving a staff line changes the reader input and requires another staff read. A changed note value needs stitching. Preserve an earlier engraving while work is pending and label it by version. The service already distinguishes these paths in `Service.put_layout`, `put_symbols` and `put_events`. Its `right` method accepts a cell ID. A whole ensemble column would need several review records.

## Where the examples come from

Measured. The quartet source crops retain the first mockup’s page coordinates. Each orchestral row uses the saved predictions from the 18-staff walkthrough. The paper and the source overlays share a coordinate transform in each pane.

| Source | Rectangle in original pixels (left, top, width, height) | Notes pass |
|---|---|---|
| Haydn, IMSLP28078, validation page 2 | 469, 511, 3241, 1389 | Four parts × page bars 1–3. The stitcher assumed 4/4. The example uses its saved page-2 prediction. |
| Mozart, validation render page 1 | 529, 1698, 1149, 787 | Four parts × bars 13–15 of system 3. The pickup counts as bar 0. |
| Beethoven, validation render page 1 | 0, 0, 2480, 3435 | Eighteen parts × bars 1–4. The opening system of Op. 21, movement 1, shows the resting staves. |

The Haydn source passed through `realguard.manifest` and `read_real`. Mozart uses the first page in the rendered validation bundle. The page reader returned 1,555 marks on Haydn and 789 on Mozart. The three excerpts retain 936 source marks. The quartet runs used the published layout model and epoch-33 reader.

Beethoven uses the documented validation render `a4/beethoven21_1/clean`. The paper is a reduced 32-grey PNG of its first page. Job 319496 supplies the predicted layout, events and score. The source and its validation status are documented in the [orchestral walk](01-flow.md) and [render recipe](../../../scripts/pipeline_check/orch.py).

Verovio rendered one-measure MusicXML specimens on a CPU Slurm job. The HTML embeds 92 distinct engraved measures, including examples of all five frequent corrections. The noteheads retain event addresses for selection and playback. The offline layout draws other combinations from note values and the same glyph outlines. The two PNG comparisons record the first design’s higher-threshold staff reads.

On Haydn bar 2 the omitted augmentation dot scored 0.777. The candidate lasts 7/8 of a whole note. On Mozart bar 14 the candidate omits two stems and the assembler assumes a triplet. Neither change establishes the correct reading. The 0.80 threshold only illustrates the comparison view. The joined design proposes the bar crop of `03-engine.md` for a bar re-read; the stricter threshold was not measured on the 280-bar sample. The later-step sheet labels these as recorded examples.

## Visual checks

Measured. Chromium opened the local file offline. Forty views were captured in light and dark at 1440 × 900 and 1100 × 700. All 160 screenshots were inspected. The smallest measured text contrast for enabled controls and labels across the four runs was 5.41:1. Every visible button, input and selector measured at least 24 × 24 CSS pixels.

Inspection led to a larger selected scan beside the system, a separate palette for secondary note actions and more room for the second voice. The empty-bar hint now uses the paper’s text colour in both themes. The reasons demonstration opens a bar with actual reported findings.

The [browser check](../../../scripts/editor_v2/check_mockup.cjs) exercises linked selection, musical edits, audio scheduling, range undo, checks, names, mark drafts and download. Eleven sample exports passed the MusicXML 4.0 schema. The initial exports match the pitches and durations of all 360 events in the three excerpts.

## First release and decisions

My reading. Ship selection, bar stepping, next doubtful, a named mark or note-value correction, bar engraving, check/reopen and Undo together. That is enough to find a wrong event and verify its repair without leaving the score. The joined first version (`README.md`) also takes drawn marks and shared barline handles, because both reuse existing service calls without the reader. Follow with cancellable, scoped re-read proposals. An exact boundary can move ownership on both sides. A candidate read needs protection for hand edits and a way to discard it before committing.

The service currently commits a whole-staff re-read. Its public call accepts staff IDs and a replacement policy. It lacks per-request sensitivity, preview and cell-only acceptance. `pipeline.edit.reread_staff` already preserves person marks and suppressions by default. Per-mark scores exist today. A probability-ranked picker would need additional model output. The static mockup exercises drafts, checks and precomputed comparisons in memory. It does not write an edit record. A downloaded MusicXML excerpt carries the review summary.

Not tested. Native Mac controls, Retina rendering, listening quality, musician review speed and production edit latency still need a user session. The packaged benchmark timed full pages on a virtual M1. It cannot supply a latency estimate for this proposed bar interaction. See [the Mac measurements](../mac-numbers.md).

| Owner decision | Recommendation | Other option |
|---|---|---|
| What does Checked cover? | The named staff in this bar. Move to the next part explicitly. | A separate “Check all parts in bar” command after the whole column has been reviewed. |
| Where should stepping go next? | Stay with one part across systems. This preserves melodic and rhythmic context. | Visit every part top to bottom before moving to the next bar. |
| When should a re-read replace the current reading? | Require “Use re-read”. The stricter Haydn candidate loses a printed dot. | Apply immediately and rely on Undo. |
