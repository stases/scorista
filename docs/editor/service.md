# The service: calls in detail

The calls are those of `docs/editor/PLAN.md` ("The service"), with three additions the editor asked for (marking a cell as right, redo, putting off a re-read); this file gives their exact requests and answers. Code: `src/scorista/service/` (HTTP in `server.py`, what each call does in `app.py`, the project folder in `project.py`), the pipeline it runs in `src/scorista/pipeline/`. How to start it is in `running.md`.

The service listens on `http://127.0.0.1:<port>` (8765 by default) and nowhere else. Requests and answers are JSON (UTF-8) except the page image (PNG), an uploaded page (the file's bytes) and MusicXML.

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
| 400 | Malformed input: not JSON, a file that does not match its field table (exact keys in the specified order, docs/formats.md section 2), a field of the wrong type (booleans must be JSON booleans), an edit after which the page would not be valid, an upload too large once decoded |
| 403 | A request from a web page that is not allowed (above) |
| 404 | No such page, stage file, job or route; events or flags of a page that assembly has not run on |
| 409 | A model job is running on that page, or any model job for a new one (the answer holds the running `job`); nothing to undo or redo; an undo or redo whose `edit` is not the next one; events edited on a page without events |
| 411, 413 | Body without a length; body larger than 512 MB |
| 501 | A stage whose code has not landed (`GET /musicxml` before the score task's code exists); reading new pages in fake mode |

## Jobs

Calls that run a model answer `202 {"job": job, ...}` at once. Poll `GET /jobs/{job id}` until `state` is `"done"` or `"failed"`:

```json
{"id": "j3", "what": "read 2 staves again", "pages": ["0001"], "state": "running",
 "progress": {"stage": "reading staves", "done": 0, "total": 2},
 "started": 1796471770.7, "seconds": null, "result": null, "error": null}
```

`result` is what the call would have answered at once; `error` is `{"type", "message", "problems"}`. One job runs at a time. A job is registered while the files it starts from are read, under the project's lock; from then until it has written its result every edit, undo or redo of its pages answers 409 with the job, so a job never writes over an edit it did not see. `GET /project` shows the running job.

## Calls

`GET /project`: the document.

```json
{"title": "...", "fake": false, "edits": 4, "undo": "e4", "redo": null, "job": null,
 "classes": ["accidental.doubleflat", "...", "notehead.black", "..."],
 "pages": [{"id": "0001", "page": "title/0001", "width": 4817, "height": 6762,
            "state": "edited", "stale": ["events", "flags"], "stale_staves": ["st3"],
            "right": ["c12"], "flags": 7, "flags_open": 5}],
 "score_flags": null}
```

`state` is `read`, `edited` or `accepted`. `stale` names the stages that are out of date because their code is missing (assembly, checks); `stale_staves` the staves whose geometry changed without being read again (`?reread=false`); `right` the cells marked as right; `flags` the number of flags and `flags_open` the number of those not on a cell marked as right (what the editor still shows), both null without flags.json. `undo` and `redo` name the edit the next undo or redo would apply, null when there is none. `classes` are the mark classes of symbols.json the reader can give (its class names without the staff position), sorted. `score_flags` lists what the stitcher found doubtful when the document's MusicXML was last made (`GET /musicxml`): `{"kind", "part", "bar", "detail"}` with the part id and the bar's index in the document (score.json, `flags`); it is null when no MusicXML has been made since the last edit, undo or redo.

`POST /pages[?name=file.pdf]`: the body is the file itself (PNG, JPEG, TIFF, or PDF; `Content-Type` as for the file). Before anything is decoded the sizes of all pages are read from the file's headers and checked: at most 400 pages, 150 million pixels a page and 4,000 million in all (else 400). A PDF page whose only visible content is one scanned image is read at the image's own resolution; any other page is rasterised at 300 dpi. Answers `202 {"job": ..., "pages": ["0003", "0004"]}`. The job reads the pages one at a time, runs assembly and checks on each, and publishes all pages together when every one has been read; when one fails, none is added. Its result is `{"pages": [...], "assembled": true|false, "note": "..."}` (`note` says which stage was not available).

`GET /pages/{id}/image`: page.png. `GET /pages/{id}/layout`, `/symbols`, `/events`, `/text`, `/flags`: the stage files as stored (docs/formats.md); flags.json is `{"page": page id, "flags": [what scorista.checks.flags returns: {"cell", "kind", "marks", "text"}]}`.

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

`GET /musicxml`: MusicXML of the document from the current state (`application/vnd.recordare.musicxml+xml`); also writes score.json into the project folder, which any later edit, undo or redo removes. 501 while the score task's code is missing or a page's events are out of date.

`GET /history`: edits.json (docs/formats.md, section 18).

`POST /undo`, body optional `{"edit": "e7"}`: undoes the last edit; its page's files and its entry in project.json are again byte for byte what they were before it (other pages, also pages added later, are not touched). The undone edit can be redone. With `edit` the call answers 409 unless that is the edit it would undo, so a retried request cannot undo a second edit. Answer `{"undone": "e7", "page": "0001", "call": "PUT /pages/0001/layout", "files": [...]}`. Undo goes back over every edit of the log, one at a time.

`POST /redo`, body optional `{"edit": "e7"}`: applies again the edit undone last (its page's files and entry as they were after it); answer as for undo with `redone`. A new edit after an undo drops the edits that could have been redone.

## Fake mode

`--fake` serves the fixture page (`tests/data/fixtures/trio`) with its ground truth as model output: layout, symbols and text by a "model" with scores from a seeded generator (about one in seven below 0.5), events by a "rule"; no truth.json; flags when the checks' code is present. Edits, undo, redo, re-assembly through the adapter and re-reads run for real; a re-read hands back the fixture's marks nearest to each staff through the same conversion as the reader's detections, so their geometry is then derived from boxes and ink. Reading new pages answers 501. No torch, no GPU.
