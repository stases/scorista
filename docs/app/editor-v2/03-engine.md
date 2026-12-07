# Correcting a bar in the local engine

My reading. Ship manual bar correction, a checked preview and undo first. Offer a cropped re-read as a proposal the musician can inspect.

Measured. On 70 real validation pages, we selected 280 wrong part-bars and 280 already right. A part-bar is one instrument's music in one measure. Every method faced the same bars.

Re-read offered | Wrong bars repaired / 280 | Right bars broken / 280
--- | ---: | ---:
Same staff, same settings | 0 | 0
Bar crop with four staff spaces on each side | 28 | 13
Whole staff, lower detection threshold | 6 | 3
Highest-scoring extra mark from that threshold | 5 | 2

My reading, joined design. The first version has no re-read. A cropped bar re-read comes later, only as a Before/After proposal with “Keep current” as the default, because it broke 13 right bars for 28 repaired. The same-settings staff pass runs only after a staff-line change. See `README.md`.

Measured. A staff re-read took 228 ms at the median on the compute CPU. A saved change to one notehead took 673 ms. The current service exported 40 pages in 5.30 seconds. M3 figures below are targets awaiting measurement.

## What the engine timed

Measured. Both ONNX sessions ran on eight allocated CPU cores, one reader window per batch. The real sample covers every page of the two allowed quartets. The rendered sample uses the first page of the first complete variant from each of 18 validation scores. Times are median / 95th percentile in milliseconds. Each page supplied one seeded cell and its containing staff. Peak resident memory is reported in MiB, each equal to 1,048,576 bytes.

Operation | Real scans, 70 pages | Clean renders, 18 pages
--- | ---: | ---:
One local cell reading, preselected marks to provisional onsets | 0.26 / 1.25 | 0.38 / 0.73
One complete staff re-read into page marks | 228 / 317 | 290 / 337
Whole page assembly and flags after a mark edit | 108 / 153 | 77 / 125
Whole image through layout and reader into marks | 4,962 / 5,619 | 5,740 / 8,042

Measured. The 70 scans produced 1,120 staves, 6,340 predicted cells and 90,159 marks. The rendered pages produced 264 staves, 1,472 cells and 17,351 marks. Model loading reached 203–206 MiB peak resident memory across the two processes. The highest observed peak after real pages was 1,203 MiB. Processing renders afterward brought the process high-water mark to 1,335 MiB. These peaks include Python, both models, page pixels, ink and intermediate arrays.

Measured. A separate fresh-process probe isolated each operation on one real page and one render. With both models loaded, cell reading peaked at 211 / 210 MiB and checked page assembly at 208 / 207 MiB, real / rendered. A staff re-read peaked at 451 / 457 MiB. Before its timer, decoding the page and preparing the ink mask had already reached 448 / 431 MiB. These are whole-process peaks, including setup, sampled independently for each operation.

My reading. The 0.26 ms cell result times `CellReader.read` and `schedule` with preselected marks. It excludes indexing, cross-cell curves, page-level meter inference and final event IDs. A one-cell save today pays the page cost because `edit.reassemble` always assembles the page. Then `checks.flags` reads the marks again to check attachments. Share that reading before attempting full incremental assembly. [Page assembly](../../../src/scorista/assemble/page.py) · [Page checks](../../../src/scorista/checks/__init__.py)

Measured. The staff clock wraps `edit.reread_staff` with warm models and decoded pixels plus ink. It includes strip warping, network calls, mark conversion, page relinking and sorting. The whole-image clock starts after image decode. HTTP, file validation, durable writes and engraving are outside these clocks.

Measured. We also exercised the current service on pages 1, 8 and 16 of each real work. These are warm method calls with validation, disk writes and undo history. Staff jobs were timed until completion. Each undo restored the original layout and marks.

Gesture on six pages | Median | Range | Staff reads per gesture
--- | ---: | ---: | ---:
Change one notehead position and save its cell | 673 ms | 622–793 ms | 0
Move both box edges on one staff | 586 ms | 532–663 ms | 0
Move one barline across its staves | 592 ms | 524–680 ms | 0
Move five lines, refit to ink and save | 1,100 ms | 1,065–1,259 ms | 1

Boxes and barlines moved one quarter of a staff space right. Lines moved the same distance down before refitting. These controlled gestures measure cost and dependency scope. They do not measure whether a musician redrew better lines. `Service._assembled` validates derived stages and `Project.commit` validates the files again. Reuse validation against the same immutable snapshot when saving an accepted preview. [Edit probe](../../../scripts/editor_v2/edit_probe.py) · [Project commit](../../../src/scorista/service/project.py)

Measured. The 40-page benchmark used consecutive scans 1–40 of IMSLP407265, with 890 output measures per part. Each of three repetitions loaded both models in a fresh process. With stages already decoded, median stitching took 1.16 seconds and MusicXML writing took 2.64 seconds. Peak process memory was 383 MiB across these three runs.

The existing `Service.musicxml` method took 5.24–5.31 seconds, median 5.30 seconds, and peaked at 409 MiB. This includes reading stages, stitching, XML generation and the atomic score write. It holds the project lock throughout. [Service export](../../../src/scorista/service/app.py)

Three more runs timed a token-authenticated loopback GET through saving the MusicXML file. They took 5.25–5.34 seconds, median 5.30 seconds. The combined Python client and engine peaked at 434.4 MiB. All nine exports produced identical bytes, with SHA-256 prefix `0b0d45687348`. Disk cache was warm. Electron, engraving, and time in the save dialog are outside the measurement. [Export harness](../../../scripts/editor_v2/export_score.py) · [Standalone app caller](../../../app/src/main/host.ts)

## What changed when one bar was read again

Measured. Each scan was read alone and exported to MusicXML. A part-bar is one part in one measure. Exact means the project's note, rest, timing, tie, articulation and state comparisons all passed. Dynamics, slurs, words, repeats and drawn beam grouping are outside this metric. At a page start we used the evaluator's single-page meter convention. [MusicXML comparison](../../../src/scorista/eval/musicxml.py)

We paired output with reference parts using `_pair_parts`. We aligned bar columns once with `align`. The stitcher's cell-to-part and cell-to-bar tables located each actual editor target. A missing bar, multiple cells for one target, or a cell spanning several bars had no unique target. Of 6,336 reference part-bars, 6,332 had a unique aligned cell. Of those, 4,797 were initially exact and 1,535 were wrong. Four reference part-bars fell outside the selectable cohort.

A seeded draw took up to four wrong cells and four right controls per page, independent of flags. Each method changed only that one cell in the original page. Changed hypotheses passed through assembly, full-page stitching and XML writing. We tested the same part and reference measure after every change, with the original alignment fixed.

Variant | Pixels and selection
--- | ---
Same staff | Original fitted staff, original threshold 0.10. Retain the selected cell's marks.
Bar crop | Full staff height. Keep the original line samples and scale, with four staff spaces left and right, clipped to staff ends.
Weak detections | Original full staff. Lower the winning-class threshold from 0.10 to 0.03. Evaluate the full replacement and the highest-scoring extra mark separately.

Cell ownership follows the final page-space anchor and the staff nearest the detection. We recomputed curve openness against full-staff heads. Identical semantic marks retained their baseline result in the comparison. A change of opaque mark ID alone did not count. Shared staff reads were reused within a page, then evaluated separately for each cell.

Measured. The crop repaired 10.0% of selected wrong bars and broke 4.6% of selected right bars. Each crop changed some mark geometry, score or class. It took 96 ms median and 127 ms at the 95th percentile from pixels to proposed marks. The equivalent staff pass took 227 / 324 ms. The 0.03 pass took 225 / 323 ms. These timings exclude proposal assembly and validation.

The weak pass produced 164 subthreshold marks in 95 of 560 target cells. Taking just the highest weak mark abstained on the other 465 cells. We also checked every initially right, aligned neighbour after each isolated trial. Six off-target part-bar regressions occurred with the crop and one with the full weak reading. The same-staff pass and single weak addition had zero. These count incidents across independent edits. The neighbouring marks stayed in place, but their stitched music could change.

My reading. An unchanged staff pass has a defined role after line correction. Model sampling is deterministic on this CPU. A blind re-read on unchanged geometry offered no repairs in this sample. Both alternatives need an inspectable diff and an explicit choice.

Not tested. The sample is balanced by baseline outcome within each page. A per-click repair rate in normal use would require the distribution of bars musicians choose. These two works informed assembly and scan-damage design. Generalization to a third work remains unmeasured. A musician might reject bad proposals or recover a mark missed by every variant.

## From a gesture to a saved correction

My reading. A cell is one staff between two bar boundaries. A mark is a glyph or stroke. An event is the note, chord or rest assembled from marks. The engine can change the ink it interprets, the marks it accepts, or the event it exports. These have different costs.

Use one preview tied to the document revision, followed by one explicit commit. A preview returns the affected cells, changed marks, resulting events and flags. Users can select any cell. The earlier damaged-cell study found 73% flag coverage. [M1 gate](../../gates/M1.md)

Copy the revision from the project summary when opening the bar. Keep the scan in place while the musician compares the changed notes. A commit applies the chosen option and saves one undoable gesture.

Proposed calls below use page pixels at original resolution. The origin is at the top left. A staff space means the distance between adjacent lines. Identifiers and coordinates in the examples are illustrative. Each JSON example contains a request body and the corresponding result.

Route | Purpose
--- | ---
`POST /pages/{id}/previews` | Make an edit or re-read preview from one document revision.
`POST /pages/{id}/suggestions` | Return ranked proposals for a drawn box, an existing mark or a bar's rhythm.
`GET /jobs/{id}` | Retrieve the worker's result, including preview and option IDs.
`POST /pages/{id}/apply` | Apply an option to the same revision, validate and record one edit.
`POST /exports` | Export a particular document revision. Keep the existing MusicXML download route for current clients.

A model request returns HTTP 202 immediately. Here and below, the example result for asynchronous work is the job's final `result`.

```json
{
  "request": {"revision":"r14","op":"rereadCell","cell":"c12","method":"crop","contextSpaces":4},
  "accepted": {"job":"j3","revision":"r14"},
  "result": {
    "revision":"r14","preview":"v2","affectedCells":["c12"],"conflicts":[],
    "options":[{
      "id":"o1","cell":"c12","remove":[],
      "add":[{"id":"candidate1","class":"dot","box":[175,211,179,215],"score":0.41}],
      "events":[{"id":"e4","before":{"duration":"1/4","dots":0},"after":{"duration":"3/8","dots":1}}],
      "flagsRemoved":["bar_duration"],"flagsAdded":[]
    }]
  }
}
```

The `events` field contains changed fields on affected events. Return flag changes with cell IDs when more than one cell changes. Include before and after values for replaced fields. Preview IDs name immutable server-side results. The renderer never needs the detector tensor or a complete replacement stage file.

For a staff pass, accept `{"revision":"r14","op":"rereadStaff","staff":"st3"}` and return the same envelope across that staff's cells. For a single bar, `method:"staff"` re-reads its staff and retains marks owned by the selected cell. A weak request returns each additional detection as a separate option. Selecting one previews its own assembly consequences.

```json
{
  "request":{"revision":"r14","op":"rereadCell","cell":"c12","method":"weak","scoreMin":0.03},
  "result":{"revision":"r14","preview":"v9","options":[
    {"id":"o1","cell":"c12","add":[{"id":"candidate2","class":"dot","box":[175,211,179,215],"score":0.07}]}
  ],"affectedCells":["c12"],"conflicts":[]}
}
```
A score of 0.07 describes detector support for the dot. Its value as a correction depends on what that dot does to the music.

Filter by the mark anchor using `LayoutIndex.cell_at` after mapping back to page pixels. Preserve neighbouring marks even if their boxes overlap the selected bar. Re-evaluate open curves against heads across the complete staff. Leading clefs before the first cell and courtesy signs after the last cell need an explicit staff-level edit.

```json
{"request":{"revision":"r14","preview":"v2","options":["o1"],"requestId":"gesture21"},"result":{"revision":"r15","edit":"e21","affectedCells":["c12"],"affectedPages":["0001"],"scoreDirty":true,"conflicts":[]}}
```

When several optional marks are chosen, assemble that exact combination before acceptance. Return a replacement preview if its consequences differ from the displayed option. An empty diff returns the same revision. A stale base returns HTTP 409 with the current revision. Malformed coordinates, classes or staff IDs return a validation error before inference. A retried gesture returns its original result. Undo and redo advance the revision too.

Keep person-authored marks, moved or deleted model marks, and event overrides. Match unchanged detections before generating new mark IDs. Existing `edit.reread_staff` protects person marks and uses family plus box overlap to suppress duplicates. Its new model IDs can make an unchanged cell appear changed to `edit.cells_changed`. Preserve the edit record's identity rules across that match. Return ambiguous matches and invalidated event overrides as conflicts before committing. A cancelled or expired preview writes nothing. Existing fake-mode, whole-stage PUTs and undo remain available to current clients. [Partial re-runs](../../../src/scorista/pipeline/edit.py) · [Service calls](../../../src/scorista/service/app.py)

## Geometry after a redraw

My reading. A selectable bar box is derived from fitted staff lines and boundary crossings. `LayoutIndex.cell_region` already outlines a bowed staff. The rectangle itself has no persistent version-1 layout object.

Gesture | Request to the previews route | Example result
--- | --- | ---
Redraw a bar box | `{"revision":"r14","op":"redrawBar","cell":"c12","box":[120,195,460,235],"scope":"system"}` | `{"revision":"r14","preview":"v3","options":[{"id":"o1","borders":["b2","b3"]}],"affectedCells":["c11","c12","c13","c21","c22","c23"],"rereadStaves":[]}`
Move a shared barline | `{"revision":"r14","op":"moveBarline","barline":"b3","crossings":[{"staff":"st3","x":461},{"staff":"st4","x":462}]}` | `{"revision":"r14","preview":"v4","options":[{"id":"o1","barline":"b3"}],"affectedCells":["c12","c13","c22","c23"],"rereadStaves":[]}`
Redraw staff lines | `{"revision":"r14","op":"setStaffLines","staff":"st3","mode":"exact","xs":[50,500],"ys":[[195,196],[205,206],[215,216],[225,226],[235,236]]}` | `{"revision":"r14","preview":"v5","options":[{"id":"o1","staff":"st3"}],"affectedCells":["c11","c12","c13"],"rereadStaves":["st3"]}`

A horizontal box drag moves the dragged boundary at every crossing of its system column (`"scope":"system"`, the joined default). Option-drag sends `"scope":"staff"` and moves only the crossing on the selected row. Its vertical range identifies that row. Show the resulting outline before accepting. A vertical resize changes staff geometry only through the explicit line tool. A boundary at an unprinted staff end requires an explicit endpoint or split operation. Never silently create a printed barline.

After a box or barline redraw, “read this bar again” uses the accepted crossings at the new revision. For one combined gesture, generate the same crop against the preview layout and commit both changes together.

Moving a shared barline changes both adjacent cells on each named row. Preserve unedited crossings and reject crossed neighbours, zero-width bars and crossings outside a staff. For a split or merge, invalidate later bar numbers and part mappings. Keep a split, merge or repeat-opening change as its own operation with an old-to-new cell map. Recompute barline ink, derive cells, relink marks by anchor, then assemble and check the page.

`pipeline.edit.apply_layout_edit`, `layout.derive_cells`, `marks.relink` and `Service.put_layout` already do most of this. Add small operation constructors and a preview-only path. Staff lines currently call `fit_staff` from the bounding rectangle. This can move a precisely drawn middle line back. Offer exact polylines as the default after a redraw, with an explicit “fit to ink” option. Validate five ordered lines over a common increasing x range, recompute spacing and preview the strip. Run the reader once for the changed staff. Check adjacent rows if the nearest-staff boundary moved and surface ownership conflicts.

## A mark drawn or selected

My reading. Accept an explicit class immediately. For a new notehead, `marks.position_of` uses `geometry.measured_position` when no position was supplied. It interpolates the five lines at the box centre and rounds half to even. Middle line is 0. Half a staff space upward adds 1. Ledger positions continue beyond the staff. A dragged pitch can override the computed position. Clefs use an even line and a glyph offset. Accidentals use their own offsets. Other families can have a null position.

Gesture | Request | Example result
--- | --- | ---
Draw a mark, previews route | `{"revision":"r14","op":"addMark","staff":"st3","box":[150,201,162,210],"class":"notehead.black","snap":true}` | `{"revision":"r14","preview":"v6","options":[{"id":"o1","class":"notehead.black","position":2,"cell":"c12","by":"person","score":null}],"affectedCells":["c12"]}`
Suggest classes, suggestions route | `{"revision":"r14","op":"classes","mark":"m7","k":3}` | `{"revision":"r14","preview":"v7","options":[{"id":"o1","class":"notehead.black","position":2,"score":0.81},{"id":"o2","class":"notehead.half","position":2,"score":0.07},{"id":"o3","class":"notehead.black","position":1,"score":0.04}],"source":"readerAnchor"}`
Suggest for a drawn box | `{"revision":"r14","op":"classes","staff":"st3","box":[150,201,162,210],"k":3}` | `{"revision":"r14","options":[],"reason":"noMatchingDetection","positionIfNotehead":2}`

Reuse `edit.apply_symbols_edit`, `marks.make_mark` and `geometry_from_box`. Derive stroke and curve geometry from the page ink and the proposed class. On a class change discard geometry from the old family. Show the snapped position before committing. Offer the class palette on every draw, including when a crop produces no detection.

Measured. On the first validation render from each of 18 scores, we sampled 216 labelled boxes. Each page supplied three noteheads, three rests, three strokes and three other marks. The box and staff lines came from the renderer. The class label was used only for sampling and scoring. Each box was tried twice at native strip scale.

Input to the same reader | Matching anchor | Correct first class | Correct within top three
--- | ---: | ---: | ---:
Tight glyph pixels at the original staff height | 151 / 216 | 148 / 216 | 148 / 216
Staff-height crop with four spaces of horizontal context | 216 / 216 | 216 / 216 | 216 / 216

A match required intersection over union of at least 0.35 with the supplied box and winner score above 0.10. We selected the anchor with the largest overlap times score and ranked its classes. Missing matches counted as misses. The tight chip recognized the exact class of 53/54 noteheads, 46/54 rests, 10/54 strokes and 39/54 other marks. Geometric snapping matched all 54 reference head positions. Both chip modes took 76 ms median from an already rectified staff strip. [Region classifier probe](../../../scripts/editor_v2/mark_probe.py)

My reading. The existing detector can suggest a class at a well-localized box with staff context. The tight glyph performed poorly on stems, beams and ledger lines as a group. Keep the full staff height and allow an empty answer.

Not tested. The clean-render result covers known positive boxes and in-vocabulary classes. Scan boxes, empty selections, rough gestures and score calibration need a separate evaluation.

My reading. The model export can support class alternatives now. `infer.check_graph` verifies one output with four box coordinates and one score per class per anchor. The measured graph reported `[batch,236,anchors]` for 232 reader classes. `infer.decode.nms_rows` takes the best class, thresholds it and applies class-aware non-maximum suppression. This removes overlapping duplicate boxes. `reader.predict.merge_windows` then resolves strip seams. The surviving mark stores one class, position and score. [Exported graph contract](../../../src/scorista/infer/__init__.py) · [Anchor decoding](../../../src/scorista/infer/decode.py) · [Mark conversion](../../../src/scorista/pipeline/marks.py)

Carry the winning anchor's index through suppression, window ownership, seam merging and conversion to page marks. Retain the best few class scores and positional suffixes in a bounded preview cache. Key it by page revision, pixel transform, staff geometry and model digest. Recompute the owning window on a cache miss. Exclude other-staff classes from user choices. A different object candidate from a neighbouring anchor needs its own box and identity. The scores are independent detector scores. Keep the raw scores and allow abstention.

Persist the accepted class using the existing mark format. `formats.validate` rejects extra keys in version 1. Persisting alternative evidence across sessions would require a separately versioned cache or an agreed format change. A purpose-trained crop classifier and calibration on musician-drawn scan boxes remain untested.

## Suggest a duration correction

My reading. Use the printed or user-confirmed meter for this part. Prefer the actual intended length for a confirmed pickup. An inferred page mode alone gives insufficient evidence for a correction. For one contiguous voice, enumerate a dot toggle or one step to the next shorter or longer printed value. Try one event first, then pairs of distinct events. Rank exact fits by edit count, then by the sum of the weakest mark scores supporting the affected events. Break ties in event order. This defines “cheapest” within this stated set of edits.

```json
{
  "request":{"revision":"r14","op":"fitDuration","cell":"c12","k":3},
  "result":{
    "revision":"r14","preview":"v8","meter":{"beats":3,"beatType":4,"source":"printed"},
    "actual":"1/2","target":"3/4",
    "options":[
      {"id":"o1","edits":[{"event":"e4","from":"1/4","to":"1/2","type":"half","dots":0}],
       "reflowVoice":1,"after":"3/4","cost":{"changedEvents":1,"evidence":0.31}},
      {"id":"o2","edits":[{"event":"e3","from":"1/4","to":"1/2","type":"half","dots":0}],
       "reflowVoice":1,"after":"3/4","cost":{"changedEvents":1,"evidence":0.87}}
    ]
  }
}
```

`assemble.page._bar_lengths` distinguishes a column pickup from a printed meter. Its `_repair` already tries bounded tuplet readings. `checks._voice_ends` checks overlaps and elapsed time by voice. Use exact whole-note fractions, preserve chord membership, and recalculate later onsets in that voice. Reject edits that would shift a locked event. Show before and after flags. Validate the winning candidate through page checks and stitching before export. A duration fit cannot certify the notes or their spelling.

Measured. The prototype searched bars with a meter printed earlier on the same part and page, including a meter at the bar start. On the 70 real pages it returned exact-duration options for 68 bars. All 68 were initially wrong against the reference XML. The cheapest fit needed one changed event in 59 bars and two in nine. Its first-ranked option made 22/68 bars musically exact. The other 46 still differed in the XML comparison. Producing the ranked list took 0.41 ms median and 1.42 ms at the 95th percentile among those 68 calls. [Duration search](../../../scripts/editor_v2/rhythm.py)

My reading. The first suggestion implementation should abstain on uncertain length, multiple voices, gaps, grace, multi-bar rests, tuplets or tremolo. Return `{"options":[],"reason":"ambiguousVoice"}` or the specific cause. Later, expose the assembler's tuplet alternatives, beam evidence and the cost of inserting a missing rest. Manual event editing stays available when the search yields nothing.

## Export and response budgets

My reading. Serve the selected cell's local events and flags immediately after commit. Any pitch preview needs the incoming clef, key, time and part identity. A changed sign or tie can affect later cells and pages. Mark the document score dirty, then restitch one immutable document revision in a worker. Publish its score, flags and MusicXML only while that revision remains current. Retain earlier results solely under their original revision.

```json
{"request":{"revision":"r15","format":"musicxml"},"accepted":{"revision":"r15","job":"j8"},"result":{"revision":"r15","download":"/exports/x8/musicxml","pages":40,"format":"musicxml","scoreFlags":4}}
```

My reading. These are warm M3 CPU service targets at the 95th percentile, including serialization. The 500 ms save target requires work on the measured validation and disk path. Acknowledgement and completion have different budgets. Debounce drag previews. Submit a fitted line or reader job on pointer release.

Call | Target
--- | ---
Cell selection or cached top classes | 50 ms
Explicit mark placement, changed bar box or shared barline, including checked page preview | 500 ms
Duration suggestions | 150 ms for the list, 500 ms for the checked choice
Drawn-box classes or classes from an uncached window | 350 ms
Crop or lower-threshold alternatives for a selected cell | 50 ms acknowledgement, 1 s for the checked preview
One full staff, including a staff-line redraw and checked preview | 50 ms acknowledgement, 1.5 s completion
Apply a checked proposal and record the edit | 500 ms
Forty-page MusicXML | 50 ms acknowledgement, 8 s completion from saved stages

Not tested. The cited Mac smoke test used a three-core virtual M1. It read the fixture in 3.8 seconds and two rendered pages in 8.9 seconds per page. Its larger input peaked at 1,326 MB. Re-run the per-operation suite through the signed app on an M3 with 8 GB. Record CPU variant, model hashes, cold and warm runs, memory pressure and p50/p95. Measure from gesture to rendered response separately. [Mac smoke measurements](../mac-numbers.md)

## Code changes and acceptance tests

My reading. Keep the first implementation in the existing local service. A second inference process would duplicate model and image memory. Reuse the production ONNX sessions and existing job cancellation. Keep one current page's pixels and ink mask, with a byte limit for any neighbouring-page cache. `Service._pixels` currently retains visited pages until removal or project switch.

Operation | Pipeline and service changes | Acceptance test
--- | --- | ---
Local feedback | Index cell and staff marks at a revision. Share the page reading between assembly and checks. Add the selected-cell response to the service. | Match full-page events, flags and cross-cell spans on the trio, including a pickup, courtesy sign and a changed column majority.
Redraw | Add the two-boundary and shared-crossing operations to `pipeline.edit`. Extend `Service.put_layout` with preview, scope and exact-lines handling. | Move a shared border across a head. Verify both rows and both neighbours. Count zero model calls. Redraw bowed lines, preserve handles, count one staff read.
Re-read | Add region and threshold arguments beside `read_staves`. Preserve original scale, anchor ownership, person marks and suppressed marks. Return proposals through `Service.reread`. | Replay unchanged input. Check no ID churn, a right-edge anchor, a window seam, an open tie, an erased dot and an edited neighbour. Cancel before publish.
Draw or relabel | Translate gestures to `apply_symbols_edit`, snap at local x and recompute class-specific geometry. Pass the delta into `Service._assembled`. | Add a ledger-line note on a curved staff. Change a stroke to a glyph. Confirm author, null score, ownership, export and byte-for-byte undo.
Class suggestions | Preserve top scores at the surviving anchor in `infer.decode`. Expose the cache and abstention through the suggestions route. | Synthetic anchors with competing classes and adjacent stems. Test a blank box, off-page box, positional suffix, seam duplicate and cache invalidation after redraw.
Duration suggestions | Factor the timing checks for reuse. Return ranked event deltas from the pipeline. Apply through the existing event-edit path. | Compare every returned fit with page checks and MusicXML. Test a dotted chord, equal costs, pickup, second voice, gaps and an impossible fit.
Commit and export | Extend `service.server.Handler.ROUTES`, `Service`, `Jobs` and `Project.commit` with revision checks, preview IDs and idempotent writes. Move `Service.musicxml`'s long read outside the project lock using a revision snapshot. | Two windows edit during a read. Retry, undo, redo, reopen and export. The file must contain one complete revision, including a clef or tie across a page break.

## Reproducing the measurements

Measured. The base revision was `2f8189e`. Use the original FP32 exports in `$SCORISTA_DATA/models/layout-v1-reader-v2-a-e033/`. The jobs verified manifest checksums through `infer.load`. The SHA-256 prefixes were `5173b58f57f8` for layout and `0af754abc970` for the reader. Both inference sessions requested the CPU provider. The runtime disabled its CPU memory arena and used one inter-op thread, matching the packaged engine. The prototypes import the worktree's `src` through `PYTHONPATH`.

Submit from the worktree root on the data partition with the shared export environment available. Use a fresh run name for different models, code or thresholds. Complete both shards of a step before starting the next step. Run at most two jobs at once.

```bash
logs="$SCORISTA_LOGS/night/ed2-engine"
mkdir -p "$logs"
job=scripts/editor_v2/run.sbatch
run=e033-01
for shard in 0 1; do sbatch -o "$logs/%j.out" "$job" measure "$shard" "$run"; done
# After both measure jobs finish
for shard in 0 1; do sbatch -o "$logs/%j.out" "$job" reread "$shard" "$run"; done
# After both reread jobs finish
for shard in 0 1; do sbatch -o "$logs/%j.out" "$job" reread "$shard" "$run" --individual; done
# Run these individually after the trials
sbatch -o "$logs/%j.out" "$job" export_score "$run"
sbatch -o "$logs/%j.out" "$job" mark_probe "$run"
sbatch -o "$logs/%j.out" "$job" edit_probe "$run"
sbatch -o "$logs/%j.out" "$job" measure 0 "$run" --memory
# After all measurements finish
sbatch -o "$logs/%j.out" "$job" report "$run"
```

All derived results use `$SCORISTA_DATA/tmp/night/ed2-engine/<run>/`. The guarded manifest supplies every real image and reference XML opened by the probes. Rendered scores come from `score_variants(..., "render_validation", None)` on the quartet split. The reports retain per-cell outcomes, timings, evidence scores and export digests. Nothing writes into a validation set.

Measured. The 13 prototype tests and 52 existing service, pipeline and ONNX adapter tests passed on a CPU compute node. Run the same selection with the project environment:

```bash
python -m pytest -q scripts/editor_v2/test_probes.py tests/service/test_service.py tests/pipeline/test_pipeline.py tests/infer/test_infer.py
```

## Decisions for the owner

Decision | Recommended default | Other option
--- | --- | ---
Extent of a dragged box edge | Joined decision: the whole system column; Option-drag for the selected staff. (This document first recommended the selected staff.) | Selected staff by default, column through the barline tool.
Later notes after a duration edit | Reflow a contiguous voice. Keep explicit onset editing for polyphony. | Preserve every onset and show resulting gaps or overlaps.
When to show weak marks | On request, under “show alternatives.” | Display weak marks during normal navigation.

## Smallest release and order of work

1. Ship select-cell, manual mark and duration edits, a checked page preview, undo, reopen and export. Include a shared-barline move using existing marks. A musician can correct a note, reopen the score and export the corrected pitch.
2. Add exact staff-line redraw and a cancellable staff re-read with a diff. Ship when protected edits survive and an unchanged staff yields an empty diff.
3. Add ranked duration and class suggestions with a manual fallback. Add crop and weak-mark proposals only behind explicit preview. Measure actual correction time on scans.
4. Add split and merge, voice-aware repairs and cached score segments when measured delays justify them. Cross-page invalidation must agree with the full stitcher before enabling partial score export.
