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
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXPECTED = HERE / "expected.json"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Engine:
    """The engine as a child process, with its stdout read line by line and its memory sampled."""

    def __init__(self, cmd: list[str], log: Path):
        self.log = log.open("w")
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=self.log, text=True)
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


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--engine", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--fake", action="store_true")
    ap.add_argument("--write-expected", action="store_true")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    result = {"platform": sys.platform, "machine": os.uname().machine}
    result["fake"] = run_fake(args.engine, args.out)

    failures = []
    if args.write_expected:
        expected = {"fake": {"musicxml": result["fake"]["musicxml"]}}
        EXPECTED.write_text(json.dumps(expected, indent=1) + "\n")
    else:
        expected = json.loads(EXPECTED.read_text())
        want, got = expected["fake"]["musicxml"], result["fake"]["musicxml"]
        for key in ("parts", "measures", "notes", "rests", "sha256"):
            if want[key] != got[key]:
                failures.append(f"fake musicxml {key}: expected {want[key]}, got {got[key]}")
    result["failures"] = failures
    (args.out / "summary.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))
    for f in failures:
        print("FAIL", f, file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
