"""What the review of the engine found, each as a test: the token on every route, project
names and folders kept inside the root, a damaged project that is not served, cancelling
while a job publishes, uploads judged by their content, sizes before decoding, 16-bit scans,
large uploads one at a time, nothing of a document in the log or outside the project."""

from __future__ import annotations

import io
import json
import logging
import re
import threading
import unicodedata
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from scorista.pipeline import source
from scorista.service import project as project_module
from scorista.service import server as server_module
from scorista.service.app import Service
from scorista.service.fake import FIXTURE, FakeModels, init_fake_project
from scorista.service.project import Project, ProjectError
from scorista.service.server import Handler

PAGE = FIXTURE / "pages" / "0001" / "page.png"
TOKEN = "route-token-0123456789"


def png(size=(24, 24)) -> bytes:
    buf = io.BytesIO()
    Image.new("L", size, 255).save(buf, "PNG")
    return buf.getvalue()


def tiff(n: int) -> bytes:
    page = Image.open(PAGE).convert("L")
    buf = io.BytesIO()
    page.save(buf, "TIFF", save_all=True, append_images=[page.copy() for _ in range(n - 1)])
    return buf.getvalue()


def concrete(pattern: str) -> str:
    """A path that a route's pattern matches."""
    path = re.sub(r"\(\?P<pid>[^)]*\)", "0001", pattern)
    path = re.sub(r"\(\?P<what>[^)]*\)", "layout", path)
    return re.sub(r"\(\?P<jid>[^)]*\)", "j1", path)


@pytest.mark.parametrize(("method", "pattern"), [(m, p) for m, p, _ in Handler.ROUTES])
def test_every_route_needs_the_token(served, method, pattern):
    c, _ = served(token=TOKEN)
    path = concrete(pattern)
    assert re.fullmatch(pattern, path)
    for given in (None, "", TOKEN[:-1] + "x"):
        status, _, _ = c.call(method, path, headers={"X-Scorista-Token": given})
        assert status == 401, (method, path, given)
    status, _, _ = c.call(method, path)
    assert status != 401, (method, path)


@pytest.mark.parametrize(
    "name",
    [
        "a/b",
        "..",
        ".",
        ".hidden",
        "logs",
        "LOGS",
        "nul\x00name",
        "x" * 256,
        "é" * 128,  # 256 bytes
        "Recueil/../Third",
        "  ",
    ],
)
def test_project_names_stay_one_folder_in_the_root(served, tmp_path, name):
    c, _ = served()
    before = sorted(p.name for p in tmp_path.iterdir())
    for route in ("/projects", "/project/open"):
        status, obj = c.json("POST", route, {"folder": name})
        assert status == 400, (route, name, obj)
    assert sorted(p.name for p in tmp_path.iterdir()) == before


def test_project_paths_outside_the_root_and_links_are_refused(served, tmp_path):
    c, proj = served()
    outside = tmp_path.parent / f"{tmp_path.name}-outside"
    init_fake_project(outside / "doc")
    assert c.json("POST", "/projects", {"folder": str(outside / "new")})[0] == 400
    assert c.json("POST", "/project/open", {"folder": str(outside / "doc")})[0] == 400
    assert c.json("POST", "/project/open", {"folder": str(proj / ".." / ".." / "x")})[0] == 400
    (tmp_path / "alias").symlink_to(outside / "doc")
    assert c.json("POST", "/project/open", {"folder": "alias"})[0] == 400
    assert c.json("POST", "/projects", {"folder": "alias"})[0] in (400, 409)
    names = [p["name"] for p in c.json("GET", "/projects")[1]["projects"]]
    assert names == ["proj"]  # the link is not listed
    status, made = c.json("POST", "/projects", {"folder": str(tmp_path / "Second")})
    assert status == 200 and made["folder"] == str(tmp_path / "Second")


def test_names_that_a_mac_takes_for_the_same_folder(served, tmp_path):
    c, _ = served()
    assert c.json("POST", "/projects", {"folder": "Édition"})[0] == 200
    nfd = unicodedata.normalize("NFD", "Édition")
    for same in ("ÉDITION", "édition", nfd):
        assert c.json("POST", "/projects", {"folder": same})[0] == 409, same
    status, opened = c.json("POST", "/project/open", {"folder": nfd})
    assert status == 200 and opened["folder"] == str(tmp_path / "Édition")
    assert [p.name for p in tmp_path.iterdir() if p.name.casefold() == "édition"] == ["Édition"]


def test_a_damaged_project_is_not_served(served, tmp_path):
    c, proj = served()
    bad = tmp_path / "damaged"
    init_fake_project(bad)
    (bad / "pages" / "0001" / "page.json").unlink()
    status, obj = c.json("POST", "/project/open", {"folder": "damaged"})
    assert status == 409 and "cannot be read" in obj["error"]
    summary = c.json("GET", "/project")[1]
    assert summary["folder"] == str(proj) and summary["pages"][0]["id"] == "0001"
    # its lock was given back: another process (here: this one again) may open it
    assert bad.resolve() not in project_module._held


def test_a_cancel_while_the_job_publishes_is_refused(served, kit, monkeypatch):
    c, root = served(kit.FixtureModels(), fake=False)
    kit.StubDownstream(monkeypatch, c.json("GET", "/pages/0001/events")[1])
    ready, go = threading.Event(), threading.Event()
    publish = c.service.project.add_pages

    def slow(*args):
        ready.set()
        assert go.wait(30)
        return publish(*args)

    monkeypatch.setattr(c.service.project, "add_pages", slow)
    status, obj = c.json("POST", "/pages", raw=PAGE.read_bytes(), ctype="image/png")
    jid = obj["job"]["id"]
    assert ready.wait(60)
    status, refused = c.json("POST", f"/jobs/{jid}/cancel")
    assert status == 409 and "can no longer be cancelled" in refused["error"]
    go.set()
    job = c.service.jobs.wait(jid)
    assert job["state"] == "done" and job["cancel"] is False
    assert len(c.json("GET", "/project")[1]["pages"]) == 2


def test_uploads_are_judged_by_their_content_not_their_label():
    upload = source.Upload(png(), "application/pdf")
    assert not upload.pdf and [p.size for p in upload.pages()] == [(24, 24)]
    buf = io.BytesIO()
    Image.new("L", (24, 24), 255).save(buf, "BMP")
    with pytest.raises(ValueError, match="PDF, PNG, JPEG or TIFF"):
        source.Upload(buf.getvalue(), "application/pdf")


def test_pdf_sizes_are_checked_before_any_image_is_looked_at(monkeypatch):
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page(width=72, height=72)  # 300 x 300 px when rendered
    page.insert_image(page.rect, stream=png((400, 400)))
    data = doc.tobytes()

    def looked(*a, **k):
        raise AssertionError("an image of the page was looked at")

    monkeypatch.setattr(pymupdf.Page, "get_image_info", looked)
    monkeypatch.setattr(source, "MAX_PAGE_PIXELS", 300 * 300)  # the page fits, its image not
    with pytest.raises(ValueError, match="400 x 400"):
        source.Upload(data, "application/pdf")


def test_16_bit_scans_keep_their_grey_levels():
    ramp = np.array([[0, 257, 32896, 65535]], dtype=np.uint16)
    buf = io.BytesIO()
    Image.fromarray(ramp).save(buf, "TIFF")
    (page,) = source.Upload(buf.getvalue(), "image/tiff").pages()
    assert page.mode == "L" and np.asarray(page).tolist() == [[0, 1, 128, 255]]


def test_large_uploads_are_received_one_at_a_time(served, monkeypatch):
    c, _ = served()
    monkeypatch.setattr(server_module, "LARGE_BODY", 1000)
    assert server_module.LARGE.acquire(blocking=False)  # another large body is being read
    try:
        status, obj = c.json("POST", "/pages", raw=b"x" * 2000, ctype="image/png")
        assert status == 409 and "large upload" in obj["error"]
    finally:
        server_module.LARGE.release()
    status, obj = c.json("POST", "/pages", raw=b"x" * 2000, ctype="image/png")
    assert status == 501  # received; the fake mode reads no pages
    # and given back: the server thread releases it after the reply has been sent, so the
    # client may see the reply first (a race that failed this test under load)
    assert server_module.LARGE.acquire(timeout=5)
    server_module.LARGE.release()


def test_names_and_messages_stay_out_of_the_log(served, caplog, monkeypatch):
    c, _ = served()
    secret = "Private-Quartet-Title"
    with caplog.at_level(logging.INFO, logger="scorista"):
        c.json("POST", "/projects", {"folder": secret + "x" * 300})
        c.json("POST", f"/pages?name={secret}.pdf", raw=b"%PDF-1.4 broken")
        c.json("GET", f"/nothing/{secret}")

        def broken(*a, **k):
            raise RuntimeError(secret)

        monkeypatch.setattr(c.service, "summary", broken)
        status, obj = c.json("GET", "/project")
        assert status == 500 and secret in obj["error"]  # said to the app
    text = caplog.text
    assert "GET /project 500" in text and "RuntimeError" in text and "POST /projects" in text
    assert secret not in text


def test_validation_copies_stay_inside_the_project(served, monkeypatch, tmp_path):
    c, root = served()
    seen = []
    validate = project_module.formats.validate_page_set

    def spy(folder):
        seen.append(Path(folder))
        return validate(folder)

    monkeypatch.setattr(project_module.formats, "validate_page_set", spy)
    sym = c.json("GET", "/pages/0001/symbols")[1]
    sym["marks"] = sym["marks"][1:]
    assert c.json("PUT", "/pages/0001/symbols", sym)[0] == 200
    assert seen and all(f.is_relative_to(root / ".scratch") for f in seen)
    assert list((root / ".scratch").iterdir()) == []


def test_reopening_removes_what_a_killed_process_left(tmp_path, kit):
    root = tmp_path / "p"
    init_fake_project(root)
    before = kit.tree(root, skip=())
    for left in (".scratch/tmp1/page.png", ".staging/j/0002/page.json", ".trash/0003/x"):
        (root / left).parent.mkdir(parents=True, exist_ok=True)
        (root / left).write_bytes(b"left")
    (root / ".project.json.tmp-abcd1234").write_bytes(b"{")
    (root / "pages" / "0001" / ".symbols.json.tmp-zz").write_bytes(b"{")
    done = root / ".journal-done"
    done.mkdir()
    (done / "manifest.json").write_text(json.dumps({"writes": [["project.json", "f0"]]}))
    Project(root)
    assert kit.tree(root, skip=()) == before
    assert sorted(p.name for p in root.iterdir() if p.name.startswith(".")) == [".lock"]


def test_publishing_fails_when_a_staged_page_is_gone(tmp_path, kit):
    root = tmp_path / "p"
    project = init_fake_project(root)
    before = kit.tree(root, skip=())
    (root / ".staging" / "lost").mkdir(parents=True)
    with pytest.raises(ProjectError, match="no source"):
        project.add_pages("lost", [project_module.new_page_entry("0002", [])])
    assert kit.tree(root, skip=()) == before
    # a journal whose move has neither side is not taken as done
    journal = root / ".journal"
    journal.mkdir()
    (journal / "manifest.json").write_text(
        json.dumps({"writes": [], "moves": [[".staging/x/0009", "pages/0009"]]})
    )
    project.close()
    with pytest.raises(ProjectError, match="both missing"):
        Project(root)


def test_no_project_and_a_service_without_root_project(tmp_path):
    service = Service(None, FakeModels(), root=tmp_path)
    with pytest.raises(ProjectError) as e:
        service.summary()
    assert e.value.status == 409


def test_pages_without_music_are_kept_and_left_out_of_the_musicxml(served, kit, monkeypatch):
    """A title page and a blank page around a page of music: all three are kept, the two
    without music in their own state, and the MusicXML is made from the page with music."""
    c, root = served(kit.BlankModels(blank={1, 3}), fake=False)
    kit.StubDownstream(monkeypatch, c.json("GET", "/pages/0001/events")[1])
    status, obj = c.json("POST", "/pages", raw=tiff(3), ctype="image/tiff")
    job = c.service.jobs.wait(obj["job"]["id"], timeout=120)
    assert job["state"] == "done", job["error"]
    assert job["result"]["no_music"] == ["0002", "0004"] and job["result"]["not_read"] == []
    pages = c.json("GET", "/project")[1]["pages"]
    assert [(p["id"], p["state"]) for p in pages] == [
        ("0001", "read"),
        ("0002", "no_music"),
        ("0003", "read"),
        ("0004", "no_music"),
    ]
    layout = c.json("GET", "/pages/0002/layout")[1]
    assert layout["systems"] == [] and c.call("GET", "/pages/0002/image")[0] == 200
    status, obj = c.json("POST", "/pages/0002/accept")
    assert status == 409 and "has no music" in obj["error"]
    assert c.json("POST", "/pages/0002/reread")[0] == 409

    import scorista.export
    import scorista.stitch

    seen = []

    def build_score(pages):
        seen.append([layout["page"].rsplit("/", 1)[1] for layout, *_ in pages])
        return {"flags": []}

    monkeypatch.setattr(scorista.stitch, "build_score", build_score, raising=False)
    monkeypatch.setattr(scorista.export, "musicxml", lambda s: "<score-partwise/>", raising=False)
    assert c.call("GET", "/musicxml")[0] == 200 and seen == [["0001", "0003"]]


def test_a_file_without_music_is_refused_with_its_message(served, kit):
    c, root = served(kit.BlankModels(blank={1, 2}), fake=False)
    before = kit.tree(root, skip=())
    status, obj = c.json("POST", "/pages", raw=tiff(2), ctype="image/tiff")
    job = c.service.jobs.wait(obj["job"]["id"], timeout=120)
    assert job["state"] == "failed" and job["error"]["message"] == "no staff lines found"
    assert kit.tree(root, skip=()) == before


def test_a_page_that_would_not_be_valid_is_kept_with_its_layout(served, kit, monkeypatch):
    """Assembly or validation failing on one page (as for a layout with systems side by side)
    keeps the page, with its image and layout, as not read; the others are read."""
    c, root = served(kit.FixtureModels(), fake=False)
    kit.StubDownstream(monkeypatch, c.json("GET", "/pages/0001/events")[1])
    check = project_module.check_page
    problem = "layout.json: systems sy2, sy3 not ordered top to bottom"

    def picky(folder, files, *args, **kwargs):
        if Path(folder).name == "0003" and "symbols.json" in files:
            raise ProjectError("the page would not be valid; nothing was changed", [problem])
        return check(folder, files, *args, **kwargs)

    monkeypatch.setattr(project_module, "check_page", picky)
    status, obj = c.json("POST", "/pages", raw=tiff(2), ctype="image/tiff")
    job = c.service.jobs.wait(obj["job"]["id"], timeout=120)
    assert job["state"] == "done", job["error"]
    reason = f"the page would not be valid; {problem}"
    assert job["result"]["not_read"] == [{"page": "0003", "reason": reason}]
    files = sorted(p.name for p in (root / "pages" / "0003").iterdir())
    assert files == ["layout.json", "page.json", "page.png"]
    assert c.json("GET", "/project")[1]["pages"][2]["state"] == "not_read"


def test_one_image_reads_the_same_whatever_order_the_models_answer_in(kit):
    """The same page read five times by models that return their detections in another order
    each time: the stage files are identical."""
    from scorista.pipeline.read import read_page

    image = Image.open(PAGE).convert("L")
    seen = set()
    for seed in range(5):
        files = read_page(image, kit.ShuffledModels(seed), "t/0001", 1)
        seen.add(json.dumps(files, sort_keys=True))
    assert len(seen) == 1


def test_encrypted_and_broken_pdfs_are_told_apart():
    import pymupdf

    doc = pymupdf.open()
    doc.new_page(width=72, height=72)
    locked = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="u", owner_pw="o")
    with pytest.raises(ValueError, match="encrypted: it opens only with a password"):
        source.Upload(locked, "application/pdf")
    with pytest.raises(ValueError, match="not a readable PDF") as e:
        source.Upload(b"%PDF-1.7\nthis is not a PDF at all", "application/pdf")
    assert "encrypted" not in str(e.value)
