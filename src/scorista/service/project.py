"""A project folder: one document, one sub-folder per page in the stage file formats, the log
of the person's edits and the pages' states (docs/formats.md, section 18).

    <project>/
      project.json          title; per page its folder, state and what the service keeps
                            about the person's work on it
      edits.json            every edit with what it replaced, and the undone edits (for redo)
      history/<edit id>/    the bytes of the files an edit changed: before/ and after/
      score.json            the score of the document, written when MusicXML is asked for and
                            removed by every later edit, undo or redo
      pages/0001/           page.png, page.json, layout.json, symbols.json, and once assembly
                            has run events.json and flags.json

Every change of the folder is one transaction: the new bytes of every file it writes (and
the folders it moves in) are first written to `.journal/` with a manifest, then applied, then
the journal is removed. A project opened with a journal left behind by a crash applies it
again before anything else (all files of the transaction, or none when the manifest was not
complete), so the files never mix two states.

After the manifest is applied the journal is renamed to `.journal-done` in one step and only
then deleted, so a journal with a manifest always holds all its files. Files are written
through temporary files named `.<name>.tmp-<random>`, which an opening removes when a crash left
them behind, as it removes `.staging/`, `.trash/` and `.scratch/` (validation copies).

A project whose folder does not exist yet is made on first use: it reads as an empty document
and its folder and files are written by the first change (adding pages, or `ensure`).

One process at a time may hold a project: a project takes an exclusive lock on `.lock` in its
folder (`flock`, released by the system when the process ends, also when it is killed) before
it recovers or changes anything, and another process opening it gets `Locked`. Inside one
process the lock is shared by every `Project` of that folder, and only the first one recovers.
A project folder holding a symbolic link anywhere is refused: nothing is read, written or
deleted through a link.
"""

from __future__ import annotations

import contextlib
import datetime
import fcntl
import os
import re
import shutil
import tempfile
import threading
import weakref
from pathlib import Path

from scorista import formats
from scorista.formats.schema import SCHEMAS, VERSION, versions

PROJECT = "scorista-project"
EDITS = "scorista-edits"
STATES = ("read", "edited", "accepted", "no_music", "not_read")
UNREAD = ("no_music", "not_read")  # pages kept with their image but without a reading
PAGE_FILES = ("page.json", "layout.json", "symbols.json", "text.json", "events.json", "flags.json")
DIFFED = ("layout.json", "symbols.json", "events.json", "text.json")
PAGE_ID = re.compile(r"\d{4}")
EDIT_ID = re.compile(r"e\d+")
# what project.json keeps per page besides its id and state (docs/formats.md, section 18)
PAGE_FIELDS = {
    "stale": list,  # stages out of date: "events", "flags"
    "stale_staves": list,  # staves moved but not read again
    "right": list,  # cells the person marked as right
    "person_cells": list,  # cells whose events the person edited
    "suppressed": list,  # model marks the person deleted or moved: {staff, cls, box}
}


class ProjectError(ValueError):
    """A request the project cannot apply; nothing was changed."""

    def __init__(self, message: str, problems: list[str] | None = None, status: int = 400):
        super().__init__(message)
        self.problems = problems or []
        self.status = status


class Locked(ProjectError):
    """A folder that another process holds."""

    def __init__(self, folder: Path):
        super().__init__(f"{folder} is in use by another Scorista engine", status=409)


LOCK_NAME = ".lock"
_held: dict[Path, list] = {}  # folder -> [file descriptor, holders] of this process
_held_lock = threading.Lock()


def hold(folder: Path) -> None:
    """Take the exclusive lock on `folder` (made when missing) for this process, or raise
    `Locked`; held until `release` was called as often as `hold`, or the process ends."""
    folder = Path(folder)
    with _held_lock:
        if folder in _held:
            _held[folder][1] += 1
            return
        folder.mkdir(parents=True, exist_ok=True)
        fd = os.open(folder / LOCK_NAME, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            raise Locked(folder) from None
        _held[folder] = [fd, 1]


def release(folder: Path, remove: bool = False) -> None:
    """Give one hold of `folder` back; `remove` deletes the lock file with the last one."""
    with _held_lock:
        entry = _held.get(Path(folder))
        if entry is None:
            return
        entry[1] -= 1
        if entry[1] == 0:
            if remove:
                (Path(folder) / LOCK_NAME).unlink(missing_ok=True)
            os.close(entry[0])
            del _held[Path(folder)]


def links_in(folder: Path) -> list[str]:
    """Symbolic links anywhere in `folder`, by their path in it."""
    found = []
    for top, dirs, files in os.walk(folder):
        for name in dirs + files:
            if os.path.islink(os.path.join(top, name)):
                found.append(os.path.relpath(os.path.join(top, name), folder))
    return found


def _umask() -> int:
    mask = os.umask(0)
    os.umask(mask)
    return mask


FILE_MODE = 0o666 & ~_umask()  # as a plain open() would create it


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


TEMP_MARK = ".tmp-"  # in the names of write_atomic's temporary files


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}{TEMP_MARK}", dir=path.parent)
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
    _fsync_dir(path.parent)


def effective_path(folder: Path, name: str) -> Path:
    """The correcting editor's stage when present, otherwise the chain's reading."""
    if name not in PAGE_FILES:
        raise ProjectError(f"Unknown page file {name!r}", status=404)
    edited = folder / "edited" / name
    return edited if edited.is_file() else folder / name


def encode(obj) -> bytes:
    return formats.dumps(obj).encode("utf-8")


def structure(obj, fmt: str, name: str) -> list[str]:
    """Format, version and field table of one file the editor sent."""
    if not isinstance(obj, dict):
        return [f"{name}: expected a JSON object"]
    if obj.get("format") != fmt:
        return [f"{name}: format {obj.get('format')!r}, expected {fmt!r}"]
    if obj.get("version") not in versions(fmt) or isinstance(obj.get("version"), bool):
        known = " or ".join(map(str, versions(fmt)))
        return [f"{name}: version {obj.get('version')!r} is not {known}"]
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


def new_page_entry(pid: str, stale: list[str], state: str = "read", reason: str | None = None):
    """A page's entry in project.json; a page in an UNREAD state says why in `reason`."""
    entry = {"id": pid, "state": state, **{k: [] for k in PAGE_FIELDS}, "stale": stale}
    if reason is not None:
        entry["reason"] = reason
    return entry


class Project:
    def __init__(self, root: str | Path, title: str | None = None, lock=None):
        """The project in folder `root`; `lock` is shared by the projects one service opens
        in turn. A folder that does not exist is made on first use."""
        self.root = Path(root).resolve()
        self.title = title or self.root.name
        self.lock = lock or threading.RLock()
        self._holding = False
        self.generation = 0
        if not self.root.exists():
            return
        first = self._hold()
        try:
            links = links_in(self.root)
            if links:
                raise ProjectError(f"{self.root} holds symbolic links; it is not opened", links)
            if first:
                self._recover()
            self.ensure()
            problems = check_project(self.info(), self.edits())
            if problems:
                raise ProjectError(f"{self.root}: not a project folder", problems)
            if (self.root / "corrections.json").is_file():
                from scorista.edits.operations import validate_log

                validate_log(self.corrections())
            if first:
                self._clean_history()
        except BaseException:
            self.close()
            raise

    def _hold(self) -> bool:
        """Hold the folder's lock (making the folder); whether this was its first holder in
        this process (which then recovers it)."""
        if self._holding:
            return False
        first = self.root not in _held
        hold(self.root)
        self._holding = True
        self._finalizer = weakref.finalize(self, release, self.root)
        return first

    def close(self) -> None:
        """Give the folder's lock back (the process's last holder releases it)."""
        if self._holding:
            self._finalizer()
            self._holding = False

    def ensure(self) -> None:
        """Write the folder and the project's files where they are missing."""
        with self.lock:
            self._transaction({})

    def _defaults(self) -> dict[str, dict]:
        return {
            "project.json": {
                "format": PROJECT,
                "version": VERSION,
                "title": self.title,
                "pages": [],
            },
            "edits.json": {"format": EDITS, "version": VERSION, "edits": [], "undone": []},
        }

    # ---- paths and transactions
    def path(self, rel: str) -> Path:
        """The path of a file of the project; refuses one that leaves the folder."""
        p = (self.root / rel).resolve()
        if not p.is_relative_to(self.root):
            raise ProjectError(f"{rel} lies outside the project folder", status=500)
        return p

    def _transaction(self, writes: dict[str, bytes | None], moves=()) -> None:
        """Write (None: remove) the files `writes` maps by their path in the project and move
        the folders `moves` lists, all or none (see the module's docstring). The project's
        own files are written with it where they are missing."""
        self._hold()
        missing = {
            n: encode(d) for n, d in self._defaults().items() if not (self.root / n).exists()
        }
        writes = {**missing, **writes}
        if (
            "project.json" in writes
            and "corrections.json" not in writes
            and (self.root / "corrections.json").is_file()
        ):
            log = self.corrections()
            log["revision"] += 1
            writes["corrections.json"] = encode(log)
        if not writes and not moves:
            return
        journal = self.root / ".journal"
        if journal.exists():
            shutil.rmtree(journal)
        journal.mkdir()
        manifest = {"writes": [], "moves": [[s, d] for s, d in moves]}
        for k, (rel, data) in enumerate(writes.items()):
            self.path(rel)
            name = None
            if data is not None:
                name = f"f{k}"
                write_atomic(journal / name, data)
            manifest["writes"].append([rel, name])
        for s, d in moves:
            if not self.path(s).is_dir() or self.path(d).exists():
                shutil.rmtree(journal)
                raise ProjectError(f"cannot move {s} to {d}: no source, or the target exists")
        write_atomic(journal / "manifest.json", encode(manifest))
        _fsync_dir(self.root)
        self._apply(journal)
        if moves or writes.keys() - {"score.json"}:
            self.generation += 1

    def _apply(self, journal: Path) -> None:
        """Apply a journal (again, after a crash: each step can be repeated), then retire it:
        renamed in one step, then deleted."""
        manifest = formats.load(journal / "manifest.json")
        for src, dst in manifest["moves"]:
            s, d = self.path(src), self.path(dst)
            if s.exists() and not d.exists():
                d.parent.mkdir(parents=True, exist_ok=True)
                os.replace(s, d)
                _fsync_dir(d.parent)
            elif not d.exists():  # neither side: the folder was lost, say so
                raise ProjectError(f"{self.root}: {src} and {dst} are both missing", status=500)
        for rel, name in manifest["writes"]:
            target = self.path(rel)
            if name is None:
                target.unlink(missing_ok=True)
                parent = target.parent
                if parent.is_dir():
                    _fsync_dir(parent)
                    if parent.name == "edited" and not any(parent.iterdir()):
                        parent.rmdir()
                        _fsync_dir(parent.parent)
            else:
                new_folder = not target.parent.is_dir()
                write_atomic(target, (journal / name).read_bytes())
                if new_folder:
                    _fsync_dir(target.parent.parent)
        done = self.root / ".journal-done"
        if done.exists():
            shutil.rmtree(done)
        os.replace(journal, done)
        _fsync_dir(self.root)
        shutil.rmtree(done)

    def _recover(self) -> None:
        journal = self.root / ".journal"
        if (journal / "manifest.json").exists():
            self._apply(journal)
        elif journal.exists():
            shutil.rmtree(journal)  # the crash came before the manifest: nothing was applied
        for left in (".journal-done", ".staging", ".trash", ".scratch"):
            if (self.root / left).exists():
                shutil.rmtree(self.root / left)
        for top, _, files in os.walk(self.root):
            for name in files:
                if name.startswith(".") and TEMP_MARK in name:
                    os.unlink(os.path.join(top, name))

    def scratch(self) -> Path:
        """A folder for validation copies, inside the project (removed when it is opened)."""
        return self.path(".scratch")

    def _clean_history(self) -> None:
        """Remove history folders no edit refers to (a transaction cut short)."""
        log = self.edits()
        keep = {e["id"] for e in log["edits"] + log["undone"]}
        history = self.root / "history"
        if history.is_dir():
            for d in history.iterdir():
                if d.name not in keep:
                    shutil.rmtree(d) if d.is_dir() and not d.is_symlink() else d.unlink()

    # ---- reading
    def info(self) -> dict:
        path = self.root / "project.json"
        return formats.load(path) if path.exists() else self._defaults()["project.json"]

    def edits(self) -> dict:
        path = self.root / "edits.json"
        return formats.load(path) if path.exists() else self._defaults()["edits.json"]

    def corrections(self) -> dict:
        path = self.root / "corrections.json"
        if path.is_file():
            return formats.load(path)
        return {
            "format": "scorista-corrections",
            "version": 1,
            "revision": 0,
            "settings": {"instrument_rows": "ask"},
            "transactions": [],
            "undone": [],
            "receipts": [],
            "cursor": None,
        }

    def effective_file(self, pid: str, name: str):
        path = effective_path(self.folder(pid), name)
        return formats.load(path) if path.is_file() else None

    def save_corrections(self, log, changes, invalidate=True):
        """One journal for the log and all changed effective files. None removes a file."""
        writes = {"corrections.json": encode(log)}
        pages = {}
        for (pid, stage), obj in changes.items():
            name = f"{stage}.json"
            pages.setdefault(pid, {})[name] = obj
            writes[f"pages/{pid}/edited/{name}"] = None if obj is None else encode(obj)
        for pid, pending in pages.items():
            folder = self.folder(pid)
            # A removed overlay exposes its original. All other overlays still
            # participate in the same page, including ones from earlier commands.
            files = {k: v for k, v in pending.items() if v is not None}
            paths = {k: effective_path(folder, k) for k in PAGE_FILES if k not in pending}
            check_page(folder, files, scratch=self.scratch(), paths=paths)
        if invalidate and (self.root / "score.json").is_file():
            writes["score.json"] = None
        self._transaction(writes)

    def pages(self) -> list[dict]:
        return self.info()["pages"]

    def page(self, pid: str) -> dict:
        for p in self.pages():
            if p["id"] == pid:
                return p
        raise ProjectError(f"no page {pid!r}", status=404)

    def folder(self, pid: str) -> Path:
        self.page(pid)
        return self.path(f"pages/{pid}")

    def file(self, pid: str, name: str) -> dict | None:
        if name not in PAGE_FILES:
            raise ProjectError(f"no file {name!r}", status=404)
        path = self.path(f"pages/{pid}/{name}")
        self.page(pid)
        return formats.load(path) if path.exists() else None

    def next_ids(self, n: int) -> list[str]:
        have = [int(p["id"]) for p in self.pages()]
        from scorista.edits.operations import pages_of

        log = self.corrections()
        have.extend(
            int(pid)
            for tx in log["transactions"] + log["undone"]
            for op in tx["ops"]
            for pid in pages_of(op)
        )
        start = max(have, default=0) + 1
        if start + n - 1 > 9999:
            raise ProjectError("a project holds at most 9999 pages")
        return [f"{k:04d}" for k in range(start, start + n)]

    # ---- new pages
    def staging(self, job: str) -> Path:
        return self.path(f".staging/{job}")

    def stage_page(self, job: str, pid: str, files: dict[str, dict], image: bytes) -> None:
        """Write a new page into the job's staging folder, validated; `add_pages` publishes."""
        self._hold()
        folder = self.staging(job) / pid
        check_page(folder, files, image, scratch=self.scratch())
        folder.mkdir(parents=True, exist_ok=True)
        (folder / formats.IMAGE_NAME).write_bytes(image)
        for name, obj in files.items():
            (folder / name).write_bytes(encode(obj))

    def add_pages(self, job: str, entries: list[dict]) -> None:
        """Publish the staged pages of a job together, after the pages there are (not an edit:
        it cannot be undone)."""
        with self.lock:
            info = self.info()
            have = {p["id"] for p in info["pages"]}
            if any(e["id"] in have for e in entries):
                raise ProjectError("a staged page exists already", status=409)
            info["pages"] = info["pages"] + entries
            moves = [(f".staging/{job}/{e['id']}", f"pages/{e['id']}") for e in entries]
            self._transaction({"project.json": encode(info), "score.json": None}, moves)
            self.discard(job)

    def discard(self, job: str) -> None:
        """Remove a job's staging folder; a folder made only for it goes too."""
        shutil.rmtree(self.staging(job), ignore_errors=True)
        with contextlib.suppress(OSError):  # empty when no other job stages pages
            self.path(".staging").rmdir()
        if not (self.root / "project.json").exists() and self._holding:
            self.close()
            if self.root not in _held:
                shutil.rmtree(self.root / ".scratch", ignore_errors=True)
                (self.root / LOCK_NAME).unlink(missing_ok=True)
                with contextlib.suppress(OSError):
                    self.root.rmdir()

    def delete_page(self, pid: str) -> None:
        """Remove a page with its edits (from the log, undone ones too, and their history).
        Not an edit: it cannot be undone. Edits of other pages stay as they are, since an edit
        writes only its own page's files and entry."""
        with self.lock:
            self.page(pid)
            info, log = self.info(), self.edits()
            dropped = [e["id"] for e in log["edits"] + log["undone"] if e["page"] == pid]
            info["pages"] = [p for p in info["pages"] if p["id"] != pid]
            for side in ("edits", "undone"):
                log[side] = [e for e in log[side] if e["page"] != pid]
            self._transaction(
                {"project.json": encode(info), "edits.json": encode(log), "score.json": None},
                [(f"pages/{pid}", f".trash/{pid}")],
            )
            shutil.rmtree(self.path(".trash"), ignore_errors=True)
            for eid in dropped:
                shutil.rmtree(self.path(f"history/{eid}"), ignore_errors=True)

    def set_order(self, ids: list[str]) -> None:
        """Put the pages in the order `ids` (every page id once): the order of the document
        and of its MusicXML. Not an edit: it cannot be undone."""
        with self.lock:
            info = self.info()
            by_id = {p["id"]: p for p in info["pages"]}
            if len(ids) != len(by_id) or set(ids) != set(by_id):
                raise ProjectError(f"the order names every page once: {sorted(by_id)}")
            info["pages"] = [by_id[i] for i in ids]
            self._transaction({"project.json": encode(info), "score.json": None})

    # ---- edits
    def commit(
        self,
        pid: str,
        call: str,
        files: dict[str, object | None],
        page: dict | None = None,
        person: tuple[str, ...] = (),
    ) -> dict | None:
        """Apply one edit of page `pid`: `files` maps file names of the page folder to their
        new content (None: remove the file); `page` gives fields of the page's entry in
        project.json to change. The page's state becomes "edited" when a file changes, unless
        `page` sets it. The changes of the files in `person` (what the person sent) are logged
        with their objects, the others by id only. Stage files are validated together with the
        page's other files first; nothing is written when a problem is found. Returns the
        edit's entry, or None when nothing changed."""
        with self.lock:
            folder = self.folder(pid)
            old = {n: _read(folder / n) for n in files}
            new = {n: None if obj is None else encode(obj) for n, obj in files.items()}
            changed = [n for n in files if old[n] != new[n]]
            info = self.info()
            entry_page = next(p for p in info["pages"] if p["id"] == pid)
            before_page = dict(entry_page)
            entry_page.update(page or {})
            if changed and "state" not in (page or {}):
                entry_page["state"] = "edited"
            if not changed and entry_page == before_page:
                return None
            check_page(
                folder,
                {n: files[n] for n in changed if files[n] is not None},
                removed=[n for n in changed if files[n] is None],
                scratch=self.scratch(),
            )
            log = self.edits()
            number = 1 + max((int(e["id"][1:]) for e in log["edits"] + log["undone"]), default=0)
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
                "entry": [before_page, dict(entry_page)],
                "changes": changes,
            }
            writes: dict[str, bytes | None] = {}
            for n in changed:
                for side, data in (("before", old[n]), ("after", new[n])):
                    if data is not None:
                        writes[f"history/{eid}/{side}/{n}"] = data
                writes[f"pages/{pid}/{n}"] = new[n]
            dropped = log["undone"]  # a new edit drops the edits that could have been redone
            log["undone"] = []
            log["edits"].append(entry)
            writes["edits.json"] = encode(log)
            writes["project.json"] = encode(info)
            writes["score.json"] = None
            self._transaction(writes)
            for e in dropped:
                shutil.rmtree(self.path(f"history/{e['id']}"), ignore_errors=True)
            return entry

    def _swap(self, entry: dict, side: str) -> dict[str, bytes | None]:
        """Writes that put the edited page's files and entry as they were `side` the edit."""
        writes: dict[str, bytes | None] = {}
        for n in entry["files"]:
            snap = self.path(f"history/{entry['id']}/{side}/{n}")
            writes[f"pages/{entry['page']}/{n}"] = snap.read_bytes() if snap.exists() else None
        info = self.info()
        info["pages"] = [
            entry["entry"][0 if side == "before" else 1] if p["id"] == entry["page"] else p
            for p in info["pages"]
        ]
        writes["project.json"] = encode(info)
        writes["score.json"] = None
        return writes

    def undo(self, expected: str | None = None) -> dict:
        """Undo the last edit (it can be redone); `expected` names it, or 409."""
        with self.lock:
            log = self.edits()
            if not log["edits"]:
                raise ProjectError("nothing to undo", status=409)
            entry = log["edits"][-1]
            if expected is not None and expected != entry["id"]:
                raise ProjectError(f"the last edit is {entry['id']}, not {expected}", status=409)
            writes = self._swap(entry, "before")
            log["edits"].pop()
            log["undone"].append(entry)
            writes["edits.json"] = encode(log)
            self._transaction(writes)
            return entry

    def redo(self, expected: str | None = None) -> dict:
        """Apply again the edit undone last; `expected` names it, or 409."""
        with self.lock:
            log = self.edits()
            if not log["undone"]:
                raise ProjectError("nothing to redo", status=409)
            entry = log["undone"][-1]
            if expected is not None and expected != entry["id"]:
                raise ProjectError(f"the next redo is {entry['id']}, not {expected}", status=409)
            writes = self._swap(entry, "after")
            log["undone"].pop()
            log["edits"].append(entry)
            writes["edits.json"] = encode(log)
            self._transaction(writes)
            return entry

    def write_score(self, score: dict) -> None:
        with self.lock:
            self._transaction({"score.json": encode(score)})


def _read(path: Path) -> bytes | None:
    return path.read_bytes() if path.exists() else None


def check_project(info, log) -> list[str]:
    """What is wrong with project.json and edits.json (ids, files, fields)."""
    p = []
    if (
        not isinstance(info, dict)
        or info.get("format") != PROJECT
        or info.get("version") != VERSION
    ):
        return ["project.json: not a scorista-project file of version 1"]
    for x in info.get("pages", []):
        if (
            not isinstance(x, dict)
            or not PAGE_ID.fullmatch(str(x.get("id")))
            or x.get("state") not in STATES
            or any(not isinstance(x.get(k), t) for k, t in PAGE_FIELDS.items())
            or not isinstance(x.get("reason", ""), str)
        ):
            p.append(f"project.json: page entry {x!r} is not valid")
    if not isinstance(log, dict) or log.get("format") != EDITS or log.get("version") != VERSION:
        return [*p, "edits.json: not a scorista-edits file of version 1"]
    for e in log.get("edits", []) + log.get("undone", []):
        if (
            not EDIT_ID.fullmatch(str(e.get("id")))
            or not PAGE_ID.fullmatch(str(e.get("page")))
            or any(n not in PAGE_FILES for n in e.get("files", []))
        ):
            p.append(f"edits.json: edit {e.get('id')!r} is not valid")
    return p


def check_page(
    folder: Path,
    files: dict[str, object],
    image: bytes | None = None,
    removed: tuple | list = (),
    scratch: Path | None = None,
    paths: dict[str, Path] | None = None,
) -> None:
    """Validate a page folder as it would be with `files` written (and `removed` gone):
    each stage file on its own and against the others. Raises ProjectError. The copies go
    into a folder in `scratch` (the project's, so that nothing of a page is left outside it),
    the files that stay as hard links."""
    if scratch is not None:
        scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch) as d:
        tmp = Path(d)
        if folder.exists():
            for name in (*PAGE_FILES, formats.IMAGE_NAME):
                f = (paths or {}).get(name, folder / name)
                if f.exists() and name not in removed and name not in files:
                    try:
                        os.link(f, tmp / name)
                    except OSError:  # another file system, or no hard links
                        shutil.copyfile(f, tmp / name)
        if image is not None:
            (tmp / formats.IMAGE_NAME).write_bytes(image)
        for name, obj in files.items():
            (tmp / name).write_bytes(encode(obj))
        problems = formats.validate_page_set(tmp)
        if problems:
            raise ProjectError("the page would not be valid; nothing was changed", problems)


def flag_count(flags) -> int | None:
    return None if flags is None else len(flags["flags"])
