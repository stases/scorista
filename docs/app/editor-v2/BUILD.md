# Building the first correcting editor: the contract

The published 0.2.0-beta.1 introduced the notes pass and the assisted structure step. The six original work packages share one service contract and one correction log. The beta kept the 0.1.4 output on the four smoke fixtures. The operation and endpoint tables below also cover the [December corrections in 0.2.1-beta.2](REVIEW-020.md). The design decisions and historical measurements refer to the beta.

| Package (worktree) | What it builds | Round |
|---|---|---|
| `ed-core` | Correction log, replay of edits, engine calls, saving, undo | 1 |
| `ed-score` | Score overrides in the stitcher, bar excerpts, playback notes, review field in MusicXML | 1 |
| `ed-structure` | Unsure cases, label matching across systems | 1 |
| `ed-view` | The notes pass in the window | 1 |
| `ed-shell` | The structure step in the window, the frame, the engine bridge | 1 |
| `ed-e2e` | End-to-end harness, the flaky test, the three acceptance walks | 2 |

Terms used here (the design's, `README.md`): a cell is one staff in one bar of one page; a part-bar is one part in one bar; a mark is one printed item the reader found (a notehead, a stem, a dot); an event is a note, chord or rest assembled from marks; a check is the user's statement that the notes of one cell are right.

## Decisions taken for 0.2.0-beta.1

Each decision closes a point the design left open. My reading unless marked otherwise.

1. The model's stage files stay as the chain wrote them. A page with corrections gets `pages/<id>/edited/` with the effective files next to them. Reason: the owner's rule "keep the original prediction"; export and preview read one accessor that prefers `edited/`.
2. Corrections live in one project file, `corrections.json`, as an ordered list of transactions. The effective files are a replay of the transactions on the model's files. Reason: undo is "drop the last transaction and replay", so undo gives the model's bytes back exactly.
3. A correction of a note keys on its notehead mark (`h:<mark id>`); a note the user added has its own id (`u:<id>`). Reason: without a re-read, mark ids never change (joined decision); event ids from assembly can change after a mark edit.
4. A pitch correction changes the note's staff position and printed accidental, never a spelled pitch. Reason: a later clef or key correction then moves the note correctly; the stitcher keeps one way to compute pitch.
5. The stitcher reads a note's `position` in events.json before its notehead's position. The assembler writes the two equal, so the chain's output does not change. `ed-score` proves it with a byte comparison on all fixtures and the validation renders.
6. Score corrections (clef, key and time "from here on", part names, ties, staff-to-instrument answers) go to the stitcher as one `overrides` argument, anchored on a page's cell or staff, never on a bar index or a part id. Reason: bar indices and part ids move when pages are added or reordered.
7. Ties are a note-level choice: on means "tied to the next note of the same pitch in the voice", off means "not tied". Reason: one key (T) and one rule; the explicit endpoint picker of `01-flow.md` waits for cross-page tie editing.
8. Inserting a note happens on the enlarged scan of the selected staff. The vertical position snaps to a staff position; ledger lines are drawn as a guide from the staff to the note, up to 8 ledger lines (position ±20). A click within half a notehead of an existing note of the selected voice adds a chord tone; elsewhere it inserts a new event at that place in time. Reason: the user sees the missed ink there; the owner asked for clicking at a height far above or below the staff.
9. A duration change shifts the later onsets of that voice in that cell by the difference ("Shift following"). Deleting an event shifts them back; "Make rest" keeps them. The bar may stay too long or too short, and every note is kept. Reason: `01-flow.md`, trap 6.
10. A check is an operation in the undo history (`review.set`). Its digest covers the cell's notes in the stitched score: onset, duration, grace, written pitch, tie of every event of that staff. A check whose digest no longer matches shows "Changed since checked" and counts as unchecked. Reason: a key change in an earlier bar reopens the cells whose notes it changes, and nothing else.
11. The review field goes into the MusicXML only when the project has at least one check or correction. Reason: with no edits the export stays byte-identical to 0.1.4.
12. The bar engraving is the engine's own MusicXML excerpt of one part, engraved in the window with the Verovio build the app already bundles (npm `verovio` 6.4.1, LGPL-3.0, 8.3 MB in the built app, loaded once, offline). Reason: the engraved bar and the export come from one writer, so the user sees what he exports. LGPL-3.0 allows this use; the app ships Verovio as a separate, replaceable module, which the licence asks for.
13. Playback is WebAudio in the window, one plain synthesized sound, at the printed tempo or an assumed quarter = 84, written pitch as exported. Reason: `README.md` decision 2.
14. The structure step asks only for a document whose fullest system has at least 5 staves (`TRANSPOSING_ENSEMBLE`). Quartets, piano music and songs never see it. Reason: the owner's rule; 5 is the stitcher's existing ensemble size, not a new tuned number.
15. "Ask when unsure" is the default for new and old projects. With no answers yet it changes nothing in the output. "Decide automatically" ignores every stored answer, so its output is exactly today's. The setting is stored per project and is not part of undo. Reason: the owner's decision of 2026-12-07; the answers stay for a switch back.
16. Label matching uses the label crops as pictures and a mutual-best rule: a label on another system matches when each is the other's most similar crop among the answered labels and that system's labels. No threshold and no word list. The user confirms or unticks every match. Reason: the owner's "no tuned numbers, no language" rule.
17. The structure step shows the systems as the app reads them, marks every place where the app joined two systems of the layout into one or split one, and the review summary of the export lists those places. It cannot split or join a system by hand in this version. Reason: none of the three unsure cases concerns system membership, but a wrongly split system was a real failure on the owner's orchestral scan, so the user must at least see it. Hand split and join come first in the next version.
18. A re-read is not in this version and has no control in the app. Reason: the joined design (`README.md`, decision 3) and the owner's taste against dead controls.
19. Legacy M2 editor calls (`PUT /pages/<id>/layout|symbols|events`, `/reread`, `/accept`, `/right`, `/undo`, `/redo`) stay for the old editor and answer 409 on a project that has `corrections.json` transactions. Reason: two undo stacks on one page would contradict each other.
20. Pace: no estimate on screen in this version; the footer shows counts only ("4 of 12 bars checked · Violin II 0 of 3"). Reason: the visual designer's spec, change 19; no user pace has been measured (`01-flow.md`).
21. The visual designer's spec (`visual-spec.md`, ten pictures) binds round 2 of every screen. Its names replace the joined design's where they differ: "Mark checked · Next" for "Check and next", "Move bar lines", "Clef, key, time…", "Instruments" for the structure step, "Not checked" for "Unchecked". Reason: one name per action, and "check" also means "look at".
22. The reading has a Current / Original switch when the bar differs from the app's reading; Original is read-only and offers "Restore this bar" (`cell.restore`). Reason: the owner's "keep the original prediction", made visible.
23. "Add note" stores a note without a notehead mark, also when the click was on the scan. The spec proposes a mark at the click; a mark would send the page through assembly again and could join the note to a nearby stem. Reason: a predictable result for the user; Show marks lists added notes separately.
24. Primary buttons in the editor are ink, not blue: blue means "read by the app". The rest of the app keeps its blue button; the owner decides whether the whole app follows (spec, open point).
25. The designer's inspection asks for a Join or Split button beside a system the app joined or split. Not built: hand split and join are cut from this version by the owner; the sign carries a tooltip and the sentence says the place is listed in the export.
26. The reason texts of the editor are the designer's sentences, mapped in the editor's engine layer (`src/scorista/edits/`); the chain's own flags keep their words, so its files do not change.
27. The editor shows an instrument name with its key after the name, as the designer asks: "Clarinet 2 in A", "Horn 1 in D", and no key for an instrument in C ("Clarinet 1"). The export keeps the score step's part names as printed ("A Clarinet 2"), so the smoke references do not change. The mapping is display only, in one place (`app/src/renderer/editor/names.ts`, applied to the engine's replies in `client.ts`); a name the user types goes to the export as typed. Whether the export follows the display form is the owner's decision; he has not been asked yet.

## The project on disk

```
<project>/
  project.json, edits.json, history/      as in docs/formats.md section 18 (unchanged; legacy editor)
  corrections.json                        new: the correction log, reviews, settings, cursor (format below)
  pages/0001/
    page.png, page.json, layout.json, symbols.json, events.json, flags.json, text.json
                                          the chain's reading; never written by the new calls
    edited/                               only while the page has corrections in force
      layout.json, symbols.json, events.json, flags.json
                                          the effective files: the replay of the corrections on the files above
```

A project of 0.1.4 has no `corrections.json` and opens unchanged: nothing is written until the first correction. A file in `edited/` exists only when it differs from the chain's file. When the last correction of a page is undone, its `edited/` folder goes. All writes of one command (`corrections.json` and the `edited/` files of every page it touches) are one journal transaction of `Project._transaction`.

`corrections.json` (canonical JSON as in `docs/formats.md` section 2; documented there as section 19 by `ed-core`):

| Field | Type | Meaning |
|---|---|---|
| `format`, `version` | | `"scorista-corrections"`, 1 for beta operations. Use 2 if either history stack needs a sign, paired duration or system break command. |
| `revision` | integer | Increases by one with every command, undo, redo and settings change. |
| `settings` | `{instrument_rows}` | `"ask"` (default) or `"auto"`. |
| `transactions` | list | The transactions in force, oldest first. |
| `undone` | list | Undone transactions, the next to redo last. A new transaction empties it. |
| `receipts` | list | `{request, digest, result}` of the last 200 requests, so a repeated request returns its first result. |
| `cursor` | object or null | `{part_anchor: {page, staff}, cell: {page, cell}, order}`: where the notes pass was. |

| Transaction field | Type | Meaning |
|---|---|---|
| `id` | string | `t` and a number, increasing. |
| `time` | string | ISO 8601, UTC, seconds. |
| `request` | string | The window's request id. |
| `label` | string | What the user did, in words: "F4 → C4", "Checked Violin I, bar 9". |
| `ops` | list | The operations below, in order. |

Reviews are `review.set` operations in the log. The current check of a cell is the last `review.set` of it in force, with the digest the engine computed when it was committed.

## Operations

Every operation names its page (page operations) or its anchor (score operations). The TypeScript form is `Op` in `app/src/shared/editor.ts`; the Python side validates the same shapes and refuses anything else with 400 before any write.

Keys. `h:<mark id>` is a note by its notehead mark, and the event that holds that note. `r:<mark id>` is a rest by its rest mark. `u:<id>` is a note or event the user added; the window makes the id (`u` + 8 random hex digits) and sends it in the op. A key that does not resolve at replay leaves its op dormant: it changes nothing and is listed in `BarView.unresolved`.

| Operation | Replay on the page | Needs assembly again |
|---|---|---|
| `note.position` | Set the note's `position` (staff position, middle line 0, a step is 1). | no |
| `note.accidental` | Set the note's printed `accidental` (null: none printed). | no |
| `note.add` | Add a chord tone to the event, with no notehead mark. | no |
| `note.delete` | Remove the note; an event left without notes is removed as by `event.delete`. | no |
| `note.tie` | Tie on or off from this note (score override, decision 7). | no |
| `event.duration` | Set `type`, `dots` and duration. Keep tuplet ratios and move later events in that voice. In development the window sends `partner` for two-note tremolos. Each member takes half the written value and an old operation without this field keeps its original meaning. | no |
| `event.tremolo` | Development. Use `{strokes, partner}` with 1–8 strokes. A null partner repeats one note. Supply the other event key to create or edit a pair. Zero strokes remove the sign. | no |
| `event.fermata` | Development. A boolean adds or removes the hold on the entire note, chord or rest. | no |
| `event.articulation` | Add or remove one articulation name (`"staccato"`, `"accent"`, `"tenuto"`). | no |
| `event.rest` | Make the event a rest of the same duration and onset. | no |
| `event.insert` | Insert a note or rest before `before` (or after the last event of the voice) in the cell; later onsets of the voice shift by its duration. | no |
| `event.delete` | Remove the event; later onsets of the voice shift back by its duration. | no |
| `mark.add`, `mark.class`, `mark.move`, `mark.delete` | As `pipeline.edit.apply_symbols_edit`; the mark is the user's (`by` `"person"`, no score). | yes |
| `barline.move` | Move the named crossings of one barline (`apply_layout_edit`, no staff read), relink marks. | yes |
| `score.change` | Clef, key or time from this cell on, for this cell's part and staff, through the next printed change of that kind or to the end. | no |
| `part.name` | The name of the part this staff belongs to. | no |
| `structure.assign` | Each listed staff belongs to the same part as `part_of` (a staff of the fullest system). Ignored with `instrument_rows` `"auto"`. | no |
| `structure.break` | Development. Anchor to `{page, staff}`. True starts a new system here, false joins this staff’s system to the preceding system on this page. Applies in both settings. | no |
| `review.set` | Check or uncheck the notes of a cell. Tremolos and fermatas now enter the review digest when present. | no |
| `cell.restore` | Earlier note and event corrections in this cell no longer apply. | no |

Replay of one page: layout operations on the chain's layout, then mark operations on the chain's symbols (relinked to the effective layout); then assembly when any of those exist (else the chain's events); then note and event operations in log order; then the checks (`checks.flags`). The engine keeps the assembled events of the effective layout and symbols in memory, keyed by their digest, so a note correction does not assemble the page again.

Score operations become the `overrides` argument of `stitch.build_score` (next section). `ed-core` resolves every key to the current event and note ids of the effective events before the call.

## Stitcher overrides and score helpers (`ed-score`)

`build_score(pages, score_id="document", overrides=None)`. Omitting overrides uses the automatic reading. On this branch even unedited readings can gain signs. The example uses zero-based page indices in the stitcher.

```json
{"notes": {"position_first": true},
 "ties": [{"page": 0, "note": "n12", "on": true}],
 "changes": [{"page": 0, "cell": "c7", "kind": "key", "value": {"fifths": -1}, "through": "next"}],
 "names": [{"page": 0, "staff": "st3", "name": "Viola"}],
 "breaks": [{"page": 0, "staff": "st4", "value": true}],
 "staff_map": [{"page": 2, "staff": "st1", "part_of": {"page": 0, "staff": "st5"}}]}
```

`position_first` is decision 5 and is always on; it is listed so that a test can turn it off. A `staff_map` entry fixes that staff's part; the other staves of its system are mapped by today's rules around the fixed ones, in page order.

The latest `breaks` choice for each boundary is applied after automatic grouping and before staff assignments. `StitchedScore.breaks` records application or refusal with the reason. A new impossible command fails before saving. A previously saved choice invalidated by a later edit stays visible for review.

`StitchedScore` gains three attributes beside the existing ones (not written to score.json): `cells` maps (page k, cell id) to (part id, staff number, bar index, bar count); `sources` maps a score event or note id to (page k, events id); `systems` lists per (page k, system id) the part of each staff and how it was decided (`"full"`, `"label"`, `"clefs"`, `"user"`), with the alternatives when two mappings fit equally well.

`src/scorista/export/excerpt.py`:

- `excerpt(score, part, first, last) -> (xml, order)`: MusicXML of one part for bars first..last, with clef, key and time in force at its start; `order` lists the score note id of each `<note>` element in document order. The full export's writer is reused, so the excerpt's notes are the exported notes.
- `play(score, parts, first, last) -> {tempo, tempo_source, notes, length}`: sounding notes as exported (ties merged, octave lines applied), start and duration in whole notes from the start of bar `first`.
- `digest(score, part, bar, staff) -> str`: SHA-256 of the notes layer (decision 10).
- `duration_words(score, part, bar, staff) -> {total, expected, meter, source, words}`: plain words with `checks.rhythm.beat_count`.
- `musicxml(score, review=None)`: the writer gains a review manifest, written as `identification/miscellaneous/miscellaneous-field name="scorista-review"` holding canonical JSON: `{"version": 1, "revision", "goal": "notes", "parts": {part id: {"checked", "unchecked", "doubtful", "edited"}}, "questions_open"}`, each a list of exported measure ranges `[first, last]` (MusicXML measure order, from 1). None writes nothing (decision 11).

## Service calls (`ed-core`)

All new calls are under `/editor/` on the existing local service, with the token and origin checks of `server.py`. JSON in and out. A write takes `request` (an id the window makes) and `base_revision`. A stale base answers 409 `{"error", "revision"}` and changes nothing. A repeated `request` with the same body returns the first result; with another body, 409. The response shapes are the TypeScript types in `app/src/shared/editor.ts`; the names there are binding.

| Call | Answer type | Notes |
|---|---|---|
| `GET /editor/document` | `DocumentModel` | Parts, bars, cells with outlines and local reasons, checks, progress, settings, history labels, cursor and document-wide `notices`. Unknown meter can carry a page-length hint. No meter is assigned by that hint. |
| `GET /editor/bar?part=&bar=&context=0\|1[&original=1]` | `BarView` | Part-bar with MusicXML, events by key, `fermata`, `tremolo` with partner, duration, reasons, review state and optional `suggestions` of the form `{label, reason, ops}`. The original view follows the printed cell through renumbering and offers no suggestions. |
| `GET /editor/play?part=<id or all>&first=&last=` | `PlayView` | Notes to sound. |
| `POST /editor/commands` | `CommandResult` | `{request, base_revision, label, ops}`; one transaction. Ops that change nothing make no transaction (`transaction` null). |
| `POST /editor/undo`, `POST /editor/redo` | `StepResult` | `{request, base_revision}`. 409 when there is nothing to undo or redo. |
| `GET /editor/structure` | `StructureView` | Systems, staves, labels, how each row was decided, open questions and manual break outcomes. |
| `POST /editor/structure/match` | `LabelMatch[]` | `{page, block}`: the same label picture on the other systems (decision 16). |
| `PUT /editor/settings` | `{revision}` | `{settings, base_revision}`. |
| `PUT /editor/cursor` | `{}` | Saved at once, no revision. |
| `GET /editor/export-summary` | `ExportSummary` | Counts, printed bar ranges and the same document-wide `notices`. |
| `GET /musicxml` (existing) | MusicXML | From the effective files with the overrides, plus the review field when there is something to write. |
| `GET /pages/<id>/layout\|symbols\|events\|flags` (existing) | stage file | The effective file. |

The stitched score is computed once per revision and kept in memory; the document, bar, play and summary calls share it. Long reads do not hold the project lock longer than reading the files.

Latency targets on a cluster compute CPU, warm engine, measured end to end over HTTP: a saved note correction (`POST /editor/commands` with one `note.position`) at most 500 ms at the 95th percentile on a quartet page and on an orchestral page of at least 12 staves; `GET /editor/bar` after it at most 500 ms on a one-page document. The earlier measurement was 673 ms median for a saved notehead edit (`03-engine.md`).

## The window

Entry: the document view of 0.1.4 gets one button, "Review notes", once a document is read. It opens the editor on the saved cursor or on the first bar of the top part. For an ensemble with open questions and the setting on "ask", the structure step opens first; "Instrument rows…" in the editor's toolbar reopens it at any time. "Back to preview" returns to the document view.

The notes pass looks and behaves like the mockup (`mockup/`, screenshots in the design branch's `logs/mockup2/`), with the changes of the visual designer's spec, which binds round 2 of every screen unless it contradicts an owner decision; deviations are listed under Status. The layout: a toolbar (title, Undo, Redo, theme, Export…); the scan of the system with the selected staff-bar bracketed and the enlarged staff beside it; the current reading engraved below, with one rhythm row per voice; the inspector on the right (part, bar, review state and reasons, the selected note with its tools, Check and next, Next doubtful); a footer with progress and pace.

Keys with the score in focus, as in the mockup's README: ← → previous and next bar of the same part; J K previous and next note; ↑ ↓ pitch by one staff position; 0–5 whole to thirty-second; period dot; S staccato; T tie; N add a note (then a click on the enlarged scan); Delete removes the selected note or rest; P play the bar, L with the bar before, Shift+P all parts; Return check and next; C check or uncheck here; D next doubtful; hold Space for the clean scan; Escape leaves a tool or sheet; ⌘Z and ⇧⌘Z undo and redo; ⌘E export. The menu's Undo, Redo and Export go through one dispatcher.

Words on screen: musical names only. "Filled notehead", "Sharp", "Staccato", "Violin I", "Bar 14"; never a class id, a mark id or a score. Reasons come from the checks' `text`. The bar duration reads, for example, "3½ of 4 beats · an eighth short" or "Fits the bar".

The structure step: one page per screen with its systems; each staff row shows its label picture and the instrument the app chose, with a picker. Rows decided by the user or a readable label look settled; rows behind an open question carry a question card in the side panel. A card says what is unsure in one sentence and offers the choices. Answering a label opens the matched labels on the other systems as small pictures with ticks; Confirm applies all ticked ones as one step. "Instrument rows: Ask when unsure / Decide automatically" is a switch in the step's header. "Continue to notes" leaves the step.

The export sheet: checked and unchecked counts, doubtful bars, per part the printed bar ranges, open questions; "Export anyway" or "Back to bar". It then uses the app's existing save flow.

## Work packages

No two packages edit the same file. A package that needs a change in a file it does not own writes the request in its final message; the orchestrating session makes it. Each package delivers its tests and runs them through Slurm; Python with `uv run --locked pytest`, the app with `npm test` and `npx tsc --noEmit`.

| Package | Files it owns | Tests it delivers |
|---|---|---|
| `ed-core` | `src/scorista/edits/` (new), `src/scorista/service/{app,server,project}.py`, `src/scorista/pipeline/edit.py`, `docs/formats.md`, `docs/editor/service.md`, `tests/edits/`, `tests/service/test_editor*.py`, `scripts/editor_v2/latency.py` | Every op kind: apply, undo gives the model's MusicXML bytes, redo gives the edited bytes; replay determinism; reopen after a crash between journal and publish; repeated request; stale base; a 0.1.4 project opens without a write; legacy routes 409 after a correction; latency probe |
| `ed-score` | `src/scorista/stitch/{build,parts,overrides}.py`, `src/scorista/export/{musicxml,excerpt}.py`, `src/scorista/pipeline/downstream.py`, `tests/stitch/test_overrides.py`, `tests/export/test_excerpt.py`, `scripts/editor_v2/identity.py` | Empty overrides give identical bytes (fixtures; a Slurm job over all validation renders); each override kind; excerpt notes equal the export's notes; digest changes exactly when the notes layer changes; review field only when given and valid MusicXML 4.0 |
| `ed-structure` | `src/scorista/structure/` (new), `src/scorista/service/structure.py`, `tests/structure/` | The three unsure cases on synthetic layouts; quartets ask nothing; mutual-best matching on crops of the smoke orchestral page and a rendered validation page; answers feed `staff_map` |
| `ed-view` | `app/src/renderer/review/` (new), `app/standin/editor/` (new), `app/tests/review*.test.ts` | Stepping, next doubtful, keys, staff position from a click with ledger guides, pitch names, reflow preview, pace, playback scheduling, selection mapping to the engraving |
| `ed-shell` | `app/src/renderer/editor/` (new), `app/src/main/{host,main}.ts`, `app/src/preload/preload.ts`, `app/src/shared/api.ts`, `app/src/renderer/flow/{DocumentView,Flow}.tsx`, `app/tests/editor*.test.ts`, `app/tests/host.test.ts` | Only editor routes pass the host; menu dispatch once; structure cards, matches, the switch; entry and back |
| `ed-e2e` | `app/e2e/`, `jobs/app_e2e.sbatch`, `scripts/editor_v2/acceptance/` | The flaky test's cause and fix; three acceptance walks as e2e tests; input counts; three green runs in a row |

The orchestrating session owns this file, `app/src/shared/editor.ts` and the merges into `ed/main`.

Order: `ed-core`, `ed-score`, `ed-structure`, `ed-view` and `ed-shell` start together. `ed-view` and `ed-shell` build against `EditorClient` with a stand-in (`app/standin/editor/`) until the engine side lands; the orchestrating session then joins them. `ed-e2e` starts when the engine calls and the notes pass are joined. `ed-core` calls `ed-score`'s and `ed-structure`'s functions through the signatures above; each side tests against stand-ins of the other.

## Acceptance walks

Each walk is an e2e test that opens the app on a project read by the real models, performs the corrections through the window's keys and clicks, exports, and compares the MusicXML with the expected one using `scorista.eval` (notes exact per part-bar). The inputs are counted by the test.

| Walk | Page | Corrections (from `01-flow.md`) | Expected |
|---|---|---|---|
| Trio | `tests/data/fixtures/trio` | The cello tie across the system break (T on the last D4 of cello bar 3); keep the printed natural | 18 of 18 part-bars exact on notes against the fixture |
| Quartet | Haydn Op. 76 No. 2, page 1, through `realguard.read_real` only | The notes-pass repairs of the table in `01-flow.md` (key from bar 9, the sharp, durations in violin I 11, 13, 15, 17, the inserted F5 in viola 8); staccato repairs are counted but not required | All 68 part-bars exact on notes against the LEGATO page |
| Orchestra | `a4/beethoven21_1/clean` page 1 (18 staves), a rendered validation page | Structure step: confirm the rows, name three parts; one inserted note far above a staff (ledger lines) and one pitch correction made on purpose and repaired | 72 of 72 part-bars exact at written pitch against the generator score, the eleven printed-accidental differences excepted |

Two more checks run with every e2e round: the smoke references of `packaging/smoke` stay byte-identical with no edits (setting on "ask" and on "auto"), and undo of every operation kind restores byte-identical MusicXML.

## Quality bar

Python suite and app unit tests green through Slurm; e2e green three times in a row; the inputs per frequent correction measured against the design's three or four; note-correction latency measured against 500 ms; undo restores bytes; smoke references identical; no tuning on sealed works or on the owner's own score.

## Follow-up from the beta

Manual split and join are available on the development branch in Instruments. The [December review](REVIEW-020.md) records the safeguards and the remaining work.

An editor suggestion can propose a better rhythm or removal of duplicate chord tones. It uses ordinary operations in one reversible request. Suggestions are available only on the current unchecked reading with no unresolved edits. A later revision must still offer the same operations before the client sends them. The editor adds `weak_tremolo`, `weak_fermata` and `duplicate_notehead` reasons without changing the saved page flags. The check digest includes the signs the player can now edit.

## Cut, in this order, if the scope is too large

1. Show marks: drawing and relabelling marks (after note tools).
2. Playback quality beyond one plain sound.

Never cut: undo, saving and reopening, the "decide automatically" switch, inserting a note at a clicked height.

## Status of 0.2.0-beta.1

2026-12-07, evening: the first version is complete on `ed/main` and goes to the Mac as branch `sa/editor-1`. How the owner tries it: `TRY.md`.

| Item | State | Measured |
|---|---|---|
| Python suite, app unit tests | green | 1,596 Python tests passed, 7 skipped, lint clean; 224 of 224 app tests, TypeScript clean |
| End-to-end, three runs in a row | green | 63 of 63 tests in each of 3 runs in one job; inputs per frequent correction 2 to 3 (design: 3 or 4); 2 inputs for a note eight ledger lines up |
| Acceptance walks | pass | trio 18/18, quartet 68/68, orchestra 72/72 part-bars exact on notes |
| Smoke references, no edits | identical | 4 of 4 inputs, with "Ask when unsure" and with "Decide automatically" |
| Undo of every operation kind | identical bytes | 20 of 20 operation kinds, in the window |
| Saved note correction, end to end over HTTP | 111 ms p95 | 18-staff orchestral page, 30 runs, cluster CPU; 59 ms p95 on the trio; bar refresh 10 ms p95 |

Measured on the real engine, 2026-12-07:

- The three faults of the designer's last inspection are closed. Adding a note eight ledger lines above or below keeps the selected staff whole in the scan. The system note reads "Page 2: the app reads 3 systems here." with no engine words; joining is cut, so the step offers no action there. Names read "Clarinet 2 in A", "Horn 1 in D", "Clarinet 1" (decision 27).
- Polish points closed: the pitch chip moves beside the ghost when ink lies above it; no "Part 6" in the name menu; one group line across an unnamed staff; the name column fits "Clarinet 2 in A ?"; the export sheet names split or joined systems in the window's words.
- The card "two mappings fit equally" appears on the real engine. Input: Beethoven Op. 21/1 (validation work), rendered with hidden empty staves, 6 pages, the printed labels blanked after page 1. The engine asks it twice (pages 4 and 6 as one question, page 5); the card shows both instruments with their page-1 pictures (screenshots `shots/hidden/`).
- The card "fewer staves than the instrument list" did not appear on the real engine. In both inputs tried, a system with fewer staves and no readable labels always had two equal mappings, and the engine asks that question first. It is seen only with the stand-in engine.

Known faults, not fixed:

- An unread label offers the nearest named parts. When the right instrument has no name yet ("Cl 2" on the Beethoven render), it is not among the three answers; the field "Type a name" covers it.
- A staff whose name the app could not read shows "Part 7" in its chip.
- The Instruments setting has no menu item; ⌘, opens it in a document, and "…" in the Instruments step switches it.
- Not tested on a real Mac: the window, keys, playback and the editor's export. The Mac CI runs the engine's editor round trip (one edit and its undo give the reference bytes back) and the app's scripted session.

Cut in this version: system split and join by hand (owner), re-read (design), range edits beyond the same-voice run, second voices and tuplets by hand, pace estimate (designer). Show marks (draw, relabel, move, delete) and the bar-line tool are in.

The review manifest in the MusicXML records the revision of the last transaction in force; the engine's revision also advances on undo and redo, so redo gives the exported bytes back exactly while a stale write still gets 409.
