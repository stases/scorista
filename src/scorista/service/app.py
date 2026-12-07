"""What each call of the service does (docs/editor/service.md), without HTTP.

Calls that run a model (reading new pages, reading staves again) are jobs: they return a job
at once and the editor polls it (`Jobs`). A layout edit is a job when a staff's geometry
changed and it is read again, else it is applied at once. Every other call is applied at
once. A request that cannot be applied raises ProjectError (or Busy, NotAvailable) and
changes nothing.

Every job is started while the project lock is held, after the files it starts from are read:
from then until it has written its result, edits of its pages answer 409 (Busy), so a job
never writes over an edit it did not see.

The service serves one project at a time; another one is opened or made in its place
(`open_project`, `new_project`) while no job runs. All projects it opens share one lock.
Started with only a root folder it serves none until one is opened or made: calls that need
one answer 409.
"""

from __future__ import annotations

import datetime
import io
import json
import os
import random
import re
import threading
import time
import unicodedata
from pathlib import Path

import numpy as np
from PIL import Image

from scorista import formats
from scorista.assemble.cell import mark_name
from scorista.edits import bar, operations, store
from scorista.edits import score as editor_score
from scorista.edits.document import Snapshot
from scorista.edits.replay import Assemblies
from scorista.formats.schema import EVENTS, LAYOUT, SYMBOLS
from scorista.layout.predict import NoStaffLines
from scorista.pipeline import downstream, edit
from scorista.pipeline.downstream import NotAvailable
from scorista.pipeline.marks import decode, fresh_id, relink
from scorista.pipeline.read import has_music, page_file, read_page
from scorista.pipeline.source import Upload
from scorista.pipeline.staves import ink_mask
from scorista.stitch.instruments import LABEL_MODEL, LABEL_VERSION, READABLE_LABEL_VERSIONS

from .jobs import Busy, Jobs, NotRunning, TooLate
from .project import (
    UNREAD,
    Project,
    ProjectError,
    check_page,
    effective_path,
    flag_count,
    new_page_entry,
    structure,
)

LOGS = "logs"  # the engine's log folder in the root (casefolded)
STAGES = {
    "layout": "layout.json",
    "symbols": "symbols.json",
    "events": "events.json",
    "flags": "flags.json",
    "text": "text.json",
}
CLASSES = sorted(
    {
        decode(c["name"])[0]
        for c in json.loads((Path(__file__).parents[1] / "reader" / "classes_v2.json").read_text())[
            "classes"
        ]
    }
)


class Service:
    def __init__(
        self,
        project: Project | None,
        models,
        fake: bool = False,
        seed: int = 0,
        root: Path | None = None,
    ):
        """`root`: the folder whose projects `projects()` lists (default: the one that holds
        `project`); give at least one of the two."""
        self._project = project
        self.lock = project.lock if project is not None else threading.RLock()
        self.root = Path(root or project.root.parent).resolve()
        self.models = models
        self.fake = fake
        self.jobs = Jobs()
        self.rng = random.Random(seed)
        self._images: dict[str, tuple] = {}
        self._image_lock = threading.Lock()
        self._editor_writer = threading.Lock()
        self._editor_stamp = None
        self._editor_view = None
        self._assemblies = Assemblies()

    @property
    def project(self) -> Project:
        if self._project is None:
            raise ProjectError(
                "no project is open: open one (POST /project/open) or make one (POST /projects)",
                status=409,
            )
        return self._project

    # ---------------------------------------------------------------- reading
    def summary(self, project: Project | None = None) -> dict:
        """The document (of `project`, default the one served)."""
        project = project or self.project
        with self.lock:
            info = project.info()
            log = project.edits()
            pages = []
            for p in info["pages"]:
                page = project.file(p["id"], "page.json")
                pages.append(
                    {
                        "id": p["id"],
                        "page": page["id"],
                        "width": page["width"],
                        "height": page["height"],
                        "state": p["state"],
                        "reason": p.get("reason"),
                        "stale": p["stale"],
                        "stale_staves": p["stale_staves"],
                        "right": p["right"],
                        "flags": flag_count(flags := project.effective_file(p["id"], "flags.json")),
                        "flags_open": None
                        if flags is None
                        else sum(f["cell"] not in p["right"] for f in flags["flags"]),
                    }
                )
        return {
            "title": info["title"],
            "folder": str(project.root),
            "fake": self.fake,
            "pages": pages,
            "job": self.jobs.running(),
            "edits": len(log["edits"]),
            "undo": log["edits"][-1]["id"] if log["edits"] else None,
            "redo": log["undone"][-1]["id"] if log["undone"] else None,
            "classes": CLASSES,
            "score_flags": self._score_flags(project),
        }

    def _score_flags(self, project: Project) -> list | None:
        """What the stitcher flagged ({kind, part, bar, detail}) when the document's MusicXML
        was last made, or None when it has not been made since the last change (any edit,
        undo or redo removes score.json)."""
        path = project.path("score.json")
        if not path.exists():
            return None
        return formats.load(path).get("flags", [])

    def image(self, pid: str) -> bytes:
        return (self.project.folder(pid) / "page.png").read_bytes()

    def stage(self, pid: str, what: str) -> dict:
        with self.lock:
            obj = self.project.effective_file(pid, STAGES[what])
            if obj is None:
                stale = self.project.page(pid)["stale"]
                why = "assembly has not run on this page" if what in stale else "not written"
                raise ProjectError(f"page {pid} has no {STAGES[what]}: {why}", status=404)
            return obj

    def pixels(self, pid: str):
        return self._page_pixels(self.project, pid)

    def _page_pixels(self, project, pid):
        """Read the PNG under the project lock. Decode and measure its ink outside it."""
        with self.lock:
            if project is not self.project:
                raise ProjectError("The project has changed", status=409)
            cache = self._images
            with self._image_lock:
                if pid in cache:
                    return cache[pid]
            data = (project.folder(pid) / "page.png").read_bytes()
        with Image.open(io.BytesIO(data)) as im:
            gray = im.convert("L")
        result = gray, ink_mask(np.asarray(gray))
        with self._image_lock:
            return cache.setdefault(pid, result)

    def _free(self, pid: str) -> None:
        """Busy (409, with the job) while a job works on the page; 409 for a page that has no
        reading (no music on it, or not read), which cannot be edited."""
        entry = self.project.page(pid)
        if entry["state"] in UNREAD:
            why = "has no music" if entry["state"] == "no_music" else "was not read"
            raise ProjectError(f"page {pid} {why}; it cannot be edited", status=409)
        job = self.jobs.running()
        if job is not None and pid in job["pages"]:
            raise Busy(job)

    # ---------------------------------------------------------------- downstream
    def _assembled(self, pid, old_layout, layout, old_symbols, symbols, entry) -> tuple:
        """(files, page fields, note) after a change of layout or marks: events and flags
        from assembly and checks, the events of cells the person edited and whose marks and
        borders did not change kept as they are (a deleted event stays deleted). When
        assembly is missing the old events of the cells that remain are kept and the page
        is marked out of date."""
        events = self.project.file(pid, "events.json")
        cells = {c["id"] for c in layout["cells"]}
        changed = edit.cells_changed(old_layout, layout, old_symbols, symbols)
        keep = (set(entry["person_cells"]) - changed) & cells
        fields = {"right": [c for c in entry["right"] if c in cells]}
        try:
            new, flags = edit.reassemble(layout, symbols, events, keep)
            check_page(
                self.project.folder(pid),
                {"layout.json": layout, "symbols.json": symbols, "events.json": new},
                scratch=self.project.scratch(),
            )
            files = {"events.json": new, "flags.json": {"page": layout["page"], "flags": flags}}
            return files, {**fields, "stale": [], "person_cells": sorted(keep)}, None
        except NotAvailable as e:
            note = str(e)
        except ProjectError as e:
            note = "assembly gave events that are not valid: " + "; ".join(e.problems[:5])
        files = {"flags.json": None}
        if events is not None:
            files["events.json"] = edit.drop_lost_cells(events, layout)
        kept = set(entry["person_cells"]) & cells
        return files, {**fields, "stale": ["events", "flags"], "person_cells": sorted(kept)}, note

    def _result(self, entry, extra: dict) -> dict:
        return {
            "edit": entry["id"] if entry else None,
            "files": entry["files"] if entry else [],
            "changes": entry["changes"] if entry else [],
            **extra,
        }

    # ---------------------------------------------------------------- pages
    def add_pages(self, data: bytes, content_type: str, name: str = "upload") -> dict:
        if self.fake:
            raise ProjectError("the fake service has no models to read new pages", status=501)
        with self.project.lock:
            running = self.jobs.running()
            if running is not None:
                raise Busy(running)
            try:
                upload = Upload(data, content_type)  # sizes only; nothing is decoded yet
            except ValueError as e:
                raise ProjectError(str(e)) from e
            ids = self.project.next_ids(len(upload))
            title = self.project.info()["title"]
            staging = f"upload-{ids[0]}"
            project = self.project

            def work(progress):
                entries, notes, no_music, not_read = [], set(), [], []
                n, start = len(ids), time.monotonic()
                try:
                    for k, (pid, image) in enumerate(zip(ids, upload.pages(), strict=True)):
                        progress.check()  # a cancelled job stops between pages
                        pages = {
                            "pages_done": k,
                            "pages_total": n,
                            "seconds_per_page": round((time.monotonic() - start) / k, 2)
                            if k
                            else None,
                        }

                        def step(stage, done, total, k=k, pages=pages):
                            progress(f"page {k + 1} of {n}: {stage}", done, total, **pages)

                        buf = io.BytesIO()
                        image.save(buf, "PNG")
                        png = buf.getvalue()
                        page_id = f"{title}/{pid}"
                        state, files, stale, why = self._read_one(
                            image, page_id, int(pid), step, notes
                        )
                        if state == "read":
                            try:
                                project.stage_page(staging, pid, files, png)
                            except ProjectError as e:
                                state = "not_read"
                                why = "; ".join([str(e).split(";")[0], *e.problems[:3]])
                        if state != "read":  # the page stays, with what of it is valid
                            kept = {k: files[k] for k in ("page.json", "layout.json") if k in files}
                            kept.setdefault("page.json", page_file(page_id, image.size, int(pid)))
                            try:
                                project.stage_page(staging, pid, kept, png)
                            except ProjectError:
                                only = {"page.json": kept["page.json"]}
                                project.stage_page(staging, pid, only, png)
                            stale = []
                        if state == "no_music":
                            no_music.append(pid)
                        elif state == "not_read":
                            not_read.append({"page": pid, "reason": why})
                        entries.append(new_page_entry(pid, stale, state, why))
                    if len(no_music) == n:
                        raise NoStaffLines("no staff lines found")
                    if len(no_music) + len(not_read) == n:
                        raise ValueError(f"no page could be read: {not_read[0]['reason']}")
                    progress.final()  # from here on the job publishes; too late to cancel
                    seconds = round((time.monotonic() - start) / n, 2)
                    progress(
                        "publishing", n, n, pages_done=n, pages_total=n, seconds_per_page=seconds
                    )
                    project.add_pages(staging, entries)
                except BaseException:
                    project.discard(staging)
                    raise
                return {
                    "pages": ids,
                    "assembled": not notes,
                    "note": "; ".join(sorted(notes)),
                    "no_music": no_music,
                    "not_read": not_read,
                }

            job = self.jobs.submit(f"read {len(ids)} page(s) from {name}", ids, work)
        return {"job": job, "pages": ids}

    def _read_one(self, image, page_id: str, number: int, step, notes: set) -> tuple:
        """(state, files, stale, reason) of one new page: "read" with its stage files,
        "no_music" (no staff on it), or "not_read" with the reason (a model or assembly
        failed on it; what it has of a layout is kept)."""
        try:
            files = read_page(image, self.models, page_id, number, step)
        except Exception as e:  # one page must not cost the document
            return "not_read", {}, [], f"{type(e).__name__}: {e}"
        if not has_music(files["layout.json"]):
            return "no_music", files, [], None
        try:
            layout, symbols = files["layout.json"], files["symbols.json"]
            events, flags = edit.reassemble(layout, symbols, None, set())
        except NotAvailable as e:
            notes.add(str(e))
            return "read", files, ["events", "flags"], None
        except Exception as e:
            return "not_read", files, [], f"assembly failed: {type(e).__name__}: {e}"
        files["events.json"] = events
        files["flags.json"] = {"page": page_id, "flags": flags}
        return "read", files, [], None

    # ---------------------------------------------------------------- edits
    def put_layout(self, pid: str, body, reread: bool = True) -> dict:
        problems = structure(body, LAYOUT, "layout.json")
        if problems:
            raise ProjectError("malformed layout; nothing was changed", problems)
        with self.project.lock:
            self._legacy()
            self._free(pid)
            entry = self.project.page(pid)
            old_layout = self.project.file(pid, "layout.json")
            old_symbols = self.project.file(pid, "symbols.json")
            if body["page"] != old_layout["page"]:
                raise ProjectError(f"layout of page {body['page']!r} sent to page {pid}")
            gray, ink = self.pixels(pid)
            try:
                layout, changed = edit.apply_layout_edit(old_layout, body, ink)
            except (KeyError, IndexError, TypeError, ValueError) as e:
                raise ProjectError(f"the layout cannot be applied: {e}") from e
            if layout == old_layout:
                return self._result(None, {"reread": [], "stale_staves": entry["stale_staves"]})
            symbols = {**old_symbols, "marks": relink(layout, old_symbols["marks"])}
            staves = {st["id"] for s in layout["systems"] for st in s["staves"]}
            stale_staves = sorted((set(entry["stale_staves"]) | changed) & staves)
            if not changed or not reread:
                return self._finish_layout(
                    pid, entry, old_layout, layout, old_symbols, symbols, [], stale_staves
                )
            check_page(  # the layout is valid before any model work
                self.project.folder(pid),
                {"layout.json": layout, "symbols.json": symbols},
                removed=["events.json", "text.json"],
                scratch=self.project.scratch(),
            )
            suppressed = entry["suppressed"]

            def work(progress):
                progress("reading staves", 0, len(changed))
                new = edit.reread_staff(
                    gray, ink, layout, symbols, changed, self.models, self.rng, suppressed
                )
                progress("reading staves", len(changed), len(changed))
                with self.project.lock:
                    left = sorted(set(stale_staves) - changed)
                    return self._finish_layout(
                        pid, entry, old_layout, layout, old_symbols, new, sorted(changed), left
                    )

            return {"job": self.jobs.submit(f"read {len(changed)} staves again", [pid], work)}

    def _finish_layout(
        self, pid, entry, old_layout, layout, old_symbols, symbols, reread, stale_staves
    ) -> dict:
        files, fields, note = self._assembled(pid, old_layout, layout, old_symbols, symbols, entry)
        text = self.project.file(pid, "text.json")
        if text is not None:  # transcriptions of text blocks the layout no longer has
            blocks = {t["id"]: t for t in layout["text_blocks"]}
            kept = [b for b in text["blocks"] if b["block"] in blocks]
            if text["producer"]["name"] == LABEL_MODEL:
                # A moved box may cover a different word. Re-evaluate the edited geometry.
                if reader := getattr(self.models, "label_reader", None):
                    from scorista.infer.part_names import transcribe

                    kept = [b for b in kept if b["by"] != "model"]
                    edited = {b["block"] for b in kept}
                    fresh = transcribe(self.pixels(pid)[0], layout, reader)
                    text = {**text, "producer": fresh["producer"]}
                    kept += [b for b in fresh["blocks"] if b["block"] not in edited]
                else:
                    previous = {t["id"]: t for t in old_layout["text_blocks"]}
                    kept = [
                        b
                        for b in kept
                        if b["by"] != "model"
                        or (
                            text["producer"]["version"] in READABLE_LABEL_VERSIONS
                            and previous.get(b["block"]) == blocks[b["block"]]
                            and old_layout["systems"] == layout["systems"]
                        )
                    ]
                order = {tid: i for i, tid in enumerate(blocks)}
                kept.sort(key=lambda b: order[b["block"]])
            files["text.json"] = {**text, "blocks": kept}
        fields["stale_staves"] = stale_staves
        fields["suppressed"] = [
            s
            for s in entry["suppressed"]
            if s["staff"] in {st["id"] for sy in layout["systems"] for st in sy["staves"]}
        ]
        result = self.project.commit(
            pid,
            f"PUT /pages/{pid}/layout",
            {"layout.json": layout, "symbols.json": symbols, **files},
            page=fields,
            person=("layout.json",),
        )
        return self._result(
            result,
            {
                "reread": reread,
                "stale_staves": stale_staves,
                "assembled": not fields["stale"],
                "note": note,
            },
        )

    def put_symbols(self, pid: str, body) -> dict:
        if isinstance(body, dict) and isinstance(body.get("marks"), list):
            used = {m.get("id") for m in body["marks"] if isinstance(m, dict)}
            for m in body["marks"]:
                if isinstance(m, dict) and m.get("id") is None:
                    m["id"] = fresh_id(used, self.rng)
        problems = structure(body, SYMBOLS, "symbols.json")
        if problems:
            raise ProjectError("malformed symbols; nothing was changed", problems)
        with self.project.lock:
            self._legacy()
            self._free(pid)
            entry = self.project.page(pid)
            layout = self.project.file(pid, "layout.json")
            old = self.project.file(pid, "symbols.json")
            if body["page"] != old["page"]:
                raise ProjectError(f"symbols of page {body['page']!r} sent to page {pid}")
            _, ink = self.pixels(pid)
            try:
                symbols = edit.apply_symbols_edit(old, body, layout, ink, self.rng)
            except (KeyError, IndexError, TypeError, ValueError) as e:
                raise ProjectError(f"the marks cannot be applied: {e}") from e
            if symbols == old:
                return self._result(None, {"assembled": not entry["stale"], "note": None})
            files, fields, note = self._assembled(pid, layout, layout, old, symbols, entry)
            fields["suppressed"] = entry["suppressed"] + edit.removed_model_marks(old, symbols)
            result = self.project.commit(
                pid,
                f"PUT /pages/{pid}/symbols",
                {"symbols.json": symbols, **files},
                page=fields,
                person=("symbols.json",),
            )
            return self._result(result, {"assembled": not fields["stale"], "note": note})

    def put_events(self, pid: str, body) -> dict:
        problems = structure(body, EVENTS, "events.json")
        if problems:
            raise ProjectError("malformed events; nothing was changed", problems)
        with self.project.lock:
            self._legacy()
            self._free(pid)
            entry = self.project.page(pid)
            old = self.project.file(pid, "events.json")
            if old is None:
                raise ProjectError(f"page {pid} has no events to edit yet", status=409)
            if body["page"] != old["page"]:
                raise ProjectError(f"events of page {body['page']!r} sent to page {pid}")
            events = dict(body, edited_by=list(body["edited_by"]))
            before = {c["cell"]: c for c in old["cells"]}
            after = {c["cell"]: c for c in events["cells"]}
            edited = {c for c in before.keys() | after.keys() if before.get(c) != after.get(c)}
            if not edited:
                return self._result(None, {})
            edit.add_editor(events)
            layout = self.project.file(pid, "layout.json")
            symbols = self.project.file(pid, "symbols.json")
            fields = {"person_cells": sorted(set(entry["person_cells"]) | edited)}
            try:
                flags = downstream.flags(layout, symbols, events)
                files = {"flags.json": {"page": layout["page"], "flags": flags}}
                fields["stale"] = [s for s in entry["stale"] if s != "flags"]
            except NotAvailable:
                files = {"flags.json": None}
                fields["stale"] = sorted(set(entry["stale"]) | {"flags"})
            result = self.project.commit(
                pid,
                f"PUT /pages/{pid}/events",
                {"events.json": events, **files},
                page=fields,
                person=("events.json",),
            )
            return self._result(result, {})

    def reread(
        self, pid: str, staves: list[str] | None = None, replace_person: bool = False
    ) -> dict:
        with self.project.lock:
            self._legacy()
            self._free(pid)
            entry = self.project.page(pid)
            layout = self.project.file(pid, "layout.json")
            symbols = self.project.file(pid, "symbols.json")
            known = [st["id"] for s in layout["systems"] for st in s["staves"]]
            staves = known if staves is None else staves
            unknown = [s for s in staves if s not in known]
            if unknown or not staves:
                raise ProjectError(f"no such staves on page {pid}: {unknown or 'none given'}")
            gray, ink = self.pixels(pid)
            start, suppressed = symbols, entry["suppressed"]
            if replace_person:  # the person asked for the model's reading of these staves
                start = {
                    **symbols,
                    "marks": [
                        m
                        for m in symbols["marks"]
                        if not (m["by"] == "person" and m["staff"] in staves)
                    ],
                }
                suppressed = [s for s in suppressed if s["staff"] not in staves]

            def work(progress):
                progress("reading staves", 0, len(staves))
                new = edit.reread_staff(
                    gray, ink, layout, start, staves, self.models, self.rng, suppressed
                )
                progress("reading staves", len(staves), len(staves))
                with self.project.lock:
                    files, fields, note = self._assembled(pid, layout, layout, symbols, new, entry)
                    fields["stale_staves"] = [s for s in entry["stale_staves"] if s not in staves]
                    fields["suppressed"] = suppressed
                    result = self.project.commit(
                        pid,
                        f"POST /pages/{pid}/reread",
                        {"symbols.json": new, **files},
                        page=fields,
                    )
                    return self._result(
                        result,
                        {"reread": staves, "assembled": not fields["stale"], "note": note},
                    )

            return {"job": self.jobs.submit(f"read {len(staves)} staves again", [pid], work)}

    def accept(self, pid: str) -> dict:
        with self.project.lock:
            self._legacy()
            self._free(pid)
            result = self.project.commit(
                pid, f"POST /pages/{pid}/accept", {}, page={"state": "accepted"}
            )
            return self._result(result, {"state": "accepted"})

    def right(self, pid: str, cell: str, right: bool = True) -> dict:
        """Mark a cell as read right (or take the mark back)."""
        with self.project.lock:
            self._legacy()
            self._free(pid)
            entry = self.project.page(pid)
            layout = self.project.file(pid, "layout.json")
            if cell not in {c["id"] for c in layout["cells"]}:
                raise ProjectError(f"no cell {cell!r} on page {pid}")
            cells = set(entry["right"])
            cells = cells | {cell} if right else cells - {cell}
            result = self.project.commit(
                pid, f"POST /pages/{pid}/right", {}, page={"right": sorted(cells)}
            )
            return self._result(result, {"right": sorted(cells)})

    def _step(self, which: str, expected: str | None) -> dict:
        with self.project.lock:
            self._legacy()
            log = self.project.edits()["edits" if which == "undo" else "undone"]
            if log:
                self._free(log[-1]["page"])
            entry = getattr(self.project, which)(expected)
            key = "undone" if which == "undo" else "redone"
            return {
                key: entry["id"],
                "page": entry["page"],
                "call": entry["call"],
                "files": entry["files"],
            }

    def undo(self, expected: str | None = None) -> dict:
        return self._step("undo", expected)

    def redo(self, expected: str | None = None) -> dict:
        return self._step("redo", expected)

    def history(self) -> dict:
        return self.project.edits()

    def delete_page(self, pid: str) -> dict:
        """Remove a page and its edits; refused while a job runs."""
        with self.lock:
            running = self.jobs.running()
            if running is not None:
                raise Busy(running)
            self.project.delete_page(pid)
            with self._image_lock:
                self._images = {k: v for k, v in self._images.items() if k != pid}
            return {"deleted": pid, "pages": [p["id"] for p in self.project.pages()]}

    def set_order(self, ids) -> dict:
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise ProjectError('the body is {"pages": [page ids in reading order]}')
        with self.lock:
            self.project.set_order(ids)
            return {"pages": [p["id"] for p in self.project.pages()]}

    def cancel(self, jid: str) -> dict:
        try:
            return self.jobs.cancel(jid)
        except KeyError as e:
            raise ProjectError(f"no job {jid}", status=404) from e
        except (NotRunning, TooLate) as e:
            raise ProjectError(str(e), status=409) from e

    # ---------------------------------------------------------------- projects
    def projects(self) -> dict:
        """The projects in the root folder (sub-folders with a project.json, not links), the
        one changed last first."""
        found = []
        for d in sorted(self.root.iterdir()) if self.root.is_dir() else []:
            files = [d / "project.json", d / "edits.json", d / "corrections.json"]
            if d.is_symlink() or not d.is_dir() or not files[0].is_file():
                continue
            changed = max(f.stat().st_mtime for f in files if f.exists())
            entry = {
                "folder": str(d),
                "name": d.name,
                "modified": datetime.datetime.fromtimestamp(changed, datetime.UTC).isoformat(
                    timespec="seconds"
                ),
            }
            try:
                info = formats.load(files[0])
                entry.update(title=info["title"], pages=len(info["pages"]), error=None)
            except (ValueError, KeyError, TypeError) as e:
                entry.update(title=None, pages=None, error=f"project.json cannot be read: {e}")
            found.append(entry)
        found.sort(key=lambda e: e["modified"], reverse=True)
        current = None if self._project is None else str(self._project.root)
        return {"root": str(self.root), "current": current, "projects": found}

    def _folder(self, folder, new: bool) -> Path:
        """The folder of a project in the root: `folder` is its name, or a path whose parent is
        the root. A name is one path component, not a link, not hidden, not `logs`, at most
        255 bytes. Names are compared as the Mac's file system does (case and Unicode
        normalisation ignored): a new name may not match an existing entry that way, and an
        existing project is found by it."""
        if not isinstance(folder, str):
            raise ProjectError('the body is {"folder": a name in the root folder, or its path}')
        name = unicodedata.normalize("NFC", folder)
        if os.path.isabs(name):
            if Path(os.path.normpath(name)).parent.resolve() != self.root:
                raise ProjectError(f"projects are folders directly in {self.root}")
            name = Path(os.path.normpath(name)).name
        if (
            not name.strip()
            or "\x00" in name
            or "/" in name
            or name in (".", "..")
            or name.startswith(".")
            or len(name.encode("utf-8")) > 255
        ):
            raise ProjectError("a project's name is one folder name: no '/', not hidden, short")
        key = name.casefold()
        if key == LOGS:
            raise ProjectError(f"{LOGS!r} is the engine's log folder, not a project")
        same = [
            d
            for d in (self.root.iterdir() if self.root.is_dir() else [])
            if unicodedata.normalize("NFC", d.name).casefold() == key
        ]
        if new and same:
            raise ProjectError(f"{same[0]} exists already", status=409)
        exact = [d for d in same if unicodedata.normalize("NFC", d.name) == name]
        path = (exact or same or [self.root / name])[0]
        if path.is_symlink():
            raise ProjectError(f"{path} is a link; projects are folders in {self.root}")
        return path

    def _switch(self, project: Project) -> dict:
        """Serve `project` from now on, once its document has been read (else it is closed
        and the one served stays)."""
        try:
            summary = self.summary(project)
        except Exception as e:
            project.close()
            raise ProjectError(
                f"the project in {project.root} cannot be read ({type(e).__name__})", status=409
            ) from e
        old, self._project = self._project, project
        if old is not None and old.root != project.root:
            old.close()
        with self._image_lock:
            self._images = {}
        return summary

    def new_project(self, folder, title=None) -> dict:
        """Make an empty project in the root folder (`folder`: its name) and serve it."""
        if title is not None and not (isinstance(title, str) and title.strip()):
            raise ProjectError("title is a non-empty string")
        with self.lock:
            running = self.jobs.running()
            if running is not None:
                raise Busy(running)
            path = self._folder(folder, new=True)
            project = Project(path, title, lock=self.lock)
            project.ensure()
            return self._switch(project)

    def open_project(self, folder) -> dict:
        """Serve the project in the root folder named `folder`."""
        with self.lock:
            running = self.jobs.running()
            if running is not None:
                raise Busy(running)
            path = self._folder(folder, new=False)
            if not (path / "project.json").is_file():
                raise ProjectError(f"no project in {path}", status=404)
            if self._project is not None and path == self._project.root:
                return self.summary()
            return self._switch(Project(path, lock=self.lock))

    def musicxml_name(self, title=None) -> str:
        """A file name for the document's MusicXML: its title, without characters a file
        system refuses."""
        name = re.sub(
            r'[\x00-\x1f/\\:*?"<>|]+',
            "_",
            title if title is not None else self.project.info()["title"],
        ).strip(" ._")
        return (name[:120] or "score") + ".musicxml"

    def _legacy(self):
        log = self.project.corrections()
        if log["transactions"] or log["undone"]:
            raise store.Conflict("Use the correcting editor for this project", log["revision"])

    def _editor_text(self, image_data, layout, text):
        reader = getattr(self.models, "label_reader", None)
        stale_names = (
            text is not None
            and text["producer"]["name"] == LABEL_MODEL
            and text["producer"]["version"] != LABEL_VERSION
        )
        if stale_names and (reader or text["producer"]["version"] not in READABLE_LABEL_VERSIONS):
            text = {**text, "blocks": [b for b in text["blocks"] if b["by"] != "model"]}
        if (
            (text is None or stale_names)
            and reader
            and any(t["role"] == "instrument_name" for t in layout["text_blocks"])
        ):
            # Old projects already hold the pixels and boxes. Read only their names.
            from scorista.infer.part_names import transcribe

            with Image.open(io.BytesIO(image_data)) as image:
                fresh = transcribe(image.convert("L"), layout, reader)
            if text:
                edited = {b["block"] for b in text["blocks"]}
                fresh["blocks"] = text["blocks"] + [
                    b for b in fresh["blocks"] if b["block"] not in edited
                ]
                fresh["edited_by"] = text["edited_by"]
            text = fresh
        return text

    def snapshot(self):
        """Read files under the lock. Stitch and serve views outside it."""
        with self.lock:
            project = self.project
            stamp = (project, project.generation)
            if self._editor_stamp == stamp:
                return self._editor_view
            info, log = project.info(), project.corrections()
            raw, overlays, images = {}, {}, {}
            for page in info["pages"]:
                if page["state"] in UNREAD:
                    continue
                pid = page["id"]
                folder = project.path(f"pages/{pid}")
                raw[pid], overlays[pid] = {}, {}
                for stage, name in STAGES.items():
                    path = folder / name
                    raw[pid][stage] = path.read_bytes() if path.is_file() else None
                    edited = effective_path(folder, name)
                    if edited != path:
                        overlays[pid][stage] = edited.read_bytes()
                if raw[pid]["events"] is None or "events" in page["stale"]:
                    raise NotAvailable(
                        f"page {pid} has no current events (assembly has not run on it)"
                    )
                if getattr(self.models, "label_reader", None):
                    text = raw[pid]["text"]
                    producer = formats.loads(text.decode())["producer"] if text else {}
                    if not text or (
                        producer["name"] == LABEL_MODEL and producer["version"] != LABEL_VERSION
                    ):
                        images[pid] = (folder / "page.png").read_bytes()

        def parse(files):
            return {
                k: formats.loads(data.decode()) if data is not None else None
                for k, data in files.items()
            }

        base = {pid: parse(files) for pid, files in raw.items()}
        effective = {pid: {**files, **parse(overlays[pid])} for pid, files in base.items()}
        view = Snapshot(
            project,
            info["title"],
            log,
            base,
            effective,
            self._assemblies,
            lambda pid: self._page_pixels(project, pid),
            lambda pid, layout, text: self._editor_text(images.get(pid), layout, text),
        )
        with self.lock:
            if project is self._project and stamp == (project, project.generation):
                if self._editor_stamp != stamp:
                    self._editor_stamp, self._editor_view = stamp, view
                return self._editor_view
        return view

    def effective_pages(self):
        return self.snapshot().effective_pages()

    def stitched(self):
        return self.snapshot().stitched()

    @property
    def settings(self):
        return self.snapshot().settings

    @property
    def revision(self):
        return self.snapshot().revision

    def editor_document(self):
        classes = [
            {"cls": cls, "name": _class_name(cls), "family": cls.split(".")[0]} for cls in CLASSES
        ]
        return self.snapshot().document(classes)

    def editor_write(self, action, body):
        operations.validate(action, body)
        with self._editor_writer:
            return self._publish_editor(action, body)

    def _publish_editor(self, action, body):
        # Work on immutable inputs, then compare again under the publishing lock. An
        # idempotent retry may have won the race while this command was being prepared.
        with self.lock:
            old = self.snapshot()
            stamp = self._editor_stamp
            repeated = store.receipt(old.log, action, body)
            if repeated is not None:
                return repeated
            if running := self.jobs.running():
                raise Busy(running)
        try:
            new, writes, result = store.plan(old, action, body)
        except (ValueError, KeyError, IndexError, TypeError) as e:
            if isinstance(e, ProjectError):
                raise
            raise ProjectError(f"The correction could not be applied: {e}") from e
        with self.lock:
            if stamp != (self.project, self.project.generation):
                if self.project is old.project:
                    log = self.project.corrections()
                    repeated = store.receipt(log, action, body)
                    if repeated is not None:
                        return repeated
                raise store.Conflict(
                    "The document has changed", self.project.corrections()["revision"]
                )
            if running := self.jobs.running():
                raise Busy(running)
            self.project.save_corrections(new.log, writes, invalidate=action != "cursor")
            self._editor_view = new
            self._editor_stamp = (self.project, self.project.generation)
            return result

    def editor_bar(self, part, index, context, original=False):
        return bar.bar_view(self.snapshot(), part, index, context, original)

    def editor_play(self, part, first, last):
        return bar.playback(self.snapshot(), part, first, last)

    def musicxml(self, view=None) -> str:
        view = view or self.snapshot()
        if not view.effective:
            raise ProjectError("No page of the document has music that was read", status=409)
        score = view.stitched()
        active = any(
            op["op"] != "structure.assign" or view.settings["instrument_rows"] == "ask"
            for tx in view.log["transactions"]
            for op in tx["ops"]
        )
        review = view.summary()[1] if active else None
        xml = editor_score.xml(score, review)
        with self.lock:
            if self._editor_view is view and self._editor_stamp == (
                self.project,
                self.project.generation,
            ):
                self.project.write_score(score)
        return xml


def _class_name(cls):
    if cls.endswith(".small"):
        return "Small " + _class_name(cls.removesuffix(".small")).lower()
    names = {
        "notehead.black": "filled notehead",
        "notehead.half": "open notehead",
        "notehead.diamond.half": "open diamond notehead",
        "notehead.whole": "whole notehead",
        "clef.g": "treble clef",
        "clef.f": "bass clef",
        "clef.c": "C clef",
        "ledger": "ledger line",
        "extender.dashes": "dashed extension line",
        "hairpin.cresc": "crescendo",
        "hairpin.dim": "diminuendo",
        "gliss.line": "glissando line",
        "timesig.cut": "cut time",
        "timesig.common": "common time",
        "rest.doublewhole": "double whole rest",
        "wiggle.arpeggio": "arpeggio",
        "wiggle.trill": "trill extension",
        "breath.comma": "breath mark",
    }
    fam, _, value = cls.partition(".")
    if cls.endswith(".change"):
        return _class_name(cls.removesuffix(".change")) + " change"
    if cls in names:
        return names[cls][:1].upper() + names[cls][1:]
    if fam in ("timesig", "tuplet", "tremolo") and value.isdigit():
        return (
            {"timesig": "Time signature", "tuplet": "Tuplet", "tremolo": "Tremolo"}[fam]
            + " "
            + value
        )
    if fam in ("artic", "accidental") or not value:
        return mark_name(cls).capitalize()
    return " ".join(reversed(cls.replace("8th", "eighth").split("."))).capitalize()


__all__ = ["Busy", "NotAvailable", "ProjectError", "Service"]
