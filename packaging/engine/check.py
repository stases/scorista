"""Prove a built engine bundle on this machine (Linux): moved, read-only, without PATH,
PYTHONPATH or network, in fake mode and with real models on three pages.

    python packaging/engine/check.py BUNDLE WORK [--models MODELS] [--strace]

The bundle is copied to `WORK/moved bundle/engine` (a path with a space), made read-only
(`chmod -R a-w`) and started through `bin/scorista-engine` with an environment that holds only
an empty PATH and an empty PYTHONPATH (and HOME for the run with models, to see that nothing
is written there). Fake mode: the project is listed, a mark edited,
undone, and MusicXML written. With --models (a models folder with manifest.json): a project is
made under a root and three pages are read, one at a time: page 2 of the first rendered
validation score, the first real validation page (through `realguard`), and page 2 of the
second rendered validation score as a PDF; MusicXML is written. When this environment can
import `scorista.infer`, the same pages are also read in-process and the stage files compared.

Measured: start-up time to the port line, seconds per page (the job's), the engine's peak
memory (VmHWM). Checked: the bundle's files are unchanged after the runs, and (--strace, with
strace at /usr/bin/strace) the engine made no network call other than binding 127.0.0.1.
Results go to WORK/check.json and stdout.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TOKEN = "check-token-0123456789"
STRACE = Path("/usr/bin/strace")


def tree_digest(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        h.update(str(p.relative_to(root)).encode())
        if p.is_file():
            h.update(p.read_bytes())
    return h.hexdigest()


class Engine:
    def __init__(self, launcher: Path, args: list[str], home: Path | None, trace: Path | None):
        cmd = [str(launcher), *args, "--port", "0", "--token", TOKEN]
        if trace is None:  # under strace the parent is strace
            cmd += ["--parent-pid", str(os.getpid())]
        else:
            cmd = [str(STRACE), "-f", "-qq", "-e", "trace=network", "-o", str(trace), *cmd]
        env = {"PATH": "", "PYTHONPATH": ""} | ({} if home is None else {"HOME": str(home)})
        t = time.monotonic()
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        ready, _, _ = select.select([self.proc.stdout], [], [], 120)
        if not ready:
            raise SystemExit(f"no port line: {self.proc.stderr.read1().decode()}")
        line = self.proc.stdout.readline()
        self.startup = round(time.monotonic() - t, 2)
        self.port = json.loads(line)["port"]
        self.pid = self.proc.pid if trace is None else self._child(self.proc.pid)

    @staticmethod
    def _child(pid: int) -> int:
        """The engine under strace: the traced child of the strace process."""
        for _ in range(100):
            for task in Path(f"/proc/{pid}/task").iterdir():
                kids = (task / "children").read_text().split()
                if kids:
                    return int(kids[0])
            time.sleep(0.05)
        raise SystemExit("the engine under strace was not found")

    def call(self, method, path, body=None, raw=None, ctype="application/json"):
        data = raw if raw is not None else None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data, method=method)
        req.add_header("Content-Type", ctype)
        req.add_header("X-Scorista-Token", TOKEN)
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                body = r.read()
                return r.status, json.loads(body) if "json" in r.headers["Content-Type"] else body
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def job(self, reply) -> dict:
        status, obj = reply
        if status != 202:
            raise SystemExit(f"expected a job, got {status}: {obj}")
        while True:
            job = self.call("GET", f"/jobs/{obj['job']['id']}")[1]
            if job["state"] != "running":
                return job
            time.sleep(0.1)

    def peak_memory_mb(self) -> float:
        status = Path(f"/proc/{self.pid}/status").read_text()
        return round(int(re.search(r"VmHWM:\s+(\d+) kB", status).group(1)) / 1024, 1)

    def stop(self) -> int:
        os.kill(self.pid, signal.SIGTERM)
        return self.proc.wait(60)


def network_calls(trace: Path) -> dict:
    """Network system calls in a strace log: the binds and anything that reaches out."""
    binds, outward = [], []
    for line in trace.read_text().splitlines():
        call = re.match(r"\d+\s+(\w+)\(", line)
        if not call or call.group(1) not in ("bind", "connect", "sendto", "sendmsg"):
            continue
        local = "AF_UNIX" in line or "AF_NETLINK" in line
        if call.group(1) == "bind" and "AF_INET" in line:
            binds.append(line.split(None, 1)[1])
        elif not local and ("AF_INET" in line or call.group(1) == "connect"):
            outward.append(line.split(None, 1)[1])
    return {"binds": binds, "outward": outward}


def pages(data: Path) -> list[tuple[str, bytes, str]]:
    """(name, bytes, content type) of the three pages."""
    sys.path.insert(0, str(REPO / "scripts" / "pipeline_check"))
    import measure  # its rendered page choice and realguard
    import pymupdf
    from PIL import Image

    rendered = measure.rendered_pages(data, REPO / "splits" / "quartets.tsv")
    manifest = measure.realguard.manifest(data)
    real = manifest[measure.REAL[0]]
    real_bytes = measure.realguard.read_real(real.full, manifest, lambda p: Path(p).read_bytes())
    doc = pymupdf.open()
    w, h = Image.open(rendered[1] / "page.png").size
    page = doc.new_page(width=w * 72 / 300, height=h * 72 / 300)
    page.insert_image(page.rect, filename=str(rendered[1] / "page.png"))
    return [
        (
            "rendered " + rendered[0].parents[2].name,
            (rendered[0] / "page.png").read_bytes(),
            "image/png",
        ),
        (f"real {real.work} p{real.page:03d}", real_bytes, "application/octet-stream"),
        ("pdf of rendered " + rendered[1].parents[2].name, doc.tobytes(), "application/pdf"),
    ]


def reference(models_folder: Path, data: bytes, ctype: str, page_id: str) -> dict | None:
    """The page read in this process (same code and models), or None without scorista.infer."""
    try:
        from scorista import infer
    except ImportError:
        return None
    from scorista.pipeline.read import read_page
    from scorista.pipeline.source import Upload

    image = next(Upload(data, ctype).pages())
    return read_page(image, infer.load(models_folder), page_id, int(page_id[-4:]))


def same_reading(a: dict, b: dict) -> dict:
    ma, mb = a["marks"], b["marks"]
    diff = max(
        (
            abs(x - y)
            for p, q in zip(ma, mb, strict=False)
            for x, y in zip(p["box"], q["box"], strict=True)
        ),
        default=0.0,
    )
    return {
        "marks": [len(ma), len(mb)],
        "same_classes": sorted(m["cls"] for m in ma) == sorted(m["cls"] for m in mb),
        "max_box_difference_px": round(diff, 3),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("bundle", type=Path)
    ap.add_argument("work", type=Path)
    ap.add_argument("--models", type=Path)
    ap.add_argument("--strace", action="store_true")
    args = ap.parse_args(argv)
    work = args.work.resolve()
    if work.exists():
        raise SystemExit(f"{work} exists; give a new folder")
    bundle = work / "moved bundle" / "engine"
    shutil.copytree(args.bundle, bundle, symlinks=True)
    subprocess.run(["chmod", "-R", "a-w", str(bundle)], check=True)
    before = tree_digest(bundle)
    launcher = bundle / "bin" / "scorista-engine"
    home = work / "home"
    home.mkdir()
    out: dict = {"bundle": json.loads((bundle / "BUILD.json").read_text())}

    # fake mode
    trace = work / "strace-fake.txt" if args.strace else None
    # no HOME, no TMPDIR, an empty PATH
    e = Engine(launcher, ["--project", str(work / "projects" / "fake"), "--fake"], None, trace)
    summary = e.call("GET", "/project")[1]
    sym = e.call("GET", "/pages/0001/symbols")[1]
    sym["marks"] = sym["marks"][1:]
    edit = e.call("PUT", "/pages/0001/symbols", sym)
    undo = e.call("POST", "/undo")
    xml = e.call("GET", "/musicxml")
    out["fake"] = {
        "startup_s": e.startup,
        "pages": len(summary["pages"]),
        "edit": edit[0],
        "undo": undo[0],
        "musicxml": xml[0],
        "measures": xml[1].count(b"<measure ") if xml[0] == 200 else None,
        "peak_mb": e.peak_memory_mb(),
        "exit": e.stop(),
    }
    if trace is not None:
        out["fake"]["network"] = network_calls(trace)

    if args.models is not None:
        data = Path(os.environ["SCORISTA_DATA"])
        trace = work / "strace-models.txt" if args.strace else None
        root = work / "projects"
        e = Engine(
            launcher, ["--project-root", str(root), "--models", str(args.models)], home, trace
        )
        assert e.call("POST", "/projects", {"folder": "proof"})[0] == 200
        rows = []
        for name, raw, ctype in pages(data):
            job = e.job(e.call("POST", "/pages", raw=raw, ctype=ctype))
            row = {"page": name, "state": job["state"], "seconds": job["seconds"]}
            if job["state"] != "done":
                row["error"] = job["error"]
            else:
                pid = job["result"]["pages"][0]
                symbols = e.call("GET", f"/pages/{pid}/symbols")[1]
                layout = e.call("GET", f"/pages/{pid}/layout")[1]
                row.update(
                    staves=sum(len(s["staves"]) for s in layout["systems"]),
                    marks=len(symbols["marks"]),
                    assembled=job["result"]["assembled"],
                )
                ref = reference(args.models, raw, ctype, symbols["page"])
                if ref is not None:
                    row["in_process"] = same_reading(symbols, ref["symbols.json"])
            rows.append(row)
            print(json.dumps(row), flush=True)
        status, xml = e.call("GET", "/musicxml")
        out["models"] = {
            "startup_s": e.startup,
            "pages": rows,
            "musicxml": status,
            "measures": xml.count(b"<measure ") if status == 200 else None,
            "notes": xml.count(b"<note") if status == 200 else None,
            "peak_mb": e.peak_memory_mb(),
            "exit": e.stop(),
        }
        if trace is not None:
            out["models"]["network"] = network_calls(trace)

    out["bundle_unchanged"] = tree_digest(bundle) == before
    out["home_files"] = sorted(str(f.relative_to(home)) for f in home.rglob("*") if f.is_file())
    out["log_lines"] = len((work / "projects" / "logs" / "engine.log").read_text().splitlines())
    (work / "check.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))
    runs = [out[k] for k in ("fake", "models") if k in out]
    read = out.get("models", {}).get("pages", [])

    def same(page):
        ref = page.get("in_process")
        if ref is None:  # no scorista.infer in this environment: nothing to compare
            return True
        return (
            ref["marks"][0] == ref["marks"][1]
            and ref["same_classes"]
            and ref["max_box_difference_px"] <= 0.01
        )

    failed = [
        why
        for why, bad in [
            ("the bundle changed", not out["bundle_unchanged"]),
            ("files written under HOME", out["home_files"]),
            ("a run did not exit with 0", any(r["exit"] != 0 for r in runs)),
            ("MusicXML failed", any(r["musicxml"] != 200 for r in runs)),
            ("a network call", any(r.get("network", {}).get("outward") for r in runs)),
            ("a page failed", any(p["state"] != "done" for p in read)),
            ("the bundle read otherwise than in-process", any(not same(p) for p in read)),
        ]
        if bad
    ]
    if failed:
        print("CHECK FAILED: " + "; ".join(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
