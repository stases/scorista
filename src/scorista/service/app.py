"""What each call of the service does (docs/editor/service.md), without HTTP.

Calls that run a model (reading new pages, reading staves again) are jobs: they return a job
at once and the editor polls it (`Jobs`). A layout edit is a job when a staff's geometry
changed and it is read again, else it is applied at once. Every other call is applied at
once. A request that cannot be applied raises ProjectError (or Busy, NotAvailable) and
changes nothing.

Every job is started while the project lock is held, after the files it starts from are read:
from then until it has written its result, edits of its pages answer 409 (Busy), so a job
never writes over an edit it did not see.
"""

from __future__ import annotations

import contextlib
import io
import json
import random
import shutil
import threading
from pathlib import Path

import numpy as np
from PIL import Image

from scorista import formats
from scorista.formats.schema import EVENTS, LAYOUT, SYMBOLS
from scorista.pipeline import downstream, edit
from scorista.pipeline.downstream import NotAvailable
from scorista.pipeline.marks import decode, fresh_id, relink
from scorista.pipeline.read import read_page
from scorista.pipeline.source import Upload
from scorista.pipeline.staves import ink_mask

from .jobs import Busy, Jobs
from .project import Project, ProjectError, check_page, flag_count, new_page_entry, structure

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
    def __init__(self, project: Project, models, fake: bool = False, seed: int = 0):
        self.project = project
        self.models = models
        self.fake = fake
        self.jobs = Jobs()
        self.rng = random.Random(seed)
        self._images: dict[str, tuple] = {}
        self._image_lock = threading.Lock()

    # ---------------------------------------------------------------- reading
    def summary(self) -> dict:
        with self.project.lock:
            info = self.project.info()
            log = self.project.edits()
            pages = []
            for p in info["pages"]:
                page = self.project.file(p["id"], "page.json")
                pages.append(
                    {
                        "id": p["id"],
                        "page": page["id"],
                        "width": page["width"],
                        "height": page["height"],
                        "state": p["state"],
                        "stale": p["stale"],
                        "stale_staves": p["stale_staves"],
                        "right": p["right"],
                        "flags": flag_count(flags := self.project.file(p["id"], "flags.json")),
                        "flags_open": None
                        if flags is None
                        else sum(f["cell"] not in p["right"] for f in flags["flags"]),
                    }
                )
        return {
            "title": info["title"],
            "fake": self.fake,
            "pages": pages,
            "job": self.jobs.running(),
            "edits": len(log["edits"]),
            "undo": log["edits"][-1]["id"] if log["edits"] else None,
            "redo": log["undone"][-1]["id"] if log["undone"] else None,
            "classes": CLASSES,
            "score_flags": self._score_flags(),
        }

    def _score_flags(self) -> list | None:
        """What the stitcher flagged ({kind, part, bar, detail}) when the document's MusicXML
        was last made, or None when it has not been made since the last change (any edit,
        undo or redo removes score.json)."""
        path = self.project.path("score.json")
        if not path.exists():
            return None
        return formats.load(path).get("flags", [])

    def image(self, pid: str) -> bytes:
        return (self.project.folder(pid) / "page.png").read_bytes()

    def stage(self, pid: str, what: str) -> dict:
        obj = self.project.file(pid, STAGES[what])
        if obj is None:
            stale = self.project.page(pid)["stale"]
            why = "assembly has not run on this page" if what in stale else "not written"
            raise ProjectError(f"page {pid} has no {STAGES[what]}: {why}", status=404)
        return obj

    def _pixels(self, pid: str):
        """(grey image, ink mask) of a page, computed once."""
        with self._image_lock:
            if pid not in self._images:
                with Image.open(self.project.folder(pid) / "page.png") as im:
                    gray = im.convert("L")
                    gray.load()
                self._images[pid] = (gray, ink_mask(np.asarray(gray)))
            return self._images[pid]

    def _free(self, pid: str) -> None:
        """Busy (409, with the job) while a job works on the page."""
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

            def work(progress):
                entries, notes = [], set()
                try:
                    for k, (pid, image) in enumerate(zip(ids, upload.pages(), strict=True)):

                        def step(stage, done, total, k=k):
                            progress(f"page {k + 1} of {len(ids)}: {stage}", done, total)

                        files = read_page(image, self.models, f"{title}/{pid}", int(pid), step)
                        try:
                            events, flags = edit.reassemble(
                                files["layout.json"], files["symbols.json"], None, set()
                            )
                            files["events.json"] = events
                            files["flags.json"] = {"page": f"{title}/{pid}", "flags": flags}
                            stale = []
                        except NotAvailable as e:
                            notes.add(str(e))
                            stale = ["events", "flags"]
                        buf = io.BytesIO()
                        image.save(buf, "PNG")
                        self.project.stage_page(staging, pid, files, buf.getvalue())
                        entries.append(new_page_entry(pid, stale))
                    self.project.add_pages(staging, entries)
                except BaseException:
                    shutil.rmtree(self.project.staging(staging), ignore_errors=True)
                    with contextlib.suppress(OSError):
                        self.project.path(".staging").rmdir()
                    raise
                return {"pages": ids, "assembled": not notes, "note": "; ".join(sorted(notes))}

            job = self.jobs.submit(f"read {len(ids)} page(s) from {name}", ids, work)
        return {"job": job, "pages": ids}

    # ---------------------------------------------------------------- edits
    def put_layout(self, pid: str, body, reread: bool = True) -> dict:
        problems = structure(body, LAYOUT, "layout.json")
        if problems:
            raise ProjectError("malformed layout; nothing was changed", problems)
        with self.project.lock:
            self._free(pid)
            entry = self.project.page(pid)
            old_layout = self.project.file(pid, "layout.json")
            old_symbols = self.project.file(pid, "symbols.json")
            if body["page"] != old_layout["page"]:
                raise ProjectError(f"layout of page {body['page']!r} sent to page {pid}")
            gray, ink = self._pixels(pid)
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
            blocks = {t["id"] for t in layout["text_blocks"]}
            files["text.json"] = {
                **text,
                "blocks": [b for b in text["blocks"] if b["block"] in blocks],
            }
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
            self._free(pid)
            entry = self.project.page(pid)
            layout = self.project.file(pid, "layout.json")
            old = self.project.file(pid, "symbols.json")
            if body["page"] != old["page"]:
                raise ProjectError(f"symbols of page {body['page']!r} sent to page {pid}")
            _, ink = self._pixels(pid)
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
            self._free(pid)
            entry = self.project.page(pid)
            layout = self.project.file(pid, "layout.json")
            symbols = self.project.file(pid, "symbols.json")
            known = [st["id"] for s in layout["systems"] for st in s["staves"]]
            staves = known if staves is None else staves
            unknown = [s for s in staves if s not in known]
            if unknown or not staves:
                raise ProjectError(f"no such staves on page {pid}: {unknown or 'none given'}")
            gray, ink = self._pixels(pid)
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
            self._free(pid)
            result = self.project.commit(
                pid, f"POST /pages/{pid}/accept", {}, page={"state": "accepted"}
            )
            return self._result(result, {"state": "accepted"})

    def right(self, pid: str, cell: str, right: bool = True) -> dict:
        """Mark a cell as read right (or take the mark back)."""
        with self.project.lock:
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

    def musicxml(self) -> str:
        with self.project.lock:
            pages = []
            for p in self.project.pages():
                events = self.project.file(p["id"], "events.json")
                if events is None or "events" in p["stale"]:
                    raise NotAvailable(
                        f"page {p['id']} has no current events (assembly has not run on it)"
                    )
                pages.append(
                    (
                        self.project.file(p["id"], "layout.json"),
                        events,
                        self.project.file(p["id"], "text.json"),
                        self.project.file(p["id"], "symbols.json"),
                    )
                )
            score, xml = edit.rescore(pages)
            self.project.write_score(score)
            return xml


__all__ = ["Busy", "NotAvailable", "ProjectError", "Service"]
