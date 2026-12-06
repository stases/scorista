"""Orchestral scores through assembly, the stitcher and the MusicXML writer, from rendered
pages with full truth (docs/stitch-parts.md).

1. `render`: OpenScore orchestral scores (paths under `$SCORISTA_DATA/openscore/`, or absolute
   paths of other scores) rendered
   by the generator into OUT/<score>/s<seed>-full/ with every staff shown (the generator's
   pages with hidden staves fail on Verovio's system dividers, so `condensed` below hides
   staves instead).
2. `predict`: the whole page pipeline (`scorista.pipeline.read_page`, ONNX models folder) on
   every rendered page; stage files to RUN/<score>/<variant>/pages/<page>/.
3. `pages`: the pages task orch-pipeline rendered (`$SCORISTA_DATA/tmp/orch/rendered/<set>/`,
   a selection of pages per score) and its pipeline run on them, each page a document of its
   own, against the same page through stitcher and writer from its truth (orchestra), or
   against the source MusicXML where the page holds the whole song (songs: the source has the
   piano as one part on two staves, the truth layout as two parts).
4. `measure`: every variant in each mode, compared with the source MusicXML by
   `scorista.eval.compare_musicxml`; writes OUT/report-<label>.json and prints a table.

Modes (what the stitcher is given; symbols are the truth marks except in `predicted`):
- `truth`: the truth layout (staff parts and bar indices known) and the truth text;
- `blind`: the truth layout as the pipeline would give it: staff parts, bar numbers and bar
  indices removed, no text (no text reader exists);
- `condensed`: `blind` with every staff that only rests in a system removed from it (not on
  the first system), as an engraving that hides resting staves prints it;
- `short`: `blind` with the last two staves of every system split off as systems of one
  staff, what the pipeline makes when the layout model's system box stops short
  (`pipeline.layout.build_layout`: "a staff in no system box is a system of its own");
- `fragments`: `blind` with every system split into one system per staff (no system box);
- `predicted`: the pipeline's own layout and marks (RUN from `predict`).

The source is compared at written pitch (its `transpose` elements removed): the pages print
written pitch and the writer exports what is printed. `rows right` counts the staves whose part
is the truth's (blind and fragments: the staves keep their truth ids), braced pairs as one part.

    python scripts/pipeline_check/orch_stitch.py render OUT --seeds 1 2 --scores REL ...
    python scripts/pipeline_check/orch_stitch.py predict OUT --models DIR --run RUN
    python scripts/pipeline_check/orch_stitch.py pages RENDERED --run RUN --out OUT --label L
    python scripts/pipeline_check/orch_stitch.py measure OUT --label L [--run RUN] \
        [--modes MODE ...] [--scores ID ...] [--workers W]
"""

from __future__ import annotations

import argparse
import copy
import itertools
import json
import multiprocessing
import os
import re
import shutil
import sys
import traceback
from collections import Counter
from pathlib import Path

from lxml import etree

from scorista import formats

MODES = ("truth", "blind", "condensed", "short", "fragments", "predicted")


def data() -> Path:
    return Path(os.environ["SCORISTA_DATA"])


# ---- render ---------------------------------------------------------------------------------
def render(args) -> None:
    from scorista.generator import pagesettings, source, write

    for rel in args.scores:
        path = Path(rel) if Path(rel).is_absolute() else data() / "openscore" / rel
        sid = path.stem
        folder = args.out / sid
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, folder / path.name)
        src = source.prepare(folder / path.name, folder / "source.mei")
        for seed in args.seeds:
            name = f"s{seed}-full"
            if (folder / name / "score.json").exists():
                continue
            settings = {**pagesettings.sample(seed), "hide_empty_staves": False}
            try:
                s = write.write_score(src, folder / name, settings, None, sid, variant=name)
                print(sid, name, s["pages"], "pages", flush=True)
            except Exception as e:
                shutil.rmtree(folder / name, ignore_errors=True)
                print(sid, name, "failed:", type(e).__name__, e, flush=True)


# ---- predict --------------------------------------------------------------------------------
def predict(args) -> None:
    from PIL import Image

    from scorista.pipeline.read import load_models, read_page

    models = load_models(args.models, threads=args.threads)
    for variant in variants(args.out):
        for page in sorted(p for p in (variant / "pages").iterdir() if p.is_dir()):
            out = args.run / variant.parent.name / variant.name / "pages" / page.name
            if (out / "symbols.json").exists():
                continue
            with Image.open(page / "page.png") as im:
                files = read_page(im.convert("L"), models, f"orch/{page.name}", int(page.name))
            out.mkdir(parents=True, exist_ok=True)
            for name, obj in files.items():
                formats.dump(obj, out / name)
            print(out, flush=True)


# ---- layouts as the pipeline would give them -----------------------------------------------
def blind(layout: dict) -> dict:
    """The layout without what the pipeline does not know: staff parts, bar numbers and
    indices."""
    out = copy.deepcopy(layout)
    out["kind"] = "prediction"
    for s in out["systems"]:
        for st in s["staves"]:
            st["part"] = None
    for c in out["cells"]:
        c["bar"] = {"number": None, "index": None, "count": c["bar"]["count"]}
    return out


def split(layout: dict, short: bool) -> dict:
    """Each system cut after its first staff, or (`short`) above its last two staves; every staff
    below the cut a system of its own: barlines cut to the staff's crossing and ink, a group
    kept with the piece that holds its first staff (as `pipeline.layout.groups_of` assigns a
    box to one system)."""
    out = blind(layout)
    systems = []
    for s in out["systems"]:
        cut = max(1, len(s["staves"]) - 2) if short else 1
        pieces = [s["staves"][:cut]] + [[st] for st in s["staves"][cut:]]
        for k, staves in enumerate(pieces):
            ids = {st["id"] for st in staves}
            top, bottom = staves[0]["lines"][0][0][1], staves[-1]["lines"][4][0][1]
            barlines, renamed = [], {}
            for b in s["barlines"]:
                cross = [c for c in b["crossings"] if c["staff"] in ids]
                ink = [
                    [max(a, top), min(z, bottom)] for a, z in b["ink"] if a <= bottom and z >= top
                ]
                renamed[b["id"]] = f"{b['id']}-{k}" if k else b["id"]
                if not cross:  # a barline of a multi-bar rest's other staves
                    continue
                barlines.append(
                    {
                        **b,
                        "id": renamed[b["id"]],
                        "crossings": cross,
                        "ink": ink if b["ink"] else [],
                    }
                )
            for c in out["cells"]:  # each piece's cells name its own barlines
                if c["staff"] in ids:
                    c["left"], c["right"] = (renamed.get(c[x], c[x]) for x in ("left", "right"))
            groups = [
                {**g, "staves": [x for x in g["staves"] if x in ids]}
                for g in s["groups"]
                if g["staves"][0] in ids
            ]
            sid = s["id"] if k == 0 else f"{s['id']}-{k}"
            systems.append(
                {**s, "id": sid, "staves": staves, "barlines": barlines, "groups": groups}
            )
    out["systems"] = systems
    return out


def condensed(layout: dict, symbols: dict, events: dict, first: bool) -> tuple:
    """`blind` without the staves that only rest in their system (all but the system's top
    staff kept on the score's first system, `first`)."""
    out, symbols = blind(layout), copy.deepcopy(symbols)
    sounding = {c["cell"] for c in events["cells"] if any(e["notes"] for e in c["events"])}
    cells: dict = {}
    for c in out["cells"]:
        cells.setdefault(c["staff"], []).append(c["id"])
    drop = set()
    for k, s in enumerate(out["systems"]):
        if first and k == 0:
            continue
        resting = [st["id"] for st in s["staves"] if not set(cells.get(st["id"], [])) & sounding]
        drop |= set(resting[: len(s["staves"]) - 1])
    for s in out["systems"]:
        s["staves"] = [st for st in s["staves"] if st["id"] not in drop]
        for b in s["barlines"]:
            b["crossings"] = [c for c in b["crossings"] if c["staff"] not in drop]
        for g in s["groups"]:
            g["staves"] = [x for x in g["staves"] if x not in drop]
        s["groups"] = [g for g in s["groups"] if g["staves"]]
    gone = {c["id"] for c in out["cells"] if c["staff"] in drop}
    out["cells"] = [c for c in out["cells"] if c["id"] not in gone]
    out["text_blocks"] = [t for t in out["text_blocks"] if t["owner"] not in gone | drop]
    symbols["marks"] = [m for m in symbols["marks"] if m["staff"] not in drop]
    return out, symbols


# ---- measure --------------------------------------------------------------------------------
def variants(root: Path) -> list:
    return sorted(v for v in root.glob("*/s*") if (v / "score.json").exists())


def written(source: Path):
    """The source MusicXML at written pitch: its transpose elements removed."""
    from scorista.eval.musicxml_events import read_mxl

    root = read_mxl(source)
    for t in list(root.iter("transpose")):
        t.getparent().remove(t)
    return root


def expected_rows(layout: dict, parts: list, staves: list) -> dict:
    """staff id -> index of its score part: the generator's parts are one per staff, the
    source's parts have `staves` staves each (a piano two)."""
    index = [k for k, n in enumerate(staves) for _ in range(n)]  # generator part -> source
    rank = {p["id"]: index[k] for k, p in enumerate(parts) if k < len(index)}
    return {st["id"]: rank[st["part"]] for s in layout["systems"] for st in s["staves"]}


def source_staves(root) -> list:
    """The staves of each part of a MusicXML score."""
    return [max([int(x.text) for x in p.iter("staves")] or [1]) for p in root.iter("part")]


def run_variant(job) -> dict:
    variant, mode, run = job
    from scorista.assemble import assemble_page
    from scorista.eval import compare_musicxml
    from scorista.export import musicxml
    from scorista.stitch import build

    sid = variant.parent.name
    row = {"score": sid, "variant": variant.name, "mode": mode}
    truth_score = formats.load(variant / "score.json")
    pages, staff_rows = [], {}
    original = next(f for f in variant.parent.iterdir() if f.stem == sid and f.suffix != ".mei")
    staves = source_staves(written(original))
    try:
        for page in sorted(p for p in (variant / "pages").iterdir() if p.is_dir()):
            layout = formats.load(page / "layout.json")
            symbols = formats.load(page / "symbols.json")
            text = formats.load(page / "text.json")
            want = expected_rows(layout, truth_score["parts"], staves)
            if mode != "truth":
                text = None
            if mode in ("blind", "short", "fragments"):
                layout = split(layout, mode == "short") if mode != "blind" else blind(layout)
            if mode == "condensed":
                events = formats.load(page / "events.json")
                layout, symbols = condensed(layout, symbols, events, not pages)
            if mode == "predicted":
                pred = run / sid / variant.name / "pages" / page.name
                layout, symbols = (formats.load(pred / f) for f in ("layout.json", "symbols.json"))
            staff_rows.update({(len(pages), k): v for k, v in want.items()})
            pages.append((layout, assemble_page(layout, symbols), text, symbols))
        b = build._Builder([build.Page(k, *p) for k, p in enumerate(pages)], sid)
        score = b.run()
        xml = musicxml(score)
        if mode not in ("truth", "predicted"):
            index = {p["id"]: k for k, p in enumerate(score["parts"])}
            got = {
                key: index[getattr(b, "score_part", {}).get(pid, pid)]
                for key, pid in b.staff_part.items()
            }
            row["rows"] = len(got)  # the staves the stitcher was given
            row["rows right"] = sum(staff_rows[key] == v for key, v in got.items())
            # the staves read into a wrong part, by the flag their system carries
            flagged = {}
            for f in score["flags"]:
                if f["kind"] in ("parts", "hidden staves"):
                    flagged.setdefault(f["detail"].split(":")[0], f["kind"])
            layout = [f["detail"] for f in score["flags"] if f["kind"] == "layout"]
            wrong = Counter()
            for pg, system in b.systems:
                kind = flagged.get(f"page {pg.k + 1} system {system['id']}", "no flag")
                ids = getattr(b, "joined", {}).get((pg.k, system["id"]), [system["id"]])
                named = [d for d in layout if d.startswith(f"page {pg.k + 1}:")]
                if kind == "no flag" and any(
                    re.search(rf"(?<![\w-]){re.escape(x)}(?![\w-])", d) for x in ids for d in named
                ):
                    kind = "layout"
                for st in system["staves"]:
                    key = (pg.k, st["id"])
                    wrong[kind] += key in got and staff_rows[key] != got[key]
            row["wrong rows by flag"] = dict(wrong)
        row["flags"] = dict(Counter(f["kind"] for f in score["flags"]))
        row["part flags"] = [f["detail"] for f in score["flags"] if f["kind"] == "parts"][:3]
    except Exception as e:  # scored as an empty export
        row["failed"] = f"{type(e).__name__}: {e}"
        row["traceback"] = traceback.format_exc(limit=6)
        xml = ""
    rep = compare_musicxml(written(original), xml)
    exp, got = rep["notes"]["expected"], rep["notes"]["got"]
    found = rep["notes"]["found"]
    from scorista.eval.musicxml import parse

    src = parse(written(original))
    try:
        out = parse(xml)
    except Exception:
        out = {"parts": []}
    row.update(
        {
            "parts expected": len(src["parts"]),
            "parts got": len(out["parts"]),
            "bars expected": len(src["parts"][0]["bars"]),
            "bars got": sorted({len(p["bars"]) for p in out["parts"]}),
            "notes expected": exp,
            "notes got": got,
            "notes found": found,
            "part-bars expected": rep["bars"]["expected"],
            "part-bars exact": rep["bars"]["exact"],
            "kinds": dict(Counter(m["kind"] for m in rep["mismatches"]).most_common(6)),
        }
    )
    return row


def f1(found, exp, got) -> float:
    p, r = found / max(got, 1), found / max(exp, 1)
    return 2 * p * r / max(p + r, 1e-9)


def measure(args) -> None:
    chosen = [v for v in variants(args.out) if not args.scores or v.parent.name in args.scores]
    jobs = [(v, m, args.run) for m in args.modes for v in chosen]
    with multiprocessing.Pool(args.workers) as pool:
        rows = pool.map(run_variant, jobs, chunksize=1)
    summary = {}
    for m in args.modes:
        rs = [r for r in rows if r["mode"] == m]
        t = Counter()
        for r in rs:
            for k in ("notes expected", "notes got", "notes found", "part-bars expected"):
                t[k] += r[k]
            t["part-bars exact"] += r["part-bars exact"]
            t["rows"] += r.get("rows", 0)
            t["rows right"] += r.get("rows right", 0)
            for k, v in r.get("wrong rows by flag", {}).items():
                t[f"wrong rows, {k}"] += v
            t["parts right"] += r["parts expected"] == r["parts got"]
            t["bars right"] += r["bars got"] == [r["bars expected"]]
            t["failed"] += "failed" in r
        summary[m] = {
            "variants": len(rs),
            **t,
            "notes F1": round(f1(t["notes found"], t["notes expected"], t["notes got"]), 4),
            "exact share": round(t["part-bars exact"] / max(t["part-bars expected"], 1), 4),
        }
    out = args.out / f"report-{args.label}.json"
    out.write_text(json.dumps({"summary": summary, "rows": rows}, indent=1))
    for m, s in summary.items():
        print(m, json.dumps(s))
    for r in rows:
        keep = ("score", "variant", "mode", "parts got", "bars got", "part-bars exact", "failed")
        print({k: r.get(k) for k in keep}, r.get("rows right"), "/", r.get("rows"))


def run_page(job) -> dict:
    """One page of the other task's renders as a document of its own: the truth (layout with
    its parts, events, marks) through stitcher and writer is the reference; `blind` (truth
    marks, the layout without parts) and `predicted` (the pipeline's layout and marks of RUN)
    are compared with it, a page alone (`single_page`)."""
    page, run, mode = job
    from scorista.assemble import assemble_page
    from scorista.eval import compare_musicxml
    from scorista.eval.round_trip import linked
    from scorista.export import musicxml
    from scorista.stitch import build_score

    name = "/".join(page.parts[-5:-2] + page.parts[-1:])
    row = {"page": name, "mode": mode}
    layout, symbols = formats.load(page / "layout.json"), formats.load(page / "symbols.json")
    events = linked(formats.load(page / "events.json"), symbols, formats.load(page / "truth.json"))
    ref = musicxml(build_score([(layout, events, None, symbols)]))
    truth = formats.load(page.parents[1] / "score.json")
    first = min(c["bar"]["index"] for c in layout["cells"])
    last = max(c["bar"]["index"] + c["bar"]["count"] for c in layout["cells"])
    whole = (first, last) == (0, len(truth["bars"]))
    source = page.parents[2] / "source.musicxml"
    if page.parts[-4].startswith("song"):
        if not whole or not source.exists():
            return {**row, "skipped": "a song page that is not the whole song"}
        # the source has the piano as one part on two staves, as the stitcher makes it now
        ref = etree.tostring(written(source))
    if mode == "blind":
        layout = blind(layout)
    else:
        pred = run / Path(*page.parts[-5:-2]) / page.name
        if not (pred / "symbols.json").exists():
            return {**row, "skipped": "no prediction"}
        layout, symbols = (formats.load(pred / f) for f in ("layout.json", "symbols.json"))
    try:
        score = build_score([(layout, assemble_page(layout, symbols), None, symbols)])
        xml = musicxml(score)
        row["flags"] = dict(Counter(f["kind"] for f in score["flags"]))
        row["parts got"] = len(score["parts"])
    except Exception as e:
        row["failed"] = f"{type(e).__name__}: {e}"
        xml = ""
    rep = compare_musicxml(ref, xml, single_page=True)
    root = etree.fromstring(ref if isinstance(ref, bytes) else ref.encode())
    row["parts expected"] = sum(1 for _ in root.iter("score-part"))
    row.update(
        {
            "staves": sum(len(s["staves"]) for s in layout["systems"]),
            "systems": [len(s["staves"]) for s in layout["systems"]],
            **{f"notes {k}": rep["notes"][k] for k in ("expected", "got", "found")},
            "part-bars expected": rep["bars"]["expected"],
            "part-bars exact": rep["bars"]["exact"],
        }
    )
    return row


def pages(args) -> None:
    found = sorted(args.rendered.glob("*/*/*/pages/[0-9]*"))
    found = [p for p in found if p.parts[-5] in args.sets]
    jobs = [(p, args.run, m) for m in ("blind", "predicted") for p in found]
    with multiprocessing.Pool(args.workers) as pool:
        rows = [r for r in pool.map(run_page, jobs, chunksize=1) if "skipped" not in r]
    summary = {}
    for m, kind in itertools.product(("blind", "predicted"), ("orchestra", "songs")):
        t = Counter()
        song = kind == "songs"
        for r in (r for r in rows if r["mode"] == m and ("/song" in r["page"]) == song):
            for k in ("notes expected", "notes got", "notes found"):
                t[k] += r[k]
            t["part-bars expected"] += r["part-bars expected"]
            t["part-bars exact"] += r["part-bars exact"]
            t["pages"] += 1
            t["parts right"] += r.get("parts got") == r["parts expected"]
            t["failed"] += "failed" in r
        summary[f"{m} {kind}"] = {
            **t,
            "notes F1": round(f1(t["notes found"], t["notes expected"], t["notes got"]), 4),
            "exact share": round(t["part-bars exact"] / max(t["part-bars expected"], 1), 4),
        }
    out = args.out / f"report-pages-{args.label}.json"
    out.write_text(json.dumps({"summary": summary, "rows": rows}, indent=1))
    for m, s in summary.items():
        print(m, json.dumps(s))
    for r in rows:
        keep = ("page", "mode", "systems", "parts expected", "parts got", "part-bars exact")
        print({k: r.get(k) for k in keep}, r.get("failed", ""))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="step", required=True)
    r = sub.add_parser("render")
    r.add_argument("out", type=Path)
    r.add_argument("--seeds", type=int, nargs="+", default=[1])
    r.add_argument("--scores", nargs="+", required=True)
    p = sub.add_parser("predict")
    p.add_argument("out", type=Path)
    p.add_argument("--models", type=Path, required=True)
    p.add_argument("--run", type=Path, required=True)
    p.add_argument("--threads", type=int, default=8)
    m = sub.add_parser("measure")
    m.add_argument("out", type=Path)
    m.add_argument("--label", required=True)
    m.add_argument("--run", type=Path)
    m.add_argument("--modes", nargs="+", choices=MODES, default=list(MODES[:5]))
    m.add_argument("--workers", type=int, default=4)
    m.add_argument("--scores", nargs="*", help="score folders to measure (default: all)")
    g = sub.add_parser("pages")
    g.add_argument("rendered", type=Path, help="the other task's rendered sets")
    g.add_argument("--run", type=Path, required=True, help="its pipeline run on them")
    g.add_argument("--sets", nargs="+", default=["a4"])
    g.add_argument("--out", type=Path, required=True)
    g.add_argument("--label", required=True)
    g.add_argument("--workers", type=int, default=4)
    args = ap.parse_args(argv)
    {"render": render, "predict": predict, "measure": measure, "pages": pages}[args.step](args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
