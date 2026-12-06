"""New pages: read with (stand-in) models, assembled before they are published, published
together or not at all, and bounded in size before anything is decoded."""

from __future__ import annotations

import io
import socket

from PIL import Image

from scorista import formats
from scorista.pipeline import source
from scorista.service.fake import FIXTURE


def two_page_tiff() -> bytes:
    page = Image.open(FIXTURE / "pages" / "0001" / "page.png").convert("L")
    buf = io.BytesIO()
    page.save(buf, "TIFF", save_all=True, append_images=[page.copy()])
    return buf.getvalue()


def upload(c, data, ctype="image/tiff"):
    return c.json("POST", "/pages?name=two.tif", raw=data, ctype=ctype)


def test_new_pages_are_assembled_and_published_together(served, monkeypatch, kit):
    c, root = served(kit.FixtureModels(), fake=False)
    _, events = c.json("GET", "/pages/0001/events")
    stub = kit.StubDownstream(monkeypatch, events)
    status, obj = upload(c, two_page_tiff())
    assert status == 202 and obj["pages"] == ["0002", "0003"]
    job = c.service.jobs.wait(obj["job"]["id"], timeout=120)
    assert job["state"] == "done", job["error"]
    assert job["result"] == {
        "pages": ["0002", "0003"],
        "assembled": True,
        "note": "",
        "no_music": [],
        "not_read": [],
    }
    assert stub.calls.count("assemble") == 2 and stub.calls.count("flags") == 2
    _, proj = c.json("GET", "/project")
    new = [p for p in proj["pages"] if p["id"] != "0001"]
    assert [(p["state"], p["stale"], p["flags"]) for p in new] == [("read", [], 1)] * 2
    for pid in ("0002", "0003"):
        assert formats.validate_page_set(root / "pages" / pid) == []
        assert c.json("GET", f"/pages/{pid}/flags")[0] == 200
    assert not (root / ".staging").exists()


def test_without_assembly_new_pages_say_so(served, kit, without_downstream):
    c, _ = served(kit.FixtureModels(), fake=False)
    status, obj = upload(c, two_page_tiff())
    job = c.service.jobs.wait(obj["job"]["id"], timeout=120)
    assert job["result"]["assembled"] is False and "not available" in job["result"]["note"]
    _, proj = c.json("GET", "/project")
    assert proj["pages"][1]["stale"] == ["events", "flags"]


def test_a_page_a_model_fails_on_is_kept_as_not_read(served, kit, monkeypatch):
    """One bad page does not cost the document: it is kept, with its image and the reason."""
    c, root = served(kit.FixtureModels(fail_on_page=2), fake=False)
    kit.StubDownstream(monkeypatch, c.json("GET", "/pages/0001/events")[1])
    status, obj = upload(c, two_page_tiff())
    job = c.service.jobs.wait(obj["job"]["id"], timeout=120)
    assert job["state"] == "done", job["error"]
    assert job["result"]["not_read"] == [
        {"page": "0003", "reason": "RuntimeError: the layout model failed on page 2"}
    ]
    pages = {p["id"]: p for p in c.json("GET", "/project")[1]["pages"]}
    assert (pages["0002"]["state"], pages["0003"]["state"]) == ("read", "not_read")
    assert "failed on page 2" in pages["0003"]["reason"] and pages["0002"]["reason"] is None
    assert c.call("GET", "/pages/0003/image")[0] == 200
    assert formats.validate_page_set(root / "pages" / "0003") == []
    status, obj = c.json("POST", "/pages/0003/accept")
    assert status == 409 and "was not read" in obj["error"]


def test_a_file_none_of_whose_pages_can_be_read_is_refused(served, kit):
    class Failing(kit.FixtureModels):
        def detect_layout(self, gray, space=None):
            raise RuntimeError("the layout model failed")

    c, root = served(Failing(), fake=False)
    before = kit.tree(root, skip=())
    status, obj = upload(c, two_page_tiff())
    job = c.service.jobs.wait(obj["job"]["id"], timeout=120)
    assert job["state"] == "failed" and "no page could be read" in job["error"]["message"]
    assert kit.tree(root, skip=()) == before


def test_upload_sizes_are_checked_before_decoding(served, monkeypatch, kit):
    c, root = served(kit.FixtureModels(), fake=False)
    before = kit.tree(root, skip=())
    monkeypatch.setattr(source, "MAX_PAGES", 1)
    status, obj = upload(c, two_page_tiff())
    assert status == 400 and "at most 1" in obj["error"]
    monkeypatch.setattr(source, "MAX_PAGES", 400)
    monkeypatch.setattr(source, "MAX_PAGE_PIXELS", 1000)
    status, obj = upload(c, two_page_tiff())
    assert status == 400 and "px" in obj["error"]
    monkeypatch.setattr(source, "MAX_PAGE_PIXELS", 10**9)
    monkeypatch.setattr(source, "MAX_TOTAL_PIXELS", 10**7)  # one page fits, two do not
    status, obj = upload(c, two_page_tiff())
    assert status == 400 and "per upload" in obj["error"]

    # a PDF page to be rasterised is measured from its page box, before rendering
    import pymupdf

    doc = pymupdf.open()
    doc.new_page(width=900, height=900).draw_line((0, 10), (900, 10))  # 3750 x 3750 px
    status, obj = upload(c, doc.tobytes(), "application/pdf")
    assert status == 400 and "per upload" in obj["error"]

    # a body shorter than its length is refused
    s = socket.create_connection(("127.0.0.1", c.port))
    s.sendall(
        f"POST /pages HTTP/1.1\r\nHost: 127.0.0.1:{c.port}\r\nContent-Type: image/png\r\n"
        "Content-Length: 1000\r\n\r\n".encode()
        + b"x" * 10
    )
    s.shutdown(socket.SHUT_WR)
    reply = b""
    while chunk := s.recv(4096):
        reply += chunk
    reply = reply.decode()
    s.close()
    assert reply.startswith("HTTP/1.1 400") and "10 of the 1000 bytes" in reply
    assert kit.tree(root, skip=()) == before
