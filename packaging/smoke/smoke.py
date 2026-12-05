"""Smoke test of the engine bundle: start bin/scorista-engine, read the test inputs, check the MusicXML.

    python3 smoke.py --engine DIR --out DIR [--fake] [--write-expected]

Runs where the bundle was built: on macOS in the CI job, and on Linux to write the expected
values (--write-expected), which are committed next to this file. Standard library only, so
any python3 can run it. --fake runs the engine on the fixture project without models (the
stand-in until the models and the engine of the contract exist). Exits non-zero when a check
fails; everything measured goes to --out (summary.json and the files it names).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import shutil
import socket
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


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Engine:
    """The engine as a child process, with its stdout read line by line and its memory sampled."""

    def __init__(self, cmd: list[str], log: Path, env: dict | None = None):
        self.log = log.open("w")
        self.proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=self.log, text=True, env=env
        )
        self.lines: list[str] = []
        self.peak_kb = 0
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._sample, daemon=True).start()

    def _read(self) -> None:
        for line in self.proc.stdout:
            self.lines.append(line.rstrip("\n"))
            self.log.write("stdout: " + line)
            self.log.flush()

    def _sample(self) -> None:
        while self.proc.poll() is None:
            ps = subprocess.run(
                ["ps", "-o", "rss=", "-p", str(self.proc.pid)], capture_output=True, text=True
            )
            if ps.stdout.strip():
                self.peak_kb = max(self.peak_kb, int(ps.stdout.split()[0]))
            time.sleep(0.2)

    def wait_for(self, test, timeout: float) -> str:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            for line in self.lines:
                if test(line):
                    return line
            if self.proc.poll() is not None:
                raise RuntimeError(f"engine exited with {self.proc.returncode} before it was ready")
            time.sleep(0.05)
        raise RuntimeError(f"engine not ready after {timeout} s")

    def stop(self) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.log.close()


def call(port: int, path: str, headers: dict | None = None, method: str = "GET", body=None):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", data=body, method=method, headers=headers or {}
    )
    with urllib.request.urlopen(req, timeout=600) as r:
        return r.read()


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


def run_fake(engine_dir: Path, out: Path) -> dict:
    """The fixture project served by the engine in fake mode; its MusicXML."""
    project = Path(tempfile.mkdtemp(prefix="smoke project ")) / "fake project"
    port = free_port()
    cmd = [str(engine_dir / "bin" / "scorista-engine"), "--project", str(project)]
    cmd += ["--port", str(port), "--fake"]
    t0 = time.monotonic()
    engine = Engine(cmd, out / "engine-fake.log")
    try:
        engine.wait_for(lambda line: line.startswith("scorista service on"), 120)
        started = time.monotonic() - t0
        doc = json.loads(call(port, "/project"))
        t1 = time.monotonic()
        xml = call(port, "/musicxml")
        seconds = time.monotonic() - t1
    finally:
        engine.stop()
        shutil.rmtree(project.parent, ignore_errors=True)
    (out / "fake.musicxml").write_bytes(xml)
    return {
        "start_seconds": round(started, 2),
        "musicxml_seconds": round(seconds, 2),
        "peak_rss_mb": round(engine.peak_kb / 1024, 1),
        "pages": len(doc["pages"]),
        "musicxml": musicxml_counts(xml),
    }


INPUTS = {"page.png": "image/png", "pages.pdf": "application/pdf"}
BOX_TOLERANCE = 1.0  # pixels
SCORE_TOLERANCE = 0.01


def read_input(engine_dir: Path, models: Path, name: str, out: Path, env: dict) -> dict:
    """One engine with a fresh project reads one input; its marks and MusicXML go to `out`."""
    project = Path(tempfile.mkdtemp(prefix="smoke project ")) / "project"
    token = secrets.token_hex(16)
    cmd = [str(engine_dir / "bin" / "scorista-engine"), "--project", str(project)]
    cmd += ["--models", str(models), "--port", "0", "--token", token]
    cmd += ["--parent-pid", str(os.getpid())]
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    engine = Engine(cmd, out / "engine.log", env)
    try:
        port = json.loads(engine.wait_for(lambda line: line.startswith("{"), 300))["port"]
        started = time.monotonic() - t0
        try:
            call(port, "/project")
            refused = None
        except urllib.error.HTTPError as e:
            refused = e.code
        auth = {"X-Scorista-Token": token}
        body = (HERE / name).read_bytes()
        answer = json.loads(
            call(port, f"/pages?name={name}", {**auth, "Content-Type": INPUTS[name]}, "POST", body)
        )
        job = answer["job"]
        while job["state"] not in ("done", "failed"):
            time.sleep(0.5)
            job = json.loads(call(port, f"/jobs/{job['id']}", auth))
        if job["state"] == "failed":
            raise RuntimeError(f"reading {name} failed: {job['error']}")
        for pid in answer["pages"]:
            (out / f"{pid}.symbols.json").write_bytes(call(port, f"/pages/{pid}/symbols", auth))
        xml = call(port, "/musicxml", auth)
    finally:
        engine.stop()
        shutil.rmtree(project.parent, ignore_errors=True)
    (out / "score.musicxml").write_bytes(xml)
    return {
        "start_seconds": round(started, 2),
        "read_seconds": round(job["seconds"], 2),
        "seconds_per_page": round(job["seconds"] / len(answer["pages"]), 2),
        "peak_rss_mb": round(engine.peak_kb / 1024, 1),
        "pages": answer["pages"],
        "without_token": refused,
        "musicxml": musicxml_counts(xml),
    }


def compare_marks(ours: Path, reference: Path) -> list[str]:
    """Differences between the marks of two runs: same classes, staves, cells and positions in
    the same order; boxes within BOX_TOLERANCE pixels, scores within SCORE_TOLERANCE."""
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
        diffs.append("MusicXML differs from the reference")
    return diffs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--engine", required=True, type=Path)
    ap.add_argument("--models", type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--fake", action="store_true")
    ap.add_argument("--coreml", action="store_true", help="also read page.png with CoreML")
    ap.add_argument("--write-expected", action="store_true")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    result = {"platform": sys.platform, "machine": os.uname().machine}
    failures = []

    if args.fake:
        result["fake"] = run_fake(args.engine, args.out)
        if args.write_expected:
            expected = {"fake": {"musicxml": result["fake"]["musicxml"]}}
            EXPECTED.write_text(json.dumps(expected, indent=1) + "\n")
        else:
            expected = json.loads(EXPECTED.read_text())
            want, got = expected["fake"]["musicxml"], result["fake"]["musicxml"]
            for key in ("parts", "measures", "notes", "rests", "sha256"):
                if want[key] != got[key]:
                    failures.append(f"fake musicxml {key}: expected {want[key]}, got {got[key]}")
    else:
        manifest = json.loads((args.models / "manifest.json").read_text())
        result["models"] = {k: f"{manifest[k]['name']} {manifest[k]['version']}" for k in ("layout", "reader")}
        cpu = {**os.environ, "SCORISTA_PROVIDER": "cpu"}
        for name in INPUTS:
            run = args.out / name
            result[name] = read_input(args.engine, args.models, name, run, cpu)
            if result[name]["without_token"] not in (401, 403):
                failures.append(f"{name}: a request without token got {result[name]['without_token']}")
            if args.write_expected:
                reference = REFERENCE / name
                shutil.rmtree(reference, ignore_errors=True)
                shutil.copytree(run, reference, ignore=shutil.ignore_patterns("engine.log"))
            else:
                diffs = parity(run, REFERENCE / name)
                result[name]["parity"] = diffs or "same marks and MusicXML as the reference"
                failures += diffs
        if args.write_expected:
            expected = {"models": result["models"]}
            expected |= {name: {"musicxml": result[name]["musicxml"]} for name in INPUTS}
            EXPECTED.write_text(json.dumps(expected, indent=1) + "\n")
        else:
            expected = json.loads(EXPECTED.read_text())
            if expected["models"] != result["models"]:
                failures.append(f"models {result['models']}, expected {expected['models']}")
            for name in INPUTS:
                want, got = expected[name]["musicxml"], result[name]["musicxml"]
                for key in ("parts", "measures", "notes", "rests"):
                    if want[key] != got[key]:
                        failures.append(f"{name} {key}: expected {want[key]}, got {got[key]}")
        if args.coreml:
            # Reported, never a failure: CoreML is used only where it gives the CPU's results.
            run = args.out / "coreml" / "page.png"
            env = {**os.environ, "SCORISTA_PROVIDER": "coreml"}
            try:
                result["coreml"] = read_input(args.engine, args.models, "page.png", run, env)
                diffs = parity(run, args.out / "page.png")
                result["coreml"]["same_as_cpu"] = not diffs
                result["coreml"]["differences"] = diffs[:20]
            except Exception as e:  # noqa: BLE001 - reported, not failed
                result["coreml"] = {"error": repr(e)}

    result["failures"] = failures
    (args.out / "summary.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))
    for f in failures:
        print("FAIL", f, file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
