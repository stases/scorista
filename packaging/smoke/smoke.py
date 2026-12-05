"""Smoke test of the engine bundle: start bin/scorista-engine, read the test inputs, check the result.

    python3 smoke.py --engine DIR --models DIR --out DIR [--coreml] [--write-expected]

Runs where the bundle was built: on macOS in the CI job, and on Linux to write the expected
values and the reference reading (--write-expected), committed next to this file. Standard
library only, so any python3 can run it. For each input (page.png, pages.pdf) one engine with a
fresh project root and a fresh HOME reads it with the CPU provider; checked: the MusicXML's
parts, bars and notes against expected.json, the marks and MusicXML against the Linux reference
(parity), the token, no connection other than to 127.0.0.1 while it runs (sampled with lsof
where it exists), nothing written under HOME, and that the engine stops when the process given
as its parent ends. With --coreml page.png is read once more with the CoreML provider and
compared with the CPU reading (reported, never a failure). Everything measured goes to
--out/summary.json; the exit status is non-zero when a check fails.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXPECTED = HERE / "expected.json"
REFERENCE = HERE / "reference"  # marks and MusicXML of the Linux run
INPUTS = {"page.png": "image/png", "pages.pdf": "application/pdf"}
BOX_TOLERANCE = 1.0  # pixels
SCORE_TOLERANCE = 0.01
READ_LIMIT = 300  # seconds for one input
LSOF = shutil.which("lsof")


class Engine:
    """The engine as the child of a stand-in parent (a shell, `proc`, which the engine takes as
    its --parent-pid: the engine accepts only its own parent): stdout read line by line, the
    engine's memory and sockets sampled."""

    def __init__(self, cmd: list[str], log: Path, env: dict, pidfile: Path):
        self.log = log.open("w")
        self.pidfile = pidfile
        parent = 'f=$1; shift; "$@" --parent-pid $$ & echo $! >"$f"; wait'
        self.proc = subprocess.Popen(
            ["/bin/sh", "-c", parent, "sh", str(pidfile), *cmd],
            stdout=subprocess.PIPE,
            stderr=self.log,
            text=True,
            env=env,
        )
        self.lines: list[str] = []
        self.peak_kb = 0
        self.outward: set[str] = set()
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._sample, daemon=True).start()

    def _read(self) -> None:
        for line in self.proc.stdout:
            self.lines.append(line.rstrip("\n"))

    def engine_pid(self) -> int:
        while not self.pidfile.exists() or not self.pidfile.read_text().strip():
            time.sleep(0.05)
        return int(self.pidfile.read_text())

    def engine_alive(self) -> bool:
        try:
            os.kill(self.engine_pid(), 0)
        except ProcessLookupError:
            return False
        return True

    def _sample(self) -> None:
        pid = str(self.engine_pid())
        while self.engine_alive():
            ps = subprocess.run(["ps", "-o", "rss=", "-p", pid], capture_output=True, text=True)
            if ps.stdout.strip():
                self.peak_kb = max(self.peak_kb, int(ps.stdout.split()[0]))
            if LSOF:
                ls = subprocess.run(
                    [LSOF, "-nP", "-a", "-i", "-p", pid], capture_output=True, text=True
                )
                for line in ls.stdout.splitlines()[1:]:
                    name = line.split(None, 8)[-1]
                    if not all(a.startswith(("127.0.0.1:", "[::1]:")) for a in name.split()[0].split("->")):
                        self.outward.add(name)
            time.sleep(0.2)

    def port(self, timeout: float) -> int:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.lines:
                return json.loads(self.lines[0])["port"]
            if self.proc.poll() is not None:
                raise RuntimeError(f"engine exited with {self.proc.returncode} before it was ready")
            time.sleep(0.05)
        raise RuntimeError(f"engine not ready after {timeout} s")

    def stop(self) -> None:
        if self.engine_alive():
            os.kill(self.engine_pid(), signal.SIGTERM)
            end = time.monotonic() + 10
            while self.engine_alive() and time.monotonic() < end:
                time.sleep(0.05)
            if self.engine_alive():
                os.kill(self.engine_pid(), signal.SIGKILL)
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()
        self.log.close()


def call(port: int, token: str, method: str, path: str, body=None, ctype="application/json"):
    data = json.dumps(body).encode() if isinstance(body, dict) else body
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method)
    req.add_header("Content-Type", ctype)
    if token:
        req.add_header("X-Scorista-Token", token)
    with urllib.request.urlopen(req, timeout=600) as r:
        raw = r.read()
        return json.loads(raw) if "json" in r.headers["Content-Type"] else raw


def musicxml_counts(data: bytes) -> dict:
    root = ET.fromstring(data)
    parts = root.findall("part")
    notes = [n for p in parts for n in p.iter("note")]
    return {
        "parts": len(parts),
        "measures": [len(p.findall("measure")) for p in parts],
        "notes": sum(1 for n in notes if n.find("rest") is None),
        "rests": sum(1 for n in notes if n.find("rest") is not None),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def read_input(engine_dir: Path, models: Path, name: str, out: Path, provider: str) -> dict:
    """One engine with a fresh project root and HOME reads one input; its marks and MusicXML go
    to `out`. The engine's parent (--parent-pid) is a stand-in shell killed at the close."""
    work = Path(tempfile.mkdtemp(prefix="smoke run "))
    home, root = work / "home", work / "projects"
    home.mkdir()
    token = secrets.token_hex(16)
    cmd = [str(engine_dir / "bin" / "scorista-engine"), "--project-root", str(root)]
    cmd += ["--models", str(models), "--port", "0"]
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin", "SCORISTA_TOKEN": token}
    env["SCORISTA_PROVIDER"] = provider
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    engine = Engine(cmd, out / "engine.stderr.txt", env, work / "engine.pid")
    try:
        port = engine.port(300)
        started = time.monotonic() - t0
        try:
            call(port, "", "GET", "/projects")
            without_token = 200
        except urllib.error.HTTPError as e:
            without_token = e.code
        call(port, token, "POST", "/projects", {"folder": "smoke"})
        answer = call(port, token, "POST", f"/pages?name={name}", (HERE / name).read_bytes(), INPUTS[name])
        job = answer["job"]
        deadline = time.monotonic() + READ_LIMIT
        while job["state"] not in ("done", "failed"):
            if time.monotonic() > deadline:
                raise RuntimeError(f"reading {name} took more than {READ_LIMIT} s")
            time.sleep(0.2)
            job = call(port, token, "GET", f"/jobs/{job['id']}")
        if job["state"] == "failed":
            raise RuntimeError(f"reading {name} failed: {job['error']}")
        pages = job["result"]["pages"]
        for pid in pages:
            (out / f"{pid}.symbols.json").write_bytes(
                json.dumps(call(port, token, "GET", f"/pages/{pid}/symbols"), indent=1).encode()
            )
        xml = call(port, token, "GET", "/musicxml")
        # the parent goes: the engine must stop by itself
        engine.proc.kill()
        engine.proc.wait()
        t1 = time.monotonic()
        stopped = None
        while time.monotonic() - t1 < 30:
            if not engine.engine_alive():
                stopped = round(time.monotonic() - t1, 1)
                break
            time.sleep(0.1)
    finally:
        engine.stop()
    (out / "score.musicxml").write_bytes(xml)
    log = root / "logs" / "engine.log"
    if log.exists():
        shutil.copyfile(log, out / "engine.log")
    home_files = sorted(str(p.relative_to(home)) for p in home.rglob("*"))
    shutil.rmtree(work, ignore_errors=True)
    return {
        "provider": provider,
        "start_seconds": round(started, 2),
        "read_seconds": round(job["seconds"], 2),
        "seconds_per_page": round(job["seconds"] / len(pages), 2),
        "peak_rss_mb": round(engine.peak_kb / 1024, 1),
        "pages": pages,
        "without_token": without_token,
        "stopped_after_parent_s": stopped,
        "outward_connections": sorted(engine.outward) if LSOF else "not checked (no lsof)",
        "files_under_home": home_files,
        "musicxml": musicxml_counts(xml),
    }


def compare_marks(ours: Path, reference: Path) -> list[str]:
    """Differences between the marks of two readings: same classes, staves, cells and positions
    in the same order; boxes within BOX_TOLERANCE pixels, scores within SCORE_TOLERANCE."""
    a = json.loads(ours.read_text())["marks"]
    b = json.loads(reference.read_text())["marks"]
    if len(a) != len(b):
        return [f"{ours.name}: {len(a)} marks, reference {len(b)}"]
    diffs = []
    for i, (m, r) in enumerate(zip(a, b)):
        for key in ("cls", "staff", "cell", "position"):
            if m[key] != r[key]:
                diffs.append(f"{ours.name} mark {i} {key}: {m[key]} vs {r[key]}")
        box = max(abs(x - y) for x, y in zip(m["box"], r["box"]))
        if box > BOX_TOLERANCE:
            diffs.append(f"{ours.name} mark {i} box differs by {box:.2f} px")
        if abs((m["score"] or 0) - (r["score"] or 0)) > SCORE_TOLERANCE:
            diffs.append(f"{ours.name} mark {i} score: {m['score']} vs {r['score']}")
    return diffs


def parity(run: Path, reference: Path) -> list[str]:
    diffs = []
    for f in sorted(reference.glob("*.symbols.json")):
        diffs += compare_marks(run / f.name, f)
    if (run / "score.musicxml").read_bytes() != (reference / "score.musicxml").read_bytes():
        diffs.append(f"{run.name}: MusicXML differs from the reference")
    return diffs


def checks(name: str, r: dict) -> list[str]:
    failures = []
    if r["without_token"] != 401:
        failures.append(f"{name}: a request without the token got {r['without_token']}, not 401")
    if r["stopped_after_parent_s"] is None:
        failures.append(f"{name}: the engine did not stop within 30 s after its parent ended")
    if r["outward_connections"] and isinstance(r["outward_connections"], list):
        failures.append(f"{name}: connections other than 127.0.0.1: {r['outward_connections']}")
    if r["files_under_home"]:
        failures.append(f"{name}: files written under HOME: {r['files_under_home'][:10]}")
    return failures


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--engine", required=True, type=Path)
    ap.add_argument("--models", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--coreml", action="store_true")
    ap.add_argument("--write-expected", action="store_true")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((args.models / "manifest.json").read_text())
    models = {k: f"{manifest[k]['name']} {manifest[k]['version']}" for k in ("layout", "reader")}
    result = {"platform": sys.platform, "machine": os.uname().machine, "models": models}
    failures = []

    for name in INPUTS:
        run = args.out / name
        result[name] = read_input(args.engine, args.models, name, run, "cpu")
        failures += checks(name, result[name])
        if args.write_expected:
            reference = REFERENCE / name
            shutil.rmtree(reference, ignore_errors=True)
            reference.mkdir(parents=True)
            for f in [*run.glob("*.symbols.json"), run / "score.musicxml"]:
                shutil.copyfile(f, reference / f.name)
        else:
            diffs = parity(run, REFERENCE / name)
            result[name]["parity"] = diffs[:50] or "same marks and MusicXML as the Linux reference"
            failures += diffs[:50]

    if args.write_expected:
        expected = {"models": models}
        for name in INPUTS:
            counts = dict(result[name]["musicxml"])
            del counts["sha256"]
            expected[name] = counts
        EXPECTED.write_text(json.dumps(expected, indent=1) + "\n")
    else:
        expected = json.loads(EXPECTED.read_text())
        if expected["models"] != models:
            failures.append(f"models {models}, expected {expected['models']}")
        for name in INPUTS:
            got = result[name]["musicxml"]
            for key, want in expected[name].items():
                if got[key] != want:
                    failures.append(f"{name} {key}: expected {want}, got {got[key]}")

    if args.coreml:
        run = args.out / "coreml"
        try:
            result["coreml"] = read_input(args.engine, args.models, "page.png", run, "coreml")
            diffs = parity(run, args.out / "page.png")
            result["coreml"]["same_as_cpu"] = not diffs
            result["coreml"]["differences"] = diffs[:20]
        except Exception as e:  # noqa: BLE001 - reported, never a failure
            result["coreml"] = {"error": repr(e)}

    result["failures"] = failures
    (args.out / "summary.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))
    for f in failures:
        print("FAIL", f, file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
