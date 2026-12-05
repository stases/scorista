"""The service as the Mac app's engine: the port line, the token, the parent watchdog, a clean
stop during a job, cancelling between pages, page progress, projects under a root, deleting
pages, the reading order, and a run with the heavy packages blocked."""

from __future__ import annotations

import io
import json
import os
import re
import select
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from PIL import Image

from scorista import formats
from scorista.service.app import Service
from scorista.service.fake import FIXTURE, FakeModels, init_fake_project
from scorista.service.project import Project

RUNNER = Path(__file__).parent / "engine_runner.py"
TOKEN = "0123456789abcdef"
PAGE = FIXTURE / "pages" / "0001" / "page.png"
# names in sys.modules that are no package: the script, its multiprocessing alias, the
# virtual environment's hook, PyMuPDF's SWIG type table
NOT_PACKAGES = ("__main__", "__mp_main__", "_virtualenv", "swig_runtime_data5")


def tiff(n: int) -> bytes:
    page = Image.open(PAGE).convert("L")
    buf = io.BytesIO()
    page.save(buf, "TIFF", save_all=True, append_images=[page.copy() for _ in range(n - 1)])
    return buf.getvalue()


def image(fmt: str) -> bytes:
    buf = io.BytesIO()
    Image.open(PAGE).convert("L").save(buf, fmt)
    return buf.getvalue()


def pdf() -> bytes:
    import pymupdf

    doc = pymupdf.open()
    w, h = Image.open(PAGE).size
    doc.new_page(width=w * 72 / 300, height=h * 72 / 300).insert_image(
        pymupdf.Rect(0, 0, w * 72 / 300, h * 72 / 300), filename=str(PAGE)
    )
    return doc.tobytes()


def alive(pid: int) -> bool:
    """Whether a process runs (a zombie does not): /proc where there is one, else kill(0)."""
    if Path("/proc/self/stat").exists():
        try:
            with open(f"/proc/{pid}/stat") as f:
                return f.read().rsplit(")", 1)[1].split()[0] != "Z"
        except FileNotFoundError:
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def run_engine(args, env=None, token=TOKEN):
    """Start the engine and return (process, its first stdout line as JSON)."""
    cmd = [sys.executable, str(RUNNER), *args, "--port", "0"]
    if token is not None:
        cmd += ["--token", token]
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env={**os.environ, **(env or {})},
    )
    ready, _, _ = select.select([proc.stdout], [], [], 60)
    assert ready, "nothing on stdout within 60 s"
    line = proc.stdout.readline()
    return proc, json.loads(line) if line else None


class Engine:
    """The engine in a process of its own, reached over HTTP with the token."""

    def __init__(self, args, env=None, token=TOKEN, stderr=subprocess.DEVNULL, clean=False):
        """`clean`: the environment is `env` alone (as `env -i`)."""
        self.proc = subprocess.Popen(
            [sys.executable, str(RUNNER), *args, "--port", "0", "--token", token],
            stdout=subprocess.PIPE,
            stderr=stderr,
            env=dict(env or {}) if clean else {**os.environ, **(env or {})},
        )
        ready, _, _ = select.select([self.proc.stdout], [], [], 60)
        assert ready, "no port line within 60 s"
        line = self.proc.stdout.readline()
        self.port = json.loads(line)["port"]
        assert line == json.dumps({"port": self.port}).encode() + b"\n"
        self.token = token

    def call(self, method, path, body=None, raw=None, ctype="application/json", headers=None):
        data = raw if raw is not None else None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data, method=method)
        req.add_header("Content-Type", ctype)
        for k, v in {"X-Scorista-Token": self.token, **(headers or {})}.items():
            if v is not None:
                req.add_header(k, v)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def wait_job(self, jid, until=lambda job: job["state"] != "running", timeout=120):
        end = time.time() + timeout
        while time.time() < end:
            job = self.call("GET", f"/jobs/{jid}")[1]
            if until(job):
                return job
            time.sleep(0.05)
        raise TimeoutError(jid)

    def stop(self, sig=signal.SIGTERM, timeout=20) -> int:
        self.proc.send_signal(sig)
        return self.proc.wait(timeout)


def test_port_line_token_log_and_restart(tmp_path):
    root = tmp_path / "projects"
    for _ in range(2):  # the second start serves the same project
        e = Engine(["--project", str(root / "p"), "--fake"], stderr=subprocess.PIPE)
        try:
            assert e.call("GET", "/project")[1]["pages"][0]["id"] == "0001"
            assert e.call("GET", "/project", headers={"X-Scorista-Token": None})[0] == 401
            assert (
                e.call("GET", "/project", headers={"X-Scorista-Token": TOKEN[:-1] + "x"})[0] == 401
            )
            assert e.call("GET", "/project", headers={"Host": "evil.example:80"})[0] == 403
            status, obj = e.call("POST", "/pages?name=Private-Title.tif", raw=tiff(1))
            assert status == 501  # the fake mode reads no new pages
        finally:
            assert e.stop() == 0
        assert e.proc.stdout.read() == b""  # nothing on stdout but the port line
        assert str(root) not in e.proc.stderr.read().decode()  # no folder of a document
    text = (root / "logs" / "engine.log").read_text()
    assert "GET /project 200" in text and "GET /project 401" in text
    assert "POST /pages 501" in text and "Private-Title" not in text
    assert text.count("stopped") == 2


def test_engine_exits_when_its_parent_is_killed(tmp_path):
    parent = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import os, subprocess, sys, time\n"
            f"p = subprocess.Popen([sys.executable, {str(RUNNER)!r}, '--project', "
            f"{str(tmp_path / 'p')!r}, '--fake', '--port', '0', '--token', 't', "
            "'--parent-pid', str(os.getpid())], stdout=subprocess.PIPE, "
            "stderr=subprocess.DEVNULL)\n"
            "p.stdout.readline()\n"
            "print(p.pid, flush=True)\n"
            "time.sleep(600)\n",
        ],
        stdout=subprocess.PIPE,
    )
    engine = int(parent.stdout.readline())
    assert alive(engine)
    parent.kill()
    parent.wait()
    killed = time.monotonic()
    while alive(engine) and time.monotonic() - killed < 3:
        time.sleep(0.05)
    assert not alive(engine), "the engine outlived its parent by 3 s"
    assert "parent process" in (tmp_path / "logs" / "engine.log").read_text()


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGKILL])
def test_stop_during_a_job_leaves_a_consistent_project(tmp_path, kit, sig):
    root = tmp_path / "p"
    init_fake_project(root)
    before = kit.tree(root, skip=())
    e = Engine(
        ["--project", str(root), "--models", str(tmp_path / "models")],
        env={"SCORISTA_TEST_SECONDS": "1"},
    )
    status, obj = e.call("POST", "/pages?name=three.tif", raw=tiff(3), ctype="image/tiff")
    assert status == 202
    job = e.wait_job(obj["job"]["id"], until=lambda j: j["progress"].get("pages_done", 0) >= 1)
    assert job["state"] == "running" and job["progress"]["pages_total"] == 3
    t = time.monotonic()
    rc = e.stop(sig)
    assert time.monotonic() - t < 15
    assert rc == (0 if sig == signal.SIGTERM else -signal.SIGKILL)
    if sig == signal.SIGTERM:  # the job was cancelled and cleaned up before the exit
        assert not (root / ".staging").exists()
        assert "job j1 cancelled" in (tmp_path / "logs" / "engine.log").read_text()
    project = Project(root)  # recovery on opening removes what a killed job left
    assert [p["id"] for p in project.pages()] == ["0001"]
    assert kit.tree(root, skip=()) == before
    assert formats.validate_page_set(root / "pages" / "0001") == []


def test_cancel_between_pages_and_page_progress(served, kit):
    models = kit.GatedModels(gate=2)
    c, root = served(models, fake=False)
    before = kit.tree(root, skip=())
    status, obj = c.json("POST", "/pages?name=three.tif", raw=tiff(3), ctype="image/tiff")
    assert status == 202 and obj["pages"] == ["0002", "0003", "0004"]
    jid = obj["job"]["id"]
    assert models.entered.wait(60)
    job = c.json("GET", f"/jobs/{jid}")[1]
    progress = job["progress"]
    assert (progress["pages_done"], progress["pages_total"]) == (1, 3)
    assert progress["seconds_per_page"] > 0 and progress["stage"].startswith("page 2 of 3")
    status, job = c.json("POST", f"/jobs/{jid}/cancel")
    assert status == 200 and job["cancel"] is True and job["state"] == "running"
    models.go.set()
    job = c.service.jobs.wait(jid)
    assert job["state"] == "cancelled" and job["result"] is None and job["error"] is None
    assert models.pages == 2  # stopped before the third page
    assert kit.tree(root, skip=()) == before
    assert c.json("POST", f"/jobs/{jid}/cancel")[0] == 409
    assert c.json("POST", "/jobs/j99/cancel")[0] == 404


def test_pdf_png_jpeg_and_tiff_are_read_and_others_refused(served, kit, monkeypatch):
    c, root = served(kit.FixtureModels(), fake=False)
    kit.StubDownstream(monkeypatch, c.json("GET", "/pages/0001/events")[1])
    uploads = [
        (pdf(), "application/pdf"),
        (image("PNG"), "image/png"),
        (image("JPEG"), "image/jpeg"),
        (tiff(1), "image/tiff"),
    ]
    for data, ctype in uploads:
        status, obj = c.json("POST", "/pages", raw=data, ctype=ctype)
        assert status == 202, obj
        job = c.service.jobs.wait(obj["job"]["id"], timeout=120)
        assert job["state"] == "done", job["error"]
        progress = job["progress"]
        assert (progress["pages_done"], progress["pages_total"]) == (1, 1)
    pages = c.json("GET", "/project")[1]["pages"]
    assert [p["id"] for p in pages] == ["0001", "0002", "0003", "0004", "0005"]
    status, obj = c.json("POST", "/pages", raw=image("BMP"), ctype="image/bmp")
    assert status == 400 and "PDF, PNG, JPEG or TIFF" in obj["error"]


def test_projects_under_a_root(served, tmp_path):
    c, proj = served()
    (tmp_path / "logs").mkdir()  # not a project
    listing = c.json("GET", "/projects")[1]
    assert listing["root"] == str(tmp_path) and listing["current"] == str(proj)
    assert [(p["name"], p["pages"]) for p in listing["projects"]] == [("proj", 1)]

    status, made = c.json("POST", "/projects", {"folder": "second", "title": "Second"})
    assert status == 200 and made["title"] == "Second" and made["pages"] == []
    assert made["folder"] == str(tmp_path / "second")
    assert (tmp_path / "second" / "project.json").exists()
    assert c.json("GET", "/project")[1]["title"] == "Second"
    listing = c.json("GET", "/projects")[1]
    assert {p["name"] for p in listing["projects"]} == {"proj", "second"}
    assert listing["current"] == str(tmp_path / "second")

    assert c.json("POST", "/projects", {"folder": "proj"})[0] == 409  # not empty
    assert c.json("POST", "/projects", {})[0] == 400
    assert c.json("POST", "/project/open", {"folder": "nothing"})[0] == 404
    status, opened = c.json("POST", "/project/open", {"folder": str(proj)})
    assert status == 200 and [p["id"] for p in opened["pages"]] == ["0001"]
    assert c.json("GET", "/pages/0001/layout")[0] == 200


def test_no_project_open_and_a_project_made_on_first_use(served, kit, tmp_path, monkeypatch):
    service = Service(None, FakeModels(), root=tmp_path)
    c, _ = served(service=service)
    status, obj = c.json("GET", "/project")
    assert status == 409 and "no project is open" in obj["error"]
    assert c.json("GET", "/projects")[1]["current"] is None

    lazy = tmp_path / "lazy"
    service = Service(Project(lazy), kit.FixtureModels())
    c, _ = served(service=service)
    assert c.json("GET", "/project")[1]["pages"] == [] and not lazy.exists()
    kit.StubDownstream(monkeypatch, formats.load(FIXTURE / "pages" / "0001" / "events.json"))
    status, obj = c.json("POST", "/pages", raw=image("PNG"), ctype="image/png")
    assert c.service.jobs.wait(obj["job"]["id"])["state"] == "done"
    assert (lazy / "project.json").exists() and (lazy / "pages" / "0001" / "page.png").exists()

    gone = tmp_path / "gone"  # a failed first upload leaves no folder behind
    service = Service(Project(gone), kit.FixtureModels(fail_on_page=2))
    c, _ = served(service=service)
    status, obj = c.json("POST", "/pages", raw=tiff(2), ctype="image/tiff")
    assert c.service.jobs.wait(obj["job"]["id"])["state"] == "failed"
    assert not gone.exists()


def test_delete_page_and_reading_order(served, kit, monkeypatch):
    c, root = served(kit.FixtureModels(), fake=False)
    kit.StubDownstream(monkeypatch, c.json("GET", "/pages/0001/events")[1])
    status, obj = c.json("POST", "/pages", raw=tiff(2), ctype="image/tiff")
    assert c.service.jobs.wait(obj["job"]["id"])["state"] == "done"
    c.finish(c.json("POST", "/pages/0002/accept"))
    c.finish(c.json("POST", "/pages/0001/accept"))
    sym = c.json("GET", "/pages/0002/symbols")[1]
    sym["marks"] = sym["marks"][1:]
    undone = c.finish(c.json("PUT", "/pages/0002/symbols", sym))["edit"]
    assert (root / "history" / undone).exists()
    c.finish(c.json("POST", "/undo"))  # an undone edit of the page goes as well

    status, obj = c.json("DELETE", "/pages/0002")
    assert status == 200 and obj == {"deleted": "0002", "pages": ["0001", "0003"]}
    assert not (root / "pages" / "0002").exists() and not (root / ".trash").exists()
    log = c.json("GET", "/history")[1]
    assert [e["page"] for e in log["edits"]] == ["0001"] and log["undone"] == []
    assert not (root / "history" / undone).exists()
    assert c.json("DELETE", "/pages/0002")[0] == 404
    assert c.finish(c.json("POST", "/undo"))["page"] == "0001"

    assert c.json("PUT", "/order", {"pages": ["0001"]})[0] == 400
    assert c.json("PUT", "/order", {"pages": ["0003", "0001", "0001"]})[0] == 400
    assert c.json("PUT", "/order", {"pages": ["0003", "0001"]})[1] == {"pages": ["0003", "0001"]}
    assert [p["id"] for p in c.json("GET", "/project")[1]["pages"]] == ["0003", "0001"]

    import scorista.export
    import scorista.stitch

    seen = []

    def build_score(pages):
        seen.append([layout["page"].rsplit("/", 1)[1] for layout, *_ in pages])
        return {"flags": []}

    monkeypatch.setattr(scorista.stitch, "build_score", build_score, raising=False)
    monkeypatch.setattr(scorista.export, "musicxml", lambda s: "<score-partwise/>", raising=False)
    status, headers, xml = c.call("GET", "/musicxml")
    assert status == 200 and seen == [["0003", "0001"]]
    title = c.json("GET", "/project")[1]["title"]
    assert headers["Content-Disposition"].startswith(f'attachment; filename="{title}.musicxml"')


def test_engine_runs_without_heavy_packages_and_opens_no_connection(tmp_path, monkeypatch):
    """With torch, scipy, verovio and the rest blocked, the engine reads a PDF, a PNG and a
    JPEG, edits, re-reads and writes MusicXML; it imports only numpy, Pillow, PyMuPDF and
    OpenCV besides the standard library, and opens no socket but the one it listens on."""
    root = tmp_path / "p"
    init_fake_project(root)
    report = tmp_path / "modules.json"
    e = Engine(
        ["--project", str(root), "--models", str(tmp_path / "models")],
        env={"SCORISTA_TEST_BLOCK": str(report)},
    )
    try:
        for data, ctype in [(pdf(), "application/pdf"), (image("PNG"), "image/png")]:
            status, obj = e.call("POST", "/pages", raw=data, ctype=ctype)
            job = e.wait_job(obj["job"]["id"])
            assert job["state"] == "done", job["error"]
        sym = e.call("GET", "/pages/0002/symbols")[1]
        sym["marks"] = sym["marks"][1:]
        assert e.call("PUT", "/pages/0002/symbols", sym)[0] == 200
        status, obj = e.call("POST", "/pages/0002/reread", {"staves": ["st1"]})
        assert e.wait_job(obj["job"]["id"])["state"] == "done"
        req = urllib.request.Request(f"http://127.0.0.1:{e.port}/musicxml")
        req.add_header("X-Scorista-Token", TOKEN)
        with urllib.request.urlopen(req) as r:
            assert b"<score-partwise" in r.read()
    finally:
        assert e.stop() == 0
    found = json.loads(report.read_text())
    modules = set(found["modules"]) - set(sys.stdlib_module_names) - set(NOT_PACKAGES)
    assert modules <= {"numpy", "PIL", "pymupdf", "cv2", "scorista", "standin"}, modules
    assert [s[0] for s in found["sockets"]] == ["socket.bind"], found["sockets"]
    assert found["sockets"][0][1][0] == "127.0.0.1"
    assert found["seen"]["ORT_DISABLE_TELEMETRY"] == "1"  # set before ONNX Runtime loads


def test_one_engine_per_root_and_per_project(tmp_path):
    """A second engine on a root or a project another one holds does not start: one JSON line
    with the reason, exit status 3, and nothing of the first one's work is touched."""
    root = tmp_path / "root"
    init_fake_project(root / "doc")
    first = Engine(["--project-root", str(root), "--models", str(tmp_path / "m")])
    try:
        assert first.call("POST", "/project/open", {"folder": "doc"})[0] == 200
        for args in (
            ["--project-root", str(root), "--models", str(tmp_path / "m")],
            ["--project", str(root / "doc"), "--fake"],
        ):
            proc, line = run_engine(args)
            assert proc.wait(20) == 3, args
            assert line["reason"] == "in use" and "in use by another" in line["error"]
            assert proc.stdout.read() == b""
    finally:
        assert first.stop(signal.SIGKILL) == -signal.SIGKILL
    second = Engine(["--project-root", str(root), "--models", str(tmp_path / "m")])
    assert second.call("POST", "/project/open", {"folder": "doc"})[0] == 200  # lock given back
    assert second.stop() == 0


def test_a_project_served_elsewhere_keeps_its_staged_pages(tmp_path, kit):
    """The review's case: a page read in one process is staged when another engine starts on
    the project; the second refuses, so the first publishes all its pages."""
    from scorista.service.app import Service

    root = tmp_path / "doc"
    models = kit.GatedModels(gate=2)
    service = Service(init_fake_project(root), models)
    jid = service.add_pages(tiff(2), "image/tiff")["job"]["id"]
    assert models.entered.wait(60)
    assert (root / ".staging").exists()
    proc, line = run_engine(["--project", str(root), "--fake"])
    assert proc.wait(20) == 3 and line["reason"] == "in use"
    models.go.set()
    assert service.jobs.wait(jid)["state"] == "done"
    assert [p["id"] for p in service.project.pages()] == ["0001", "0002", "0003"]
    assert sorted(p.name for p in (root / "pages").iterdir()) == ["0001", "0002", "0003"]


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--project-root", "R"], "needs a token"),
        (["--project", "P", "--fake", "--parent-pid", str(os.getpid())], "needs a token"),
        (["--project", "P", "--fake", "--token", " "], "the token is empty"),
        (["--project-root", "R", "--token", "t", "--parent-pid", "1"], "is not this process"),
        (["--project-root", "R", "--token", "t", "--parent-pid", "OTHER"], "is not this process"),
    ],
)
def test_the_app_mode_needs_a_token_and_its_own_parent(tmp_path, args, message):
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    args = [str(tmp_path / a) if a in ("R", "P") else a for a in args]
    args = [str(other.pid) if a == "OTHER" else a for a in args]  # alive, not the parent
    if "--project-root" in args:
        args += ["--models", str(tmp_path / "m")]
    out = subprocess.run(
        [sys.executable, str(RUNNER), *args, "--port", "0"], capture_output=True, timeout=60
    )
    other.kill()
    other.wait()
    assert out.returncode == 2 and message in out.stderr.decode() and out.stdout == b""
    assert not (tmp_path / "R").exists() and not (tmp_path / "P").exists()


def test_fake_engine_runs_without_path_home_or_tmpdir(tmp_path):
    """Started as with `env -i`: no PATH, HOME, TMPDIR or anything else."""
    root = tmp_path / "p"
    e = Engine(["--project", str(root), "--fake"], env={}, clean=True, stderr=subprocess.PIPE)
    try:
        sym = e.call("GET", "/pages/0001/symbols")[1]
        sym["marks"] = sym["marks"][1:]
        assert e.call("PUT", "/pages/0001/symbols", sym)[0] == 200
        assert e.call("POST", "/undo")[0] == 200
        req = urllib.request.Request(f"http://127.0.0.1:{e.port}/musicxml")
        req.add_header("X-Scorista-Token", TOKEN)
        with urllib.request.urlopen(req) as r:
            assert b"<score-partwise" in r.read()
    finally:
        assert e.stop() == 0, e.proc.stderr.read().decode()


def test_the_launcher_runs_from_any_folder_with_an_empty_environment(tmp_path):
    """The launcher that build.sh writes, with a stand-in interpreter: found through the
    launcher's own path (with a space), the arguments passed on, the environment as given
    plus ONNX Runtime's telemetry off."""
    script = (Path(__file__).parents[2] / "packaging" / "engine" / "build.sh").read_text()
    launcher = re.search(r"scorista-engine\" <<'EOF'\n(.*?)\nEOF\n", script, re.S).group(1)
    bundle = tmp_path / "moved bundle"
    (bundle / "bin").mkdir(parents=True)
    (bundle / "python" / "bin").mkdir(parents=True)
    (bundle / "bin" / "scorista-engine").write_text(launcher + "\n")
    fake_python = bundle / "python" / "bin" / "python3.12"
    fake_python.write_text(
        '#!/bin/sh\necho "args:$*"\necho "ort:$ORT_DISABLE_TELEMETRY"\n'
        'echo "keep:$SCORISTA_PROVIDER"\n'
    )
    for f in (bundle / "bin" / "scorista-engine", fake_python):
        f.chmod(0o755)
    out = subprocess.run(
        [str(bundle / "bin" / "scorista-engine"), "--project-root", "a b"],
        capture_output=True,
        env={"SCORISTA_PROVIDER": "coreml"},
        cwd=tmp_path,
        timeout=30,
    )
    assert out.returncode == 0, out.stderr
    assert out.stdout.decode().splitlines() == [
        "args:-I -B -m scorista.service --project-root a b",
        "ort:1",
        "keep:coreml",
    ]
