"""Self-check of `compare_musicxml` on real scores.

    python -m scorista.eval.selfcheck FILE... [--trials 3] [--seed 0] [--second-writer]
        [--omr-ned] [--workers W] [--json OUT]

For every file: the file against itself must be perfect; every rewrite of `inject.REWRITES`
(one at a time, then all together) must compare as equal; every error of `inject.ERRORS`,
injected `--trials` times at random places, must be reported as exactly its kind and count
and nothing else. `--second-writer` also writes the file again with music21 (another MusicXML
writer, in the optional `musicdiff` dependency group) and lists what the comparison finds,
which should be nothing. `--omr-ned` adds musicdiff's OMR-NED for the file against itself and
against one injected wrong pitch, with its run time.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import random
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

from lxml import etree

from . import inject
from .musicxml import compare_musicxml
from .musicxml_events import read_mxl


def check_file(path: Path, trials: int, seed: int, second_writer: bool, omr_ned: bool) -> dict:
    root = read_mxl(path)
    out = {"file": path.name, "checks": []}

    def record(name, report, want):
        got = report["differences"]
        ok = got == want and (bool(want) or report["notes"]["f1"] == 1.0)
        examples = [m for m in report["mismatches"] if want.get(m["kind"]) is None][:3]
        out["checks"].append(
            {"check": name, "ok": ok, "want": want, "got": got, "unexpected": examples}
        )

    t = time.time()
    rep = compare_musicxml(root, root)
    out["seconds_per_compare"] = round(time.time() - t, 2)
    out["notes"] = rep["notes"]["expected"]
    out["bars"] = rep["bars"]["expected"]
    out["problems"] = rep["problems"]["expected"]
    record("identity", rep, {})
    for name, rewrite in inject.REWRITES.items():
        record(f"rewrite: {name}", compare_musicxml(root, rewrite(root)), {})
    record("rewrite: all together", compare_musicxml(root, inject.all_rewrites(root)), {})
    for kind, error in inject.ERRORS.items():
        for k in range(trials):
            rng = random.Random(f"{seed}/{path.name}/{kind}/{k}")
            try:
                changed, want, where = error(root, rng)
            except inject.NoPlace:
                out["checks"].append({"check": f"error: {kind}", "ok": None, "no_place": True})
                break
            rep = compare_musicxml(root, changed)
            record(f"error: {kind}", rep, want)
            out["checks"][-1]["where"] = where
    for flag, key, f in (
        (second_writer, "second_writer", _music21),
        (omr_ned, "omr_ned", _omr_ned),
    ):
        if not flag:
            continue
        try:  # music21 refuses some files; that is a fact about music21, recorded
            out[key] = f(root) if f is _music21 else f(root, seed, path.name)
        except Exception as e:
            out[key] = {"error": f"{type(e).__name__}: {e}"}
    return out


def _music21(root) -> dict:
    import music21

    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "in.musicxml"
        src.write_bytes(etree.tostring(root, xml_declaration=True, encoding="UTF-8"))
        t = time.time()
        score = music21.converter.parse(str(src), forceSource=True)
        written = Path(score.write("musicxml", fp=str(Path(tmp) / "out.musicxml")))
        seconds = time.time() - t
        rep = compare_musicxml(root, written)
    examples = {}
    for m in rep["mismatches"]:
        examples.setdefault(m["kind"], [])
        if len(examples[m["kind"]]) < 3:
            examples[m["kind"]].append(m)
    return {
        "music21": music21.__version__,
        "seconds": round(seconds, 1),
        "f1": rep["notes"]["f1"],
        "bars_exact_share": rep["bars"]["exact_share"],
        "differences": rep["differences"],
        "examples": examples,
        "problems": rep["problems"]["got"],
    }


def _omr_ned(root, seed, name) -> dict:
    import musicdiff

    changed, _, _ = inject.wrong_pitch(root, random.Random(f"{seed}/{name}/omrned"))
    out = {"musicdiff": musicdiff.__version__ if hasattr(musicdiff, "__version__") else "?"}
    with tempfile.TemporaryDirectory() as tmp:
        a, b = Path(tmp) / "expected.musicxml", Path(tmp) / "got.musicxml"
        a.write_bytes(etree.tostring(root, xml_declaration=True, encoding="UTF-8"))
        for label, other in (("identity", root), ("one wrong pitch", changed)):
            b.write_bytes(etree.tostring(other, xml_declaration=True, encoding="UTF-8"))
            t = time.time()
            out[label] = omr_ned(b, a)
            out[label]["seconds"] = round(time.time() - t, 1)
    return out


def omr_ned(got: Path, expected: Path) -> dict:
    """musicdiff's OMR edit distance and OMR-NED of `got` against `expected` (two files)."""
    import contextlib
    import io

    import musicdiff

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        musicdiff.diff(
            str(got),
            str(expected),
            visualize_diffs=False,
            print_text_output=False,
            print_omr_ned_output=True,
        )
    text = buf.getvalue()
    values = json.loads(text[text.index("{") : text.rindex("}") + 1])
    return {"omr_ed": int(values["OMR-ED"]), "omr_ned": float(values["OMR-NED"])}


def _check(job):
    return check_file(*job)


def summary(results: list) -> str:
    rows = Counter()
    for r in results:
        for c in r["checks"]:
            rows[(c["check"], {True: "passed", False: "FAILED", None: "no place"}[c["ok"]])] += 1
    names = sorted({k[0] for k in rows}, key=lambda n: (not n.startswith("identity"), n))
    lines = ["| check | passed | failed | no place in file |", "|---|---|---|---|"]
    for n in names:
        lines.append(
            f"| {n} | {rows[(n, 'passed')]} | {rows[(n, 'FAILED')]} | {rows[(n, 'no place')]} |"
        )
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--second-writer", action="store_true")
    ap.add_argument("--omr-ned", action="store_true")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    jobs = [(f, args.trials, args.seed, args.second_writer, args.omr_ned) for f in args.files]
    results = []
    with multiprocessing.Pool(args.workers) as pool:
        for r in pool.imap(_check, jobs):
            bad = [c["check"] for c in r["checks"] if c["ok"] is False]
            print(
                f"{r['file']}: {r['notes']} notes, {r['bars']} bars, "
                f"{r['seconds_per_compare']} s, failed: {bad or 'none'}",
                flush=True,
            )
            results.append(r)
    print(summary(results))
    if args.json:
        args.json.write_text(json.dumps(results, indent=1, default=str) + "\n")
    return int(any(c["ok"] is False for r in results for c in r["checks"]))


if __name__ == "__main__":
    sys.exit(main())
