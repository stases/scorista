"""The project folder: transactions that survive a crash, undo that touches only its page,
and files that stay inside the folder."""

from __future__ import annotations

import json
import shutil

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
    svc = Service(Project(root), kit.NoModels(), fake=True)
    with pytest.raises(ProjectError) as e:
        svc.stage("0001", "layout")
    assert "outside" in str(e.value)
