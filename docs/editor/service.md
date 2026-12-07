# The service: calls in detail

The calls are those of `docs/editor/PLAN.md` ("The service"), with three additions the editor asked for (marking a cell as right, redo, putting off a re-read); this file gives their exact requests and answers. Code: `src/scorista/service/` (HTTP in `server.py`, what each call does in `app.py`, the project folder in `project.py`), the pipeline it runs in `src/scorista/pipeline/`. How to start it is in `running.md`.

The service listens on `http://127.0.0.1:<port>` (8765 by default) and nowhere else. Requests and answers are JSON (UTF-8) except the page image (PNG), an uploaded page (the file's bytes) and MusicXML.

## As the engine of the Mac app

The app starts the service as a child process (from the bundle: `bin/scorista-engine`, which runs `python -m scorista.service`; packaging/engine/README.md):

```
scorista-engine --project-root <folder> --models <models folder> --port 0 --token <t> --parent-pid <pid>
```

- One engine per root and per project: with `--project-root` the engine takes an exclusive lock on the root (`<root>/.lock`, `flock`) before it recovers or logs anything, and every project it opens takes one on its folder (`<project>/.lock`); the system releases them when the process ends, also after SIGKILL. When another process holds either, the engine does not start: in place of the port line stdout carries `{"error": "<root> is in use by another Scorista engine", "reason": "in use"}`, and the exit status is 3; the app can show the message. A project opened through a call while another process holds it answers 409. A project folder that holds a symbolic link anywhere is not opened.
- `--project-root`: the folder that holds all documents, one project folder each. The engine starts with no project open; the app lists, makes and opens projects through the calls below (until one is open, calls about a project answer 409). `--project <folder>` instead serves that one project, as on the cluster; it is made on first use (the folder appears with the first page added). With `--project` alone the root is the folder that holds it.
- `--models`: the models folder (`manifest.json`, docs/app/STANDALONE.md), read through `scorista.infer`; `SCORISTA_MODELS` when not given. `SCORISTA_PROVIDER` (cpu or coreml) is read by `scorista.infer`; the launcher passes the environment on unchanged.
- `--port 0`: the system picks a free port. Once the service listens it writes one line to stdout, `{"port": N}`, and nothing else ever: anything else written to stdout, by Python or a library, goes to stderr. Stderr carries one start line and errors that stop the start; the app should read it or discard it, never leave the pipe full.
- `--token <t>`: every request must carry the token in the header `X-Scorista-Token`, else 401 (compared in constant time), after the Host and Origin checks below (403 first). A CORS preflight (OPTIONS) needs no token; it changes nothing. The token may also be given in the environment variable `SCORISTA_TOKEN`, which other users of the machine cannot see, while they can see a command line. An engine for the app (`--project-root` or `--parent-pid`) does not start without a token, and an empty token is refused (exit status 2, the reason on stderr).
- `--parent-pid <pid>`: must be the engine's own parent (else, and for pid 1, it does not start: exit status 2); the engine stops when that process has ended, checked every second: it watches its parent pid change, which also happens when the parent is killed with SIGKILL (measured: the engine is gone within 3 seconds). A pipe on stdin was not used because a pipe stays open as long as any other process holds its end.
- SIGTERM, SIGINT and the end of the parent stop it cleanly: no new requests, a running job is cancelled (reading pages stops between pages and publishes nothing; a re-read runs to its end; up to 10 seconds are given), and the process ends holding the project lock, so no change of the project folder is cut in half. Each change is a journalled transaction in any case: after a SIGKILL the next start applies or discards it (docs/formats.md, section 18).
- Log: `<root>/logs/engine.log`, rotated at 1 MB, three older files kept. It holds the start (versions, port, model names), every request as method, route (`PUT /pages/{pid}/symbols`, never the path as sent), status and time, every job's end, failures by the exception's type and its stack without the message, and the stop. No file name, title, folder of a project or page content is written to it, nor to stderr.
- Nothing is written into the engine's own folder, and nothing of a document outside its project: logs and projects are under the root, the copies made to validate a page before it is written go to `<project>/.scratch/` (removed when the project is opened), bytecode is compiled at build time and Python runs with `-B`. The engine needs no PATH, HOME or TMPDIR (tested with an empty environment).
- No network: the engine binds 127.0.0.1 only and binds without a reverse name lookup; it sets `ORT_DISABLE_TELEMETRY=1` before ONNX Runtime loads, which otherwise sends usage events to Microsoft and writes under `~/.cache` (packaging/engine/README.md, "Network and files").

## Who may call

The editor app's main process makes the requests; it sends no `Origin` header and needs nothing else. A web page in a browser sends an `Origin`; the service answers it only when that origin was given at start with `--allow-origin` (exactly as the browser sends it, or `http://127.0.0.1:*` for any port of that host, as the editor's development page on a random port needs). Before any request is dispatched:

- the `Host` header must be `127.0.0.1:<port>` or `localhost:<port>`, any port, since a tunnel may forward another local port (no DNS rebinding);
- an `Origin` header must be an allowed origin (`null` is not);
- a browser's `Sec-Fetch-Site` other than `same-origin` or `none` needs an allowed `Origin`.

Otherwise the answer is 403 and nothing is read or changed. Answers to an allowed origin carry `Access-Control-Allow-Origin`.

The body of every request is read in full before the call runs, so a kept-alive connection carries nothing over; a body shorter than its `Content-Length` is refused (400) and a body without one (chunked) gets 411, both closing the connection.

## Errors

Every error is `{"error": message, "problems": [...]}`; `problems` lists what the validator of `scorista.formats` found, one line each. Nothing is changed by a request that fails.

| Status | When |
|---|---|
| 401 | A request without the engine's token (started with `--token`) |
| 400 | Malformed input: not JSON, a file that does not match its field table (exact keys in the specified order, docs/formats.md section 2), a field of the wrong type (booleans must be JSON booleans), an edit after which the page would not be valid, an upload too large once decoded |
| 403 | A request from a web page that is not allowed (above) |
| 404 | No such page, stage file, job or route; events or flags of a page that assembly has not run on |
| 409 | A model job is running on that page, or any model job for a new one, a page deletion or another project (the answer holds the running `job`); nothing to undo or redo; an undo or redo whose `edit` is not the next one; events edited on a page without events; no project open; a new project in a folder that is not empty; cancelling a job that is not running |
| 411, 413 | Body without a length; body larger than 512 MB |
| 500 | A fault of the service itself (the message names the exception; the trace is in the log) |
| 501 | A stage whose code has not landed (`GET /musicxml` before the score task's code exists); reading new pages in fake mode |

## Jobs

Calls that run a model answer `202 {"job": job, ...}` at once. Poll `GET /jobs/{job id}` until `state` is `"done"` or `"failed"`:

```json
{"id": "j3", "what": "read 2 staves again", "pages": ["0001"], "state": "running",
 "progress": {"stage": "reading staves", "done": 0, "total": 2},
 "started": 1796471770.7, "seconds": null, "result": null, "error": null}
```

`result` is what the call would have answered at once; `error` is `{"type", "message", "problems"}`. `cancel` is true once the job was asked to stop; its state then becomes `"cancelled"` where the work checks (reading new pages: before each page and before publishing), with `result` and `error` null. One job runs at a time.

While new pages are read, `progress` also has `pages_done` and `pages_total` (pages of the upload) and `seconds_per_page`, the mean time of the pages done so far (null during the first page), from which the app can estimate the time left: `(pages_total - pages_done) * seconds_per_page`. `done` and `total` count the staves of the page being read; `stage` says `page k of n: ...`, and `publishing` at the end.

`POST /jobs/{job id}/cancel`: asks the running job to stop; answers the job (200), 404 for an unknown job, 409 for one that is not running or that has begun to write its result (the job then shows `"final": true`, and it ends "done"). A cancel that was answered 200 always ends the job "cancelled", which keeps none of its pages (all or none, as when a page fails). A job is registered while the files it starts from are read, under the project's lock; from then until it has written its result every edit, undo or redo of its pages answers 409 with the job, so a job never writes over an edit it did not see. `GET /project` shows the running job.

## Calls

`GET /project`: the document.

```json
{"title": "...", "folder": "/.../projects/Quartet", "fake": false, "edits": 4, "undo": "e4", "redo": null, "job": null,
 "classes": ["accidental.doubleflat", "...", "notehead.black", "..."],
 "pages": [{"id": "0001", "page": "title/0001", "width": 4817, "height": 6762,
            "state": "edited", "stale": ["events", "flags"], "stale_staves": ["st3"],
            "right": ["c12"], "flags": 7, "flags_open": 5}],
 "score_flags": null}
```

`folder` is the project's folder. `pages` are in reading order (`PUT /order`). `state` is `read`, `edited`, `accepted`, `no_music` (no staff on the page) or `not_read` (it could not be read; `reason` says why, null for the other states). Pages in the last two states have no symbols, events or flags, cannot be edited (409) and are left out of the MusicXML. `stale` names the stages that are out of date because their code is missing (assembly, checks); `stale_staves` the staves whose geometry changed without being read again (`?reread=false`); `right` the cells marked as right; `flags` the number of flags and `flags_open` the number of those not on a cell marked as right (what the editor still shows), both null without flags.json. `undo` and `redo` name the edit the next undo or redo would apply, null when there is none. `classes` are the mark classes of symbols.json the reader can give (its class names without the staff position), sorted. `score_flags` lists what the stitcher found doubtful when the document's MusicXML was last made (`GET /musicxml`): `{"kind", "part", "bar", "detail"}` with the part id and the bar's index in the document (score.json, `flags`); it is null when no MusicXML has been made since the last edit, undo or redo.

`POST /pages[?name=file.pdf]`: the body is the file itself (PNG, JPEG, TIFF, or PDF). What it is comes from its content, not its `Content-Type`: a PDF header in the first 1024 bytes, else the image's own format; any other format is refused with 400, and so is a PDF that cannot be read, with one of two messages: `the PDF is encrypted: it opens only with a password`, or `not a readable PDF: ...` (damaged, or not a PDF at all). 16-bit grey scans are scaled to 8 bits from their full range. A body above 16 MB is received only while no other one is (else 409), so parallel uploads cannot hold several large files in memory. On a project not yet made, this makes its folder. Before anything is decoded the sizes of all pages are read from the file's headers and checked: at most 400 pages, 150 million pixels a page and 4,000 million in all (else 400). A PDF page whose only visible content is one scanned image is read at the image's own resolution; any other page is rasterised at 300 dpi. Answers `202 {"job": ..., "pages": ["0003", "0004"]}`. The job reads the pages one at a time, runs assembly and checks on each, and publishes all pages together, after the pages there are; when the job is cancelled, none is added. One page never costs the document:

- A page without staff lines (a title page, a preface, a blank page) is kept with its image and an empty layout in the state `no_music`.
- A page on which a model, assembly or the validation of its stage files fails is kept with its image, and its layout when that alone is valid, in the state `not_read`, with the reason in `reason` (for example `the page would not be valid; layout.json: systems sy2, sy3 not ordered top to bottom`).

The other pages are read as usual. A file in which no page has music is refused as before (the job fails with `no staff lines found`), and one in which no page could be read fails with `no page could be read: <the first reason>`; then nothing is added. The result is `{"pages": [...], "assembled": true|false, "note": "...", "no_music": ["0002"], "not_read": [{"page": "0005", "reason": "..."}]}` (`note` says which stage was not available).

The reading of one image is the same every time on one machine: the reader's detections are put in a fixed order before marks are made of them, so neither threads nor ties in the detector change a mark or its id (tested with a stand-in that answers in another order each time).

`DELETE /pages/{id}`: removes the page, and every edit of it from the log (also undone ones) with their history, in one transaction; edits of other pages stay and can still be undone, since an edit touches only its own page. Not an edit: it cannot be undone. Refused (409) while any job runs. Answer `{"deleted": "0002", "pages": [remaining ids in order]}`.

`PUT /order`, body `{"pages": ["0003", "0001", "0002"]}`: the reading order of the pages, every page id once (else 400); the order of `GET /project` and of the MusicXML. Not an edit: it cannot be undone. Answer `{"pages": [...]}`.

`GET /projects`: the projects in the root folder, the one changed last first:

```json
{"root": "/.../projects", "current": "/.../projects/Quartet",
 "projects": [{"folder": "/.../projects/Quartet", "name": "Quartet", "title": "Quartet",
               "pages": 12, "modified": "2026-12-05T17:40:02+00:00", "error": null}]}
```

A project is a sub-folder with a project.json (`logs/` is none); one whose project.json cannot be read is listed with `error` and null `title` and `pages`. `current` is null while no project is open.

`POST /projects`, body `{"folder": "Quartet", "title": "String quartet"}` (`title` optional, default the folder's name): makes an empty project in the root folder and serves it from then on. Answers as `GET /project`.

`POST /project/open`, body `{"folder": "Quartet"}`: serves the project in that folder from then on (404 when it holds none). Answers as `GET /project`; a project that cannot be read answers 409 and the project served stays. Both are refused (409) while a job runs.

`folder` is a project's name in the root folder, or a path whose parent is the root: one folder name, no `/`, not hidden (`.`), not `logs` (the engine's log folder), at most 255 bytes, no NUL; else 400. A symbolic link is never a project (400, and links are not listed). Names are compared as the Mac's file system compares them, ignoring case and Unicode normalisation (`Édition`, `ÉDITION` and the decomposed `Édition` are one name): a new project whose name matches an existing entry that way answers 409, and opening finds the project by such a name, on Linux as on a Mac.

`GET /pages/{id}/image`: page.png. `GET /pages/{id}/layout`, `/symbols`, `/events`, `/text`, `/flags`: the stage files as stored (docs/formats.md); flags.json is `{"page": page id, "flags": [what scorista.checks.flags returns: {"cell", "kind", "marks", "text"}]}`. Confidence findings also carry the numeric `score`. A specific finding carries any general reason it covers in the optional list `also`.

`PUT /pages/{id}/layout[?reread=true|false]`: the whole layout.json as edited. The service
- marks every system, staff, barline, group and text block that differs from the stored one as the person's (`by` "person", `score` null) and adds the person to `edited_by`;
- fits the five lines again for a staff whose lines changed (or a new staff), between the ends the editor gave; if no staff is found there the editor's lines stand; `staff_space` is always recomputed;
- measures the ink intervals again of a barline that moved or whose staff moved;
- derives the cells again from staves and barlines: the editor's `cells` are read only for which staves end with a cell without right barline (a bar that continues on the next system) and to keep ids and bar numbers of unchanged cells;
- gives a text block whose owner no longer fits (docs/formats.md, Text block) the owner by rule, and removes the transcription of a deleted text block from text.json;
- recomputes the cell of every mark; drops the marks of deleted staves;
- reads again every staff whose geometry changed (a job), unless `reread=false`: then the staves are recorded in the page's `stale_staves` and their marks stay as they are; a later re-read of a staff takes it off the list;
- assembles the page again.

Answer, at once (no staff read again) or as the job's result:

```json
{"edit": "e7", "files": ["layout.json", "symbols.json"], "changes": [...],
 "reread": ["st3"], "stale_staves": [], "assembled": false,
 "note": "scorista.assemble.assemble_page is not available yet ..."}
```

`changes` lists every object with an id that was added, changed or deleted, with `file`, `id` and `op` (`add`, `change`, `delete`); for the file the person sent (layout.json here) also `before` and `after` (nested objects with ids appear by their id). Changes that follow from it (marks read again, cells of marks, events) are listed by id only; their old content is in the edit's history folder. `edit` is null when nothing changed: a file sent back unchanged writes nothing and leaves every stage as it was.

`PUT /pages/{id}/symbols`: the whole symbols.json as edited. A new mark may have `"id": null` (the service gives it one). The marks may come in any order: the service sorts them (`formats.sort_marks`). For a stroke or curve whose box was moved or resized send `"geometry": null`: the service derives the geometry from the box and the ink in it (as for the reader's boxes). A notehead's `position` is kept as sent; a null one is measured from the staff lines; clefs and accidentals sent with a position keep it. Changed and new marks become the person's; every mark's cell is recomputed. A model mark the person deleted, or moved to another box or staff, is remembered so that a later re-read does not bring it back. Then the page is assembled again. Answer as above without `reread` and `stale_staves`.

`PUT /pages/{id}/events`: the whole events.json as edited; validated and stored, and the checks run again on it (the flags are marked out of date when the checks' code is missing). The cells whose events the person changed (including cells emptied or removed) keep those events through later re-assembly, as long as the cell's marks and borders do not change.

`POST /pages/{id}/reread`, body optional: `{"staves": ["st1", "st2"], "replace_person_marks": false}`. Without `staves` every staff is read. The model's marks of those staves are replaced; the person's marks stay, and a new mark of the same family on the same place (box overlap at least 0.5) as one of them, or as a model mark the person deleted or moved, is dropped. With `replace_person_marks` (a JSON boolean) true the person's marks of those staves are dropped first and deleted or moved model marks may come back. A job; its result as for PUT symbols plus `reread`.

`POST /pages/{id}/accept`: the page's state becomes `accepted` (an edit, so it can be undone). Any later edit of its files makes it `edited` again.

`POST /pages/{id}/right`, body `{"cell": "c12", "right": true}` (`right` optional, default true; false takes the mark back): records that the person checked the cell and found it right; listed in `GET /project` under the page's `right`. An edit, so it can be undone; a cell that no longer exists after a layout edit drops out of the list.

`GET /musicxml`: MusicXML of the document from the current state, its pages with music in reading order (409 when no page has music that was read) (`application/vnd.recordare.musicxml+xml`), with `Content-Disposition: attachment; filename="<title>.musicxml"; filename*=UTF-8''<title>.musicxml` as the suggested file name (the title without characters file systems refuse: `/ \ : * ? " < > |` and control characters become `_`); also writes score.json into the project folder, which any later edit, undo or redo removes. 501 while the score task's code is missing or a page's events are out of date.

`GET /history`: edits.json (docs/formats.md, section 18).

`POST /undo`, body optional `{"edit": "e7"}`: undoes the last edit; its page's files and its entry in project.json are again byte for byte what they were before it (other pages, also pages added later, are not touched). The undone edit can be redone. With `edit` the call answers 409 unless that is the edit it would undo, so a retried request cannot undo a second edit. Answer `{"undone": "e7", "page": "0001", "call": "PUT /pages/0001/layout", "files": [...]}`. Undo goes back over every edit of the log, one at a time.

`POST /redo`, body optional `{"edit": "e7"}`: applies again the edit undone last (its page's files and entry as they were after it); answer as for undo with `redone`. A new edit after an undo drops the edits that could have been redone.

## Fake mode

`--fake` serves the fixture page (`tests/data/fixtures/trio`) with its ground truth as model output: layout, symbols and text by a "model" with scores from a seeded generator (about one in seven below 0.5), events by a "rule"; no truth.json; flags when the checks' code is present. Edits, undo, redo, re-assembly through the adapter and re-reads run for real; a re-read hands back the fixture's marks nearest to each staff through the same conversion as the reader's detections, so their geometry is then derived from boxes and ink. Reading new pages answers 501. No torch, no GPU.

## Correcting editor

The correcting editor saves each command, its receipt and its effective page files in one project transaction. Its requests use the same local origin and token checks as the other calls.

| Method and route | Request or query | Response |
|---|---|---|
| GET `/editor/document` | None | Parts, bars, staff-cell outlines, reasons, reviews, progress, history labels, settings and cursor. |
| GET `/editor/bar` | `part`, zero-based `bar`, `context=0 or 1`, optional `original=1` | One part-bar with MusicXML, rhythm, review, staff lines, marks, barlines and the next printed clef, key and time changes. Context 1 includes the previous bar in the excerpt when available. |
| GET `/editor/play` | `part` or `part=all`, inclusive `first` and `last` | Tempo and notes to play, with start and duration in whole notes. |
| POST `/editor/commands` | `request`, `base_revision`, `label`, `ops` | Revision, transaction id, affected pages and cells, reopened checks and created ids. A command with no effect returns a null transaction. |
| POST `/editor/undo`, `/editor/redo` | `request`, `base_revision` | Revision, moved transaction, label and pages. An empty stack gives 409. |
| GET `/editor/structure` | None | Systems, instrument rows, labels and open questions. |
| POST `/editor/structure/match` | `page`, `block` | Matching label crops for confirmation. |
| PUT `/editor/settings` | `settings`, `base_revision`, optional `request` | Revision. Instrument rows accept `ask` or `auto`. |
| PUT `/editor/cursor` | `part`, zero-based `bar`, `order` (`part` or `system`), optional `staff` (1 or 2) | Empty object. Saving the cursor keeps history and revision. |
| GET `/editor/export-summary` | None | Counts, open structure questions, places where the stitcher joined or split systems, and printed bar ranges by part. |

Use the [shared types](../../app/src/shared/editor.ts) for field names and the [operations table](../app/editor-v2/BUILD.md#operations) for the correction vocabulary. Request objects accept keys in any order. Invalid operations return 400 before publication.

A matching request id and body return the original result, including after reopening. Reusing the id for another action or body returns 409. A stale base returns 409 with the current `revision`. Cache the returned revision even when a command made no transaction.

Stage GETs and MusicXML use the effective page files. A review expires when the stitched notes digest of its cell changes. The export includes the review manifest when a correction or check is in force. Its measure ranges count from one. Its `systems_joined` list matches the export summary. The manifest records the revision of the last active transaction. Undo and redo each advance the HTTP revision and restore the corresponding MusicXML bytes.

`original=1` reads the part-bar from the source files with no corrections or checks. Both views report the current HTTP revision. The `changed` field compares the selected bar with its original reading, independently of checks and the previous bar. The next printed changes use the saved cursor staff for that part, or its first staff otherwise.

Before publishing a stage change, the service validates the proposed page with `scorista.formats.validate_page_set`. The check includes existing overlays and any source file exposed by undo or restore. Commands that write only the correction log have no new stage files to validate.

Legacy layout, symbols, events, reread, accept, right, undo and redo return 409 while the correcting editor has an active or redoable transaction. Reading stages remains available.
