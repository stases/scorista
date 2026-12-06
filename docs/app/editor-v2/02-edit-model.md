# What survives a correction

My reading. Save what the musician changed, including the field, its subject, and the ink identifying that subject. A new reading proposes changes to that record. Publish it only when each correction has a destination or the musician releases it.

Measured. On the trio, a staff re-read erased a corrected C♯7. The cell still appeared checked. A cell is one staff in one bar.

| On re-reading the same music | What the musician gets |
|---|---|
| The same head returns with a new detector ID | The written pitch correction follows that head. |
| Two heads could own the correction | The current score stays playable. The two candidates appear over the scan for a choice. |
| A head previously changed into a dot returns | The old head remains suppressed. The corrected dot remains visible. |
| An untouched cell changes musically | Its review expires. Other reviewed cells keep their status. |

Not tested. The table describes the proposed editor. Matching accuracy on scans, project migration, training export and Mac editing latency still need implementation tests.

## What version 0.1.3 does

The shipped renderer opens a read-only preview. The older editor and the local HTTP service still exist. The following measurements concern the service. See `app/src/renderer/flow/Flow.tsx` (`Flow`), `app/src/renderer/edit/ops.ts` (`outgoing`), and `docs/app/STANDALONE.md`.

### Measured on the trio

At commit `2f8189e`, Slurm job 319439 uploaded the PNG from `tests/data/fixtures/trio` through HTTP to a fresh project. The shipping CPU ONNX layout and epoch-33 reader produced two systems, six staves, 18 cells, 147 marks and 43 events. An event is a note, chord or rest with onset, duration and voice.

Each row below started from that reading. After each accepted change, the probe exported MusicXML, undid the edit, and checked byte equality against the original XML. HTTP 202 means the probe waited for the job to complete. Unchanged XML describes this example only.

| Submitted to the service | Observed result |
|---|---|
| Remove the second system and its cells | 200. Its marks and events disappeared. XML changed. |
| Move the five lines of one staff down 1 px, then separately extend its right edge 2 px | 202 each. Only that staff was re-read. Both XML exports matched the original. |
| Add a rectangle called `box` to a cell | 400, unknown key. No stored bar rectangle. |
| Move one shared barline 10 px at all crossings | 200, no reader job. Layout, symbols and flags changed. XML stayed identical. |
| Move one edge of a text block 1 px | 200. Only layout bytes changed. Writing a transcription with `PUT /pages/0001/text` returned 404. |
| Add a staccato, delete a black head, change a black head to half, move it 10 px, widen it 2 px | Five separate 200s. Adding, deleting and moving changed XML. Relabelling and widening changed the stored mark but left this XML identical. |
| Set duration to 1/12, write C♯7, assign voice 3 | Three separate 200s. Each changed XML. The duration exported as a triplet eighth. C♯7 retained its spelling. |
| Flip the note's tie-start bit, then separately set only its tuplet ratio to 6:4 | Two 200s. Both edits changed event bytes. Both XML exports remained byte-identical. |
| Set a cell sign to bass clef, three flats or 5/8 | Three separate 200s. Each changed XML. All three history entries had an empty object-change list. |
| Assign part IDs to the six staff rows, then separately change a barline to repeat-end | Two 200s. Both changed XML. The new part IDs still displayed as “Part 1” through “Part 3”. A direct score write returned 404. |

Twenty independent writes succeeded. For the survival test, the probe then changed note `n32` in cell `c10` to C♯7, marked the cell right, and accepted the page. A different staff returned 39 marks with 39 new IDs. The pitch survived. Its own staff returned 23 marks with 23 new IDs. The pitch disappeared, `person_cells` emptied, and `right` still contained `c10`. Undo restored the pitch. Redo removed it again.

Job 319449 changed a black head into a staccato at exactly the same box. Re-reading returned both the person's dot and the model's black head, with identical boxes. Explicit replacement removed the person's dot. Both jobs used the same single synthetic page. Neither is an accuracy estimate.

Job 319408 ran 21 tests in `tests/service/test_service.py` and `tests/service/test_project.py`. All passed. These start the fixture service, use stand-ins where specified, and cover journal recovery, history, deferred reads, validation and suppression. The two ONNX probes used the real assembler, stitcher and writer.

To reproduce the probes on a CPU allocation, use the epoch-33 models with `service.server.make_server` or `python -m scorista.service --project DIR --models MODELS --port 0`. Upload the fixture PNG with `POST /pages`. GET the stage, change the specified field, PUT the entire stage, poll any job, GET `/musicxml`, then POST `/undo`. The reproducible drivers are in task scratch runs 319445 and 319449, each named `probe.py`.

### My reading of the current contract

`service.server.Handler.ROUTES` accepts three stage writes per page, each a full replacement document. There is no field command, base revision, score PUT, transcription PUT or bar-scoped detector endpoint. `Service._free` blocks edits to a page during its job. A later whole-file PUT can still overwrite another client's completed change.

| Stage | What the service can express today |
|---|---|
| Layout | A valid replacement can add, remove or regroup systems, staves, groups and crossings. Systems contain staves. Five sampled lines define each staff. Changed or new lines are refitted to ink between the supplied ends. The submitted lines survive if fitting fails. Re-reading defaults on, or the staff can be marked stale. Changed printed crossings get new ink intervals. A deleted staff loses its marks. |
| Bar and text geometry | Detector bar boxes feed boundary finding. Cells come from staff edges and ordered crossings. Matching staff and border IDs preserve a submitted cell's ID and bar metadata. A box cannot own independent edges. Text has box, role and owner. Invalid owners are reassigned by rule. Removing a block removes its transcription. |
| Symbols | A full list expresses addition, omission, class, position, staff, move and resize. A missing or null mark ID gets allocated. A changed mark needs a valid staff. Geometry and box must agree. The older editor clears stroke or curve geometry on box edits so the service derives it again. Cell ownership follows the mark's anchor. |
| Events | A valid cell list can add, change or remove notes, rests and chords. It carries rational durations and onsets, voices, pitched notes or staff positions, signs, ties, spans and written rhythm. PUT refreshes flags and records entire edited cells. It neither edits the source ink nor immediately stitches. |
| Score and export | GET MusicXML stitches ordered readable pages, writes a score cache, then returns XML. Supplied complete written pitches take precedence. Cell signs can supply clef, key and meter. Layout part IDs and barline kinds can influence mapping and repeats. Text can supply names on input. No durable score override or free-text part-name command exists. |

Sources are `pipeline/edit.py` (`apply_layout_edit`, `apply_symbols_edit`, `reassemble`), `pipeline/layout.py` (`find_barlines`, `derive_cells`) and `pipeline/marks.py` (`make_mark`, `relink`). For export see `service/app.py` (`put_events`, `musicxml`) and `stitch/build.py` (`_event`, `_signs`, `_map_parts`, `_curves`). With symbols present, the stitcher resolves curves geometrically. A stored tie bit cannot force a link. The score strips written tuplet spelling. The writer derives type, dots and ratio from duration. See `export/musicxml.py` (`notated`, `pieces`).

`pipeline/edit.py:reread_staff` keeps person marks and marks outside the requested staves. It gives fresh IDs to new detections. It suppresses detections overlapping a person's mark of the same family by at least 0.5 intersection-over-union. That comparison can cross staves. A deletion or move of a model mark also records its old staff, class and box. Matching those records requires the same staff. A pure class change across families leaves no such record. Explicit `replace_person_marks` clears the selected staves' person marks and suppression records. It still runs normal event assembly.

`Service._assembled` assembles the whole page. It copies previous events for surviving person-edited cells only when their horizontal borders and complete ordered mark records compare equal. Fresh IDs alone break equality. A change to one mark can discard every event edit in its cell. A surviving cell ID alone keeps its “right” badge. Missing assembly or invalid new events can instead leave surviving old events, clear flags, and mark stages stale. Export rejects stale or missing events. A deferred staff re-read alone does not block current export.

The v1 log describes file differences. Here is the actual direct change for the lost pitch, excerpted from edit `e21`.

```json
{"file":"events.json","id":"n32","op":"change",
 "before":{"id":"n32","step":null,"alter":null,"octave":null,"tie":false,"position":5,"accidental":null,"head":"m42af9fc3"},
 "after":{"id":"n32","step":"C","alter":1,"octave":7,"tie":false,"position":5,"accidental":null,"head":"m42af9fc3"}}
```

`Project.commit` appends an ID, UTC time, page, HTTP call, changed filenames, before/after page states, full page entries and object changes. Direct changes have before/after objects with nested IDs flattened. Consequential changes have only file, ID and operation. Only objects with an `id` enter the diff. A cell sign, transcription keyed by `block`, or cell record keyed by `cell` can change without such an entry. Flags have no object diff.

Changed file bytes live on both sides of each edit in history. State-only actions also enter history. Undo and redo swap saved bytes and page entries across two project-wide stacks. A new edit clears redo. Edits and history steps invalidate cached score. Import, page order and page deletion are outside undo. Deletion also removes that page's history. A process lock and replayable filesystem journal protect each commit. See `service/project.py` (`object_changes`, `commit`, `_swap`, `_transaction`, `_recover`).

V1 records file producer and `edited_by`. Several layout objects, text transcriptions and marks carry last writer `by` and confidence `score`. An edited mark becomes `person` with null confidence. Old confidence can survive in the history bytes. Cells, individual events, notes and most score objects lack that attribution. A model mark carries its winning class and score. Notehead position is decoded from the reader class. No saved ranked alternatives or original detector bar boxes are available in the stage files. See `formats/schema.py`, `pipeline/marks.py:marks_from_detections` and `pipeline/layout.py:build_layout`.

## The correction record

My reading. Keep the original reading, each accepted re-read, and typed user commands in the project. Build effective stage files by applying commands where their musical meaning is known. A user command owns only its named fields. Releasing it restores the current underlying reading. A duration correction therefore leaves the scanned stem and every unrelated note available for inspection.

Use opaque project-wide IDs for editable objects. These IDs survive regeneration and page reordering. Existing stage IDs are local to one page or score snapshot. A project-side index maps each stable ID to its current stage locator and evidence. The detector and assembler never consume editor identities as input features.

| Level of truth | Commands and consequences |
|---|---|
| System | Create, delete, split, merge, or assign ordered staff rows. A system outline derives from membership and staff extents. A drawn system rectangle selects rows for a proposed regrouping. Preview displaced rows, crossings and attached edits together. |
| Staff and staff lines | Create, delete, move, resize or transfer a staff. Store five ordered page-coordinate polylines. Moving the staff transforms the lines. “Fit to ink” proposes new lines. A committed manual line stays exact. Changed strip geometry re-reads that staff. |
| Bar box and barline | Redraw left or right edges by moving shared boundary crossings. Insert a boundary to split, remove it to merge, or set printed style and crossed staves. A logical unprinted boundary may have no ink. Default horizontal edits span the system. An explicit one-staff edit changes only that crossing. Vertical handles identify the staff or enter staff editing. They never write a second cell rectangle. |
| Text block | Add, delete, move, resize, set role or owner in layout. Correct the transcription separately, linked to the block. A part-name command can use the text as evidence. Renaming a part does not rewrite printed text. |
| Mark | Add, delete, change class, move, resize or correct staff position. Store canonical geometry, staff and class. A glyph owns its box. A stroke or curve owns its geometry. Derive its box and cell. Moving a head vertically previews its snapped staff position. Class changes retain evidence of the original class. Re-assemble and check. |
| Event or note | Set an event's written duration, dots and voice, or a note's written pitch. Bind a tie to two note IDs, including across pages, or explicitly remove that tie. Bind tuplets to ordered event IDs with an exact ratio and bracket choice. Recompute effective events, checks and score. |
| Score | Set clef, key or meter at a score bar and rational onset, scoped to a part or numbered staff. Carry state until its next change. Set a part's name or assign page staff rows to a part and staff number. Set repeat boundaries, count and ending ranges by stable score bars. Re-stitch and export from the corrected state. |

Written pitch means a spelled pitch, including alteration and octave. Store a pitch lock on the note. Apply it during stitching after reading the active clef and key, before resolving ties. A later clef change recomputes unlocked pitches. A printed accidental is separate from the pitch lock. A corrected pitch never becomes a notehead-position training label.

Change propagation follows musical dependencies. Layout membership rebuilds cells and part mapping. New or reshaped staves also invalidate their reader strips. Boundary edits relink marks without reading pixels through the model. Mark edits re-assemble the page because rhythm repair consults neighbouring staves. Event edits refresh checks and re-stitch. Score edits invalidate the affected state through its next change, including later pages. Full-document stitching is sufficient for the first release. See `assemble/page.py` (`_bar_lengths`, `_repair`) and `stitch/build.py` (`build_score`).

For rhythm, store an exact whole-note fraction, plus written type, dots and tuplet membership. Apply duration and voice corrections before scheduling. Reflow subsequent unlocked onsets in that voice inside that bar. Keep explicit onsets, grace ordering and other voices fixed. Report gaps, overlaps and bar-total disagreement. Never stretch another voice or silently borrow from the next bar. A changed meter feeds expected lengths and whole-bar rests before final checks. Explicit ties take precedence over geometric curve classification. A contradictory pitch or missing endpoint requires review.

### Wire and disk examples

A command names the committed revision it was based on. The server validates the batch, resolves anchors, calculates consequences and journals one undo step. The example changes one written pitch. IDs in the proposal examples are illustrative.

```json
{"format":"scorista-command","version":1,"request":"q17","base_revision":41,
 "ops":[{"op":"note.pitch","target":"N32","value":{"step":"C","alter":1,"octave":7}}]}
```

A committed row adds evidence and exact snapshot references. `before` is the prior explicit override, null if absent. The snapshot still contains the prior effective pitch. `after` stores the requested value. Snapshots include resulting stage bytes, object bindings, conflicts and review state.

```json
{"format":"scorista-edits","version":2,"head":"T42","redo":[],
 "transactions":[{"id":"T42","parent":"T41","request":"q17","base_revision":41,
 "time":"2026-12-06T12:00:00Z","cause":"user","before_snapshot":"S41","after_snapshot":"S42",
 "ops":[{"op":"note.pitch","target":"N32","anchor":"A32","before":null,
         "after":{"step":"C","alter":1,"octave":7}}]}]}
```

This log excerpt refers to a parent stored earlier. In each command below, `target` is a stable ID. A create reserves a new ID atomically. Deletion has a null value and saves a tombstone, meaning the old observation must stay absent. Multi-object gestures send one ordered `ops` list. Compatible field edits compose. Within a batch, reject two different values for the same field.

| Further operation | Example `target` and `value` |
|---|---|
| `system.members` | `"Y1", {"staves":["L1","L2","L3"]}` |
| `staff.lines` | `"L1", {"lines":[[[80,100],[900,102]],[[80,110],[900,112]],[[80,120],[900,122]],[[80,130],[900,132]],[[80,140],[900,142]]]}` |
| `bar.redraw` | `"B7", {"scope":"system","left":"D6","right":"D7","x_left":160,"x_right":390}` translates to boundary moves. Unmoved edges keep their slopes. |
| `barline.move` | `"D7", {"crossings":[{"staff":"L1","x":390},{"staff":"L2","x":391}]}` names the crossings to change. |
| `text.set` and `text.transcribe` | `"X2", {"role":"instrument_name","owner":"L1","box":[12,96,75,112]}` and `"X2", {"text":"Viola"}` |
| `mark.add`, `mark.class`, `mark.delete` | `"M9", {"cls":"notehead.black","box":[210,116,221,125],"staff":"L1","position":0}` then `"M9", {"cls":"notehead.half"}` or `"M9", null` |
| `mark.move`, `mark.resize` | `"M9", {"staff":"L1","dx":4,"dy":0}` or `"M9", {"box":[214,116,227,125]}`. Persist resolved geometry for replay. |
| `event.duration`, `event.voice` | `"E8", {"type":"eighth","dots":1,"duration":"3/16"}` and `"E8", {"voice":2}` |
| `tie.set`, `tuplet.set` | `"K1", {"from":"N32","to":"N36"}` and `"U4", {"events":["E8","E9","E10"],"actual":3,"normal":2,"bracket":"show"}` |
| `score.clef`, `score.key`, `score.time` | Target a stable change ID. Include `{"part":"P1","staff":1,"bar":"B7","onset":"0","value":{"sign":"C","line":3,"octave":0}}`. Key and meter values use `{"fifths":-3}` and `{"beats":5,"beat_type":8}`. |
| `part.name`, `staff.map` | `"P1", {"name":"Viola"}` and `"L1", {"part":"P1","staff_number":1}`. Apply to selected rows across systems in one gesture. |
| `repeat.set`, `ending.set` | `"R1", {"first":"B2","last":"B7","times":2}` and `"V1", {"repeat":"R1","first":"B7","last":"B7","numbers":[1]}` |

In events v2, persist the exact written value and group membership. The score v2 projection carries those fields through to the writer. These are row excerpts from the two schemas.

```json
{"event":{"id":"E8","onset":"0","duration":"1/12","voice":1,"written":{"type":"eighth","dots":0},"tuplet":"U4"},
 "tuplet":{"id":"U4","actual":3,"normal":2,"members":["E8","E9","E10"],"bracket":"show"},
 "tie":{"id":"K1","from":"N32","to":"N36","curve":null},
 "score_bar":{"id":"B7","index":6,"number":"7","cells":["C7","C27","C47"]},
 "score_change":{"id":"H2","bar":"B7","part":"P1","staff":1,"onset":"1/4","kind":"key","value":{"fifths":-3}}}
```

A cross-page tie lives once in the project relation table. Page stages refer to that relation through the index. The score projection resolves both endpoints document-wide. Preserve ratio spelling without reducing 6:4 to 3:2. Require positive counts, ordered members in one voice, and a consistent written duration for every ordinary member. Reject nested tuplets until the stage and writer can express them. A score-only repeat print style and a layout boundary can disagree. Export follows the score override and preserves the scanned boundary as its evidence.

Use explicit operations for creating or deleting layout entities and inserting, releasing or retargeting a correction. For a first unbarred edge, materialize an unprinted boundary at the staff extent before moving it. A shared boundary updates both adjacent bars. After a split, old and new bar numbers are display labels. They have no identity semantics.

## Identity when the ink is read again

An anchor is the evidence for one stable ID at the time of editing. Store both the old observation and the current binding. Moving a mark updates the binding. Suppressing the old detection still uses its original evidence. Coordinates always refer to the immutable source raster, in page pixels. Changing zoom, cropping a staff strip and reordering pages leave that coordinate system intact.

```json
{"id":"A32","kind":"note","page":"Pg1","image_sha256":"a433069dbe383344b0a8522e93f1117f5c99cf6f5271e4114ee1fb1f22e88a99",
 "system":"Y1","staff":"L1","cell":"C7","borders":["D6","D7"],
 "evidence":{"head":"M9","family":"notehead","raw_cls":"notehead.black","box":[210,116,221,125],"position":0},
 "context":{"event":"E8","onset":"1/4","voice":1,"previous":"M8","next":"M10"},
 "binding":{"snapshot":"S41","file":"events.json","local_id":"n32"}}
```

My reading. Reconcile from parents to children. Resolve the page by identity and image digest, then system, staff, boundaries, cell, mark, note and event. Map a score bar through its member cells or an explicit split/merge record. Map part state and spans after their subjects resolve. A verified identity from the same snapshot wins. A recycled local ID from another snapshot proves nothing.

For a first matcher, use these deliberately conservative rules. Thresholds are proposed acceptance criteria. The fixture did not establish them.

1. For edited geometry, carry the stable IDs through the user's explicit move. For a fresh layout, require one compatible system and staff in both directions. Use staff order, horizontal extent and the five lines. For automatic reuse, require at least 80% horizontal interval overlap and a median line displacement below half a staff space. Compare on shared x samples. Reject reordered or ambiguous neighbours.
2. Within a matched staff, require the same ordered pair of surviving boundaries for a cell. Match a replaced boundary by crossed staff identities, order and x within half a staff space on every crossing. Treat a missing outer boundary as the same staff edge. Splits, merges and changed membership create lineage records. Never apply the old bar's repeat or review to every descendant.
3. Match a mark against its *original* observation, before applying class or geometry overrides. Require the same mapped staff, compatible original family and exactly one candidate in both directions. Start with box intersection-over-union ≥0.5 and anchor distance ≤0.5 staff space. Use endpoint evidence for long strokes and curves. Require both mapped endpoints within the same tolerance, respecting open sides. A one-to-many or many-to-one match is ambiguous. Never break ties by detector score or list order.
4. An edited note follows its unique head, even in a chord. An event follows the same set of mapped heads, or one rest mark. Shared beams alone cannot identify it. Require a compatible cell or unique declared descendant and matching event kind. If two unisons have no distinct heads, ask. For a manual event without ink, store its explicit cell, voice, onset and neighbours. After its parent changes, require confirmation before reattachment.
5. Compose edits on distinct fields. A unique match with a different model value keeps the user's locked field. A tombstone consumes its matched detection, including the original family of a relabelled mark. A pure user addition has no original detection. Keep it if its parent survives. If new ink could duplicate it, present the two candidates before publishing. Missing evidence for a deleted mark leaves its tombstone dormant for a future read. A missing parent, incompatible kind, competing ownership or broken tie/tuplet opens a conflict.

For “re-read this bar”, select a cell, or explicitly select all its staves for an ensemble bar. After a staff-line change, run the existing whole-staff reader once per distinct affected staff. On unchanged lines and settings that read returns the same marks (0 of 280 wrong bars changed, `03-engine.md`), so the bar alternative there is the cropped read of `03-engine.md`. Keep new marks whose canonical anchors fall inside the requested cell's half-open interval. Replace only old model observations owned there. A curve anchored outside stays outside even if its tail crosses the border. Recompute relationships and flags on both sides. A staff-line change invalidates the whole staff strip and therefore needs a staff-wide re-read. See `pipeline/read.py:detect_staves`, `reader/predict.py:read_page` and `formats/geometry.py:anchor`.

If an out-of-scope correction depends on changed ink, include it in reconciliation even though its observation stays fixed.

The proposed bar cost is the strip reads plus reconciliation and downstream computation. A lower threshold requires a parameterized reader and run record. Do not promise quicker detection for one bar or different results at identical settings. Existing full-page numbers describe a virtual M1. Neither those numbers nor these probes time a bar preview on the owner's Mac. See `docs/app/mac-numbers.md`.

### What the musician sees

A re-read is a candidate snapshot against an exact revision. Publish immediately when all anchors resolve. Otherwise retain the current accepted reading and show the proposed changes together. For “Which note keeps C♯7?” highlight the old head and candidate heads, show both spellings, and allow audition or engraving comparison. Offer “Attach to this note”, “Keep as a manual note”, “Use re-read”, and “Keep current” where applicable. A manual note needs a chosen cell and position in time. Keep that event separate from detector marks.

```json
{"id":"F1","base_revision":42,"candidate":"S43","op_ref":["T42",0],
 "reason":"two_candidate_heads","old_target":"N32","candidates":["N44","N45"],
 "state":"pending","region":{"page":"Pg1","cell":"C7"}}
```

Resolution records name the conflict, choice and selected target. “Use re-read” explicitly releases the affected field or deletion. Resetting an entire bar lists how many corrections will be released. A failed re-read leaves the committed bytes and history head intact. Committing the re-read and its resolutions is one undo step. Cancelling leaves the current score intact. Pending previews survive reopen, tied to their base revision. A different published revision expires the preview. Export uses the last committed revision and identifies it when a preview is pending.

Keep conflicting proposals in the project layer. Passing unresolved alternative marks to assembly would count both as ink. Freezing the entire cell would protect its old pitch but also freeze unrelated bad rhythm. Both approaches fail on the measured example.

## Provenance, review and autosave

Use the same object index for every selectable or derived object. Include pages, systems, staves, individual lines, crossings, groups, cells, text, marks, events, notes, signs, spans, parts, score bars, measures, repeats and flags. Give previously anonymous objects an index entry. Its locator can address a nested element within one immutable snapshot. The stable ID is independent of that address.

```json
{"object":"M9","kind":"mark","created":{"actor":"model","run":"Run1"},
 "observed":{"actor":"model","run":"Run5","cause":"reread","local_id":"m7390","score":0.87},
 "fields":{"cls":{"actor":"user","transaction":"T40"},"box":{"actor":"model","run":"Run5"}},
 "derived_from":["L1","C7"],"review":null}
```

Store author (`model`, `rule`, `user`, `generator` or `unknown`) separately from cause (`initial`, `reread`, `edit` or `migration`). Each run names its parent snapshot, model manifest hashes or rule version, page, requested scope, settings and stage. Fields inherit their observation's author unless overridden. A rule-derived note records its head and event inputs. A user correction downstream never paints those inputs as human-drawn. Show user edits in the user-edit colour and model marks in the model colour of `04-visual.md`. New re-read observations get no colour of their own: they appear only in the Before/After comparison, and once applied they are model marks. Expose field authorship and original model confidence on inspection. Use labels or outlines in both colour schemes. A separate checkmark means verified. Never assign a human edit a probability.

Review is an explicit statement about a layer and region at a particular content digest. Here a musician checked the notes layer of one cell (pitches, rhythm and sounding ties, the "Notes and timing" goal of `01-flow.md`). The other layers are `notation` (printed signs) and `labels` (mark boxes and classes). This verifies no layout or symbol labels.

```json
{"op":"review.set","target":"C7","value":{"layer":"notes","coverage":"whole_cell",
 "digest":"b138069dbe383344b0a8522e93f1117f5c99cf6f5271e4114ee1fb1f22e88a99","verified":true}}
```

Hash effective labels, relevant geometry, membership and dependencies in canonical order, excluding transient IDs, scores and timestamps. A musical review includes the effective score context, including ties crossing its edges. A geometry review includes the image and applicable staff lines. Changing those dependencies expires only the corresponding reviews. Re-reading identical labels need not expire them. Page acceptance summarizes review for navigation. Unflagged cells remain reviewable. The published damage test caught 73.0% of deliberately damaged cells. See `docs/gates/M1.md` and `checks.flags`.

```json
{"format":"scorista-project","version":2,"id":"Doc1","title":"Trio","revision":42,
 "snapshot":"S42","edit_log":"edits.json","object_index":"snapshots/S42/objects.json",
 "pages":[{"id":"Pg1","folder":"0001","state":"edited","image":"pages/0001/page.png",
           "image_sha256":"a433069dbe383344b0a8522e93f1117f5c99cf6f5271e4114ee1fb1f22e88a99"}],
 "stage_versions":{"layout":1,"symbols":1,"events":1,"score":1},"pending":[],"training_consent":null}
```

The example is the first shipping version with v1 stage projections. A snapshot manifest names the immutable files by relative path, byte hash and individual format version. It includes underlying observations, effective stages, anchor bindings, operations in force, run records and reviews. Reuse unchanged blobs by hash. Save source images once. Bind derived score and XML caches to a snapshot digest. Opening a project, undoing or exporting a saved result must work without the original weights.

A local `.scorista` project is a directory package with this manifest. The app library can manage it in place. “Save a copy” captures one committed snapshot and its reachable history. The project includes its rasters, so embedded images survive removal of the imported PDF. Display the saved project title independently of its folder name.

Reuse the project's exclusive writer lock and journal. Commit a drag at pointer-up, a text edit on confirmation, and a multi-note change as one transaction. Autosave before acknowledging it. Write new blobs and a validated manifest, sync them, then atomically publish the new head. A crash before publication leaves the preceding head or a recoverable complete journal. A failed save keeps the draft visible with a retry action.

Every command, including undo and redo, takes a request ID and base revision. Store the request's digest and result with the commit. Keep these receipts even when branching clears redo. Retrying identical bytes returns the original result. Reusing an ID with different content fails. A stale base returns 409 and the current revision. Preview workers also compare their base at publication. Undo moves the head to the parent snapshot. Redo restores the exact child, including matches and released overrides. Both advance the monotonic revision. A new edit after undo clears the redo branch. History restoration never runs inference. Preserve every snapshot still reachable by undo, redo or a pending preview.

## Verified training labels

My reading. Editing is private by default. Keep consent for dataset use separate from correcting, accepting a page and exporting MusicXML. Start with a local, inspectable training package. Record the permitted purpose, work ID, image rights, allowed layers and regions, policy version, and consent time. A withdrawn or expired grant blocks further export. Track package digests so an importer can exclude withdrawn packages from future datasets.

First check eligibility using trusted work metadata without opening candidate images. Require positive training eligibility and permission for both the images and labels. Keep all editions, crops and pages of one work in one partition. Unknown identity or rights, fixture/null split, validation works and sealed works produce zero training items, even with consent. Recheck at ingestion against the approved work registry. Reject aliases, moved copies and duplicate image hashes. Never enumerate sealed folders, sealed split rows or the two excluded orchestral pilot folders to construct a denylist.

For repository-managed real material, `scripts/scan_look/realguard.py:manifest` and `read_real` are the access boundary. They admit only the two designated validation works, IMSLP28078 and IMSLP407265. They grant no training clearance. A future contributed work needs a separately approved positive training manifest and guarded intake. The current guard remains intact. No training export from either validation work is possible under this design.

```json
{"format":"scorista-verified-labels","version":1,"work":"WorkTrain17","split":"real_train",
 "consent":{"id":"G3","purpose":"reader_training","image_rights":"licensed","policy":1,"at":"2026-12-06T12:00:00Z"},
 "items":[{"image":"images/i1.png","sha256":"a433069dbe383344b0a8522e93f1117f5c99cf6f5271e4114ee1fb1f22e88a99",
 "layer":"symbols","vocabulary":"glyph-1","region":{"staff":"L1","x":[160,390]},
 "crop_to_page":[[1,0,50],[0,1,80]],
 "lines":[[[0,100],[400,100]],[[0,110],[400,110]],[[0,120],[400,120]],[[0,130],[400,130]],[[0,140],[400,140]]],
 "ignore_outside_region":true,
 "complete":true,"verified_digest":"b138069dbe383344b0a8522e93f1117f5c99cf6f5271e4114ee1fb1f22e88a99",
 "labels":[{"cls":"notehead.black","position":0,"box":[210,116,221,125]}]}]}
```

The example uses crop-local pixels. Its transform puts the crop origin at page pixel (50, 80). Reviewed lines and the mask determine eligible reader targets. `real_train` belongs to the proposed export schema. The v1 page split enum has no such value.

Export only conflict-free, current reviews for the chosen layer. A reviewer confirming one corrected head verifies that label alone. Only an exhaustive review of a bounded region certifies missing marks as negatives. Supply ignore masks for other staves, unreviewed areas and boundary fragments. If a loader cannot mask its background loss, omit that partial sample. Admit a layout detector page only with complete coverage for its target classes. Use verified event/score projections as separate assembly or transcription supervision. A corrected pitch, accepted page or empty flag list cannot certify detector labels.

Write fresh relative paths and package-local IDs. Include only eligible image material, canonical target labels, coverage, transforms, vocabulary version, rights receipt and hashes. Remove source filenames, machine paths, user identities, histories, model scores and alternative predictions. Keep dataset-side review lineage separate from inference-visible stage files. Validate the package and deduplicate by work/image/review digest before adding it to a dataset manifest. Existing target conventions are in `layout/labels.py:page_boxes`, `reader/predict.py:strip_of` and `docs/formats.md`, sections 2–4.

## Migration and delivery

My reading. Version each format independently. The app's 0.1.3 version is separate from project, log and stage versions. V1 stage validation checks field order and rejects unknown keys. A new project envelope and sidecars let the first editor keep the strict v1 stage readers. Materialize changed stage shapes only behind their new version. Reject unsupported required versions before any write. Offer read-only access to supported snapshots or reopening with a compatible app.

In 0.1.3, the app library stores document name, creation time, page count and source basenames separately from the engine's project. The index ID locates the project folder. Use both records on import and prefer the library's displayed name. Read ordered pages, pixels, all existing stages, unread reasons and stale lists under the engine lock. See `app/src/main/library.ts` (`Library.get`, `folder`) and `app/src/main/host.ts` (`Host`).

1. Validate the legacy project, log and reachable before/after history on a copy. Recover any complete v1 journal on that copy before conversion. Allocate stable IDs from project identity, page identity, kind and first appearance in the historical snapshots. Preserve images, pages, state and exact old bytes. No model run is needed.
2. Import both undo stacks with their transition snapshots, including missing files and state-only edits. Reconstruct by applying history in its recorded order. Do not infer cross-run identity from a reused local ID. If history is incomplete, offer a new baseline from the valid current reading. Report the unavailable steps before the user chooses that import. Keep the original available.
3. Import person marks, their original evidence where available, and legacy suppression records. Import `person_cells` as whole-cell overrides until a person resolves their contents into field edits. Any ambiguous historical binding requires review before re-reading that region. A legacy `right` or `accepted` becomes a navigation marker only. Consent starts empty. Unknown producer versions and missing confidences remain unknown.
4. Validate the new copy. Compare ordered pages, image hashes, effective geometry, events and XML on currently exportable projects. Exercise both history directions on copies. Switch the library pointer atomically only after success. On failure retain the original binding. Record the legacy project digest and migration version so retrying cannot import twice. Keep the v1 project available to the old app.

| Implementation order | Owner and contract |
|---|---|
| 1. Read and save an old project | Format owner specifies project/log v2, command, anchors, object index, revisions, reviews and per-file compatibility. Service owner implements migration, atomic snapshots, validation and history. App library owner handles document IDs, copies and reopen. Stage v1 stays usable. |
| 2. First release worth shipping | App and engine owners ship bar navigation, note and rest edits, add/delete/reclassify/move/resize marks, and dragging shared bar boundaries, with undo, autosave and export. No re-read runs in this release (joined decision, `README.md`), so mark IDs stay stable and an event correction can key on its head mark ID. Use existing whole-page assembly. Imported cell overrides require protection from the first release. The bar re-read with preview, the anchor matcher and scoped reader output come in the next step. |
| 3. Complete layout and event correction | Layout owner defines authoritative lines, exact manual fits, split/merge lineage and unprinted boundaries. Format owner versions layout as needed. Symbols keep v1 geometry until extra evidence is required. Assembly and checks owners add ordered stable source links, scheduling constraints, grouped tuplets and note-to-note ties to events v2. Text owner implements transcription writes. App consumes review/conflict records for all levels. |
| 4. Musical state through export | Stitch owner adds scoped state/part-map overrides and stable score-bar/part identities. Format owner specifies score v2 with written rhythm, explicit ties, tuplet groups, repeat counts and ending references. Writer owner carries these to MusicXML. Renderer reads the same effective score. Evaluation owner compares voice, tie endpoints, tuplet spelling and repeats in exported fixtures. |
| 5. Consented data export | Dataset owner defines approved-work intake, layer completeness, masks, split and consent receipts in the separate export schema. Format owner reviews training conversions. Model owners test reader and layout loaders. Raw layout-box evidence also needs a detector-output sidecar if exact detector labels are wanted. Ranked alternatives require inference changes and an evidence format with top classes, scores and vocabulary identity. Defer them until available. |

### Acceptance tests for the proposed formats

| Given and action | Required result |
|---|---|
| Change `n32` to C♯7, verify its cell, regenerate identical marks with fresh IDs | The uniquely matched head retains C♯7, verification and spelling in XML. A changed effective pitch expires its dependent review. |
| Relabel a head as a dot, move a second mark, delete a third, then re-read | The corrected dot and moved mark each occur once. No original detection or deleted mark reappears. Undo restores exact observations and tombstones. |
| Two near-identical heads compete, or a cell splits under a repeat | Zero automatic attachments. Show old ink and candidates. No wrong note or repeat enters exported XML. Explicit resolution and undo restore opposite outcomes. |
| Drag a shared boundary across a head; re-read only one resulting cell | Derive both neighbours and one owner per mark using the canonical anchor. Marks exactly on the boundary belong to the right cell. Out-of-scope observations retain identity and bytes. |
| Commit manual lines, then rerun the reader | All five lines remain ordered at common x samples. Staff space stays positive. Reader uses the saved lines. Derived boxes agree with stroke/curve geometry at format precision. |
| Change voice or dotted duration inside a two-voice bar | Fractions remain reduced. Other voices retain their onsets. Chord members share the event rhythm. An overfull voice raises a flag without changing the other voice. |
| Join two notes across a page break; apply a 6:4 tuplet and a repeated ending | Export ties at both endpoints, the requested ratio and group endpoints, plus correct forward/backward repeat and ending bars. An absent endpoint requires review. |
| Rename a part and map a staff in a later system; add a mid-bar clef | Score and XML use the name and mapping. State crosses the next page until superseded. Only unlocked pitches in scope follow the clef. |
| Stop the engine between blob write and head publication; retry a request; undo after reopen | Exactly one complete revision becomes visible. The same request returns one result. New edits invalidate redo. A stale worker cannot publish. |
| Migrate a 0.1.3 project twice with one unread page and one undone edit | Pixels, order, unread reason, export and reachable undo/redo states match the source. One library entry results. Legacy review grants zero training coverage. |
| Review one note on an eligible page, then export; repeat with a sealed, validation or unknown work | Only the explicitly covered label can enter a masked sample with valid consent. Ineligible works cause zero source-image opens and zero exported items. |

### Owner decisions

My reading. Ship horizontal redraw across the system by default, with Option-drag for one staff. This is the joined decision in `README.md`. The alternative is a one-staff default with an explicit “all staves” modifier. The former keeps ensemble bars aligned; the latter favours independent barlines.

Ship bar re-read with the existing reader settings first. A “try a more sensitive reading” action would need recorded threshold settings and a comparison preview. Matching tolerances and the additional review burden still need measurement on eligible pages.

For training, offer a local package only after explicit, layer-specific review. A later managed contribution workflow would require separate transfer consent and a withdrawal process. Ordinary project saving and MusicXML export need neither.
