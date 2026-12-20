# Scorista 0.2.0 review and correction log

20 December 2026 · Development branch `review/020-corrections` · Based on `app-v0.2.0-beta.1` at `cdb0fa8`

**Keep the review step.** The most useful feature in the musician’s report was knowing where to look. A bar can last exactly four beats and still sound wrong. In one example Scorista found the tremolo strokes, paired the notes, then discarded the strokes on the way to MusicXML. Training another detector would leave that loss in place.

**What changed.** The app retains the local models. It preserves tremolos and fermatas in the export, plays the tremolos, offers rhythm and duplicate-note corrections, and lets the musician split or join systems. No suggestion calls a language model. On 70 familiar quartet pages, Review notes located 622 of 725 note-error bars, up from 516, with 423 fewer checks. Automatic note F1 stayed the same.

**Version note.** This report compares the [original beta](https://github.com/stases/scorista/releases/tag/app-v0.2.0-beta.1) with the corrections first packaged in **0.2.1-beta.1**. The [0.2.1-beta.2 update](#clicking-a-hollow-note-in-021-beta2) improves selection in Reading. The terms “beta” and “development” below refer to those two readings, respectively. See the [trial guide](TRIAL-021.md) to try the newer version.

[Musician’s tour](#how-to-try-the-changes) · [Published beta](#what-was-already-in-the-published-beta) · [Pipeline](#how-a-page-becomes-music) · [Case studies](#what-happened-on-the-example-pages) · [Design decisions](#decisions-and-implementation) · [Results](#results) · [Reproduction](#reproducing-the-measurements) · [Mac trial](#trying-the-source-build-on-a-mac) · [Next steps](#what-to-try-next)

## How to try the changes

Use a **copy** of a project when trying a development build. The beta cannot open a correction history containing a new command, even in the redo stack. MusicXML export still works in the new build. The [beta tour](TRY.md) covers the original shortcuts.

| In Review notes | What to do | What to check |
|---|---|---|
| A beam has two implausibly long notes | Compare the reason with the scan. Use **Apply** if the reading fits the music. | One undo reverses both changes. A proposal does nothing until accepted. |
| A number above several wind parts looks like a tuplet | Check whether it belongs to a playing direction such as *a 2*. Apply on each affected staff. | A printed 2 can be a genuine duplet. Keep the current reading when in doubt. Ignoring the number for rhythm does not transcribe the words. |
| The reading shows two notes where you see one | Click the warning to locate the conflicting heads. Check the original for a real unison before using **Keep one copy of the note**. | The correction keeps the length, the rest of the chord and any protected tie or accidental. There can be several copies in one bar. |
| A note repeats, or two notes alternate | Select a note and use **Tremolo**. Choose a single note or pair it with the next eligible note. Set the number of strokes. Press **P**. | A pair shares one written value. Editing either changes both. Removing the pair restores both full written values, so check the bar total again. |
| A hold is missing | Select the note, chord or rest. Toggle **Fermata**. | The hold appears in the engraving and MusicXML. Playback keeps the ensemble in time and leaves the length of the hold to the player. |
| Winds and strings that play together appear one after the other | Open **Instruments → Split or join systems…**. Click **Join** above the first staff of the lower group. Choose **Done**. | The two groups should occupy the same bars. Then check their instrument assignments. |
| Two successive lines of music appear as one large ensemble | Use **Split** at the gap and check the first bar of the next system. | The lower rows should now follow the upper rows in time. Undo restores the previous grouping. |
| One or more names are missing | Open **Instruments** from the notice or export sheet. Compare the left margin, part names and written key. | Hiding a notice leaves the warning on export. It does not confirm the instrument or the transposition. |

A **cell** is one printed staff in one bar. A **part-bar** is the music of one instrument in one bar. A two-staff part may contribute two cells. A **system** is a set of staves that play together. A bracket can identify a family of instruments within that system. A second visual group does not by itself mean the next bars.

## What was already in the published beta

The December 8 release was a test of the correcting editor. The tag points to the editor branch. A checkout of `main` alone gives a different app. The stable app at the review baseline was 0.1.4. The release tag adds packaging to the editor work at `427ca17`. The earlier overview, mockups and experimental service endpoints describe other stages of the project. This account uses the release source and tests to settle what shipped. The project handoff, editor designs and locally available Claude and Codex discussions informed the design choices. We checked those accounts against the tagged code and used the release behaviour where they differed.

- **Inherited from 0.1.4.** Local PDF and image import, page and symbol recognition, instrument-name OCR, matching across systems with hidden staves, score preview, MusicXML and export options. The beta kept the same recognition models and the same output on the four unedited smoke references.
- **Review notes.** Compare enlarged ink, the engraved reading and voice rhythms. Jump with **D** to the next doubtful bar, step by part or system, adjust pitch with the arrows and choose a value with 0–5 from whole through thirty-second. Add dots, ties, articulations, notes and rests. Correct a key, clef or meter over a range. Show marks to relabel, move, draw or delete a mark. Drag a barline.
- **Listening and review.** Play a bar or include the preceding bar. Return checks a bar and advances. The export sheet counts checked and unchecked music. An edit that changes checked musical content can reopen it. The original prediction remains available. Commands are saved as reversible transactions.
- **Instruments.** With at least five staves in a system, the assisted step can ask about uncertain assignments, labels or missing rows. The automatic setting bypasses manual staff assignments. Hand grouping was the first follow-up in the editor plan.
- **Limits of that build.** The beta lacked hand grouping, sign controls, export of these signs and a proposal button for these rhythms. The new branch still has no general re-read, free creation of voices or tuplets, expressive fermata timing or orchestral sound library.

## How a page becomes music

1. **Get the pixels.** A PDF consisting of a suitable single scan can supply its original image. Other PDF pages, including vector scores, are rendered in grayscale at 300 dpi. Both paths reach the image reader. The clean engraving and the scan can therefore behave differently without any change of model or musical content. The reported perfect conversion of two vector pages could not be verified without those files.
2. **Locate the music.** The local Python service fits the page and staff lines, with extra tiles for small staves on tall pages. The 14-class layout detector supplies systems, staves, barlines, groups and text regions. PP-OCRv5 Latin reads instrument labels. Staff lines and barline evidence refine what the detector proposed.
3. **Read marks in context.** The symbol reader sees overlapping runs of a staff across multiple bars, normalised to 20 pixels per staff space and padded to 416 × 1,280. It detects heads with staff positions, stems, beams, rests, signs and other marks. The deployed 232-class reader is `reader-v2-a`, epoch 33. The layout model is `layout-pages-v1-inked-yolo26s`. The app uses CPU ONNX inference.
4. **Assemble cells and check them.** Rules attach marks to events, choose durations and voices, and schedule onsets in fractions of a whole note. Timing, missing marks, weak detections and agreement across staves supply reasons to review. A full bar alone cannot certify pitches, ties or performance signs.
5. **Build the score.** The stitcher decides which staves play together, matches instruments, counts bars, carries signatures, assigns written pitches and connects spans across systems. The writer emits MusicXML. The Electron/React editor displays Verovio excerpts and plays a local synthesized preview. A correction replays against the original evidence. A mark edit may reassemble the page without running image inference again.

The project’s training pipeline uses labelled Verovio renders, including OpenScore quartets, with simulated scan damage. This review used the existing weights. No training examples were collected. The private images, conversations, project copies and reference music are outside version control.

## What happened on the example pages

The evidence was a written review and two compressed images. The release tag gives a reproducible baseline. The images do not establish which binary produced the screenshot. We used the existing CPU engine and its label reader. The model checksums matched the deployed manifest. The test read just the scan side of the Octet comparison and the four complete rows of the Adagio. The transcription shown on the right was never input. The original clean and scanned PDFs, an exported project and a full orchestral page were unavailable.

### Mendelssohn Octet, Op. 20

**Violin I, bar 1.** The quarter rest, eighth rest and five eighth notes last four beats. The reader found a regular beam with score 0.95 but called the two middle heads under it open, at 0.63 and 0.76. The duration rule recorded a conflict and let the heads override the beam. The result was seven beats. Detector scores here describe confidence. We have no calibration that would turn them into error probabilities. Changing just the two head classes to filled restored four beats. Removing the beam made it six.

In the beta, select each of those two notes in turn and press **3**. The total goes from 7 to 5½ to 4. In development **Use eighths inside the beam** offers both changes in one transaction. This needs the evidence of the neighbouring notes and an exact fit. In an exploratory test on the quartets, forcing the beam reading in every such conflict repaired one case and broke another.

**Violin III, bar 1.** The page assembler paired the four written half notes correctly. Each occupies a quarter of elapsed time. The old score builder copied the elapsed time but dropped the pairing. The writer inferred four quarter notes. The bar still lasted four beats so duration checks passed. In development the score keeps two alternating pairs with two strokes each. The preview plays 16 alternating attacks and reaches the next bar at the same time. A controlled example reproduced the old loss of both tremolos and a fermata with perfect note F1 and no duration warning.

**Across the five visible bars.** The crop has eight staves. Assembly produced 39 candidate pairs plus one single tremolo. The old MusicXML contained none. The new unedited XML contains 39 starts, 39 stops and one single. These are candidate readings. In the first two bars of Violin II the first pair had three detected strokes where the scan appears to show two. A weak single stroke in Viola I, bar 2, looks spurious. In a disposable project we changed those counts to two and removed that single stroke. Both Violin II bars then played 16 attacks. The result passed XML validation and survived reopening, undo and redo.

**Names.** Two labels were unreadable to the name reader. In the beta editor this made all 40 cells doubtful. Entering the names left 20. With the new editor the same initial label problem produces one visible notice. There are 21 cells to review on local evidence, including a newly detected overlap. The Violin I correction takes that to 20. The preview tint and the review editor use different criteria.

### Adagio

There are three separate problems in the opening column.

- **Ink.** The last note of the second staff lies on a ledger line. Its filled-looking centre gave a quarter at 0.83. The same position one row up gave a half at 0.60 and the half in a space on the third row scored 0.96. A thick line makes the error more likely. A ledger line alone cannot identify the intended duration.
- **The playing direction.** The 2 in *a 2* tells both players to play together. The reader supplied a duplet digit on each of the four rows, one at 0.94. On row two the resulting bar lasted 3 15/16 beats. Taking the digit out of the rhythm made it three. Lengthening the last note to a half made it four. The fourth row also needed a sixteenth shortened to a thirty-second.
- **Bar numbering.** A second reading of the numeral as a time digit over music triggered a multiple-rest count. The beta could write three bars for this two-bar crop. The stitcher now consults a printed rest count only in an empty cell or one containing a lone rest. The same count is used to validate system joins.

In the beta, use **Show marks**, select the false tuplet digit and **Delete mark** on each affected staff. Then use **1** for the half and **5** for the thirty-second. In development the four **Apply** actions restore the opening rhythm on all four staves. A quarter, a double-dotted eighth, a thirty-second and a half add to one whole note. Seven detected holds survive automatically. Adding the missing fermata on the second staff brings the two bars to eight. This does not transcribe the *a 2* text itself.

### When one patch of ink gives two notes

There were 15 cases in the Octet and one on the third staff of the Adagio, bar 2. A filled and an open detection overlapped almost exactly. A single event could then contain the same pitch twice. The assembler already merges duplicate detections of the same class. These had different classes.

On copies of both projects we accepted the extra-copy suggestions. They removed 15 notes across 11 Octet cells and one from the Adagio, with no change to the length of any bar. The Adagio went from 33 to 32 MusicXML note elements including rests. The Octet went from 204 to 189. These counts describe the edits. Removing a duplicate leaves the event’s length unchanged. We tested the following additional **manual** steps on this reading, counting notes and rests from 1. Each of these bars then lasted four beats.

| Violin I bar | Before | Change after the duplicate check |
|---|---:|---|
| 2 | 8½ beats | Keep the dot on the first event and change its value to a quarter with **2**. Set events 3 and 4 to eighths with **3**. |
| 3 | 7 beats | Set events 3 and 4 to eighths. |
| 5 | 5½ beats | Set the last note to an eighth. |

Check the scan before making these edits. Another scan can produce a different number or order of events. Bar 4 is difficult to decipher at this size. Ties, part names, dynamics and individual pitches also need checking. No one has certified either crop as a finished edition.

### Testing the thick-line observation

The controlled test uses four music fonts, three pitch orders, 14 positions, two head types, three line widths and four levels of ink spread. It supplies the staff location directly to isolate the reader. Each of the 4,032 head presentations is matched by horizontal position. The script reports head type and staff-position agreement separately.

At a line width of 0.20 staff spaces and 20 pixels per space, all 84 half notes on lines and all 84 in spaces were classified correctly without ink spread. With three pixels of additional spread in every direction, **57 of 84** halves on staff or ledger lines became filled heads, against **0 of 84** in spaces. The 168 quarter-note controls remained filled. This is a deliberately difficult render. It shows how such an error can arise. Its frequency in historical scans remains unknown.

### Orchestral families

A family bracket, a system boundary and a part identity answer different questions. One says which instruments belong together. One advances the score to new bars. One tracks a player across the score, including rests when the player drops out. A wrong boundary can turn simultaneous music into successive music and make the app fill the absent parts with rests. Relabelling the instruments cannot repair this.

Correct the boundary first, then the part names and assignments, then individual notes. Check the number of bars, the first attack after the gap and the sound of the ensemble. The crop does not show enough page layout to judge the original boundary failure. The branch supplies a repair tool. Automatic family recognition remains an open problem.

## Decisions and implementation

### How the work was divided

Five Claude Opus 5.5 sessions worked from separate copies of the beta source. Each focused on one part of the change and its tests. The assignments used code and a description of the failure. No private review image or chat export was supplied to those sessions. These were development assistants. The installed app makes no calls to them.

| Assignment | Design retained in the integrated branch |
|---|---|
| Notation | Preserve single and alternating tremolos and fermatas in the score and one MusicXML writer shared by the preview and full export. |
| Rhythm | Propose an explained, reversible correction when the evidence supports one reading. |
| Listening | Audition repeated and alternating notes, keep pairs linked during edits and update the meaning of a checked bar. |
| Systems | Let the player override the boundary above a staff, with validation and undo. |
| Editor | Add the controls to the existing notes and instruments views, handle changing row identities and show global warnings once. |

The integration added the sign controls and commands, evidence from parallel staves, duplicate-note handling, warning placement, rest-count checks, stricter join checks, project compatibility and a separate measure of notation accuracy. The combined changes were tested together. The five local working branches contain earlier drafts. Only the integrated history is needed to try the changes.

| Integrated change | What changed for a musician or maintainer |
|---|---|
| `57ee6ee` | Event and score handling, reversible commands, review decisions, suggestions, MusicXML, audition, evaluation and service tests. |
| `055ad11` | Desktop controls and keyboard behaviour, display of notices, instrument grouping, event previews, test doubles and acceptance walks. |
| `220ae21` | A controlled open-head experiment and paired comparison of saved model predictions. |
| `ac705f6` | Warnings for faint attached signs and competing readings of a single head. Optional removal of extra notes and tests for protected unisons. |
| `c9c1a23` | Attach an ambiguous tie across systems to the part and bar where the tie begins. Tested with symbols and with event spans alone. |
| `3dfccd3` | Reproduce the comparison on continuous documents and score the resulting proposals on the component pages. |

### Why these changes come first

1. **Keep the local reader.** The review valued quick navigation to wrong bars. The [earlier measurements](README.md#measured-facts-the-design-rests-on) show why blindly re-reading them is risky. On a deliberately balanced sample a cropped re-read repaired 28 of 280 wrong bars and broke 13 of 280 right bars. Choosing the first duration fit gave the right music only 22 times in 68 trials. A language model adds cost and uncertainty where a known transformation can already recover the sign.
2. **Preserve the evidence before changing the model.** In the [later reader comparison](https://github.com/stases/scorista/blob/bdb05ff/docs/plans/reader-v3/FINDINGS.md), the existing reader scored 0.899 note F1 against 0.870 for the warm-started mixed reader on 70 real quartet pages in that branch’s pipeline. On 315 rendered orchestral pages evaluated with the corrected main pipeline the two scores were 0.837 and 0.841. Early, much lower orchestral figures were affected by the evaluation pipeline. Those experiments used different code from the release comparison below. No evidence there justifies swapping in the experimental model across all scores.
3. **Keep the player in control.** The new suggestions use existing edit commands. **Apply** is explicit, undo reverses one suggestion, and the original source remains available. A proposal does not check the bar. A changed revision invalidates stale suggestions. The original, checked and unresolved views offer none.
4. **Separate time, notation and sound.** A tremolo pair can match the pitch, onset and duration tests while the strokes are missing. Export, excerpt, listening, review state and evaluation now each account for this difference.

### What the rules do

- **Beam and head.** Look for a run under the same ordinary beam with matching outer notes and suspect interior halves. A weak beam can justify a one-level count change. An uncertain quarter or half on a line can justify swapping those two values. Require an effective meter and exactly one supported way to fill the bar. Skip multistaff and multivoice cases, grace events, tremolos, unknown lengths, ambiguous fits and user-altered rhythm. The proposal does not lengthen another note to cover a deliberate deletion. Never set the meter from an estimated page length.
- **Ensemble direction.** Respect a printed bracket and a shared duplet beam. Abstain on compound meter. Check repeated 2s at the same place across parts and compare the other staves’ effective rhythms after discounting the false grouping. Require agreement from two other staves before proposing a further note change or altering a possible pickup. The editor keeps each decision separate. A real duplet is still possible.
- **Competing noteheads.** Require two different ordinary head classes predicted at one position in one event with at least 0.90 intersection over union of their boxes. For a proposal require equal stitched pitch, a single voice, an untouched cell and a safe note to remove. Protect accidentals, ties in both directions and curve endpoints. If both copies carry information, leave the question open. No meter is needed for this operation. It removes a tone, never a whole event. The original marks remain visible.
- **Signs.** Reuse low-confidence findings for tremolo strokes and fermatas. A stroke on a distant barline no longer automatically attaches to the nearest note. A whole note can still carry strokes above or below the head. An unattached stroke is a reason to check. Correcting a sign retires its specific warning. If a pair breaks, omit the invalid strokes, keep elapsed time and flag that bar. Changing the signs reopens a checked bar. A fermata applies once to a note, chord or rest.
- **Time and listening.** Write single or paired strokes, one ornament per chord. For a pair show the written values, keep elapsed durations and combine the 2-to-1 time modification with any tuplet ratio. See the MusicXML 4.0 definitions for [tremolo](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/tremolo/) and [fermata](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/fermata/). Measured strokes 1–8 are supported. Zero in an edit removes the sign. Unmeasured tremolos are outside this change. Audition limits very fast repeats to thirty-seconds and at most 64 attacks per tremolo, preserving elapsed time.
- **Grouping.** Apply overrides after automatic grouping and before assigning parts. Retain the printed staff IDs and the latest decision for each gap in both automatic and assisted modes. Reject a join at the top of a page, incompatible known numbering, inconsistent bar totals or barlines that disagree by more than a staff space. A compressed silent group may omit internal boundaries only where the cumulative bar counts still align. A new impossible edit fails before saving. A previously saved choice invalidated later stays visible. The cursor and original comparison follow the ink after renumbering.
- **Warnings.** Place whole-document and whole-part issues once in review and again at export. Keep local warnings with the affected music. At a system break a tie with several possible endings points back to its starting bar. If a meter is absent, a credible page-length discrepancy remains a reason to look. It never rewrites the bar. The decision to move score-wide messages affects the editing queue. The original preview has its own rules.

### Saved projects

The [editor contract](BUILD.md#operations) and [format reference](../../formats.md) specify the wire commands and their storage. Page stages and project index keep version 1. An unmarked stitched score still writes version 1. A score carrying these signs writes version 2. A correction history needs version 2 if either the active transactions or redo stack contains `event.tremolo`, `event.fermata`, `structure.break` or a duration operation with a partner. A beta duration edit retains its original single-event interpretation.

We saved a pitch change in the actual beta service, reopened it in development and reproduced the same export through undo and redo. After adding and undoing a fermata, the beta refused the version 2 redo history. Development could reopen and redo it. After undoing and making a different beta-compatible edit, the new transaction cleared the redo stack. Version 1 was written again and the beta could open it. **Keep a separate copy of the original project for rollback.** Do not edit the version number by hand.

## Results

### Same pages, same reader, before any accepted changes

We replayed the same cached epoch-33 layouts and symbols from 26 Haydn Op. 76 No. 2 pages and 44 Dvořák Op. 51 pages, each read as a separate document without instrument-name OCR. We ran assembly, checking, stitching and export in both the tagged package and the development package. Each proposed correction was evaluated separately on a fresh copy. The editor never sees the reference. These are familiar validation works that informed tuning. They cannot establish accuracy on unseen scans or orchestral scores.

| Measure | Published beta | Development |
|---|---:|---:|
| Pages passing the MusicXML schema | 70 of 70 | 70 of 70 |
| Note F1 | 0.88849 | 0.88849 |
| Reference part-bars with all notes correct | 5,611 of 6,336 | 5,611 of 6,336 |
| Part-bars matching the historical evaluator | 4,615 | 4,615 |
| Same comparison also requiring fermatas and tremolos | 4,513 | 4,605 |
| Tremolo elements matching the reference, out of 133 | 0 emitted | 77 of 84 emitted |
| Fermatas matching the reference, out of 117 | 0 emitted | 75 of 96 emitted |
| Editor cells with reasons to review | 1,548 of 6,340 (24.4%) | 1,125 of 6,340 (17.7%) |
| Wrong-note part-bars located by the editor | 516 of 725 (71.2%) | 622 of 725 (85.8%) |

**Review cost.** The new queue asks for 423 fewer checks, a 27.3% reduction. It picks up 117 previously missed errors and loses 11, a net gain of 106. Of the 117, 112 have a page-length discrepancy alone, two have a weak tremolo, two have a competing head and one has both a length and head warning. All 11 lost cases previously had just a tie warning repeated over the page. A different bar was the source of the ambiguity. There are still **103 note-error part-bars without a local flag**, including pitch and accidental errors. A warning can be useful for reasons other than a wrong note.

**Why other numbers differ.** An editor cell belongs to the scan, a reference part-bar to the edition and an exported part-bar to the reconstructed score. There are 6,340 cells, 6,336 reference part-bars and 6,344 exported part-bars. The beta’s [separate page preview](../../editor/flags.md) caught 601 of the same 725 while tinting 689 exported part-bars. It uses its own rules and unit of work. The queue result above compares Review notes to Review notes.

**Export fidelity.** The two packages agreed on all 70 pages under the original note and bar comparisons. Both matched 21,712 of 24,452 reference notes and emitted 24,422. Output was byte-identical on 47 pages. Under the [additional notation comparison](../../eval.md), 93 previously incomplete bars regained all their signs and one lost agreement, improving 19 pages overall. The single loss is Haydn page 8, cello, reference measure 138. Checking the scan showed two real fermatas absent from the reference. We kept both signs and retained the discrepancy in the result. The corpus contains single-note tremolos. The Octet, hand-built examples and round trips exercise alternating pairs separately.

**Optional corrections.** There were only 13 offers on individual pages. Twelve removed overlapping note readings. One changed two Dvořák notes to sixteenths. Nine more bars matched exactly on notes after those individual trials. Seven also gained exact agreement with the stricter notation comparison. Four still had note errors. No trial reduced the count of correct bars or matched notes. This small, selected sample gives no reliable success rate for the general case.

### Continuous scores, orchestral layout and independent import

- With the same cached pages in sequence the two works retained their original four parts, 1,007 and 579 bar columns, and all 6,344 exported part-bars in order. Both complete MusicXML documents validated, both before and after applying the eligible edits in disposable snapshots. In these OCR-free runs the old page-wide warnings put every cell in the queue. Development marked 724 of 4,024 Dvořák cells and 404 of 2,316 Haydn cells. These numbers specifically stress the effect of warnings that span a document.
- Carrying the meter across pages allowed two more eighth-note suggestions on Haydn page 22. We replayed all 15 offers on the corresponding single pages for comparison with the page references. Eleven additional part-bars matched the reference notes and none lost agreement. This isolates the proposed changes. Comparing complete readings with a continuous reference would require a separately aligned edition.
- On a rendered 18-staff orchestral page we split and rejoined **all 17 gaps** in turn. We repeated this with two more pages in the project. Each of the 34 trials preserved all source cells. Both intermediate and restored MusicXML passed the schema. Every rejoin recovered the original mapping and musical export bytes. Separate synthetic fixtures exercise wrongly separated groups and genuinely successive systems. These tests establish reversibility under the tested conditions. We have no full page from the reported orchestral scan.
- We loaded the two corrected example exports into Verovio 6.4.1 and music21 10.5.2. Both read 39 alternating pairs in the Octet and eight holds in the Adagio. music21 read the four Violin III notes as written halves with a quarter of elapsed time each, in two pairs with two strokes. The extracted Violin III and Adagio bars each lasted four beats. MusicXML schema validity alone would not have shown that.
- Over local HTTP on a Linux CPU, 30 warm pitch saves on the single 18-staff page took 101.9 ms median and 110.9 ms at the 95th percentile. A separate refresh took 7.5 and 9.3 ms. For the six-staff trio page the save times were 55.1 and 57.9 ms, refresh 3.7 and 6.0 ms. These timings exclude page import, first load, engraving on screen and the player’s time.

### Verification on Linux

The release comparison used the exact published tag. A focused Python baseline passed 492 tests, including the rendered validation case run on a compute node. The following checks apply to the development work. Runtime code ended at `c9c1a23` and the continuous-score study at `3dfccd3`.

| Check | Result |
|---|---|
| Python | 1,744 passed. Six skipped in the normal environment. The three slow generator cases passed explicitly and both reader training modules passed all 23 tests in the existing training environment. The counts overlap. A separate run of the 13 editor research tests also passed. |
| Ruff | Lint and formatting passed for 242 Python files under the engine, tests and editor scripts. |
| App build | TypeScript and all three Vite builds passed. Vite still reports Verovio’s bundle size and browser module externalisation. |
| App tests | 238 tests across 18 files passed, including Electron tests under a virtual display. |
| End-to-end | All 67 tests passed in each of three consecutive rounds on a clean archive of the final runtime commit. The tests include undo through the window, paired-note edits, instrument assignments and the four unchanged smoke exports. |
| Real-image walks | Both crops through the service. In Electron, applied and undid suggestions, changed strokes and timing, added a fermata, split and rejoined, and exported MusicXML. Inspected the editor at 1,350 × 825 and 910 × 600. |
| Compatibility | Beta to development, undo and redo across restarts, explicit refusal of the extended redo stack by the beta, and return to a beta-readable history. |

The tests ran on Linux CPU workers with existing Python and Node dependencies. We used the repository’s acceptance harness with a temporary virtual display and local copies of missing shared libraries on those workers. The original comparison preceded Mac packaging and versioning. The [0.2.1-beta.1 Mac build](https://github.com/stases/scorista/actions/runs/50633891613) subsequently passed the engine, app launch, quarantine and update checks. These test builds use ad hoc signing and lack Apple notarization.

### Clicking a hollow note in 0.2.1-beta.2

In the first 0.2.1 beta, clicking the white center of an engraved half note could clear the selection. At that point the pointer reached the staff line or background. The enlarged scan and the buttons beneath the bar already selected the correct pitch.

In Reading, each selectable engraved notehead now uses its own SVG bounding box for pointer events. The target follows the rendered head at any scale and excludes the extent of the stem and the rest of the chord. The existing note identifier still resolves the selection. The fix adds no pitch, duration or score-specific rule. Recognition, editing history, playback and export are unchanged.

The desktop regression test changes a note in the trio fixture to a half and then a whole, selects a different note and clicks the measured center of the hollow head each time. It checks which event is selected. This failed on the earlier hit area and passed with the change. On the Octet example the centers of both hollow heads now select the right event. The manual sequence **3**, **K**, **3** brings the bar from seven to five and a half to four beats. Two undos restore the initial reading. Accepting the suggestion reaches four beats in one action and takes one undo.

## Reproducing the measurements

Run from the root of the development checkout in a prepared environment. For this cluster use CPU allocations. `SCORISTA_DATA` selects the existing data root, `PREDICTIONS` the cached validation predictions with one directory per work and page, `MODELS` the deployed reader and layout, and `BETA` a clean checkout of the published tag. Use the development scripts for both halves of each comparison. The first run imports the beta engine. The second imports the development engine. Use a fresh private directory on temporary storage. The scratch exports should be discarded when the comparison is complete.

```bash
set -eu
test "$(git -C "$BETA" rev-parse HEAD)" = "$(git rev-parse 'app-v0.2.0-beta.1^{commit}')"
WORK=$(mktemp -d)

PYTHONPATH="$BETA/src" python scripts/editor_v2/review_check.py "$PREDICTIONS" --export-only "$WORK/old"
PYTHONPATH="$PWD/src" python scripts/editor_v2/review_check.py "$PREDICTIONS" --previous "$WORK/old"
PYTHONPATH="$BETA/src" python scripts/editor_v2/review_check.py "$PREDICTIONS" --documents --export-only "$WORK/books"
PYTHONPATH="$PWD/src" python scripts/editor_v2/review_check.py "$PREDICTIONS" --documents --previous "$WORK/books"
PYTHONPATH="$PWD/src" python scripts/editor_v2/line_heads.py "$MODELS"
```

The page scripts restrict references to the two validation works through `realguard`. The paired run writes only temporary predictions and queue positions. No reference XML is copied. The continuous run requires the complete sequence for each work. It also checks the effect of applying all its proposals on a disposable snapshot. No bulk-accept control is exposed in the app.

```bash
ruff check src tests scripts/editor_v2
ruff format --check src tests scripts/editor_v2
python -m pytest -q -rs
python -m pytest -q scripts/editor_v2/test_probes.py
python -m pytest -q -m slow tests/generator/test_labels.py
# In the training environment with PyTorch
python -m pytest -q tests/reader/test_train_v2.py tests/reader/test_train_script.py
# In the app environment with a display
(cd app && npm run build && npm test -- --maxWorkers=3)
# On the cluster with the repository's standard prerequisites
mkdir -p logs
sbatch --output=logs/app-e2e-%j.out jobs/app_e2e.sbatch all 3
# PROJECT must be a prepared disposable project
python scripts/editor_v2/latency.py "$PROJECT" --repeats 30
```

The standard batch job provisions dependencies. For this review a clean archive of the runtime commit used the same fixtures, runner and three passes with existing dependencies. The private images are outside the test suite. Reproduce the musical cases with the original images only with permission or use the synthetic regression tests. No validation scores or reviewer data belong in training.

## Trying the source build on a Mac

The comparison used a local branch. A Git bundle containing the changes since the original release tag can move that snapshot to a separate checkout. The bundle contains source and tests. Building still needs the normal model and package sources. In an existing clone set `BUNDLE` to the absolute path of the copied bundle and `DEST` to a new absolute worktree path. The following uses a new local branch. If the beta tag already exists locally the first fetch is unnecessary.

```bash
git fetch origin tag app-v0.2.0-beta.1
git bundle verify "$BUNDLE"
git fetch "$BUNDLE" refs/heads/review/020-corrections
git worktree add -b try-review-020 "$DEST" FETCH_HEAD
(cd "$DEST" && unset SCORISTA_ENGINE_CACHE && packaging/build-mac.sh --build-only)
```

The project’s build script targets macOS 15 or later on Apple silicon and uses Git, Node 22 or later, npm and uv. This command keeps the engine cache inside the fresh worktree and leaves the installed app in place. Confirm the commit printed in the build log against `git -C "$DEST" rev-parse HEAD`. Early snapshots used the same version string as the original beta. Quit the installed app, then run `open "$DEST/build/mac/Scorista.app"` after a successful build. Both use the same local library. Use a fresh import or a backed-up throwaway project. Avoid the updater when testing the branch.

## What to try next

1. **Repeat the original comparison.** With permission, obtain the same two Octet pages from the clean and scanned editions, the full troublesome orchestral page with margins and its neighbours, the build identifier, and ideally the pre-edit MusicXML or a project copy. Keep the two editions separate. Locate where their layout, mark detections and assembled music first diverge.
2. **Have a musician try the copy.** Ask for the two opening bars, a genuine duplet or unison to leave alone and an orchestral join. Record time to a correct bar, unwanted suggestions, undo use, missed mistakes and whether the target notation program preserves the exported pairs, ties and holds. Verify the clean case remains clean. Test a genuine multi-bar rest before a new section.
3. **Improve automatic layout with intact pages.** Compare continuations using aligned barlines, repeated clefs, labels, brackets and expected players across adjacent systems. Count displaced bars, silent parts inserted in error and correct part identities. Show an uncertain boundary for confirmation when two groupings fit. Keep the manual repair.
4. **Investigate remaining scan errors.** On new, eligible material stratify results by line versus space, ledger lines, print weight, resolution and font. Include both directions of error, legitimate duplets, true unisons, multiple voices, hollow tremolo heads and off-staff ink. Test matched degradation and targeted reader changes on different works than those used to set rules. Preserve the quartet baseline and check notation separately.
5. **On the musician’s Mac.** Keep the previous app and project available, confirm the new version in About and compare exports in the musician’s notation program.
