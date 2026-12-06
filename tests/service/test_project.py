"""The project folder: transactions that survive a crash, undo that touches only its page,
files that stay inside the folder, and a kill at any step of adding pages."""

from __future__ import annotations

import json
import os
import shutil
import signal
from pathlib import Path

import pytest

from scorista import formats
from scorista.service import project as project_module
from scorista.service.app import Service
from scorista.service.fake import init_fake_project
from scorista.service.project import Project, ProjectError


def moved_barline(service: Service) -> dict:
    lay = service.stage("0001", "layout")
    for c in lay["systems"][0]["barlines"][1]["crossings"]:
        c["x"] = round(c["x"] - 60, 2)
    return lay


def test_a_crash_inside_an_edit_leaves_all_or_nothing(tmp_path, monkeypatch, kit):
    clean = init_fake_project(tmp_path / "a")
    shutil.copytree(tmp_path / "a", tmp_path / "b")
    shutil.copytree(tmp_path / "a", tmp_path / "c")
    before = kit.tree(tmp_path / "a", skip=())

    # the reference: the same edit without a crash
    ref = Service(Project(tmp_path / "c"), kit.NoModels(), fake=True)
    ref.put_layout("0001", moved_barline(ref))
    want = kit.tree(tmp_path / "c")

    # killed after the first file of the transaction was written
    def crash(self, journal):
        rel, name = formats.load(journal / "manifest.json")["writes"][0]
        project_module.write_atomic(self.path(rel), (journal / name).read_bytes())
        raise KeyboardInterrupt

    svc = Service(clean, kit.NoModels(), fake=True)
    lay = moved_barline(svc)
    monkeypatch.setattr(Project, "_apply", crash)
    with pytest.raises(KeyboardInterrupt):
        svc.put_layout("0001", lay)
    monkeypatch.undo()
    clean.close()  # as the process that crashed would have ended
    reopened = Project(tmp_path / "a")  # recovery runs before anything is served
    assert kit.tree(tmp_path / "a") == want
    assert [e["call"] for e in reopened.edits()["edits"]] == ["PUT /pages/0001/layout"]
    assert reopened.page("0001")["state"] == "edited"
    assert formats.validate_page_set(tmp_path / "a" / "pages" / "0001") == []

    # killed while the journal was written, before its manifest: nothing happened
    svc = Service(Project(tmp_path / "b"), kit.NoModels(), fake=True)
    real = project_module.write_atomic

    def die_on_manifest(path, data):
        if path.name == "manifest.json":
            raise KeyboardInterrupt
        real(path, data)

    monkeypatch.setattr(project_module, "write_atomic", die_on_manifest)
    with pytest.raises(KeyboardInterrupt):
        svc.put_layout("0001", moved_barline(svc))
    monkeypatch.undo()
    svc.project.close()
    Project(tmp_path / "b")
    assert kit.tree(tmp_path / "b", skip=()) == before


def test_undo_restores_only_the_edited_page(tmp_path, kit):
    project = init_fake_project(tmp_path / "p")
    svc = Service(project, kit.NoModels(), fake=True)
    svc.accept("0001")
    files = {
        n: formats.load(tmp_path / "p" / "pages" / "0001" / n)
        for n in ("page.json", "layout.json", "symbols.json", "text.json", "events.json")
    }
    image = (tmp_path / "p" / "pages" / "0001" / "page.png").read_bytes()
    project.stage_page("later", "0002", files, image)
    project.add_pages("later", [project_module.new_page_entry("0002", ["flags"])])
    svc.undo()
    assert [p["id"] for p in project.pages()] == ["0001", "0002"]
    assert project.page("0001")["state"] == "read"


def test_files_stay_inside_the_project(tmp_path, kit):
    root = tmp_path / "p"
    init_fake_project(root)
    info = json.loads((root / "project.json").read_text())
    info["pages"][0]["id"] = "../../x"
    bad = tmp_path / "bad"
    shutil.copytree(root, bad)
    (bad / "project.json").write_text(json.dumps(info))
    with pytest.raises(ProjectError):
        Project(bad)

    outside = tmp_path / "outside"
    shutil.copytree(root / "pages" / "0001", outside)
    shutil.rmtree(root / "pages" / "0001")
    (root / "pages" / "0001").symlink_to(outside)
    with pytest.raises(ProjectError) as e:  # nothing is opened through a link
        Project(root)
    assert "symbolic links" in str(e.value) and e.value.problems == ["pages/0001"]


def _import_three_pages(where: Path, cutoff: int, channel: int) -> None:
    """In a child process: add three pages to the project in `where`, counting every change of
    the file system on `channel`, and kill this process with SIGKILL at change `cutoff`."""
    import contextlib
    import tempfile
    from unittest.mock import patch

    stream = os.fdopen(channel, "w", buffering=1)
    count = 0

    def watched(original):
        def call(*args, **kwargs):
            nonlocal count
            result = original(*args, **kwargs)
            count += 1
            stream.write(f"{count}\n")
            if count == cutoff:
                os.kill(os.getpid(), signal.SIGKILL)
            return result

        return call

    seed = where / "pages" / "0001"
    files = {p.name: formats.load(p) for p in seed.glob("*.json")}
    image = (seed / "page.png").read_bytes()
    with contextlib.ExitStack() as stack:
        for owner, name in [
            (os, "mkdir"),
            (os, "replace"),
            (os, "fsync"),
            (os, "rmdir"),
            (os, "unlink"),
            (os, "link"),
            (Path, "write_bytes"),
            (tempfile, "mkstemp"),
        ]:
            stack.enter_context(patch.object(owner, name, watched(getattr(owner, name))))
        project = Project(where)
        entries = []
        for n in (2, 3, 4):
            pid = f"{n:04d}"
            page = {name: dict(obj) for name, obj in files.items()}
            page["page.json"]["id"] = f"trio/{pid}"
            for obj in page.values():
                if "page" in obj:
                    obj["page"] = f"trio/{pid}"
            project.stage_page("job", pid, page, image)
            entries.append(project_module.new_page_entry(pid, []))
        project.add_pages("job", entries)


def test_a_kill_at_any_step_of_an_import_leaves_the_old_or_the_new_project(tmp_path):
    """SIGKILL after each change of the file system while three pages are added: opening the
    project again gives exactly the folder before or exactly the folder after, nothing else
    (no lost journal file, no temporary file)."""
    seed = tmp_path / "seed"
    init_fake_project(seed)

    def tree(root):
        return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}

    def run(cutoff):
        where = tmp_path / "case"
        shutil.copytree(seed, where)
        read, write = os.pipe()
        child = os.fork()
        if child == 0:
            os.close(read)
            code = 0
            try:
                _import_three_pages(where, cutoff, write)
            except BaseException:
                code = 1
            os._exit(code)
        os.close(write)
        with os.fdopen(read) as stream:
            steps = len(stream.read().splitlines())
        _, status = os.waitpid(child, 0)
        reopened = Project(where)
        pages = [p["id"] for p in reopened.pages()]
        result = tree(where)
        reopened.close()
        shutil.rmtree(where)
        return steps, status, pages, result

    steps, status, pages, after = run(0)
    assert os.waitstatus_to_exitcode(status) == 0 and pages == ["0001", "0002", "0003", "0004"]
    before = tree(seed)
    outcomes = {"old": 0, "new": 0}
    for cutoff in range(1, steps + 1):
        _, status, pages, result = run(cutoff)
        assert os.waitstatus_to_exitcode(status) == -signal.SIGKILL
        assert result in (before, after), (cutoff, sorted(set(result) ^ set(before)))
        outcomes["old" if result == before else "new"] += 1
    assert outcomes["old"] and outcomes["new"]


def test_a_kill_while_the_journal_is_deleted_keeps_the_project_readable(tmp_path, monkeypatch, kit):
    """The review's case: a payload of the journal deleted, its manifest not yet, then the
    process killed. The journal is renamed before it is deleted, so the opening that follows
    finds no half journal (which file a file system deletes first is not fixed)."""
    root = tmp_path / "p"
    project = init_fake_project(root)
    svc = Service(project, kit.NoModels(), fake=True)
    real = shutil.rmtree

    def killed(path, *args, **kwargs):
        path = Path(path)
        if path.name.startswith(".journal") and (path / "f0").exists():
            (path / "f0").unlink()
            raise KeyboardInterrupt
        return real(path, *args, **kwargs)

    monkeypatch.setattr(shutil, "rmtree", killed)
    with pytest.raises(KeyboardInterrupt):
        svc.accept("0001")
    monkeypatch.undo()
    project.close()
    reopened = Project(root)
    assert reopened.page("0001")["state"] == "accepted"
    assert not [p.name for p in root.iterdir() if p.name.startswith(".journal")]
