"""Round trip of rendered scores: ground-truth stitcher input in, MusicXML out, compared with
the score's original MusicXML note by note.

    python scripts/score/roundtrip.py SET_DIR --split render_validation --json OUT [--blind]

For each score of the split in a rendered set (<set>/<score>/<variant>/pages/...), the
stitcher input is built from the ground truth (`truth_input`), stitched, exported, checked
against the MusicXML 4.0 schema and by Verovio (bars and notes per bar and part), and read
back with `scorista.eval.musicxml_events.source_events`, the independent reader of the
original `<score>.mxl`. A development comparison, not the official one of `scorista.eval`:

- An item is a note (step, alter, octave, tie start) or a rest of an event, with the event's
  onset, duration, grace flag and voice. Items the original hides are left out of precision
  and recall and counted apart (no assembler sees them).
- Items match when all fields agree; voices are compared up to a renaming per part and bar
  (the renaming that matches most items).
- A bar (one part, one bar) is exact when every item of it matches.
- Every unmatched item is sorted into a category: an item of the original paired with one
  of the export at the same onset that differs in one field (alter, octave, step, tie,
  duration, voice), else missing (in the original only) or extra (in the export only).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import checks  # noqa: E402
import truth_input  # noqa: E402

from scorista.eval.musicxml_events import read_mxl, source_events  # noqa: E402
from scorista.export import musicxml  # noqa: E402
from scorista.stitch import build_score  # noqa: E402

SPLITS = Path(__file__).parents[2] / "splits" / "quartets.tsv"


def items(events: list) -> list:
    """(fields without voice, voice, visible) per note or rest of a bar's events."""
    out = []
    for e in events:
        base = (e["onset"], e["duration"], e["grace"])
        if e["kind"] == "rest":
            out.append(((*base, "rest", None, None, None, None), e["voice"], e["visible"]))
        for step, alter, octave, tie in e["notes"]:
            out.append(((*base, "note", step, alter, octave, tie), e["voice"], e["visible"]))
    return out


FIELDS = ("onset", "duration", "grace", "kind", "step", "alter", "octave", "tie")


def compare_bar(src: list, got: list) -> tuple[int, list]:
    """Matched items and the categorised differences of one part in one bar."""
    a = [x for x in src if x[2]]
    hidden = len(src) - len(a)
    b = list(got)
    # voice renaming: the pairing of voices that matches the most items
    pairs = Counter()
    for fa, va, _ in a:
        for fb, vb, _ in b:
            if fa == fb:
                pairs[(va, vb)] += 1
    rename, used = {}, set()
    for (va, vb), _ in pairs.most_common():
        if va not in rename and vb not in used:
            rename[va] = vb
            used.add(vb)
    matched = 0
    for x in list(a):
        y = next((y for y in b if y[0] == x[0] and rename.get(x[1]) == y[1]), None)
        if y is not None:
            a.remove(x)
            b.remove(y)
            matched += 1
    diffs = [("hidden in the original", None)] * hidden
    for x in list(a):
        same = [y for y in b if y[0][0] == x[0][0] and y[0][3] == x[0][3]]
        best = min(
            same, key=lambda y: sum(p != q for p, q in zip(x[0], y[0], strict=True)), default=None
        )
        if best is None:
            continue
        differ = [f for f, p, q in zip(FIELDS, x[0], best[0], strict=True) if p != q]
        if len(differ) > 1 and set(differ) != {"step", "octave"}:
            continue
        cat = "pitch" if set(differ) == {"step", "octave"} else differ[0] if differ else "voice"
        a.remove(x)
        b.remove(best)
        diffs.append((cat, (x, best)))
    diffs += [(f"missing {x[0][3]}", (x, None)) for x in a]
    diffs += [(f"extra {y[0][3]}", (None, y)) for y in b]
    return matched, diffs


def check_score(score_dir: Path, mxl: Path, blind: bool, symbols: bool = True) -> dict:
    t0 = time.time()
    pages = truth_input.score_input(score_dir, symbols=symbols, blind_layout=blind)
    score = build_score(pages, score_dir.name)
    xml = musicxml(score)
    xsd = checks.xsd_problems(xml)
    n_vrv, vrv = checks.verovio_counts(xml)
    n_bars, ours = checks.score_counts(score)
    vrv_diff = sorted(k for k in set(vrv) | set(ours) if vrv[k] != ours[k])
    src = source_events(read_mxl(mxl))
    got = source_events(read_mxl_text(xml))
    numbers = {b["index"]: b["number"] for b in score["bars"]}
    out = Counter()
    examples: dict = {}
    for key in sorted(set(src) | set(got)):
        s_items, g_items = items(src.get(key, [])), items(got.get(key, []))
        matched, diffs = compare_bar(s_items, g_items)
        out["items original"] += sum(1 for x in s_items if x[2])
        out["items export"] += len(g_items)
        out["items matched"] += matched
        out["bars"] += 1
        real = [d for d in diffs if d[0] != "hidden in the original"]
        out["bars exact"] += not real
        for cat, detail in diffs:
            out[f"category {cat}"] += 1
            if detail is not None and len(examples.setdefault(cat, [])) < 3:
                examples[cat].append(
                    {
                        "score": score_dir.parent.name,
                        "part": key[0] + 1,
                        "bar": numbers.get(key[1]),
                        "bar_index": key[1],
                        "original": _show(detail[0]),
                        "export": _show(detail[1]),
                    }
                )
    flags = Counter(f["kind"] for f in score["flags"])
    return {
        "counts": dict(out),
        "examples": examples,
        "bars": {
            "original": len({k[1] for k in src}),
            "export": len(score["bars"]),
            "verovio": n_vrv,
            "verovio_expected": n_bars,
        },
        "verovio_note_count_differences": [list(k) for k in vrv_diff[:20]],
        "verovio_bars_with_other_note_counts": len(vrv_diff),
        "xsd_problems": xsd[:10],
        "flags": dict(flags),
        "flag_examples": score["flags"][:10],
        "seconds": round(time.time() - t0, 1),
    }


def read_mxl_text(xml: str):
    from lxml import etree

    return etree.fromstring(xml.encode(), etree.XMLParser(resolve_entities=False, no_network=True))


def _show(x) -> str | None:
    if x is None:
        return None
    f, voice, _ = x
    return " ".join(f"{k}={v}" for k, v in zip(FIELDS, f, strict=True) if v is not None) + (
        f" voice={voice}"
    )


def split_scores(split: str) -> list:
    rows = [line.split("\t") for line in SPLITS.read_text(encoding="utf-8").splitlines()[1:]]
    return [r[0] for r in rows if r[1] == split]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("set", type=Path)
    ap.add_argument("--split", default="render_validation")
    ap.add_argument("--scores", nargs="*", help="score ids (default: every score of the split)")
    ap.add_argument("--blind", action="store_true", help="drop parts and bar numbers of layouts")
    ap.add_argument("--no-symbols", action="store_true", help="pages as (layout, events, text)")
    ap.add_argument("--json", type=Path, required=True)
    args = ap.parse_args(argv)
    result, total = {}, Counter()
    for sid in args.scores or split_scores(args.split):
        variants = sorted((args.set / sid).glob("s*/pages"))
        if not variants:
            print(sid, "not rendered", flush=True)
            continue
        score_dir = variants[0].parent
        try:
            r = check_score(
                score_dir, args.set / sid / f"{sid}.mxl", args.blind, not args.no_symbols
            )
        except Exception as exc:  # report and go on with the next score
            r = {"error": f"{type(exc).__name__}: {exc}"}
        result[sid] = r
        total.update(r.get("counts", {}))
        print(
            sid,
            json.dumps({k: r.get(k) for k in ("counts", "bars", "error", "seconds")}),
            flush=True,
        )
    summary = dict(total)
    if total["items export"]:
        summary["precision"] = total["items matched"] / total["items export"]
        summary["recall"] = total["items matched"] / total["items original"]
        summary["bars exact share"] = total["bars exact"] / total["bars"]
    args.json.write_text(json.dumps({"summary": summary, "scores": result}, indent=1) + "\n")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
