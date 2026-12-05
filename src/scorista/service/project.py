"""A project folder: one document, one sub-folder per page in the stage file formats, the log
of the person's edits and the pages' states.

    <project>/
      project.json          title; per page its folder, state (read, edited, accepted) and the
                            stages that are out of date because a later stage's code is missing
      edits.json            every edit, with what it replaced (docs/formats.md, edits.json)
      history/<edit id>/    the bytes of every file the edit changed, as they were before it
      score.json            the score of the document, written when MusicXML is asked for
      pages/0001/           page.png, page.json, layout.json, symbols.json, and once assembly
                            has run events.json and flags.json

Every write goes to a temporary file in the same folder and is renamed over the old one. An
edit is written in this order: the snapshots of the files it changes, the edit's entry in
edits.json, the files, project.json. `undo` writes the snapshots back and removes the entry,
so that the files are again byte for byte what they were before the edit.
"""

from __future__ import annotations

import datetime
import json
import os
import shutil
import tempfile
import threading
from pathlib import Path

from scorista import formats
from scorista.formats.schema import SCHEMAS, VERSION

PROJECT = "scorista-project"
EDITS = "scorista-edits"
STATES = ("read", "edited", "accepted")
JSON_FILES = ("page.json", "layout.json", "symbols.json", "text.json", "events.json", "flags.json")
DIFFED = ("layout.json", "symbols.json", "events.json", "text.json")


class ProjectError(ValueError):
    """A request the project cannot apply; nothing was changed."""

    def __init__(self, message: str, problems: list[str] | None = None, status: int = 400):
        super().__init__(message)
        self.problems = problems or []
        self.status = status


def _umask() -> int:
    mask = os.umask(0)
    os.umask(mask)
    return mask


FILE_MODE = 0o666 & ~_umask()  # as a plain open() would create it


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        os.fchmod(fd, FILE_MODE)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def encode(obj) -> bytes:
    return formats.dumps(obj).encode("utf-8")


def structure(obj, fmt: str, name: str) -> list[str]:
    """Format, version and field table of one file the editor sent."""
    if not isinstance(obj, dict):
        return [f"{name}: expected a JSON object"]
    if obj.get("format") != fmt:
        return [f"{name}: format {obj.get('format')!r}, expected {fmt!r}"]
    if obj.get("version") != VERSION or isinstance(obj.get("version"), bool):
        return [f"{name}: version {obj.get('version')!r} is not {VERSION}"]
    problems: list[str] = []
    SCHEMAS[fmt](obj, name, problems)
    return problems


def _flatten(obj, out: dict) -> object:
    """Every object with an id, its nested objects with ids replaced by their ids."""
    if isinstance(obj, dict):
        flat = {k: _flatten(v, out) for k, v in obj.items()}
        if "id" in obj and isinstance(obj["id"], str):
            out[obj["id"]] = flat
            return obj["id"]
        return flat
    if isinstance(obj, list):
        return [_flatten(v, out) for v in obj]
    return obj


def object_changes(
    name: str, before: dict | None, after: dict | None, detail: bool = True
) -> list[dict]:
    """Objects with ids added, changed or deleted between two versions of a file; with
    `detail` each with the object before and after."""
    a: dict = {}
    b: dict = {}
    if before is not None:
        _flatten(before, a)
    if after is not None:
        _flatten(after, b)
    out = []
    for oid in list(a) + [k for k in b if k not in a]:
        x, y = a.get(oid), b.get(oid)
        if x == y:
            continue
        op = "add" if x is None else "delete" if y is None else "change"
        change = {"file": name, "id": oid, "op": op}
        if detail:
            change.update(before=x, after=y)
        out.append(change)
    return out


class Project:
    def __init__(self, root: str | Path, title: str | None = None):
        self.root = Path(root)
        self.lock = threading.RLock()
        self.root.mkdir(parents=True, exist_ok=True)
        if not (self.root / "project.json").exists():
            write_atomic(
                self.root / "project.json",
                encode(
                    {
                        "format": PROJECT,
                        "version": VERSION,
                        "title": title or self.root.name,
                        "pages": [],
                    }
                ),
            )
        if not (self.root / "edits.json").exists():
            write_atomic(
                self.root / "edits.json", encode({"format": EDITS, "version": VERSION, "edits": []})
            )
        problems = structure_project(self.info(), self.edits())
        if problems:
            raise ProjectError(f"{self.root}: not a project folder", problems)

    # ---- reading
    def info(self) -> dict:
        return formats.load(self.root / "project.json")

    def edits(self) -> dict:
        return formats.load(self.root / "edits.json")

    def pages(self) -> list[dict]:
        return self.info()["pages"]

    def page(self, pid: str) -> dict:
        for p in self.pages():
            if p["id"] == pid:
                return p
        raise ProjectError(f"no page {pid!r}", status=404)

    def folder(self, pid: str) -> Path:
        self.page(pid)
        return self.root / "pages" / pid

    def file(self, pid: str, name: str) -> dict | None:
        path = self.folder(pid) / name
        return formats.load(path) if path.exists() else None

    def next_ids(self, n: int) -> list[str]:
        have = [int(p["id"]) for p in self.pages()]
        start = max(have, default=0) + 1
        return [f"{k:04d}" for k in range(start, start + n)]

    # ---- writing
    def add_page(self, pid: str, files: dict[str, dict], image: bytes) -> None:
        """A new page folder (not an edit: it cannot be undone)."""
        with self.lock:
            if any(p["id"] == pid for p in self.pages()):
                raise ProjectError(f"page {pid} exists", status=409)
            folder = self.root / "pages" / pid
            check_page(folder, files, image)
            write_atomic(folder / formats.IMAGE_NAME, image)
            for name, obj in files.items():
                write_atomic(folder / name, encode(obj))
            info = self.info()
            info["pages"].append({"id": pid, "state": "read", "stale": stale_of(files)})
            info["pages"].sort(key=lambda p: p["id"])
            write_atomic(self.root / "project.json", encode(info))

    def commit(
        self,
        pid: str,
        call: str,
        files: dict[str, object | None],
        state: str | None = None,
        stale: list[str] | None = None,
        person: tuple[str, ...] = (),
    ) -> dict | None:
        """Apply one edit of page `pid`: `files` maps file names of the page folder to their
        new content (None: remove the file); the changes of the files in `person` (what the
        person sent) are logged with their objects, the others by id only. Stage files are
        validated together with the page's other files first; nothing is written when a
        problem is found. Returns the edit's entry, or None when nothing changed."""
        with self.lock:
            folder = self.folder(pid)
            old = {n: (folder / n).read_bytes() if (folder / n).exists() else None for n in files}
            new = {n: None if obj is None else encode(obj) for n, obj in files.items()}
            info = self.info()
            entry_page = next(p for p in info["pages"] if p["id"] == pid)
            before_page = dict(entry_page)
            if state is not None:
                entry_page["state"] = state
            elif any(old[n] != new[n] for n in files):
                entry_page["state"] = "edited"
            if stale is not None:
                entry_page["stale"] = stale
            changed = [n for n in files if old[n] != new[n]]
            if not changed and entry_page == before_page:
                return None
            check_page(
                folder,
                {n: files[n] for n in changed if files[n] is not None},
                removed=[n for n in changed if files[n] is None],
            )
            log = self.edits()
            number = 1 + max((int(e["id"][1:]) for e in log["edits"]), default=0)
            eid = f"e{number}"
            changes = []
            for n in changed:
                if n in DIFFED:
                    a = None if old[n] is None else formats.loads(old[n].decode("utf-8"))
                    changes += object_changes(n, a, files[n], detail=n in person)
            entry = {
                "id": eid,
                "time": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
                "page": pid,
                "call": call,
                "files": changed,
                "state": [before_page["state"], entry_page["state"]],
                "changes": changes,
            }
            snap = self.root / "history" / eid
            if snap.exists():
                shutil.rmtree(snap)
            absent = [n for n in changed if old[n] is None]
            for n in changed:
                if old[n] is not None:
                    write_atomic(snap / n, old[n])
            write_atomic(snap / "project.json", (self.root / "project.json").read_bytes())
            write_atomic(snap / "absent.json", encode(absent))
            log["edits"].append(entry)
            write_atomic(self.root / "edits.json", encode(log))
            for n in changed:
                if new[n] is None:
                    (folder / n).unlink()
                else:
                    write_atomic(folder / n, new[n])
            write_atomic(self.root / "project.json", encode(info))
            return entry

    def undo(self) -> dict:
        """Undo the last edit; returns its entry."""
        with self.lock:
            log = self.edits()
            if not log["edits"]:
                raise ProjectError("nothing to undo", status=409)
            entry = log["edits"][-1]
            snap = self.root / "history" / entry["id"]
            folder = self.root / "pages" / entry["page"]
            absent = formats.load(snap / "absent.json")
            for n in entry["files"]:
                if n in absent:
                    (folder / n).unlink(missing_ok=True)
                else:
                    write_atomic(folder / n, (snap / n).read_bytes())
            write_atomic(self.root / "project.json", (snap / "project.json").read_bytes())
            log["edits"].pop()
            write_atomic(self.root / "edits.json", encode(log))
            shutil.rmtree(snap)
            return entry

    def write_score(self, score: dict) -> None:
        with self.lock:
            write_atomic(self.root / "score.json", encode(score))


def stale_of(files: dict) -> list[str]:
    return [s for s in ("events", "flags") if f"{s}.json" not in files]


def structure_project(info, log) -> list[str]:
    p = []
    if (
        not isinstance(info, dict)
        or info.get("format") != PROJECT
        or info.get("version") != VERSION
    ):
        p.append("project.json: not a scorista-project file of version 1")
    elif not all(isinstance(x, dict) and x.get("state") in STATES for x in info.get("pages", [])):
        p.append("project.json: a page without a valid state")
    if not isinstance(log, dict) or log.get("format") != EDITS or log.get("version") != VERSION:
        p.append("edits.json: not a scorista-edits file of version 1")
    return p


def check_page(
    folder: Path, files: dict[str, object], image: bytes | None = None, removed: tuple | list = ()
) -> None:
    """Validate a page folder as it would be with `files` written (and `removed` gone):
    each stage file on its own and against the others. Raises ProjectError."""
    with tempfile.TemporaryDirectory(dir=folder.parent.parent if folder.exists() else None) as d:
        tmp = Path(d)
        if folder.exists():
            for f in folder.iterdir():
                if f.name in JSON_FILES or f.name == formats.IMAGE_NAME:
                    if f.name not in removed:
                        os.link(
                            f, tmp / f.name
                        ) if f.name == formats.IMAGE_NAME else shutil.copyfile(f, tmp / f.name)
        if image is not None:
            (tmp / formats.IMAGE_NAME).write_bytes(image)
        for name, obj in files.items():
            (tmp / name).write_bytes(encode(obj))
        problems = formats.validate_page_set(tmp)
        if problems:
            raise ProjectError("the page would not be valid; nothing was changed", problems)


def flag_count(flags) -> int | None:
    if flags is None:
        return None
    return len(flags["flags"])


def as_json(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")
