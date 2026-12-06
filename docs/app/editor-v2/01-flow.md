# Correcting a score, one bar at a time

My reading. Click a bar in the scan or the engraving. Compare the printed notes with the notes Scorista would export. Fix what differs, check the bar, and advance with one key.

| At the desk | What the musician does |
|---|---|
| The dot is on the paper but missing from the result | Select the note and press the staccato key. |
| A run of sixteenths came out as eighths | Inspect the beams on the scan or set the values on the engraved notes. Watch the rhythm change. |
| The bar looks and sounds right | Press Return to check it and advance. Use Next doubtful to visit just the bars with open questions. |

A cell is one staff in one printed bar. A system is the group of staves read together across the page. Selection and checking belong to a cell. In an ordinary quartet, checking the viola at bar 12 leaves three other cells at bar 12 to review.

## Sitting down at the score

My reading. Open the document at the last reviewed place, or at the first page with music. Keep the existing scan on the left and the current MusicXML engraving on the right. Engraving means the notes drawn from the reading. Retain the page strip and Export. Use the same outlines and text labels in the default light theme and in dark mode. A first click in either pane opens the bar for correction. Export is also available straight from the overview.

```text
Quartet               Page 8 of 40                       Export
Pages     Scan                         Engraved result
  7       Violin I    |     |     |    Violin I    |     |     |
 >8       Violin II   |     |     |    Violin II   |     |     |
  9       Viola       |  !  |     |    Viola       |  !  |     |
          Cello       |     |     |    Cello       |     |     |
          [Show marks]                 ! = reason to review
Across system v     [Previous] [Next] [Next doubtful]    76 / 180 checked
```

The numbers in the sketches illustrate screen states. Keep an outline on the active staff and bar in both panes, even after the pointer leaves. A faint column guide lets the eye compare other instruments. Show marks only in the selected cell by default. The Marks toggle exposes bare ink for comparison. Preserve the selection if the window narrows and the panes must stack.

Click the staff between its barlines, including empty space. Hit-test in scan coordinates after zoom and pan. On first entry, a click on a note also selects that note when its identity is known. A click between staves or in a margin keeps the previous selection. In the engraving, use the rendered measure and staff. Inside the cell, clicking a head selects a chord member. Clicking a stem selects its event, meaning the timed note, chord or rest.

The selection records the document, page, system and cell, plus the event or mark when available. Their pixels and horizontal spacing may differ. Carry the bar and staff identity through zoom, page changes and re-engraving. Scroll the counterpart into view only when needed. Hover gives a temporary hint. It never advances the review cursor.

The existing preview already aligns systems vertically. Its `matchBars` matches columns only when system and measure counts agree. Its `engravedPages` skips pages without bars. Keep these safeguards.

For a multi-bar rest, outline the covered bars together and show the printed range. If a link is ambiguous, keep the scan editable and show “Cannot match this system” beside the engraving. Offer Inspect barlines. Resume linked selection after repair. [Preview](../../../app/src/renderer/flow/Score.tsx) · [Matching functions](../../../app/src/shared/flow.ts) · [Scan hit testing, `cellUnder`](../../../app/src/renderer/edit/hit.ts)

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

## Turning the page without losing the part

My reading. Start in Across system. A musician proofreading an individual part can switch to This part once. Retain the current cell when switching. Keep the active scope beside the navigation buttons.

| Command | Button and key | Destination |
|---|---|---|
| Walk | Previous / Next, Left / Right | This part follows the same instrument across systems and pages. Across system visits visible staves top to bottom at one bar, then the next column. |
| Skip to a reason | Next doubtful, D. Previous doubtful, Shift+D | Same order and scope. Stop once per unchecked cell with an open reason. Group multiple reasons there. |
| Mark progress | Check and next, Return | Check this cell. Advance one cell in a walk, or to the next open reason when following doubts. |
| Check in place | Checked checkbox, C | Toggle the cell and keep both panes still. Its reasons stay available. |
| Inspect or resume | Click a page or cell, or use Go to bar | A jump by printed number offers part and page when numbers repeat. Back to last review returns to the saved cell. |

The controls work at the first and last bar without wrapping. At the end of a doubtful pass, offer “First remaining doubtful” if any lie earlier. Otherwise offer “Next unchecked” across the document. At the end of a full pass, show progress and Export. Previous and Next always restore ordinary walking. Return on an already checked bar advances without toggling it off. A correction alone keeps the cursor in place.

Part order follows the instrument ID through changing row order. Skip a hidden instrument until it reappears. For a two-staff instrument visit both visible staves in printed order at each bar. Offer each printed cell once, including a multi-bar rest. A continued bar can have two printed fragments. Reveal its other fragment and distinguish the two checked cells. For example, the trio's across-system walk begins violin 1, viola 1, cello 1, violin 2. A violin-only walk goes directly from violin 1 to violin 2.

If staff ownership is unresolved, stop at the part warning and offer the system view.

By default, D visits duration, overlap, empty, layout and part warnings, plus ambiguous or unresolved spans. The reason filter offers All reasons, including low detector scores and loose marks. Show the filter beside the count. Every selected bar still lists all its reasons. Group a shared warning once at its system or affected column. Keep page-level or unlocated warnings in a reachable list beside the page strip. Count those separately from cells. An acknowledged shared warning applies only to its stated scope.

Keyboard focus in text or a picker belongs there until Return commits or Escape cancels. Use Tab to reach the buttons, reasons, marks and events without a pointer. Give navigation focus back to the score after a command.

Measured. On intentionally damaged rendered marks, checks flagged 73.0% of damaged cells and 1.7% of undamaged cells. Accidentals, clefs, curves and articulations each had detection below 5% in this test. These rates describe synthetic damage. Real-scan recall remains unmeasured. Keep all bars reachable. The standalone preview currently selects just three cell flag kinds for its tint. [M1 damage experiment](../../gates/M1.md) · [`cellsToCheck` and `partsToCheck`](../../../app/src/shared/flow.ts)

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
| Repair the bar box or barline | Choose Edit boundaries. Drag an edge onto the printed line, or redraw the rectangle around the bar. Translate its sides to shared barline crossings. Its vertical extent identifies the staff. If the upper or lower staff bound is wrong, choose Adjust staff lines and preview a staff re-read. Preview both adjoining cells and all participating staves. |
| Merge or split bars | Click a false boundary and choose Merge, or click the true division and choose Split here. Preview renumbering and both sides across the system. Keep ink fixed. Apply once, reassign marks and reassemble. |
| Assign staves and name parts | Click the staff label. Map this row to an existing instrument for this system, with later systems as an explicit range option. Show neighboring systems before applying. Rename the persistent part once to update headers and export. |
| Re-read this bar | From the bar menu request a proposed reading. Show the affected staff and the input change, then offer Compare, Apply or Keep current. |

The first five families have measured proxies. The tail has a weaker ordering. The scan study attributed 19 bars to missing layout and 187 to meter alone, often missing across page boundaries. The M1 layout check got bar counts right on 99.5% of staff rows. It did not measure boundary position. Staff assignment on hidden rows, naming and re-read frequency lack comparable counts. Put structure repairs in the bar menu but surface them first when one repair fixes a whole passage. Check names once in the export summary. [Real-scan study](../../editor/real-rhythm.md) · [M1 layout scope](../../gates/M1.md)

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

Re-read uses the whole fitted staff strip. Propose merging only marks owned by the selected cell, using their staff and anchor. Show crossing curves and beams in context. Flag any effects on neighbors before applying. Keep edits and suppressed deletions by default. Flag ambiguous matches for review. If the same pixels, lines, model and settings yield the same reading, report “No differences”. Offer adjusting the staff lines or editing the note. A changed threshold would require an engine option. The existing job replaces model marks on the selected staff. A bar-scoped comparison and selective apply are new. [`read_staves`](../../../src/scorista/pipeline/read.py) · [`Service.reread`](../../../src/scorista/service/app.py)

```text
Viola   Bar 12   Re-read after adjusting staff lines
Current                         Proposed
| G4 eighth    A4 eighth |      | G4 sixteenth   A4 sixteenth |
One secondary beam added        Two durations changed
Earlier manual pitch retained   [Keep current]   [Apply to this bar]
```

My reading. Play bar or Space auditions the selected part. Offer All staves to hear the chord or rhythmic alignment. Start at the bar's local beat zero and stop at its end. A tie entering the clip needs a sounding note at the clip boundary. Within the clip, join tied pitches and articulate slurred notes separately. Stop immediately on navigation, edit or another Space. Highlight the sounding events in the engraving and their linked scan marks. Leave a silent rest visible for its full time.

Playback needs a local synthesizer, a tempo with an editable default and a scheduler for the saved score's onsets, durations, voices, rests and pitches. Scope the first player to non-transposing parts. Label any tempo assumption. Later support sounding transpositions, articulation length, repeats and grace timing. A one-bar audition follows the written passage once. The existing Verovio toolkit exports document MIDI. Bar clipping, playback audio and cursor mapping still need implementation. [Renderer toolkit](../../../app/src/renderer/verovio.ts) · [Export choices](../../../app/src/renderer/flow/DocumentView.tsx)

## Forty pages at the music stand

My reading. Keep the spread open, remember zoom, part, last cell and review mode across sessions. Prefetch adjacent systems and the next doubtful destination. Save each completed gesture. Count a click, a drag or one keypress as one input each. The estimates below start with a selected cell and no selected object. Each row gives the entire sequence through checking and advancing. Drawing includes the class choice, even on first use.

| Likely frequent correction | Sequence | Pointer inputs | Keypresses |
|---|---|---:|---:|
| Add or remove staccato | Click note, S, Return | 1 | 2 |
| Change an attached curve from slur to tie | Click curve, T, Return | 1 | 2 |
| Shorten one beamed note to a sixteenth | Click event, 4 (sixteenth), Return | 1 | 2 |
| Restore a missing head | A (Draw), click Black head, drag box, Return | 2 | 2 |
| Move a head one staff step | Click head, Up or Down, Return | 1 | 2 |

Deletion, the other half of the head-count category, costs one click, Delete and Return. The duration strip labels the whole, half, quarter, eighth and sixteenth values with 0 through 4. T switches a selected curve only when both endpoints support the new kind. S on an event toggles staccato. It never adds an augmentation dot. A direct event change carries a manual indicator. Actual mark addition is available for correcting the ink association.

Not tested. Target at most four inputs for each named case, including check-and-advance. A verified clean cell takes one Return. Opening from overview costs one additional click. Endpoint selection, uncommon classes, multi-event groups and conflicts cost extra. As a paper estimate, ten repetitions of each row take 160 inputs for 50 corrections. Checking another 100 clean cells adds 100 keys. Neither number predicts the time to proofread forty pages.

Test the target on a 40-page document with planted examples distributed across page breaks. Give a musician one practice bar. Log inputs, median and slowest correction time, wrong-cell edits, and time from release to visible result. Compare exported notes, spans and articulations with the planted answers after reopening. Aim for focus feedback within 100 ms and typical local edits visible within 500 ms. Measure edit-to-engraving time separately from inference. The available smoke test measured whole-page reading on a virtual M1. It took 3.8 seconds for one fixture page and 8.9 seconds per page for two quartet pages. M3 edit and staff re-read times remain unknown. [Mac measurements](../mac-numbers.md)

### When to stop

My reading. Show “76 of 180 cells checked · 8 doubtful remaining” for the active navigation scope, with a separate document total in the page strip. Count distinct checked cells. One cell with four reasons contributes one doubtful cell. A checked bar may retain a nonblocking reason, such as an intentional pickup. Preserve the reason for inspection. Editing music or layout reopens each affected check, including later bars whose pitch, meter or instrument changed.

Recompute the denominator after split or merge. Undo restores the previous counts.

```text
Across system    Page 40 of 40                 [Resume last bar]
No unchecked doubtful cells                    172 / 180 checked
8 cells still unchecked     1 page without music     [Next unchecked]
                                                     [Export MusicXML]
```

The stopping choice belongs to the musician. Show unread pages separately from pages without music. Exclude both from the cell denominator, and name any omitted pages at export. Finishing the doubtful pass does not check the remaining cells. Offer a full pass or export the current saved score with its review counts. If the writer substitutes a value, show its export warning and link to the affected bar when known. Current service primitives include cell-level `right`, page acceptance, undo, redo and score warnings. Dependency-aware reopening and a persistent last place need explicit support. [Project state and history](../../formats.md#18-the-editors-project-folder-projectjson-and-editsjson) · [`Service.right` and `Service.musicxml`](../../../src/scorista/service/app.py) · [MusicXML writer](../../../src/scorista/export/musicxml.py)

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

## Choices for the first musician trial

Choose the initial walk between Across system and This part. Choose whether Return checks and advances or checks in place. I recommend Across system and check-and-advance. The first exposes alignment errors between instruments. The second keeps clean bars to one key. A flags-only queue would miss plausible pitches and articulations. A full-window box editor would hide the musical consequence of the most common repairs.

## Smallest version worth shipping, then the next steps

My reading. Start with one complete correction loop on an ordinary single-staff part. Reuse the standalone spread, the editor's mark picker, and the service's symbol, event and check operations. Ship click-to-select, linked cell focus, both navigation scopes, the rhythm row, flag reasons, and checked counts. Ship mark class, step, delete and draw, plus event duration, written pitch and a staccato toggle in the rhythm row. Use the rhythm row for event selection wherever an engraved glyph lacks an identity link.

The release test is a reopened export. Find an intentionally lengthened sixteenth in violin bar 1, shorten it, observe three beats, undo, redo, check, then reopen. The preview and exported MusicXML must agree. On the fixture, walk violin bars 1–6, then traverse all 18 cells across both systems. Verify the second voice on viola bar 2 never doubles its length. Also test a missing engraving link and a warning that stays after checking. These are proposed acceptance tests.

1. Add direct engraved note targets, the remaining articulation choices, explicit tie/slur endpoints and a simple bar audition. Exercise the simultaneous curves at the trio's system break. These bring the frequent gestures within the input budget.
2. Add carried clef, key and meter edits, shared barline and bar-box repair, then merge and split. Show their downstream reach before applying. Add row assignment and persistent part names.
3. Add scoped re-read with a comparison, then tune prefetch and engraving latency against the 40-page trial. Extend playback to more instruments and notation as the score supports them.
