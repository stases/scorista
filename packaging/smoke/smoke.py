"""Smoke test of the engine bundle: start bin/scorista-engine, read the test inputs, check them.

    python3 smoke.py --engine DIR --models DIR --out DIR [--coreml] [--write-expected]

Runs where the bundle was built: on macOS in the CI job, and on Linux to write the expected
values and the reference reading (--write-expected), committed next to this file. Standard
library only, so any python3 can run it. For each input (page.png, pages.pdf, title-and-
music.pdf, orchestra.png) one engine with a fresh project root and a fresh HOME reads it with
the CPU provider. Checked: one note edit and its undo through the editor's calls (the MusicXML
changes, then comes back byte for byte); the MusicXML's parts, bars and notes, the pages without
music and the kinds of the stitcher's flags against expected.json; the marks and MusicXML
against the Linux reference (parity: marks matched by class and box, not by order; the MusicXML
note for note); the token; no connection other than to 127.0.0.1 while it runs (sampled with
lsof where it exists); nothing written under HOME; and that the engine stops when its parent
ends. With --coreml page.png is read once more with the CoreML provider and compared with the
CPU reading (reported, never a failure). Everything measured goes to --out/summary.json; the
exit status is non-zero when a check fails.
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
INPUTS = {
    "page.png": "image/png",
    "pages.pdf": "application/pdf",
    "title-and-music.pdf": "application/pdf",  # a title page without music, then music
    "orchestra.png": "image/png",  # 11 staves in two systems on an A4 page (tiles, parts)
}
MATCH_IOU = 0.5  # two marks are the same mark when their boxes overlap this much
UNMATCHED_SHARE = 0.005  # marks of a page that may be found on one machine only
READER_SCORE_MIN = 0.1  # scorista.reader.predict.SCORE_MIN
SCORE_MARGIN = 0.05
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
                    if not all(
                        a.startswith(("127.0.0.1:", "[::1]:")) for a in name.split()[0].split("->")
                    ):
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
        answer = call(
            port, token, "POST", f"/pages?name={name}", (HERE / name).read_bytes(), INPUTS[name]
        )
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
        no_music = job["result"].get("no_music", [])
        not_read = job["result"].get("not_read", [])
        skipped = set(no_music) | {p["page"] for p in not_read}
        for pid in (p for p in pages if p not in skipped):
            (out / f"{pid}.symbols.json").write_bytes(
                json.dumps(call(port, token, "GET", f"/pages/{pid}/symbols"), indent=1).encode()
            )
        xml = call(port, token, "GET", "/musicxml")
        editor = editor_round_trip(port, token, xml)
        score_flags = call(port, token, "GET", "/project")["score_flags"] or []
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
        "no_music": no_music,
        "not_read": not_read,
        "score_flags": score_flags,
        "without_token": without_token,
        "stopped_after_parent_s": stopped,
        "outward_connections": sorted(engine.outward) if LSOF else "not checked (no lsof)",
        "files_under_home": home_files,
        "musicxml": musicxml_counts(xml),
        "editor": editor,
    }


def editor_round_trip(port: int, token: str, xml: bytes) -> dict:
    """One note one staff position higher through the editor's calls, then undo: the MusicXML
    must change and come back byte for byte."""
    doc = call(port, token, "GET", "/editor/document")
    part = doc["parts"][0]["id"]
    for index in range(len(doc["bars"])):
        bar = call(port, token, "GET", f"/editor/bar?part={part}&bar={index}&context=0")
        notes = [n for v in bar["voices"] for e in v["events"] for n in e["notes"]]
        if notes:
            break
    else:
        return {"checked": False, "why": "no note in the first part"}
    note, page = notes[0], bar["cells"][0]["page"]
    op = {"op": "note.position", "page": page, "target": note["key"], "value": note["position"] + 1}
    t0 = time.monotonic()
    done = call(
        port,
        token,
        "POST",
        "/editor/commands",
        {"request": "smoke-1", "base_revision": doc["revision"], "label": "smoke", "ops": [op]},
    )
    saved = time.monotonic() - t0
    edited = call(port, token, "GET", "/musicxml")
    undo = {"request": "smoke-2", "base_revision": done["revision"]}
    call(port, token, "POST", "/editor/undo", undo)
    back = call(port, token, "GET", "/musicxml")
    return {
        "checked": True,
        "save_seconds": round(saved, 3),
        "changed": edited != xml,
        "restored": back == xml,
    }


def iou(a: list, b: list) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def match_marks(ours: list, reference: list) -> tuple[list, list, list]:
    """Pairs of marks of the same class whose boxes overlap most (IoU at least MATCH_IOU),
    greedily from the best overlap; then the unmatched marks of each side. Marks are matched
    by content, not by their place in the list: two machines may order marks with nearly equal
    boxes differently (float noise in the last bits)."""
    pairs = sorted(
        (
            (iou(m["box"], r["box"]), i, j)
            for i, m in enumerate(ours)
            for j, r in enumerate(reference)
            if m["cls"] == r["cls"]
        ),
        reverse=True,
    )
    used_a, used_b, matched = set(), set(), []
    for overlap, i, j in pairs:
        if overlap < MATCH_IOU:
            break
        if i not in used_a and j not in used_b:
            used_a.add(i)
            used_b.add(j)
            matched.append((ours[i], reference[j]))
    return (
        matched,
        [m for i, m in enumerate(ours) if i not in used_a],
        [r for j, r in enumerate(reference) if j not in used_b],
    )


def borderline(mark: dict, same_side: list) -> bool:
    """A mark one machine keeps and the other does not, for a reason of the last bits: its score
    is within SCORE_MARGIN of the reader's threshold, or it overlaps another mark of its class on
    its own side (a doubled detection that suppression kept on one machine only)."""
    if mark["score"] is not None and mark["score"] - READER_SCORE_MIN <= SCORE_MARGIN:
        return True
    return any(
        o is not mark and o["cls"] == mark["cls"] and iou(o["box"], mark["box"]) >= 0.3
        for o in same_side
    )


def flag_kinds(reading: dict) -> list[str]:
    """The kinds of the stitcher's flags on the document (score_flags), each once."""
    return sorted({f["kind"] for f in reading["score_flags"]})


def compare_marks(ours: Path, reference: Path) -> tuple[dict, list[str]]:
    """The marks of one page against the reference: matched by class and box (match_marks).
    Fails when more than UNMATCHED_SHARE of the reference's marks (at least one mark allowed)
    are unmatched on either side, or when an unmatched mark is not borderline, or when matched
    marks differ in staff, cell or position."""
    a = json.loads(ours.read_text())["marks"]
    b = json.loads(reference.read_text())["marks"]
    matched, only_ours, only_ref = match_marks(a, b)
    box = max(
        (max(abs(x - y) for x, y in zip(m["box"], r["box"], strict=True)) for m, r in matched),
        default=0,
    )
    score = max((abs((m["score"] or 0) - (r["score"] or 0)) for m, r in matched), default=0)
    moved = [
        f"{m['cls']} at {[round(v) for v in m['box']]}: {k} {m[k]} vs {r[k]}"
        for m, r in matched
        for k in ("staff", "cell", "position")
        if m[k] != r[k]
    ]
    short = lambda m: f"{m['cls']} at {[round(v) for v in m['box']]} score {m['score']}"  # noqa: E731
    report = {
        "marks": len(a),
        "reference_marks": len(b),
        "matched": len(matched),
        "largest_box_difference_px": round(box, 2),
        "largest_score_difference": round(score, 4),
        "only_here": [short(m) for m in only_ours],
        "only_in_reference": [short(r) for r in only_ref],
        "moved": moved,
    }
    failures = []
    allowed = max(1, int(UNMATCHED_SHARE * len(b)))
    for side, marks, pool in (("here", only_ours, a), ("in the reference", only_ref, b)):
        if len(marks) > allowed:
            failures.append(f"{ours.name}: {len(marks)} marks only {side} (at most {allowed})")
        failures += [
            f"{ours.name}: {short(m)} only {side}, not borderline"
            for m in marks
            if not borderline(m, pool)
        ]
    failures += [f"{ours.name}: {x}" for x in moved]
    return report, failures


def note_sequence(data: bytes) -> list[list[tuple]]:
    """Per part, the notes and rests in order: (bar, voice, onset in divisions, pitch or rest,
    duration in divisions, chord)."""
    parts = []
    for part in ET.fromstring(data).findall("part"):
        seq = []
        for measure in part.findall("measure"):
            onset = 0
            for el in measure:
                if el.tag == "backup":
                    onset -= int(el.findtext("duration"))
                elif el.tag == "forward":
                    onset += int(el.findtext("duration"))
                elif el.tag == "note":
                    chord = el.find("chord") is not None
                    dur = int(el.findtext("duration") or 0)
                    pitch = el.find("pitch")
                    what = (
                        "rest"
                        if pitch is None
                        else (
                            pitch.findtext("step")
                            + (pitch.findtext("alter") or "")
                            + pitch.findtext("octave")
                        )
                    )
                    at = onset - dur if chord else onset
                    seq.append((measure.get("number"), el.findtext("voice"), at, what, dur, chord))
                    if not chord:
                        onset += dur
        parts.append(seq)
    return parts


def compare_musicxml(ours: Path, reference: Path) -> list[str]:
    """Same parts, bars, notes and rests, and per part the same sequence of (bar, voice, onset,
    pitch, duration); the differing bars are listed."""
    a, b = note_sequence(ours.read_bytes()), note_sequence(reference.read_bytes())
    if len(a) != len(b):
        return [f"{ours.name}: {len(a)} parts, reference {len(b)}"]
    diffs = []
    for p, (x, y) in enumerate(zip(a, b, strict=True), 1):
        if x != y:
            bars = sorted({n[0] for n in set(x) ^ set(y)}, key=lambda n: int(n or 0))
            diffs.append(
                f"{ours.name}: part {p} differs from the reference in bars {bars or 'order'}"
            )
    return diffs


def parity(run: Path, reference: Path) -> tuple[dict, list[str]]:
    report, failures = {}, []
    for f in sorted(reference.glob("*.symbols.json")):
        report[f.name], fails = compare_marks(run / f.name, f)
        failures += fails
    same = (run / "score.musicxml").read_bytes() == (reference / "score.musicxml").read_bytes()
    report["musicxml"] = "identical bytes" if same else "differs in bytes"
    if not same:
        diffs = compare_musicxml(run / "score.musicxml", reference / "score.musicxml")
        report["musicxml"] += "; " + ("same notes" if not diffs else "; ".join(diffs))
        failures += diffs
    return report, failures


def checks(name: str, r: dict) -> list[str]:
    failures = []
    if r["without_token"] != 401:
        failures.append(f"{name}: a request without the token got {r['without_token']}, not 401")
    if r["stopped_after_parent_s"] is None:
        failures.append(f"{name}: the engine did not stop within 30 s after its parent ended")
    if r["outward_connections"] and isinstance(r["outward_connections"], list):
        failures.append(f"{name}: connections other than 127.0.0.1: {r['outward_connections']}")
    editor = r.get("editor", {})
    if not (editor.get("checked") and editor["changed"] and editor["restored"]):
        failures.append(f"{name}: an edit and its undo through the editor's calls: {editor}")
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
            result[name]["parity"], diffs = parity(run, REFERENCE / name)
            failures += diffs

    if args.write_expected:
        expected = {"models": models}
        for name in INPUTS:
            counts = dict(result[name]["musicxml"])
            del counts["sha256"]
            expected[name] = {**counts, "no_music": result[name]["no_music"]}
            expected[name]["not_read"] = result[name]["not_read"]
            expected[name]["score_flag_kinds"] = flag_kinds(result[name])
        EXPECTED.write_text(json.dumps(expected, indent=1) + "\n")
    else:
        expected = json.loads(EXPECTED.read_text())
        if expected["models"] != models:
            failures.append(f"models {models}, expected {expected['models']}")
        for name in INPUTS:
            got = {**result[name]["musicxml"], "no_music": result[name]["no_music"]}
            got["not_read"] = result[name]["not_read"]
            got["score_flag_kinds"] = flag_kinds(result[name])
            for key, want in expected[name].items():
                if got[key] != want:
                    failures.append(f"{name} {key}: expected {want}, got {got[key]}")

    if args.coreml:
        run = args.out / "coreml"
        try:
            result["coreml"] = read_input(args.engine, args.models, "page.png", run, "coreml")
            result["coreml"]["parity_with_cpu"], diffs = parity(run, args.out / "page.png")
            result["coreml"]["same_as_cpu"] = not diffs
            result["coreml"]["differences"] = diffs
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
