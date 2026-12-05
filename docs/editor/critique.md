# From a scan to an editable score

At the break before bar 4 of the trio, the violin ties B4 to B4 while slurring G5 to A5. The symbols preserve both curves. The planned stitch call receives only layout, events and text, although the format loader already permits symbols. The export can lose a slur even when every pitch and duration is correct.

## 1. What reaches MusicXML

Status refers to the current events and score. Examples use the trio’s printed bar numbers.

| Feature | Status | What survives, and the smallest addition for the example |
|---|---|---|
| Pitch spelling | Present | Step, integer alteration and octave distinguish F♯ from G♭. In viola bar 5 only the first of two F naturals prints a sign. Add an optional printed accidental with courtesy and parentheses flags. |
| Voices | Present | Both voices in viola bar 2 start at zero. Voice, onset and duration suffice to derive backup and forward movements. No addition. |
| Chords | Partly | Violin e6 holds three half-note pitches. For a double stop with one shorter pitch, allow per-note duration and written value overrides. [MusicXML chord](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/chord/) |
| Ties | Partly | The start flag survives. The violin tie ends on one chord member after the break. Add `tie_to` with a target note ID or unresolved value. Derive sounding and printed endpoints from the pair. |
| Slurs | Missing | The other violin curve crosses the same break. Add a slur span with ID, start and end note or event, and placement. Allow an unresolved endpoint. |
| Tuplets | Partly | A triplet eighth lasts 1/12 of a whole note. Add written type, actual and normal counts, group endpoints and bracket visibility. [MusicXML time modification](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/time-modification/) |
| Grace notes | Partly | The flag and written duration exist. Skip grace time in bar totals and preserve list order at a shared onset. Add slash and optional time stolen or added for playback. [MusicXML grace](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/grace/) |
| Beams | Missing | Violin e2–e4 are an eighth and two sixteenths. Level one joins all three and level two joins the last two. Add per-event beam level and value, including hooks. |
| Dots | Partly | The trio’s dotted half lasts 3/4. Add written type and dot count to distinguish dotted and tuplet spellings on notes and rests. |
| Ordinary and whole-bar rests | Partly | Violin e7 is a quarter rest. In 3/4 a full-bar rest and a dotted half rest last equally long. Reuse written type and dots. Add a measure-rest flag and optional staff position. [MusicXML rest](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/rest/) |
| Hidden, spacer and cue rests | Partly | An onset gap can export as a forward movement. Hidden rests have voice and duration, but predictions require visibility. Allow edited hidden rests and a cue flag for cue rests. |
| Multi-bar rests | Missing | Layout can count four bars in one cell. Add `multirest` count to the first part-measure and retain all four measures for alignment. [MusicXML multiple rest](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/multiple-rest/) |
| Clef changes | Present | Cello bar 2 changes to tenor clef at onset 1/4. The F clef returns in bar 4. Add a display-only marker for its courtesy printing after bar 3. |
| Key changes | Present | Timed fifths carry the trio’s one-sharp signature and ordinary changes. Optional mode and cancellation fields preserve an explicit mode and printed naturals at a change. |
| Time changes | Present | Timed beats and beat type carry 3/4 and numeric changes. Add a display symbol for common or cut time and beat groups for 3+2/8. |
| Repeats and endings | Missing | Layout distinguishes repeat-start, repeat-end and final barlines. Add left and right barline style, repeat direction and optional count to the score. Attach ending numbers and start, stop or discontinue to their boundaries. [MusicXML ending](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/ending/) |
| Pickups and incomplete bars | Partly | One beat in 3/4 could be a pickup or two missing beats. Add intended bar length and a separate implicit flag for an unnumbered pickup or split measure. |
| Dynamics | Missing | Text blocks t4 and t7 both say *p* but belong to different parts. Add per-measure directions with onset, kind, value, placement and optional source block. |
| Hairpins | Missing | The crescendo in c11 ends on beat three of a held dotted half. Add a crescendo or diminuendo span with part, bar and onset at each end. |
| Articulations | Present | Violin e8 has staccato. Accent and tenuto also fit. For exact print allow optional placement and target note within a chord. |
| Tempo and expression | Missing | Use timed directions for *Allegro* (t2) or *pizz.*. Add beat unit and rate for a metronome mark and playback tempo when known. |
| Bar numbers | Present | Index 3 has number “4”, printed at system two. For a null label, derive the required XML number from the index. Add a display override for suppressed or alternate labels. [MusicXML measure](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/measure-partwise/) |
| Part names | Present | P1, P2 and P3 have full names. Distinct part IDs also support Violin I and II. Add an optional printed abbreviation. |
| Transposition | Missing | Ordinary quartet instruments sound at written pitch. For a transposing part add a written-to-sounding interval with chromatic steps and optional diatonic and octave components. [MusicXML transpose](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/transpose/) |
| Page and system breaks | Missing | Bar 4 starts system two in layout alone. Add break kind (page or system) at bar and onset. Emit it at the same position in every part. [MusicXML print](https://www.w3.org/2021/06/musicxml40/musicxml-reference/elements/print/) |

## 2. What the editor can ask the service to do

| Editor action | Gap in the planned calls | Smallest contract that works |
|---|---|---|
| Split or merge a bar | Replacing a layout can move borders, but leaves the client to repair shared crossings, cells, mark owners and later bar references. | One split or merge operation with affected staves and boundary. Return old-to-new cell and bar IDs. Reassign marks from page coordinates, reassemble and restitch. A barline move needs no strip read. |
| Reassign a staff or rename an instrument | Layout can point a row at an existing part. It cannot rename that part or say whether a repair applies to subsequent systems. | Expose ordered parts and a row-to-part edit with an explicit range. Recompute carried state and affected spans. |
| Correct a duration | An events PUT can change a fraction. It gives no rule for the next onset, dots or the other voice. | Lengthen e2 from an eighth to a quarter by ID. Choose whether later onsets stay fixed or move in that voice. Return the resulting bar, flags and score preview. |
| Correct a direction, key or span endpoint | The service exposes boxes and events. It has no editable text string, timed state change or stitched span. | Read and patch text blocks and score objects by ID. Link notes and events to page-qualified mark IDs so selecting a tie target also selects its ink. |
| Re-read an edited staff | Layout PUT mandates a read even though the plan calls it optional. Preserving added or moved marks leaves deleted marks, manual durations and changed cell IDs unresolved. | Let the user defer the read and mark the staff stale. Compare old prediction, new prediction and edits. Retain deletions and overrides, return ambiguous matches for review, and replace only on explicit request. Use existing mark authorship (`by`) and confidence (`score`). |
| Undo one gesture | A drag can send many PUTs. A split can change several files and later pages. The log does not define the unit undone. | One transaction ID per gesture, including derived changes and acceptance. Undo that transaction atomically and return affected pages. |
| Save from two windows, accept or export | Whole-page PUTs can silently discard the other window’s edit. An accepted page can become stale after an earlier clef correction. | Require a base revision on writes and undo. Reject stale writes with the current revision. Invalidate affected acceptances and export a single document revision with its flag and acceptance summary. |
| Import a PDF or re-read a long staff | Synchronous calls give no durable status after a disconnect. An old read can finish after a new edit. | Return a job ID and base revision. Expose progress, cancellation, failure and retry. Publish results atomically against that revision and deduplicate retries. |

## 3. Where assembly will fail on predictions

The 70-page study matched notehead positions on 3,581 comparable bars, excluding polyphonic and grace-note bars. Most other figures are count ratios. The checks below apply to predictions. Today the validator enforces position agreement only on ground truth.

| Measured evidence | Likely error in the score | Check and its limit |
|---|---|---|
| Correct bar count on 65% of scan rows. Each wrong row was short one bar. | A missing cell or merged pair shifts a part by a bar. | Compare crossings, cell coverage and independent barline evidence across rows before assigning bar indices. Respect multi-bar counts. Four equally wrong rows can agree. |
| 24.4% of heads at the wrong position, 15.4% missed. Half the wrong positions are one staff space high. Of extra heads, 69% overlap another head with a different position. | A plausible wrong pitch, a missing note, or a false double stop. | Compare predicted position with box centre against fitted lines. Flag overlapping incompatible positions and inspect stem evidence before collapsing a real unison. Equal bar lengths can hide all three. |
| In-staff ledger boxes in 33% of scan bars. Long thin tie-like boxes on staff lines in 16%. | A rule trusts a false ledger or ties repeated notes that should sound twice. | Flag ledgers inside the staff. For a curve check geometry, note endpoints, voice and continuation in the next system. A slur can also join two equal pitches. Leave competing matches unresolved. |
| Counts relative to expected were 0.35 for local accidentals, 0.04 for key accidentals and 0.54 for clefs. | A missed key or clef corrupts many pitches. A missed natural changes later notes in the same bar. | Compare key evidence across quartet rows, carry clefs per part and reset local accidentals at the barline. Review uncertain changes. A plausible missing accidental can pass every timing check. |
| Stem recall was 1% even on clean renders. Scan counts reached 16% of expected flags, 29% of eighth rests and 24% of whole rests. | Eighths become quarters, secondary voices disappear, or silence is mistaken for a missing bar. | Check beam and flag attachments, gaps and overlaps per voice, then compare bar extents across parts. Count a chord once, skip grace time and use the declared pickup length. Keep unexplained gaps visible. |
| Dots missed in 48% of bars containing one. Only 11 hairpin boxes for 334 expected. Overall 38% of scan predictions fell below 0.25. | A lost dot shortens a note. A missing crescendo can leave every bar correct in pitch and time. | Flag unattached dots, text and open wedges. Surface weaker local evidence during review. A fully missing wedge needs comparison with the scan or a reference. |

## 4. Shortest path to a working export

| Order | Work | Observable result |
|---|---|---|
| 1 | Connect the fixture-backed editor to the real event save, stitcher and writer. Start with violin bar 1 and score the result against the expected events. | Change a pitch, accept, export, reopen. The saved project and parsed MusicXML both contain that pitch. |
| 2 | Feed perfect public symbols into assembly and stitching. Extend through the trio’s second voice, beamed group, clef change and simultaneous spans. | Export all six bars. Validate MusicXML 4.0, compare pitches, onsets and printed notation, then inspect the re-engraving at the system break. List each omitted feature. |
| 3 | Substitute saved reader predictions on known layout, then predicted layout on the same input. Exercise the same edit path on one permitted validation page. | Repair a shared boundary and a wrong note, undo each, then export again. Compare exact bars and flag counts before and after each substitution. |
| 4 | Expand the perfect-symbol round trip and inject measured errors before broader validation. Add focused examples for notation absent from the trio. | Report exact single-voice bars, note precision and recall, notation mismatches, and damaged cells flagged alongside clean cells falsely flagged. Compare with the proposed M2 targets of 99% exact single-voice bars and 95% of damaged cells flagged. |

## Recommendations ranked by value

1. Pass public symbols to the stitcher and link each event to its source marks. Resolve pitch using the incoming part state, including on pages that begin mid-piece. Keep evaluator-only links out of this path.
2. Make the first release test an edit that survives save, export and reopen. A read-only fixture preview misses this failure.
3. Agree on shared bar repairs, edit revisions and undo before enabling automatic re-reads. A late result must preserve the user’s correction.
4. Version the format extensions together. The current validator rejects unknown or reordered keys. Keep the existing trio readable and test each addition with the smallest bar that loses information today.
5. Report sounding and printed differences separately. Count a bar as exact only when both agree. A missing beam, slur or courtesy accidental can leave note scores perfect.
