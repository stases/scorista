# Correcting a score, one bar at a time

My reading. Put the scan beside the exported notes. Let the musician hear a bar, fix it in place, check it, or export immediately.

Measured. A quartet page had 18 differing part-bars, each one instrument in one measure. Five rhythm warnings found five of them. One key correction restored inherited B-flats in four bars.

```text
Page 1 · Violin I · Bar 9                 Order [By part ▾]      [Export…]
Scan                 │ Exported notes                 │ [Play] [With previous]
one flat · ♯ before C│ no flats · C natural           │ [Use previous key…]
                     │ Preview: Violin I, bars 9–13   │ [Cancel] [Apply]
[Previous] [Next]    [Check notes and next]           32 / 68 checked
```

Decisions for the owner

- Start with a player correcting notes and timing, or require edition-quality signs and training labels at launch? I recommend the player, with separate review evidence for the owner.
- Ship a plain bar audition and range edits with the first correction loop, or start with silent single-note edits? I recommend sound and range edits.
- Start the walk by system, by part, or by doubt? The joined design (`README.md`) takes by part as the default, with one control to switch and Return to check and advance. This document first recommended by system.
- Time the current editor against the prototype before fixing the interaction design. Use 30 seconds as the common-fix target. The break-even time depends on the score.

## One review pass

My reading. Open at the last saved bar, part, goal and zoom. On a new document, Review notes opens the first staff of the first readable system. A system is the group of staves played together. A cell is one printed staff between barlines. Piano can have two cells per part-bar. The screen says “Viola · bar 8”, “3 of 4 beats” and “5 to check”.

Click either pane, including blank space between a staff’s barlines. Outline the same staff and bar in both. Show the previous and next bar faintly. Keep the outlines anchored while the score changes. On narrow windows stack the two crops. The scan is the authority for ink. The saved, stitched score drives engraving, playback and export. The rhythm row remains selectable when a glyph lacks a link. Match by staff and measure identity across the two panes. If system or bar counts disagree, show “Cannot match this system” and open its boundaries. [Preview and measure matching](../../../app/src/shared/flow.ts) · [Scan hit testing](../../../app/src/renderer/edit/hit.ts) · [Local bar preview](../../../app/src/renderer/edit/bar.ts)

| Order | What Next visits | What happens at a difficult boundary |
|---|---|---|
| By system | First bar, top visible staff to bottom, then next column, system and page. Return checks one staff. | A printed multi-bar rest has one target with its covered range. A divided measure keeps both printed fragments. Show their shared measure and separate review states. |
| By part | Follow the chosen instrument across systems and pages. On piano, visit both visible staves at each bar. | Skip hidden rows. If assignment is uncertain, show the neighboring systems and ask which printed row belongs to this part. Never silently follow the old row number. |
| By doubt | First shared layout and part questions, then duration, overlap and empty bars, then uncertain spans and weak marks. Within a tier, use page, system, bar and staff order. | Visit each unchecked cell once with all its reasons. Give unlocated reasons a page entry. End with “No open reasons · Continue with unchecked bars”. Missing glyphs can have no score. |

Keep the part or document scope visible beside the order. The order selector keeps the current bar. Previous and Next move without checking. Return advances through pending cells in the chosen order. Previous can revisit a checked bar. At the end show the remaining count and a choice to visit earlier skipped bars, switch scope or export. No automatic wrap. Go to bar resolves repeated numbers with page and part labels. Back to review restores the saved cursor. Hold the current queue position through a save. Insert newly reopened work in the pending list with a link back to its cause.

Measured. The old editor’s `neighbourCell` works within a layout and can fall back to row index. Its `stepFlag` walks warnings, wraps and can stop twice at one cell. The standalone `cellsToCheck` tints duration, overlap and empty cells. Stitched part and layout questions have other locations. No function supplies a ranked, cross-page review walk. Build the first doubt order from named reasons. A calibrated probability or note-class runner-up needs new evidence. [Navigation](../../../app/src/renderer/edit/hit.ts) · [Existing stepping](../../../app/src/renderer/edit/EditApp.tsx) · [Preview reasons](../../../app/src/shared/flow.ts) · [Checks](../../../src/scorista/checks/__init__.py)

### What the musician has checked

My reading. Choose Notes and timing or Printed notation. The first includes pitches, rests, timing, voice and sounding ties in the chosen part. The second requires comparing signs and the whole printed bar as well. If the editor cannot represent a sign, leave that pass open. Keep the two counts separate. A notation check includes the notes check. For training, open Show marks, inspect positions, classes and ownership, then choose Labels checked. Record the label scope separately from printed notation.

Return is a positive statement about this staff-bar at this saved revision, even if it had no warning. A user can also check in place or withdraw a check. Looking, playing, editing, dismissing a warning, and applying a change across a range each have their own effects. None confers a check on another bar. A completed audition can record “heard”, scoped to solo or ensemble. Interrupted playback confers no completed audition. A checked bar may retain a reason, such as a deliberate pickup.

An unrelated edit preserves a check. Reopen affected checks when the notes, their interpretation or their reference ink change. A changed tie can reopen two cells. A changed part or key can reopen later pages. Moving a glyph without changing its music can reopen a label check alone. A split or merge replaces the previous targets. Show the new denominator and retain a way back. Undo restores review evidence for the restored revision. The existing `Service.right` already accepts every extant cell ID. The restriction on an unflagged bar is in the renderer’s `markRight`. The current Boolean and page acceptance lack these scopes. [Service](../../../src/scorista/service/app.py) · [Renderer](../../../app/src/renderer/edit/EditApp.tsx) · [Project format](../../formats.md)

### Hearing and pacing the pass

Play solos the focused staff, or both staves of a selected piano part. Ensemble plays the same measure across parts. With previous gives a one-bar lead-in, including a system or page break. Start at the current bar when there is no predecessor. Offer Play from here and Stop. Use one plain local instrument initially. Follow the saved pitches, tempo, onsets, rests and tie endpoints. Sound an incoming tied note at the clip start. Avoid reattacking it at an interior barline. Highlight sounding heads and their scan anchors. Keep rests visible. Stop on edit or navigation. A bar audition plays the passage once as written. Enter at the selected measure, even inside a repeat. Neither finishing a clip nor a clean beat total checks a bar.

Show the assumed tempo and written/sounding setting. Unknown instrument settings warrant “Playing at written pitch”. The orchestral example below shows the consequence. Repetition and grace timing need their own tests. The local Verovio toolkit can create MIDI. A player, clip scheduler, tempo control and note identities for the moving cursor are still needed. [Renderer toolkit](../../../app/src/renderer/verovio.ts) · [Transposition contract](../../stitch-parts.md)

My reading. Put “About 40 minutes left at your pace” beside the scope. Its detail might read “120 unchecked in this part · 20 seconds each including fixes”. For a mixed pass, multiply the unchecked counts with and without reasons by the recent mean active completion time in each group, then sum. Keep the most recent 20 completed cells per group. Include listening, corrections and visible save waits. Attribute group work once across its reviewed targets. Pause the clock while the window is inactive, or after a minute without input, audio or an active save. Do not divide by zero or treat skips as completions.

Show “Learning your pace” until five completions in each represented group, or show an explicitly partial estimate. Recompute after changing scope, skipping pages or applying a range edit. Freeze the displayed estimate during an open gesture. Round to minutes and prefix “about”. The calculation describes the chosen pass only. Expose open staff assignments, unread pages and unestimated work separately. The musician may hide the estimate. No user pace has been measured.

### Good enough, export

My reading. Keep Export available once a saved musical reading exists. “Good enough, export” opens one sheet with the saved revision, scope, checked counts, outstanding reasons and omitted pages. A stopped import can export the readable pages. An unfinished edit offers the last saved revision or a chance to finish saving. There is no minimum review count. The native Save dialog follows. Reopening the project returns to the same pending bar.

Write the review summary into the MusicXML itself, including the score inside compressed MusicXML. Use a named `identification/miscellaneous/miscellaneous-field` containing a versioned review manifest. Include the revision, goal, stable part ID, staff, exported measure index plus displayed range, source page and fragment where needed. List unchecked ranges, heard-only passages, explicit label checks, omitted pages and unresolved warnings. Name the scope of any part-only export. A zero count has an empty list. Preserve a local snapshot because another notation program may discard custom metadata. Keep filenames and reviewer identities out of it. [MusicXML metadata element](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/miscellaneous-field/) · [Current writer](../../../src/scorista/export/musicxml.py)

For example, after checking violin I bars 1–17 on the quartet page, export “17/68 checked for notes · 51 unchecked”. List P2, P3 and P4, staff 1, measures 1–17 each. All 68 remain unchecked for printed notation. A listened-through ensemble page can export “4 bars heard together · 0/72 staff-bars checked”. A corpus export can use the separate label checks and per-mark provenance. Unchecked cells with no warning remain identifiable. These review fields, range encoding and export controls are proposals.

## Three walks from Review to Save

Measured. SLURM job 319496 read three page images afresh at commit `5c1ea16`. It used the release FP32 ONNX layout and epoch-33 reader on eight CPU threads. Each page ran alone through `load_models`, `read_page`, `reassemble`, `rescore` and the MusicXML writer. Each run retained page, layout, symbols, events, score and exported XML under `$SCORISTA_DATA/tmp/night/ed2-flow/319496/{trio,quartet,orchestra}/`. The measurement and replay scripts are archived under `$SCORISTA_DATA/tmp/night/ed2-flow/recipe-319566/`. The diff, flags, event lists and inspected crops are in `$SCORISTA_LOGS/night/ed2-flow/319496/`. [Reader](../../../src/scorista/pipeline/read.py) · [Assembly and stitching calls](../../../src/scorista/pipeline/edit.py)

| Page and reference | Systems × staves, bars | Part-bars exact before | Wrong in the comparison |
|---|---|---:|---|
| Trio fixture, generator score | 2 × 3, 6 bars | 15/18 | Two ends of one tie and one printed natural |
| Haydn Op. 76 No. 2, PDF page 1, LEGATO page XML | 4 × 4, 17 bars | 50/68 | 18 part-bars, including 11 with reference staccato differences |
| Beethoven Op. 21, movement 1, clean A4 page 1, source MusicXML bars 1–4 | 1 × 18, 4 bars | 60/72 | Both C horns and contrabass sound an octave high in every bar |
| Same Beethoven reading, generator score at written pitch | Same page | 61/72 | Eleven printed accidental fields differ. The ink supports all eleven predictions. |

The quartet image and XML were opened inside `realguard.read_real` callbacks after `manifest` selected IMSLP28078. The orchestral render is `a4/beethoven21_1/clean`, with resting staves shown. The rendering recipe identifies Op. 21 as a layout-validation work. The original OpenScore movement supplies sounding transpositions. The generator score for the visible bars supplies a separate written-pitch check. These references answer different questions. [Guard](../../../scripts/scan_look/realguard.py) · [Render recipe and validation status](../../../scripts/pipeline_check/orch.py) · [Fixture score](../../../tests/data/fixtures/trio/score.json)

“Wrong” below enumerates every non-exact part-bar in the default aligned `compare_musicxml` report. No bar moved in alignment. Articulation, printed accidentals, ties, grace, pitch, voice, onset, duration, bar length and signatures enter that comparison. Slurs, dynamics, text, beam appearance, repeats, part names and layout do not. The separate direction inventory below identifies further editorial work. Agreement on notes cannot certify an edition. [Evaluator and ignored fields](../../../src/scorista/eval/musicxml.py)

My reading. These are paper walks through the proposed controls. Start with the read page open, fresh review history and the By system order. The joined default is By part; the input counts below do not depend on the order. Click Review notes once. Compare both panes at every stop. Press Return once per staff-bar, including unaffected bars. On the final bar it checks and stays at the end. Finish with ⌘E, Return on Good enough, export, Return on the native Save panel. Use a fresh filename and the suggested location. These four common inputs include entering review and saving.

One input is one click, keypress, shortcut chord or completed drag. No free preselection, typed text, clipboard content, model suggestion or automatic check is assumed. The tables count extra inputs at the stated stops. A drag across the rhythm row selects a contiguous run in one voice. All changes remain in the selected bar until Return. P plays a solo, L plays it with the preceding bar, Shift+P plays the ensemble. Wait for each clip to finish. The time table prices inputs only. Examining the music, playback, rereading and saving take real time as well.

### Trio · a tie with two addresses

Measured. From the fixture PNG, all 18 part-bars matched the reference on notes alone. The scan clearly prints a natural on the first F in viola 5. The generator XML omits that display field. The second F inherits the first. Keep both pitches and the visible natural. The two cello mismatches describe one lost tie at a system break. The earlier slur fragment is unresolved in the predicted score. [Fixture notation](../../../tests/data/fixture_trio.mei) · [Documented printed natural and ties](../../formats.md)

| Stop in the walk | Compare and act, in order | Extra inputs |
|---|---|---:|
| Cello 3, last D4 half note | P. Click the D4. T opens both endpoint crops. Click the D4 quarter at the start of cello 4. Replace the dangling fragment with this tie. Leave the simultaneous violin slur and tie alone. | 4 |
| Cello 4, first D4 | L. Listen across the break for one sustained D4. The stop now belongs to the same tie. | 1 |
| Viola 5, beat 2 | Compare the natural with the ink. Keep it. | 0 |

Walk bar 1 violin, viola, cello, then the same three rows for bars 2–6. On viola 2 compare the two voices separately. On cello 3 inspect the outgoing endpoint, save the tie and then check this bar. On cello 4 hear the incoming endpoint before checking. The full route is 1 entry + 18 Returns + 5 listed inputs + 3 export inputs = 27. In the score replay the tie restored both discrepancies. The remaining one is the printed natural. For a print pass, inspect the omitted Allegro and piano on violin 1, piano on cello 1 and forte on violin 6. The crescendo on violin 5 ends at 3/4 in the reading and on beat three in the fixture. The three instrument names also need transcription. These take zero inputs on this notes pass and remain unchecked.

### Haydn · one sharp, one key and an overlong run

Measured. The five `bar_duration` cells were viola 8 and violin I 11, 13, 15 and 17. All five differ from the reference. Thirteen further differing cells would be missed by that rhythm-first view. For example, violin I 9 has a full four beats and an erroneous change to zero flats. The unflagged staccatos in violin II 1 are visible on both groups of three eighths. The app’s score also contains curve questions, in addition to the five duration warnings. This is one page from a validation work used in development.

I and II below are violins, Va is viola and Vc is cello. Locations such as 3/8 are elapsed fractions of a whole note from the bar start. Duration keys 3 and 4 mean eighth and sixteenth. S on a mixed range adds staccato to every sounding event in the range, preserving existing staccatos and skipping rests. In the table, selecting a single note means one click. “Drag” includes both endpoints.

| Bar, part | What the chain got wrong and the exact repair | Extra inputs |
|---|---|---:|
| 1 II | Six A3 eighths lack dots. Drag first to last A3 across the rest, S. | 2 |
| 1 Vc | LEGATO marks the opening D2 staccato. Hold Space for clean ink. The enlarged crop shows a forte below the head, without a clear dot. Keep the reading and leave printed notation unchecked. | 1 |
| 2 II | First three B♭3 eighths lack dots. Drag their three heads, S. | 2 |
| 5 II | Two of six A4s lack dots, at 1/8 and 3/4. The printed pattern applies to all six. Drag first to last, S. | 2 |
| 6 Vc | Last three E4 eighths lack dots. Drag those three, S. | 2 |
| 8 Va | Half, quarter and eighth rests are already in the saved events. The final staccato F5 is absent. N for Add note, 3, click F5 at 7/8 on the staff grid, S. P to verify the late entry. | 5 |
| 9 I | The key changed to zero flats and the first C6 lost its sharp. Click the key, choose Use previous (one flat), Apply. Click the first C6, click Sharp. The explicit B♭5 stays. Inherited Bs recover in 9, 10, 11 and 13. | 5 |
| 9 Va | E5 at 0 and D5 at 3/8 lack dots. Drag E5 through D5, S. | 2 |
| 10 I | B♭3 is restored by bar 9. Dots are missing on it and the following A3. Drag B♭3 through A3, S. | 2 |
| 11 I | B♭4 is restored. Last E4 is an eighth, extending the bar to 17/16. Click E4, 4. | 2 |
| 12 I | Click the C♯4 at 1/4, S. | 2 |
| 12 II | The first two chords lack dots. Drag across those chords and the intervening rest, S. | 2 |
| 13 I | The twelve attacks are present, in order. The bar lasts 41/32. Click the voice-row heading, 4 for all twelve. Drag attacks 5–8, 3. P. The result is four sixteenths, four eighths, four sixteenths. The carried key supplies B♭5. | 5 |
| 14 I | The old comparison counted a change back to one flat. After bar 9 it is an ordinary restatement. Check it as printed. | 0 |
| 15 I | One E4 eighth shifts the run. Click the E4 at 1/8, 4. Subsequent onsets move back one sixteenth. The pitches already form the printed scale. | 2 |
| 15 Va | Three missing dots on B♭ at 1/4, 3/8 and 1/2. Drag those three, S. | 2 |
| 16 Va | Click fourth B♭4 at 3/8, S. | 2 |
| 17 I | First B♭5 after the rest is a quarter. Click it, 3. The next two attacks fall at 3/4 and 7/8. | 2 |

Walk I, II, Va, Vc at bars 1 through 17, doing the listed actions before that cell’s Return. The full route is 1 + 68 Returns + 42 listed inputs + 3 = 114. A literal response to the diff would insert three rests at viola 8 and replace four pitches in violin I 15. The evaluator discounts silent-only voices and pairs notes by shared time and pitch. The stage events expose the smaller corrections. [Event matching](../../../src/scorista/eval/compare.py) · [Rest normalization](../../../src/scorista/eval/musicxml.py)

Measured. Job 319566 replayed the ink-led corrections on a copy of the saved score. All 68 part-bars matched LEGATO on notes, and 67 matched on all counted fields. Cello 1 accounts for the difference. A separate replay adding the reference staccato gave 68/68 in job 319514. The replay modeled the key’s pitch consequences and same-voice onset shifts explicitly. These verify musical outcomes. Interaction times still need a user trial.

The straight-through pass leaves form and expression unchecked. All four exported parts contain extra forward repeat signs in bars 1, 8 and 11 relative to LEGATO. For a performed-order pass, inspect those three printed boundaries. On each confirmed false repeat, click boundary → Plain barline → Apply across system. Three such changes add nine inputs to the walk. A form edit applies once to all four parts.

Direction markup differs on violin I 1, 5, 9, 10, 13 and on violin II and viola 1, 5, 9, 10. Cello differs in 1, 5, 6, 10. Before edits, slur endpoint timing or counts differed on violin I 13 and 15, violin II 5, viola 4 and 14, and cello 7. Beam markup differed on violin I 13, 15 and 17. Violin I 16 lacked the reference trill. Some endpoint times move with the rhythm repair. These are inspection addresses for the print pass. They carry zero inputs in the timed notes pass.

### Beethoven · the ensemble can sound wrong with every written note right

Measured. There are four columns of 18 visible staves. The release found all 72 cells. Its sole page-check entry was a system-layout warning anchored to staff 1, bar 1. Its stitched score separately warns about transposition. It calls the instruments Part 1 through Part 18. Pairing source parts by ID gave the following complete inventories.

| Reference and bars | All affected parts | What to do |
|---|---|---|
| Source, bars 1, 2, 3, 4 on each row | P9 C horn 1, P10 C horn 2, P18 contrabass. All 12 part-bars sound one octave high. The source declares an octave change of −1 for each instrument. | Set the sounding interval on these three parts. Keep the written pitches. |
| Generated reference, bar 1 | P2 flute 2, P4 oboe 2, P5 C clarinet 1, P14 violin I. First B♭ has a printed flat. | Keep four flats. |
| Generated reference, bar 2 | P4 oboe 2 and P14 violin I. First B has a printed natural. | Keep two naturals. |
| Generated reference, bar 3 | P1 flute 1, P3 oboe 1, P14 violin I. First F♯ has a printed sharp. | Keep three sharps. |
| Generated reference, bar 4 | P14 violin I and P15 violin II. G♯ at 3/8 has a printed sharp. | Keep two sharps. |

Click Review notes. Before checking the first cell, click Parts. Beside the paired scan labels, tick rows 9, 10 and 18. Click “Sounds one octave lower” and Apply to the preview of 3 parts × 4 bars. Those six inputs produce one undoable change. Confirm the system’s 18 rows against the scan. In each column Shift+P once at its first row. Listen, then compare and Return on rows 1–18 individually. The eleven incidental signs take zero correction inputs. Finish with the three export inputs. Total 1 + 6 + 4 auditions + 72 Returns + 3 = 86.

Measured. Adding the three source transpositions to a copy of the XML restored 72/72 exact source part-bars, including 24 sounding octave differences. The release writer needs a new transposition setting for this flow. The notes pass leaves names and expression open. A separate direction-markup comparison differed in bars 1, 2 and 4 of P1–10 and P14, bar 4 of P11–13, and all four bars of P15–18. This direction inventory compares element content. It does not measure audibility. This clean full-staff page says little about a condensed scan.

For a player stopping after the ensemble sounds right, use the same six setup inputs, then Play ensemble from here once and export. That route takes 11 inputs including entry and export. It records four heard columns and 72 individually unchecked cells. It does not identify which inner part a listener could distinguish. A corpus builder needs a different pass.

### Where the design spent the time

| Complete route | Inputs | 2 seconds/input | 5 seconds/input | 10 seconds/input |
|---|---:|---:|---:|---:|
| Trio, solo and lead-in, six columns | 27 | 0:54 | 2:15 | 4:30 |
| Haydn, notes and the listed signs, 17 columns | 114 | 3:48 | 9:30 | 19:00 |
| Beethoven, ensemble and individual staff review | 86 | 2:52 | 7:10 | 14:20 |
| Beethoven, ensemble-only exit | 11 | 0:22 | 0:55 | 1:50 |

Times are minutes:seconds. At a hypothetical quarter = 60, Beethoven’s four 4/4 auditions add 16 seconds if heard to the end. The quartet’s two 4/4 solos add eight seconds. The trio’s solo bar and two-bar lead-in in 3/4 add nine. Input estimates omit these seconds, visual search, decision time and rendering. At five seconds per input, the Haydn route plus its two clips is 9:38 before visual and system waits. None is a stopwatch measurement. Chain times on this CPU were 1.4, 5.1 and 7.0 seconds respectively, from page read through comparison, with models already loaded.

My reading. The 68 confirmation keys alone cost 5:40 at five seconds per input. Keep the explicit Return for someone attesting each cell. Give a listener continuous ensemble playback and the honest early exit. Violin II 1 would take twelve inputs to select and dot six notes separately. One range and S take two. Violin I 13 would take ten inputs to change five wrong values individually. Setting the voice then the middle group takes four. At ten seconds per input that is still 50 seconds including the check, before listening. The dense-bar case misses the target. Give the user a visible rhythmic pattern and audition before suggesting a model re-read.

## One change across a passage

My reading. A range takes several inputs to specify and one Apply to change the score. Start from the musical edit. Open Apply to… beside it. Preview against the saved revision. Show the operation in words, its start and stop, the number of matches, excluded targets, and which previous checks would reopen. Keep the current bar on screen. Clicking any preview row shows both crops, old/new notes and a short audition. All targets for Apply are visible in a scrollable list. Changing the selection updates the count. Cancel costs no history entry.

| Scope | Rule for including music | Example, preview and exceptions |
|---|---|---|
| This staff from here | Identify the part and its staff within the part, starting at the selected onset. Carry a clef, key or time through page turns to the next explicit change of that kind. Offer a chosen end or document end separately. | “Violin I · previous key, one flat · bars 9–13 · next printed signature at 14.” Show newly pitched notes, preserved local accidentals and the first bar outside the range. A later differing sign requires an explicit override to cross. A missing row retains the carried state. |
| This row belongs to… | Select an instrument and system range. Match later occurrences by verified staff assignment. For a swap, show both rows together. Rename a part or set its sounding interval on its persistent part ID. | “Cello and viola swap on systems 3–5.” Preview before/after names, pitches, hidden rows and tie endpoints. Stop at competing assignments. A later full system anchors the proposed order. For Beethoven, tick three rows and apply a single interval. Each part keeps its own name. |
| Same bar in parallel parts | Choose a corrected source voice and matching destination voices in the same score measure. Offer a rhythm-only copy by ordered attacks and rests, with explicit onset and written duration. | Show one rhythm row per part and the actual pitches retained. Require matching attack/rest pattern, event count, time span and tuplet grouping. A chord occupies one attack. Skip unmatched pickups, ambiguous voices, ties made incompatible and missing rows. Show why. A different pitch or instrument is normal. Copying an entire part or replacing its notes is a different command. |
| All similar marks | From the selected mark or notes, choose the property, old value, new value and search scope. Default to the selected passage and staff. Search exact class/position family for a glyph, or musical attributes for an event. | A printed passage of detached eighths can select equal-duration notes in a voice and set Staccato. Exclude rests and preserve already marked notes. A missing dot has no detector record to search for. The scan or an explicitly selected rhythm identifies candidates. For glyph relabeling, show neighboring ink and before/after symbols at each match. |

For example, the two C horns in Beethoven bar 3 each have a half and two quarters. To copy a repaired pattern, select horn 1’s voice, choose Apply to… → Parallel parts, tick horn 2, inspect and Apply. Preserve each part’s written pitches. That page already has the right rhythm. The proposal should show zero changes and leave history untouched. Repeated wrong clefs at successive system starts are a different case. A carried clef stops at a differing explicit sign. Use Similar marks on the selected staff to preview each printed recurrence and exclude a genuine mid-piece change.

An empty match explains why Apply is unavailable. Manually edited or checked targets start excluded and can be included individually. A hidden staff has no ink target. A change of part assignment must precede copying a rhythm into that part. If a target has changed since preview, refresh the list and require another Apply. A background re-read cannot silently enlarge it. Undo restores every affected page, notes, flags, checks and part settings in one transaction. Redo restores exactly those targets. Retrying one apply after a disconnect must recognize the earlier transaction. Autosave and restart must see either the entire change or its predecessor. The existing journal supports commits and undo of a page operation. A document-wide grouped change needs support from the edit model. [Project history](../../../src/scorista/service/project.py) · [Partial re-runs](../../../src/scorista/pipeline/edit.py)

## Keyboard and pointer

My reading. These are local bindings while the score surface owns focus. Every mapped action has a visible pointer control. Tab and Shift+Tab reach those controls, Enter activates the focused control, arrows move within a list, and Escape closes it. Geometry has editable bounds and step buttons as an alternative to dragging. Pointer-only users can choose pitches, durations, intervals and ordinary part names from pickers. For a custom string or filename, a mouse user can paste via the field menu or use the macOS Accessibility Keyboard.

| Action | Key or keyboard route | Mouse-only route |
|---|---|---|
| Enter review, scope, order or goal | Tab to Review notes, Return. Tab to Order, Scope or Goal, choose with arrows and Return. | Click Review notes, then By system / By part / By doubt, part filter or review goal. |
| Walk without checking or visit another cell or page | Left / Right. Tab to page strip or Go to bar, choose page, bar and staff. | Previous / Next, thumbnail then click a staff-bar in either pane, or Go to bar lists. |
| Visit a doubt or resume the walk | D / Shift+D. Tab to Back to review. | Next doubtful / Previous doubtful, reasons list or Back to review. |
| Check and advance, check in place, reopen or verify ink labels | Return on score. C toggles this goal in place. Tab to Labels checked in Show marks. | Check and next or the current goal’s Checked box. Show marks → Labels checked. |
| Show the estimate or inspect remaining work | Tab to Progress, Return, then choose details or Hide estimate. | Click the progress count, open remaining bars or Hide estimate. |
| Select event, head, curve, mark or reason | J / K next / previous event in the voice. Tab to linked heads, marks or reasons, choose with arrows and Return. | Click the note, stem, curve, rhythm block or reason. Pick the chord member when needed. |
| Select a same-voice run, or all events of that voice in the bar | Shift+J / Shift+K extend from the focused event. Tab to voice heading, Return selects its events. | Drag between events, click the voice heading, or choose Select range and click its endpoints. |
| Hear solo, ensemble, lead-in or continuing passage and stop playback | P / Shift+P / L. Press the active play command again to stop. Tab to Play from here, ensemble or tempo options. | Play, Play together, With previous, Play ensemble from here, tempo control and Stop. |
| See bare ink, expose boxes, zoom | Hold Space for clean scan, release to restore. Tab to Show marks. ⌘+ / ⌘− / ⌘0 zoom. | Clean scan toggle, Show marks, zoom buttons, Actual size. |
| Pitch and printed accidentals | Up / Down steps one written staff position on a head. Tab to Pitch, choose letter, accidental and octave. Printed sign has its own picker. | Click a head, Step up/down or its pitch buttons, Sharp/Flat/Natural. Printed accidental selects Show, Hide or Courtesy independently of sounding pitch. |
| Duration, dot, articulation, rest or voice | 0 whole, 1 half, 2 quarter, 3 eighth, 4 sixteenth, 5 thirty-second. Period adds/removes an augmentation dot. S sets staccato on selection, clears it if all have it. Tab to other properties. | Click the written value, augmentation dot, Staccato, other articulation, Make rest, voice or tuplet controls. Choose Shift following or Keep onsets. |
| Add one note or rest | N, duration digit, arrows in onset/pitch grid, Return places it. Tab to Note/Rest for a rest. | Add note or Add rest, click value and grid position. The new event stays selected. |
| Tie/slur and choose endpoints | T on a selected head or curve opens or converts its span. Choose endpoint with J/K and Return when needed. | Click Tie/Slur on a head or curve, then the destination head in the paired crops. Choose Unresolved if it continues beyond the available music. |
| Draw, reclassify, resize or delete a mark | A opens Draw. Choose glyph, set corners on the grid, Return. Tab to class/geometry. Delete or Backspace removes the selected object. | Draw, glyph picker, drag the box or stroke. Select a mark and choose glyph or drag handles. Delete selection. |
| Edit a signature, boundary, repeat, staff, part, instrument or sounding interval | Tab to header, Boundaries or Parts. Choose property/row, adjust value or grid point and activate preview. | Click signature or Parts, then the value, part name, row or interval. In Boundaries drag the bar box or line, Split here, Merge, Plain barline or Repeat. Staff lines have their own handles. Inspect neighbors and Apply. |
| Range, parallel rhythm or similar marks | B opens Apply to… for the selected change. Arrows select scope. Tab to targets and Apply. | Apply to… → This staff from here, Parallel parts or Similar marks. Tick or untick targets, inspect and Apply. |
| Re-read, compare, save conflict, retry or cancel | Tab to Bar actions → Re-read…, compare results and focus Use re-read or Keep current. Escape cancels the proposal. | Bar actions → Re-read…, compare, Use re-read, Keep current or Retry. On a conflict choose each displayed version. |
| Undo and redo | ⌘Z / ⇧⌘Z with score focus. | Undo / Redo buttons or Edit menu. |
| Export, stop early, shortcuts | ⌘E, Return on Good enough, export, Return to Save. ⌘/ for key help. | Export… → Good enough, export → Save. Choose Selected part in that sheet for a part-only export when available. Click Keyboard shortcuts. |

Measured against the code, checked against published defaults. Electron installs the app’s menu through `setMenu`. It already owns ⌘O, ⇧⌘O, ⇧⌘D, ⌘E, ⌘Z, ⇧⌘Z, ⌘1/2, zoom and ⌘/. Reuse the appropriate menu command once. The older editor reserves ⌘Return for Accept Page. Keep that command out of this review surface because one Return must never certify a page. macOS also uses ⌘E for Find selection in text. Keep text-field commands native while typing and route Export through the visible button there. Leave ⌘Space, Control+arrows, ⌘Tab, ⌘Q/W/H/M and standard clipboard shortcuts to the system or menu. [Application menu](../../../app/src/main/main.ts) · [Apple shortcuts](https://support.apple.com/en-us/102650) · [Electron menus](https://www.electronjs.org/docs/latest/api/menu) · [Local shortcuts](https://www.electronjs.org/docs/latest/tutorial/keyboard-shortcuts)

In review, replace the older renderer’s global key handlers. It takes Space for ink, Tab for marks, arrows for nudging and letters for tools. The preview also takes arrows for pages. Mount one handler at the review surface, suppress browser scrolling there, and ignore modifiers other than those listed. Scope bare digits and letters away from text, menus, button focus, assistive navigation and input-method composition. Space activates a focused button normally. Return on Apply applies once and restores score focus. Consume the keypress there. Ignore key repeat for checks, toggles, applies and deletion. Release clean-scan peek on window blur. Native menus have a single dispatcher to avoid double undo or export. Keyboard-only and pointer-only runs on an actual Mac remain to be tested. [Existing editor](../../../app/src/renderer/edit/EditApp.tsx) · [Preview navigation](../../../app/src/renderer/flow/DocumentView.tsx)

## What the selected bar tells you

My reading. Give the bar the width of the window beneath the page pair. Show the scan crop with its actual marks, the engraved phrase and the rhythm by voice. Label the part, printed bar number and page. The selected object has a name, such as “second beam” or “A5, sixteenth”. Put its few relevant actions beside it. Show the full class list on request.

```text
Violin   Bar 1   Page 1          [Previous] [Next] [Next doubtful]
Scan + marks                            Current reading
     |   o     o==[o]==o     o   |      | D5   G5  [A5] B5   C6 |
                     ^ selected head                  ^ selected note
Voice 1     quarter   eighth   [eighth]   sixteenth   quarter
3/4 time    3¼ of 3 quarter beats     Over by a sixteenth
! Bar too long    [Show reason]         [Play bar]   [Check and next]
```

This example lengthens the A5 of the trio fixture and moves subsequent onsets in voice 1. Its true value is a sixteenth. The MusicXML writer gives 13/16 of a whole note for the altered example and 3/4 for the original. The displayed excess is one quarter of a quarter-note beat. Selecting Sixteenth returns the bar to three quarter beats. A rhythm that balances can still contain a wrong pitch, articulation or tie. [Fixture events](../../../tests/data/fixtures/trio/pages/0001/events.json) · [Fixture score](../../../tests/data/fixtures/trio/score.json)

For each voice show events in time order, written values, dots, rests, chords and tuplet ratios where known. Show each voice's end as its last sounding end or rest end. Compute it from onset plus duration in exact fractions. A chord occupies one duration. Grace notes consume no measured time. Simultaneous voices overlap legitimately. Highlight gaps or overlaps *within* a voice and retain their positions. The bar ends at the latest voice end. An early-ending second voice may be intentional.

Show the effective time signature, its source, and the comparison in named units. For a pickup show “1 quarter beat of pickup in 3/4”. If the length comes from other staves, say “Expected from other staves”. If unknown, show the measured duration and “Time unknown”. Keep a disagreement between the page check and the carried score meter visible. The current checker uses page-local evidence, including consensus from other staves. A score-context preview needs the effective meter and its source. [`_voice_ends` and `flags`](../../../src/scorista/checks/__init__.py) · [`_bar_lengths`](../../../src/scorista/assemble/page.py)

List each reason separately with a plain description, such as “Voice 2 overlaps on beat 2” or “Stem has no head”. Click the reason to outline its contributing marks and events. Keep reasons without mark IDs attached to the cell, system or page that raised them. Selecting a mark reveals its class, position, author and detector score when present. A manually drawn mark has no detector score. The stored prediction supplies one class and score. Offer compatible classes from the vocabulary. Ranked alternatives would require extra detector output.

Predicted events can carry source mark IDs, a notehead link, signs and curve fragments. Use those public links in both directions. Offer a chooser when several marks share one event. An orphan mark remains selectable on the scan. Engraved note selection needs an identity map from the score writer to the rendered elements. Until available, select events in the rhythm row. The old editor's `barView` reconstructs some pitch context on the current page. Use the stitched document for the authoritative preview, especially at page breaks. [Stage fields](../../formats.md) · [Stitcher, `build_score`](../../../src/scorista/stitch/build.py) · [Existing bar view](../../../app/src/renderer/edit/bar.ts)

## What to put under the fingers

Measured. A part-bar is one instrument's music in one measure. The scan attribution assigns a first cause per differing part-bar. It covers 70 pages from two validation quartets, read one page at a time. Inspection agreed with 31 of 40 sampled causes. The figures below come after the assembly fixes, using the reader around epoch 13. The study counts bars. Gesture frequencies are estimates. At the final reader check, the predicted staccato count was 0.86 times the reference count. This ratio includes possible false detections. Reference differences and page boundaries explain some cases. [Real-scan attribution](../../editor/real-rhythm.md) · [Reader counts](../../gates/M1.md) · [`cause` and `attribute`](../../../scripts/pipeline_check/real_attribution.py)

My reading. Give these five correction families the shortest paths, in this provisional order. Compare against the print before accepting a proposed fix.

| Priority | Evidence for the ordering | Action on the score |
|---|---|---|
| 1. Articulation | 358 bars differ only in articulation. Some reference dots are absent from the print. | Select the engraved note and toggle Staccato. Preserve a visible difference between a manually attached articulation and a detected ink mark. |
| 2. Tie or slur | 327 differ only in a tie. Some ties leave the measured page. | Click the curve to see its kind and both noteheads. Switch Tie / Slur on that span. Pick endpoints explicitly if either is wrong. |
| 3. Beamed duration | 220 attributed to merged levels, 120 to a missed beam or flag, 75 to extra levels or flags. | Select one event or a same-voice run and set its written value. On clear ink, move a stroke endpoint or draw the missing secondary beam across its actual stems. |
| 4. Missing or extra head | 155 attributed to missing or extra heads. The study groups both directions. | Delete the spurious head on the scan, or draw the missing head. Inspect the resulting note or chord. |
| 5. Wrong pitch or sign | 149 attributed to pitch, clef or key, including reference conventions. | Step a mispositioned head by one line or space, reclassify its accidental, or change written pitch on the event. Correct a shared signature once when it explains several notes. |

Measured. On 595 clean rendered pages from 18 works, 44,004 of 47,196 part-bars were exact end to end. Missing notes led the difference counts there. The real-scan measurement at epoch 33 gave 4,604 of 6,336 exact. Neither measure establishes how often musicians use a particular shortcut. The comparison omits slurs, repeats and drawn beam grouping, among other features. [End-to-end study](../../editor/end-to-end.md) · [Release measurements](../models.md)

Measured. At epoch 33, 173 scan part-bars were attributed to merged beams. Of these, 136 already had enough boxes reaching stems, and 37 had too few. Counting boxes alone cannot identify the right repair. All 2,710 stacked pairs in a separate sample of 1,200 rendered strips produced two boxes. On scans, a misplaced stroke endpoint can make distinct levels count as one. Read the branch-local study with `git show v3/beams:docs/plans/reader-v3/beams.md` (revision `156252c`).

### Making a correction

My reading. Offer duration and endpoint repair before suggesting another detection pass. Use direct manipulation for a single edit. One completed gesture is one Undo. In the scan, a head is a mark. In the engraving or rhythm row, it is a note in an event. The action panel names the affected object and exposes the same commands as the keyboard.

| Action | Gesture and consequence |
|---|---|
| Change a mark's class or position | Select the outline. Choose a named glyph, such as hollow head or natural, from recent choices or search. Drag handles to change geometry. Up/Down steps a selected head between adjacent staff positions. Preview the written pitch under the current clef. |
| Delete or draw a mark | Select and press Delete. For missing ink, choose Draw, choose a glyph and drag its box on the scan. For beams, drag between the stroke ends, including a short hook. Show staff, snapped position and recipient cell before release. Release saves one mark and leaves Draw. Escape cancels. |
| Edit an event | Select the note, chord or rest in the engraving or rhythm row. Set duration or written pitch directly. Pitch editing selects a chord member and accepts letter, accidental and octave. A pitch override leaves the source outline visible. |
| Change rhythm in context | For a single voice, shift following onsets in that voice by the duration difference, preserving existing gaps. Stop at the barline. Show any excess. For independent voices or tuplets, preview the selected voice, ratio and new onsets. Offer Keep following onsets. |
| Set a tie or slur | Show the start and end at once, with a second crop across a break. Ties need compatible pitches and a continuation. A chord requires choosing the actual tied heads. Retain an unresolved endpoint when the continuation is missing. |
| Set clef, key or time | Click the sign or its value in the bar header. Choose the new value and onset. Preview the part and affected range through its next explicit change. Offer all parts explicitly for a shared time or key. |
| Repair the bar box or barline | Choose Edit boundaries. Drag an edge onto the printed line, or redraw the rectangle around the bar. Translate its sides to shared barline crossings across the system column. Option-drag moves the crossing on this staff only. Its vertical extent identifies the staff. If the upper or lower staff bound is wrong, choose Adjust staff lines and preview a staff re-read. Preview both adjoining cells and all participating staves. |
| Merge or split bars | Click a false boundary and choose Merge, or click the true division and choose Split here. Preview renumbering and both sides across the system. Keep ink fixed. Apply once, reassign marks and reassemble. |
| Assign staves and name parts | Click the staff label. Map this row to an existing instrument for this system, with later systems as an explicit range option. Show neighboring systems before applying. Rename the persistent part once to update headers and export. |
| Re-read this bar | From the bar menu request a proposed reading. Show the affected staff and the input change, then offer Compare, Use re-read or Keep current. Not in the first version. |

The first five families have measured proxies. Evidence for the remaining order is weaker. The scan study attributed 19 bars to missing layout and 187 to meter alone, often missing across page boundaries. The M1 layout check got bar counts right on 99.5% of staff rows. It did not measure boundary position. Staff assignment on hidden rows, naming and re-read frequency lack comparable counts. Put structure repairs in the bar menu but surface them first when one repair fixes a whole passage. Check names once in the export summary. [Real-scan study](../../editor/real-rhythm.md) · [M1 layout scope](../../gates/M1.md)

A symbol edit reassembles the page and refreshes the stitched score. A boundary edit reassigns mark ownership and reassembles without invoking the reader. A staff-line change needs another staff reading or a visible stale state. Event edits run checks and refresh stitching. Existing person-edited events survive assembly only while their cell's marks and borders stay fixed. Before a conflicting repair, show the old manual value and proposed replacement together. Explicit tie choices need precedence over the stitcher's curve rule. Part naming needs a persistent override. None of these should depend on editing an exported file. [`apply_layout_edit`, `reassemble` and `reread_staff`](../../../src/scorista/pipeline/edit.py) · [`_is_tie` and `_map_parts`](../../../src/scorista/stitch/build.py) · [Service contract](../../editor/service.md)

### Seeing and hearing the effect

My reading. A drag shows a ghost outline until release. While the change saves, keep its cell selected and label the old engraving “Updating”. After the service acknowledges the edit, redraw the same passage. Briefly outline the changed notes and show a readable difference. Restore focus even if a flag clears. If the returned edit ID is null, show “Already set” and leave Undo on the preceding edit. Announce the same change to assistive technology.

```text
Violin   Bar 1                            Saved                    [Undo]
Scan                 Engraved     D5    G5    [A5]    B5    C6
A5 selected                       1/4   1/8   [1/16]  1/16  1/4
Voice 1    3 of 3 quarter beats    A5: eighth -> sixteenth
Bar duration warning cleared        [Play bar]       [Check and next]
```

If editing a mark leaves the music unchanged, say “Beam moved. Durations unchanged.” Let the musician inspect attachment or set the duration directly. For a shared edit show its reach, such as “Viola clef changed through bar 21”, with Jump to last affected bar. Undo and Redo restore the whole gesture, flags and review state. A save failure retains the proposed edit with Retry or Discard. If saving succeeds but engraving fails, say “Saved. Preview unavailable”, show the rhythm row and offer Retry preview. Only a rendering of the latest saved revision can clear “Updating”.

Re-read uses the whole fitted staff strip. Propose merging only marks owned by the selected cell, using their staff and anchor. Show crossing curves and beams in context. Flag any effects on neighbors before applying. Keep edits and suppressed deletions by default. Flag ambiguous matches for review. If the same pixels, lines, model and settings yield the same reading, report “No differences”. Offer adjusting the staff lines or editing the note. A changed threshold would require an engine option. The later bar alternative is the cropped read measured in `03-engine.md` (28 of 280 wrong bars repaired, 13 of 280 right bars broken), always as a proposal. Budget one complete staff read, page reassembly, checks and document stitching for the proposal. A barline-only correction can reuse its marks. The existing job replaces model marks on the selected staff. A bar-scoped comparison and selective apply are new. [`read_staves`](../../../src/scorista/pipeline/read.py) · [`Service.reread`](../../../src/scorista/service/app.py)

```text
Viola   Bar 12   Re-read after adjusting staff lines
Current                         Proposed
| G4 eighth    A4 eighth |      | G4 sixteenth   A4 sixteenth |
One secondary beam added        Two durations changed
Earlier manual pitch retained   [Keep current]   [Use re-read]
```

## What holds up in the user-needs study

Measured refers to a run or an identifiable implementation. My reading marks a design judgment or arithmetic using assumed inputs. Not tested marks a human, platform or data claim without a corresponding trial.

| Study claim that changes the flow | Check and consequence |
|---|---|
| A common fix needs 10–30 seconds. At 60 seconds typing wins. | Not tested. No musician or hand-entry baseline was timed. With the study’s 80 song fixes, eight minutes of review and 1–2 hours of hand entry, break-even spans 39–84 seconds per fix. For its 975 orchestral fixes it spans about 61–135 seconds. Keep 30 seconds as a trial target. Measure finding, repairing and verifying separately. |
| Looking at every cell costs about as much as fixing. | My reading. At two seconds each, 240 cells cost 8 minutes against 13:20 for 80 ten-second fixes. For 6,400 cells, review costs 3:33:20 against 2:42:30 for 975 fixes. The order of magnitude holds under those assumptions. Avoid counting inspection twice in a timed trial. Report time to usable export. |
| Four of six users stop when it sounds right. | My reading. These are six proposed roles, without six observed users. A player needs a readable transposed part. A teacher needs reusable rhythm and form. A practice user needs sounding pitch, tempo, ties and repeats. A corpus builder needs a sampling protocol and a measured error rate. An engraver needs the signs. The owner needs a usable score and verified labels. Hearing helps several goals. An audible pass leaves the corpus error rate, printed signs and label quality unresolved. Offer a listening exit, scoped note checks and a print pass. |
| About 25 wrong quartet part-bars per page, about 14 audible, five tie-only and five articulation-only. | Measured base: 6,336 part-bars / 70 pages = 90.5 per page. Epoch 33 gave 4,604 exact, 1,732 different (24.7/page), F1 0.888. Single-page meter tolerance gives 4,787 exact. The two works were used during development. The audible split borrows an older reader’s causes. A lost tie can reattack, and staccato can change note length. Neither belongs in a universally inaudible category. [Release comparison](../models.md) |
| The older causes establish how to spend the time. | The published epoch-13 rows give 610 rhythm, 358 articulation, 327 tie, 155 heads, 149 pitch/key/clef, 187 meter, 19 layout and 62 mixed. They sum to 1,867 against 1,881 stated. Leave 14 unaccounted for. Only 31 of 40 sampled attributions held on inspection. Page edges and divergent editions matter. Use those families to choose tools. A difference count is a poor proxy for gestures, as violin I 15 shows. [Attribution table](../../editor/real-rhythm.md) |
| Flags find 73% of wrong bars. An unflagged pitch or articulation is never flagged. Doubt order finds the missing 27%. | The 73.0% and 1.7% are sensitivity and false-alarm rate for synthetic mark damage. Detection was below 5% for several families. A low-scoring accidental or ambiguous curve can still generate a warning. A missing mark can generate none. The quartet’s five rhythm warnings covered 5/18 differing cells. Ranking these reasons changes attention, without supplying calibrated probabilities. [M1 experiment](../../gates/M1.md) · [Check types](../../../src/scorista/checks/__init__.py) |
| Song and orchestra totals predict workload. | My reading. The song inputs imply about 76–81 wrong cells. Its assumed two-voice error uses 62.6% exact assembly on true marks multiplied by an unmeasured reader factor. A piano part-bar may span two cells. The orchestra inputs imply 3,520 × .24 + 2,880 × .03 ≈ 931 wrong cells, versus 975 reported. Neither scenario measures a scan, silent-staff rate, audible-error mix or the number missed by flags. Do not initialize the pace display from either. [Multi-voice result](../../gates/M1.md) |
| 13% of orchestral staves go to the wrong part. Names or sounding pitches may be wrong. | The 13% applied to shown rows in the condensed-staff experiment. Every affected system was flagged. The current reader recognizes name boxes but supplies no text. Unnamed parts get numbered. The writer emits written pitch without instrument transposition. Our full-staff render found every row yet missed three source intervals. Separate assignment, naming and sounding interval in Parts. Lyrics have no recognition path. [Stitch study](../../stitch-parts.md) · [Release notes](../../../packaging/release-notes.md) |
| Linked engraving, arbitrary navigation and playback need no engine work. | The spread matches systems and columns conditionally. The M2 bar renderer reconstructs local context. Cross-page part identity, stable note targets, a saved score with carried state and a timed player still need work. Listening alone may miss inner voices, enharmonic spelling and silent signs. [Spread](../../../app/src/renderer/flow/Score.tsx) · [Local bar view](../../../app/src/renderer/edit/bar.ts) |
| Editing currently asks for class names, a page of events and prose warnings. | Substantially true. M2’s ClassPicker filters a vocabulary and also accepts a suggestion. The tools expose staff, barline, text and symbol geometry. The service validates whole-page event replacement. Beat arithmetic exists in the checker, while flagLabel parses text. Use direct event selection, structured voice totals and stable note IDs. Keep drawing in the secondary ink view from the first trial because the owner explicitly needs it. [Panel](../../../app/src/renderer/edit/Panel.tsx) · [Flag labels](../../../app/src/renderer/edit/flags.ts) · [Service](../../../src/scorista/service/app.py) |
| Re-read preserves corrections, and undo is unlimited but undefined. | The journal already stores before/after information, supports redo and recovers interrupted writes. Changed marks and suppressed deletions survive ordinary staff reads. Manual events can lose their context when marks or borders move. No demonstrated unlimited-history guarantee or multi-page gesture exists. The new contract is a visible conflict, durable grouped undo and no unsolicited re-read on model upgrade. [Partial re-runs](../../../src/scorista/pipeline/edit.py) · [Journal](../../../src/scorista/service/project.py) |
| Repeat, tuplet, slur, hairpin and direction fields are missing, and instrument support can wait. | The critique described an earlier milestone. Current events and score carry tuplet information, beams, slurs, directions, wedges, repeats and endings. Detection, missing text, span identity, authoring and playback can still fail. The writer’s transposition gap is audible even on this render. Offer an interval before claiming sounding-pitch review for orchestra. Part-only export requires a filter that preserves context. [Format fields](../../formats.md) · [Writer](../../../src/scorista/export/musicxml.py) · [Earlier critique](../../editor/critique.md) |
| Other readings and “all similar” can recover errors cheaply. | nms_rows keeps the winning class and score. There is no stored runner-up or calibrated per-cell certainty. Start with named alternatives and exact, user-defined scope. Use the same preview for a clef, part, shared rhythm or similar glyph. An absent dot cannot match a list of detected dots. [Decoder](../../../src/scorista/infer/decode.py) |
| A small page takes 3.8 seconds and a large page 8.9 seconds. A note fix can show within 250 ms. | Those two times are whole reads on a three-core virtual M1, respectively a fixture and two rendered quartet pages. They measure neither M3 editing nor interactive latency. Set 250 ms for the first visible local musical change as a target. Measure authoritative saved engraving separately. [Mac timing](../mac-numbers.md) |
| Every praised tool has linked scan, error marks and playback. | The sources document different strengths. Soundslice documents synchronized scan editing and instrument-assignment questions. ScanScore documents voice timing markers. PlayScore and Newzik illustrate the value of listening. Their praise cannot establish a universal requirement or an observed abandonment rate. [Soundslice](https://www.soundslice.com/help/en/creating/pdf-import/346/editing-scans/) · [Instrument review](https://www.soundslice.com/blog/311/sheet-music-scan-improvements/) · [ScanScore](https://scanscore.zendesk.com/hc/en-us/articles/360019816160-How-can-I-correct-errors-in-ScanScore) · [Newzik](https://support.newzik.com/en/support/solutions/articles/77000495893-frequently-asked-questions-livescores) |

My reading. Prioritize a correct reading and MusicXML handoff. Defer page layout, MIDI keyboard entry and a mixer. Part extraction, cues and multi-bar rests matter for a transposing player. Preserve their source ranges now, even when full authoring comes later. The older competitor reports describe repeated clefs, instrument switches, awkward triplets, difficult learning and expensive manual cleanup. They are individual experiences. Claims about subscriptions, current note editing in playback apps, capella-scan, Sheet Music Scanner and a missing graphical interface in homr or oemer provide no timed baseline here. An offline engine already meets the local-processing request. [2021 comparison](https://www.scoringnotes.com/reviews/a-review-of-optical-music-recognition-software/) · [2024 comparison](https://www.scoringnotes.com/reviews/scanning-the-current-omr-landscape/) · [Standalone contract](../STANDALONE.md)

### Fifteen traps, each with a rule that can be tried

| Trap | Rule and observable test |
|---|---|
| 1. A dialog for each fix | Click the selected E4, choose Sixteenth, stay in the bar. Reserve a preview for shared or ambiguous changes. |
| 2. A tiny dot or hairline target | Select the whole bar, step between events and use their named actions. A visible handle expands a boundary’s hit area. |
| 3. Re-read silently reverts an edit | Compare with the saved revision. Keep edits and suppressed deletions. Require a decision for an ambiguous new target. |
| 4. Undo reverses half a gesture | Drag through several pointer positions, release and Undo once. A range operation restores all pages and previous checks together. |
| 5. A prescribed order | Jump to another part during the doubt pass. Return to the saved review cursor or export from there. |
| 6. An overfull bar drops notes | A change may leave 17/16 in 4/4. Keep every event, show the excess and let the next change repair it. |
| 7. A warning is treated as truth | Show “to check” and its evidence. A checked pickup leaves the queue. A later musical change reopens it. Permanent dismissal would hide changed music. |
| 8. Red totals grow | Show completed / eligible staff-bars in neutral text, scoped and document-wide. Use a labeled tint for reasons in both panes. [Visual inspection](../visual-inspection.md) |
| 9. Waiting after every edit | Update selection and local rhythm immediately. Measure the 250 ms target. Save at release and label the old engraving until its revision arrives. Re-read in the background. |
| 10. Detector terms on the music stand | Say “note”, “part”, “missing eighth” and “printed natural”. Show detector class, confidence and source IDs only on request in Show marks. |
| 11. Repeating the same correction | Set one carried property, rhythm pattern or exact glyph operation. Preview all recipients. One Apply and one Undo cover the whole change. |
| 12. The passage jumps after a fix | Preserve part, cell, zoom, scroll anchor and focus through render. Removing its last warning keeps the bar selected until Next. |
| 13. Crash or upgrade loses the work | Acknowledge Saved after the durable gesture. Recover the previous or complete revision on restart. A model change offers a separate compare operation. |
| 14. No “good enough” | Export a saved partial reading, list every unchecked range in the file, and resume the project at its previous position. |
| 15. Overlays obscure the scan | Hold Space for clean ink or click its persistent toggle. Release restores the exact overlay and selection. P remains available for playback. |

## What musicians encounter in other editors

My reading of published manuals and individual user reports. These describe specific workflows and versions. No hands-on comparison or market-wide complaint count was made here.

| Tool | What to keep | Friction reported and consequence for Scorista |
|---|---|---|
| Audiveris | Users can inspect the scan behind its interpretation and correct locally before MusicXML export. | One musician liked the transparent overlay. Another found the editor counterintuitive to learn. Keep ink visible and name tools in musical terms. [Handbook](https://audiveris.github.io/audiveris/_pages/handbook/) · [Overlay experience](https://www.reddit.com/r/Musescore/comments/1g4zegf/) · [Learning experience](https://musescore.org/en/comment/1302702) |
| SmartScore | Quick-select a symbol, then insert or delete with a key and a click. Highlight rhythmic discrepancies. | A reviewer needed tutorials before editing confidently. Put shortcuts beside visible actions and leave Draw after a single gesture. [SmartScore 64 help](https://www.musitek.com/smartscore-online-help/professional/modes/insert_delete.php) · [Hands-on review](https://www.scoringnotes.com/reviews/a-review-of-optical-music-recognition-software/) |
| PhotoScore | The split output window keeps the scan above the editable notes. A familiar keypad speeds duration edits. | A reviewer saw a corrected multi-bar rest export differently through MusicXML and the Sibelius handoff. Preview the same score used for export. [PhotoScore timing guide](https://www.neuratron.com/phsctour_mac.htm) · [PhotoScore Ultimate review](https://www.scoringnotes.com/reviews/a-review-of-optical-music-recognition-software/) |
| PlayScore 2 | Hear a passage immediately, adjust tempo and loop it. | A reviewer heard repeated attacks where a tie should sustain. Fixing notation generally required another editor. Put playback and the tie action in the same bar. [Playback guide](https://www.playscore.co/how-to-use-ps2/) · [Playback and tie example](https://www.scoringnotes.com/reviews/a-review-of-optical-music-recognition-software/) |
| Soundslice scan | Review uncertain fragments, then keep the original beneath the notation while editing. | One musician corrected a 15-bar rest in one field but found the remote review and transfer slow. Let users jump directly to a reason or continue ordinary reading. [Scan review](https://www.soundslice.com/help/en/creating/pdf-import/344/reviewing/) · [Editor](https://www.soundslice.com/help/en/creating/pdf-import/346/editing-scans/) · [User's scan trial](https://forums.steinberg.net/t/forget-scan2notes-the-answer-is-soundslice/1034353/40) |
| ScanScore | Compare the panes, see which voice is over or under, and watch its warning clear after correction. | An earlier-version reviewer found repeated tool clicks tiring and curve identity hard to inspect. Show the selected curve's type and give it a shortcut. [Correction guide](https://scanscore.zendesk.com/hc/en-us/articles/360019816160-How-can-I-correct-errors-in-ScanScore) · [Hands-on review](https://www.scoringnotes.com/reviews/a-review-of-optical-music-recognition-software/) |
| MuseScore import | Studio 4.7.6 offers Convert for scans and PDFs and opens the converted score from a notification. Studio also opens MusicXML directly. | A user of the earlier import workflow kept two applications open and repeatedly reloaded MusicXML to inspect corrections. Keep the export engraving in the review window. [4.7.6 release](https://musescore.org/en/4.7.6) · [Studio handbook](https://handbook.musescore.org/file-management/opening-and-saving-scores) · [User report](https://musescore.org/en/node/389949) |

## First release and trial

My reading. For ordinary non-transposing parts, ship one complete notes pass. Include linked scan and rhythm row, all three review orders, solo and ensemble audition, check-any-bar and the partial export manifest. Include note/rest addition, pitch, duration, augmentation, staccato, tie endpoints, onsets within a voice, part naming and visible repair of a boundary or drawn glyph. Include same-voice range edits and carried clef, key and meter with preview and grouped undo. None of the three routes can be demonstrated by a silent flags-only box editor.

Bring parallel-rhythm copy, similar-mark search, range-based staff reassignment and transposing-part audition into the orchestral trial together. Keep the written-pitch status visible until then. Scoped bar re-read needs a proposal and conflict handling before release. Follow with second-voice and tuplet authoring, repeat-aware continuous playback, part-only export and training-label export from explicit label review. Store review evidence from day one. Do not send corrected music or ink out of the local project automatically.

Not tested. Run a counterbalanced trial with musicians on matched passages in the current M2 editor, prototype and hand entry. Include unflagged correct bars, a convincing wrong pitch, a repeated key, the cross-system tie and the dense run. Separate time to locate, decide, apply, hear and verify. Record seconds per correct repair, full time to export, missed errors in unflagged bars, focus losses, accidental checks and Undo use. Compare median and slow cases by task. Check the reopened export with the same metric and by eye for ignored signs. Reject a speed gain that trades away accuracy for the chosen purpose.

Exercise the keyboard and pointer-only routes on macOS, including text entry, clean scan, native Save, focus after Return, and Undo after a multi-page apply. Interrupt a save, reopen, change an upstream key and verify the review manifest against the restored revision. Test remaining-time estimates on held-out sessions with clean and difficult passages. Report actual elapsed versus predicted time before showing estimates by default. Local tests of the existing chain do not establish any of these interaction results.
