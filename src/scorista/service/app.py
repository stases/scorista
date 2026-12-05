"""What each call of the service does (docs/editor/PLAN.md, "The service"), without HTTP.

Calls that run a model (reading new pages, reading staves again) are jobs: they return a job
at once and the editor polls it (`Jobs`). A layout edit is a job when a staff's geometry
changed, else it is applied at once. Every other call is applied at once. A request that
cannot be applied raises ProjectError (or Busy, NotAvailable) and changes nothing.
"""

from __future__ import annotations

import io
import random
import threading

import numpy as np
from PIL import Image

from scorista.formats.schema import EVENTS, LAYOUT, SYMBOLS
from scorista.pipeline import downstream, edit
from scorista.pipeline.downstream import NotAvailable
from scorista.pipeline.marks import fresh_id, relink
from scorista.pipeline.read import read_page
from scorista.pipeline.source import page_images
from scorista.pipeline.staves import ink_mask

from .jobs import Busy, Jobs
from .project import Project, ProjectError, check_page, flag_count, structure

STAGES = {
    "layout": "layout.json",
    "symbols": "symbols.json",
    "events": "events.json",
    "flags": "flags.json",
    "text": "text.json",
}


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
        info = self.project.info()
        pages = []
        for p in info["pages"]:
            page = self.project.file(p["id"], "page.json")
            flags = self.project.file(p["id"], "flags.json")
            pages.append(
                {
                    "id": p["id"],
                    "page": page["id"],
                    "width": page["width"],
                    "height": page["height"],
                    "state": p["state"],
                    "stale": p["stale"],
                    "flags": flag_count(flags),
                }
            )
        return {
            "title": info["title"],
            "fake": self.fake,
            "pages": pages,
            "job": self.jobs.running(),
            "edits": len(self.project.edits()["edits"]),
        }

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
        if pid in self.jobs.busy_pages():
            raise ProjectError(
                f"page {pid} is being read (job {self.jobs.running()['id']}); "
                f"try again when it has finished",
                status=409,
            )

    # ---------------------------------------------------------------- downstream
    def _person_event_cells(self, pid: str, events: dict | None) -> set[str]:
        """Cells whose events the person edited (from the log), by the current events."""
        if events is None:
            return set()
        ids = {
            c["id"]
            for e in self.project.edits()["edits"]
            if e["page"] == pid and e["call"].endswith("/events")
            for c in e["changes"]
            if c["op"] != "delete"
        }
        return {
            c["cell"]
            for c in events["cells"]
            if any(
                ev["id"] in ids or any(n["id"] in ids for n in ev["notes"]) for ev in c["events"]
            )
        }

    def _assembled(self, pid: str, old_layout, layout, old_symbols, symbols) -> tuple:
        """(files, stale, note): events.json and flags.json after a change of layout or marks;
        when assembly is not available the old events of the cells that remain are kept and
        marked out of date."""
        events = self.project.file(pid, "events.json")
        keep = self._person_event_cells(pid, events) - edit.cells_changed(
            old_layout, layout, old_symbols, symbols
        )
        try:
            new, flags = edit.reassemble(layout, symbols, events, keep)
            folder = self.project.folder(pid)
            check_page(folder, {"layout.json": layout, "symbols.json": symbols, "events.json": new})
            return (
                {"events.json": new, "flags.json": {"page": layout["page"], "flags": flags}},
                [],
                None,
            )
        except NotAvailable as e:
            note = str(e)
        except ProjectError as e:
            note = "assembly gave events that are not valid: " + "; ".join(e.problems[:5])
        files = {"flags.json": None}
        if events is not None:
            files["events.json"] = edit.drop_lost_cells(events, layout)
        return files, ["events", "flags"], note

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
        try:
            images = page_images(data, content_type)
        except ValueError as e:
            raise ProjectError(str(e)) from e
        ids = self.project.next_ids(len(images))
        title = self.project.info()["title"]

        def work(progress):
            for k, (pid, image) in enumerate(zip(ids, images, strict=True)):

                def step(stage, done, total, k=k):
                    progress(f"page {k + 1} of {len(ids)}: {stage}", done, total)

                files = read_page(image, self.models, f"{title}/{pid}", int(pid), step)
                buf = io.BytesIO()
                image.convert("L").save(buf, "PNG")
                self.project.add_page(pid, files, buf.getvalue())
            return {"pages": ids}

        job = self.jobs.submit(f"read {len(ids)} page(s) from {name}", ids, work)
        return {"job": job, "pages": ids}

    # ---------------------------------------------------------------- edits
    def put_layout(self, pid: str, body) -> dict:
        problems = structure(body, LAYOUT, "layout.json")
        if problems:
            raise ProjectError("malformed layout; nothing was changed", problems)
        with self.project.lock:
            self._free(pid)
            old_layout = self.project.file(pid, "layout.json")
            old_symbols = self.project.file(pid, "symbols.json")
            if body["page"] != old_layout["page"]:
                raise ProjectError(f"layout of page {body['page']!r} sent to page {pid}")
            gray, ink = self._pixels(pid)
            try:
                layout, changed = edit.apply_layout_edit(old_layout, body, ink)
            except (KeyError, IndexError, TypeError, ValueError) as e:
                raise ProjectError(f"the layout cannot be applied: {e}") from e
            marks = relink(layout, old_symbols["marks"])
            symbols = {**old_symbols, "marks": marks}
            if not changed:
                return self._finish_layout(pid, old_layout, layout, old_symbols, symbols, [])
            # validate the layout before any model work
            check_page(
                self.project.folder(pid),
                {"layout.json": layout, "symbols.json": symbols},
                removed=["events.json"],
            )

        def work(progress):
            progress("reading staves", 0, len(changed))
            new = edit.reread_staff(gray, ink, layout, symbols, changed, self.models, self.rng)
            progress("reading staves", len(changed), len(changed))
            with self.project.lock:
                return self._finish_layout(
                    pid, old_layout, layout, old_symbols, new, sorted(changed)
                )

        return {"job": self.jobs.submit(f"read {len(changed)} staves again", [pid], work)}

    def _finish_layout(self, pid, old_layout, layout, old_symbols, symbols, reread) -> dict:
        files, stale, note = self._assembled(pid, old_layout, layout, old_symbols, symbols)
        entry = self.project.commit(
            pid,
            f"PUT /pages/{pid}/layout",
            {"layout.json": layout, "symbols.json": symbols, **files},
            person=("layout.json",),
            stale=stale,
        )
        return self._result(entry, {"reread": reread, "assembled": not stale, "note": note})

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
            layout = self.project.file(pid, "layout.json")
            old = self.project.file(pid, "symbols.json")
            if body["page"] != old["page"]:
                raise ProjectError(f"symbols of page {body['page']!r} sent to page {pid}")
            _, ink = self._pixels(pid)
            try:
                symbols = edit.apply_symbols_edit(old, body, layout, ink, self.rng)
            except (KeyError, IndexError, TypeError, ValueError) as e:
                raise ProjectError(f"the marks cannot be applied: {e}") from e
            files, stale, note = self._assembled(pid, layout, layout, old, symbols)
            entry = self.project.commit(
                pid,
                f"PUT /pages/{pid}/symbols",
                {"symbols.json": symbols, **files},
                stale=stale,
                person=("symbols.json",),
            )
            return self._result(entry, {"assembled": not stale, "note": note})

    def put_events(self, pid: str, body) -> dict:
        problems = structure(body, EVENTS, "events.json")
        if problems:
            raise ProjectError("malformed events; nothing was changed", problems)
        with self.project.lock:
            self._free(pid)
            old = self.project.file(pid, "events.json")
            if old is None:
                raise ProjectError(f"page {pid} has no events to edit yet", status=409)
            if body["page"] != old["page"]:
                raise ProjectError(f"events of page {body['page']!r} sent to page {pid}")
            events = dict(body, edited_by=list(body["edited_by"]))
            if {k: v for k, v in events.items() if k != "edited_by"} != {
                k: v for k, v in old.items() if k != "edited_by"
            }:
                edit.add_editor(events)
            entry = self.project.commit(
                pid, f"PUT /pages/{pid}/events", {"events.json": events}, person=("events.json",)
            )
            return self._result(entry, {})

    def reread(
        self, pid: str, staves: list[str] | None = None, replace_person: bool = False
    ) -> dict:
        with self.project.lock:
            self._free(pid)
            layout = self.project.file(pid, "layout.json")
            symbols = self.project.file(pid, "symbols.json")
            known = [st["id"] for s in layout["systems"] for st in s["staves"]]
            staves = known if staves is None else staves
            unknown = [s for s in staves if s not in known]
            if unknown or not staves:
                raise ProjectError(f"no such staves on page {pid}: {unknown or 'none given'}")
            gray, ink = self._pixels(pid)
        start = symbols
        if replace_person:
            start = {
                **symbols,
                "marks": [
                    m
                    for m in symbols["marks"]
                    if not (m["by"] == "person" and m["staff"] in staves)
                ],
            }

        def work(progress):
            progress("reading staves", 0, len(staves))
            new = edit.reread_staff(gray, ink, layout, start, staves, self.models, self.rng)
            progress("reading staves", len(staves), len(staves))
            with self.project.lock:
                files, stale, note = self._assembled(pid, layout, layout, symbols, new)
                entry = self.project.commit(
                    pid, f"POST /pages/{pid}/reread", {"symbols.json": new, **files}, stale=stale
                )
                return self._result(entry, {"reread": staves, "assembled": not stale, "note": note})

        return {"job": self.jobs.submit(f"read {len(staves)} staves again", [pid], work)}

    def accept(self, pid: str) -> dict:
        with self.project.lock:
            self._free(pid)
            entry = self.project.commit(pid, f"POST /pages/{pid}/accept", {}, state="accepted")
            return self._result(entry, {"state": "accepted"})

    def undo(self) -> dict:
        with self.project.lock:
            log = self.project.edits()["edits"]
            if log:
                self._free(log[-1]["page"])
            entry = self.project.undo()
            return {
                "undone": entry["id"],
                "page": entry["page"],
                "call": entry["call"],
                "files": entry["files"],
            }

    def history(self) -> dict:
        return self.project.edits()

    def musicxml(self) -> str:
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
                )
            )
        score, xml = edit.rescore(pages)
        self.project.write_score(score)
        return xml


__all__ = ["Busy", "NotAvailable", "ProjectError", "Service", "downstream"]
