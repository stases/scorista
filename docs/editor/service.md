# The service: calls in detail

The calls are those of `docs/editor/PLAN.md` ("The service"); this file gives their exact requests and answers. Code: `src/scorista/service/` (HTTP in `server.py`, what each call does in `app.py`, the project folder in `project.py`), the pipeline it runs in `src/scorista/pipeline/`. How to start it is in `running.md`.

The service listens on `http://127.0.0.1:<port>` (8765 by default) and nowhere else. Requests and answers are JSON (UTF-8) except the page image (PNG), an uploaded page (the file's bytes) and MusicXML. Answers to a browser carry `Access-Control-Allow-Origin` for origins on `localhost`, `127.0.0.1`, `file://`, `app://` and `null`.

A page is named in URLs by its folder, four digits (`0001`). Its stage files carry the page id of page.json (`<title>/0001` for read pages, `fixture_trio/0001` in fake mode).

## Errors

Every error is `{"error": message, "problems": [...]}`; `problems` lists what the validator of `scorista.formats` found, one line each. Nothing is changed by a request that fails.

| Status | When |
|---|---|
| 400 | Malformed input: not JSON, a file that does not match its field table (exact keys in the specified order, docs/formats.md section 2), or an edit after which the page would not be valid |
| 404 | No such page, stage file, job or route; events or flags of a page that assembly has not run on |
| 409 | A model job is running on that page (or any model job, for a new one; the answer holds the running `job`); nothing to undo; events edited on a page without events |
| 413 | Upload larger than 512 MB |
| 501 | A stage whose code has not landed (`GET /musicxml` before the score task's code exists); reading new pages in fake mode |

## Jobs

Calls that run a model answer `202 {"job": job, ...}` at once. Poll `GET /jobs/{job id}` until `state` is `"done"` or `"failed"`:

```json
{"id": "j3", "what": "read 2 staves again", "pages": ["0001"], "state": "running",
 "progress": {"stage": "reading staves", "done": 0, "total": 2},
 "started": 1796471770.7, "seconds": null, "result": null, "error": null}
```

`result` is what the call would have answered at once; `error` is `{"type", "message", "problems"}`. One job runs at a time: a second model call while one runs gets 409. `GET /project` shows the running job.

## Calls

`GET /project`: the document.

```json
{"title": "...", "fake": false, "edits": 4, "job": null,
 "pages": [{"id": "0001", "page": "title/0001", "width": 4817, "height": 6762,
            "state": "edited", "stale": ["events", "flags"], "flags": null}]}
```

`state` is `read`, `edited` or `accepted`. `stale` names the stages that are out of date because their code is missing (assembly, checks); `flags` is the number of flags, null without flags.json.

`POST /pages[?name=file.pdf]`: the body is the file itself (PNG, JPEG, TIFF, or PDF; `Content-Type` as for the file). Answers `202 {"job": ..., "pages": ["0003", "0004"]}`; the pages appear in `GET /project` as each is read. A PDF page that is one scanned image is read at the image's own resolution; any other page is rasterised at 300 dpi.

`GET /pages/{id}/image`: page.png. `GET /pages/{id}/layout`, `/symbols`, `/events`, `/text`, `/flags`: the stage files as stored (docs/formats.md); flags.json is `{"page": page id, "flags": [what scorista.checks.flags returns]}`.

`PUT /pages/{id}/layout`: the whole layout.json as edited. The service
- marks every system, staff, barline, group and text block that differs from the stored one as the person's (`by` "person", `score` null) and adds the person to `edited_by`;
- fits the five lines again for a staff whose lines changed (or a new staff), between the ends the editor gave; if no staff is found there the editor's lines stand; `staff_space` is always recomputed;
- measures the ink intervals again of a barline that moved or whose staff moved;
- derives the cells again from staves and barlines: the editor's `cells` are read only for which staves end with a cell without right barline (a bar that continues on the next system) and to keep ids and bar numbers of unchanged cells;
- gives a text block whose owner no longer fits (docs/formats.md, Text block) the owner by rule;
- recomputes the cell of every mark; drops the marks of deleted staves;
- reads again every staff whose geometry changed (a job), then assembles the page again.

Answer, at once (no staff geometry changed) or as the job's result:

```json
{"edit": "e7", "files": ["layout.json", "symbols.json"], "changes": [...],
 "reread": ["st3"], "assembled": false, "note": "scorista.assemble.assemble_page is not available yet ..."}
```

`changes` lists every object with an id that was added, changed or deleted, with `file`, `id` and `op` (`add`, `change`, `delete`); for the file the person sent (layout.json here) also `before` and `after` (nested objects with ids appear by their id). Changes that follow from it (marks read again, cells of marks, events) are listed by id only; their old content is in the edit's history folder. `edit` is null when nothing changed.

`PUT /pages/{id}/symbols`: the whole symbols.json as edited. A new mark may have `"id": null` (the service gives it one). For a stroke or curve whose box was moved or resized send `"geometry": null`: the service derives the geometry from the box (as for the reader's boxes). A notehead's `position` is kept as sent; a null one is measured from the staff lines; clefs and accidentals sent with a position keep it. Changed and new marks become the person's; every mark's cell is recomputed. Then the page is assembled again. Answer as above without `reread`.

`PUT /pages/{id}/events`: the whole events.json as edited; validated and stored, nothing below runs. The events of cells edited this way survive later re-assembly as long as the cell's marks and borders do not change.

`POST /pages/{id}/reread`, body optional: `{"staves": ["st1", "st2"], "replace_person_marks": false}`. Without `staves` every staff is read. The model's marks of those staves are replaced; the person's marks stay, and a new mark of the same family on the same place (IoU at least 0.5) as one of them is dropped. With `replace_person_marks` true the person's marks of those staves are dropped first. A job; its result as for PUT symbols plus `reread`.

`POST /pages/{id}/accept`: the page's state becomes `accepted` (an edit, so it can be undone). Any later edit makes it `edited` again.

`GET /musicxml`: MusicXML of the document from the current state (`application/vnd.recordare.musicxml+xml`); also writes score.json into the project folder. 501 while the score task's code is missing or a page's events are out of date.

`GET /history`: edits.json. `POST /undo`: undoes the last edit; every file it changed, edits.json and project.json are again byte for byte what they were. Answer `{"undone": "e7", "page": "0001", "call": "PUT /pages/0001/layout", "files": [...]}`.

## Fake mode

`--fake` serves the fixture page (`tests/data/fixtures/trio`) with its ground truth as model output: layout, symbols and text by a "model" with scores from a seeded generator (about one in seven below 0.5), events by a "rule"; no truth.json. Edits, undo, re-assembly through the adapter and re-reads run for real; a re-read hands back the fixture's marks nearest to each staff through the same conversion as the reader's detections, so their geometry is then derived from boxes. Reading new pages answers 501. No torch, no GPU.
