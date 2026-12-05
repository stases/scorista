"""Where the notes of the real validation pages are lost: for every part-bar that the
comparison with the page's MusicXML does not find exact, the first cause in the chain, decided
by comparing what the expected bar needs (noteheads, stems, beams and flags per stem, dots,
rests) with the predicted marks of the bar's cell and with what assembly read from them.

    python scripts/pipeline_check/real_attribution.py --run RUN --out OUT [--crops N]

RUN holds one folder per page with layout.json, symbols.json and page.musicxml (as written by
`real_to_musicxml.py`). OUT gets bars.jsonl (one line per part-bar that is not exact: page,
part, expected and found bar, cell, the comparison's difference kinds, the counts on both sides
and the cause), causes.json (counts per cause, per work and per instrument) and, with
--crops, crops of N part-bars sampled across causes (`crop`). Real pages are opened only
through `scripts/scan_look/realguard.py`.

The causes, checked in this order, the first that applies:

- layout: the bar is on one side only (missing or extra bar column), or no cell matches it.
- reader, notehead: the cell holds fewer or more noteheads than the bar has notes.
- reader, notehead class: the cell has more or fewer hollow noteheads than the bar.
- reader, rest: the rests of the cell differ in number or value from the bar's.
- reader, stem: a note that needs a stem has none, and no stem mark lies unattached in the cell.
- geometry, stem: the same, with a stem mark in the cell that assembly attached to nothing.
- reader, beam or flag: the notes of the bar need more beam levels and flags than the cell has
  marks for, and none lies unattached.
- geometry, beam: beam or flag marks that the stems do not reach (unattached), or a beam
  mark drawn thicker than one beam (two beams the reader took for one).
- reader, extra beam or flag: more levels than the bar needs.
- reader, dot / assembly, dot: dotted notes without dots: no dot mark in the cell, or dot
  marks that assembly attached to nothing.
- assembly, rhythm: the counts agree but the durations assembly read differ from the bar's.
- assembly, voices and onsets: the durations agree, the onsets do not.
- pitch (reader position, clef or key): only pitch, octave, alteration or key differences.
- tie, articulation: only those differences.
- stitcher or writer: the cell's events match the bar, the exported bar does not.
- page alone: only the meter differs (a page read alone has none printed; not counted as a
  loss).
- other.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scan_look"))
import realguard  # noqa: E402

from scorista import formats  # noqa: E402
from scorista.formats.schema import family  # noqa: E402

LEVELS = {"eighth": 1, "16th": 2, "32nd": 3, "64th": 4, "128th": 5}
STEMMED = {"half", "quarter", *LEVELS}
REST_TYPE = {
    "whole": "whole",
    "half": "half",
    "quarter": "quarter",
    "eighth": "8th",
    "16th": "16th",
    "32nd": "32nd",
    "breve": "doublewhole",
}
PITCH = {"pitch", "octave", "alter", "key", "accidental display", "spelling", "clef"}
INSTRUMENTS = ("violin 1", "violin 2", "viola", "cello")


def manifest():
    return realguard.manifest(Path(os.environ["SCORISTA_DATA"]))


# ---- the expected bars: written values ----------------------------------------------------
def written_bars(xml_root) -> list:
    """Per part, per bar: the notated events (chords merged): kind, type, dots, grace,
    tuplet, notes."""
    out = []
    for part in xml_root.iter("part"):
        bars = []
        for measure in part.findall("measure"):
            evs, last = [], None
            for el in measure.iter("note"):
                if el.get("print-object") == "no":
                    continue
                chord = el.find("chord") is not None
                rest = el.find("rest") is not None
                if chord and last is not None:
                    last["notes"] += 1
                    continue
                typ = (el.findtext("type") or "").strip()
                if rest and (el.find("rest").get("measure") == "yes" or not typ):
                    typ = "measure"
                last = {
                    "kind": "rest" if rest else "note",
                    "type": typ,
                    "dots": len(el.findall("dot")),
                    "grace": el.find("grace") is not None,
                    "tuplet": el.find("time-modification") is not None,
                    "notes": 0 if rest else 1,
                }
                evs.append(last)
            bars.append(evs)
        out.append(bars)
    return out


def needs(evs) -> dict:
    """What a bar's events need on the page."""
    notes = [e for e in evs if e["kind"] == "note"]
    main = [e for e in notes if not e["grace"]]
    return {
        "heads": sum(e["notes"] for e in notes),
        "hollow": sum(e["notes"] for e in notes if e["type"] in ("half", "whole", "breve")),
        "stems": sum(1 for e in main if e["type"] in STEMMED),
        "levels": sorted(LEVELS.get(e["type"], 0) for e in main if e["type"] in STEMMED),
        "dots": sum(e["dots"] for e in main),
        "rests": sorted(REST_TYPE.get(e["type"], e["type"]) for e in evs if e["kind"] == "rest"),
        "tuplets": sum(1 for e in evs if e["tuplet"]),
        "grace": sum(1 for e in notes if e["grace"]),
    }


# ---- the predicted cell --------------------------------------------------------------------
def cell_columns(layout) -> list:
    """Per bar column of the page (systems left to right in reading order), the cell of each
    staff, top to bottom."""
    idx = formats.LayoutIndex(layout)
    cols = []
    for system in layout["systems"]:
        per_staff = [idx.staff_cells[st["id"]] for st in system["staves"]]
        for k in range(max(len(c) for c in per_staff)):
            cols.append([c[k] if k < len(c) else None for c in per_staff])
    return cols


def has(reading) -> dict:
    """What assembly read in a cell: the same quantities as `needs`, and the marks."""
    from scorista.assemble.cell import FLAG_COUNT, shape

    items = reading.items
    main = [it for it in items if it.kind == "note" and not it.grace]
    loose = Counter(family(m["cls"]) for m, _ in reading.loose)
    return {
        "heads": sum(len(it.heads) for it in items),
        "hollow": sum(1 for it in items for h in it.heads if shape(h["cls"]) != "black"),
        "stems": sum(1 for it in main if it.stem is not None),
        "levels": sorted(
            len({lv for lv, _ in it.beams})
            + sum(FLAG_COUNT.get(shape(f["cls"]), 1) for f in it.flags)
            for it in main
            if it.stem is not None
        ),
        "dots": sum(it.dots for it in main),
        "rests": sorted(shape(it.rest["cls"]) for it in items if it.kind == "rest"),
        "loose": dict(loose),
        "thick_beams": sum(
            1
            for it in main
            for _, b in it.beams
            if 2 * abs(b["geometry"]["offset"][1]) > 0.75 * reading_space(reading)
        ),
    }


def reading_space(reading) -> float:
    return reading.space


def durations(events) -> list:
    return sorted(
        (e["voice"], Fraction(e["onset"]), Fraction(e["duration"]))
        for e in events
        if not e["grace"]
    )


def cause(kinds: set, need: dict, got: dict, events_ok: bool | None) -> str:
    if kinds == {"time"}:
        return "page alone: meter not printed"
    kinds = kinds - {"time"}  # a page read alone states no meter (docs/editor/end-to-end.md)
    if need["heads"] != got["heads"]:
        return "reader: notehead " + ("missed" if got["heads"] < need["heads"] else "extra")
    if need["hollow"] != got["hollow"]:
        return "reader: notehead black or hollow"
    if need["rests"] != got["rests"]:
        return "reader: rest"
    if got["stems"] < need["stems"]:
        return "geometry: stem not attached" if got["loose"].get("stem") else "reader: stem missed"
    if sum(got["levels"]) < sum(need["levels"]):
        if got["loose"].get("beam") or got["loose"].get("flag"):
            return "geometry: beam or flag not attached"
        if got["thick_beams"]:
            return "geometry: two beams read as one"
        return "reader: beam or flag missed"
    if sum(got["levels"]) > sum(need["levels"]):
        return "reader or geometry: extra beam or flag"
    if got["levels"] != need["levels"]:
        return "geometry: beam levels on the wrong stems"
    if got["dots"] < need["dots"]:
        return "assembly: dot not attached" if got["loose"].get("dot") else "reader: dot missed"
    if got["dots"] > need["dots"]:
        return "reader or assembly: extra dot"
    if need["tuplets"] and kinds & {"duration", "onset"}:
        return "assembly: tuplet"
    if events_ok is True:
        return "stitcher or writer"
    if kinds & {"duration"}:
        return "assembly: rhythm"
    if kinds & {"onset", "voice"}:
        return "assembly: voices and onsets"
    if kinds and kinds <= PITCH:
        return "pitch, clef or key"
    if kinds and kinds <= {"tie"}:
        return "tie"
    if kinds and kinds <= {"articulation"}:
        return "articulation"
    if kinds & {"missing note", "extra note", "chord"}:
        return "notes differ, counts agree"
    return "other"


def attribute(run: Path, out: Path) -> list:
    from scorista.assemble import read_page
    from scorista.eval import compare_musicxml
    from scorista.eval.musicxml import _root

    pages = {f"{p.work}_p{p.page:03d}": p for p in manifest().values()}
    rows = []
    for folder in sorted(d for d in run.iterdir() if (d / "symbols.json").exists()):
        p = pages[folder.name]
        xml_path = realguard.read_real(p.xml, manifest(), Path)
        got_xml = (folder / "page.musicxml").read_text()
        rep = compare_musicxml(xml_path, got_xml)
        layout = formats.load(folder / "layout.json")
        symbols = formats.load(folder / "symbols.json")
        page = read_page(layout, symbols)
        for r in page.readings.values():
            r.space = formats.LayoutIndex(layout).staves[layout_cell(layout, r.cell)["staff"]][
                "staff_space"
            ]
        written = written_bars(_root(xml_path))
        cols = cell_columns(layout)
        by_bar = defaultdict(set)
        for m in rep["mismatches"]:
            by_bar[(m["part"], m["bar"], m["got_bar"])].add(m["kind"])
        for (part, i, j), kinds in sorted(by_bar.items(), key=str):
            row = {
                "page": folder.name,
                "work": p.work,
                "part": part,
                "bar": i,
                "got_bar": j,
                "kinds": sorted(kinds),
            }
            if i is None or j is None or j >= len(cols) or part - 1 >= len(cols[j]):
                row["cause"] = "layout: bar missing or extra"
                rows.append(row)
                continue
            cid = cols[j][part - 1]
            if cid is None or part - 1 >= len(written) or i >= len(written[part - 1]):
                row["cause"] = "layout: no cell for the bar"
                rows.append(row)
                continue
            need = needs(written[part - 1][i])
            got = has(page.readings[cid])
            row |= {"cell": cid, "need": need, "has": got}
            row["cause"] = cause(kinds, need, got, None)
            rows.append(row)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "bars.jsonl", "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    summary = {
        "part-bars not exact": len(rows),
        "causes": dict(Counter(r["cause"] for r in rows).most_common()),
        "per work": {
            w: dict(Counter(r["cause"] for r in rows if r["work"] == w).most_common())
            for w in sorted({r["work"] for r in rows})
        },
        "per instrument": {
            INSTRUMENTS[k]: dict(
                Counter(r["cause"] for r in rows if r["part"] == k + 1).most_common(6)
            )
            for k in range(4)
        },
    }
    (out / "causes.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))
    return rows


def layout_cell(layout, cid):
    return next(c for c in layout["cells"] if c["id"] == cid)


# ---- crops ---------------------------------------------------------------------------------
def crop(run: Path, row: dict, path: Path) -> None:
    """The scan around the bar's cell with the predicted marks drawn (noteheads blue, stems
    green, beams and flags red, dots and rests orange, others grey), and as text below: the
    expected and the found bar of the comparison, the counts and the cause."""
    from PIL import Image, ImageDraw

    from scorista.eval.musicxml import parse

    folder = run / row["page"]
    p = {f"{q.work}_p{q.page:03d}": q for q in manifest().values()}[row["page"]]
    layout = formats.load(folder / "layout.json")
    symbols = formats.load(folder / "symbols.json")
    idx = formats.LayoutIndex(layout)
    cell = idx.cells[row["cell"]]
    st = idx.staves[cell["staff"]]
    s = st["staff_space"]
    x0, x1 = idx.cell_x_range(row["cell"])
    top, bottom = st["lines"][0][0][1], st["lines"][4][0][1]
    box = (int(x0 - 2 * s), int(top - 5 * s), int(x1 + 2 * s), int(bottom + 5 * s))
    image = realguard.read_real(p.full, manifest(), lambda f: Image.open(f).convert("RGB"))
    img = image.crop(box)
    d = ImageDraw.Draw(img)
    colours = {
        "notehead": (40, 90, 230),
        "stem": (20, 160, 60),
        "beam": (220, 30, 30),
        "flag": (220, 30, 30),
        "dot": (240, 140, 0),
        "rest": (240, 140, 0),
    }
    for m in symbols["marks"]:
        if m["cell"] != row["cell"]:
            continue
        b = [m["box"][0] - box[0], m["box"][1] - box[1], m["box"][2] - box[0], m["box"][3] - box[1]]
        d.rectangle(b, outline=colours.get(family(m["cls"]), (150, 150, 150)))
    exp = parse(realguard.read_real(p.xml, manifest(), Path))["parts"][row["part"] - 1]["bars"]
    got = parse((folder / "page.musicxml").read_text())["parts"][row["part"] - 1]["bars"]

    def show(evs):
        return " ".join(
            (
                "r"
                if e["kind"] == "rest"
                else "".join(n["step"] + str(n["octave"]) for n in e["notes"])
            )
            + f":{e['duration']}"
            for e in evs
        )

    text = [
        f"{row['page']} part {row['part']} bar {row['bar']} cell {row['cell']}: {row['cause']}",
        f"kinds {row['kinds']}",
        "want " + show(exp[row["bar"]]["events"])[:180],
        "got  " + show(got[row["got_bar"]]["events"])[:180],
        f"need {row['need']}"[:180],
        f"has  { {k: v for k, v in row['has'].items()} }"[:180],
    ]
    w = max(img.width, 1200)
    sheet = Image.new("RGB", (w, img.height + 16 * len(text) + 8), "white")
    sheet.paste(img, (0, 0))
    dd = ImageDraw.Draw(sheet)
    for k, line in enumerate(text):
        dd.text((4, img.height + 4 + 16 * k), line, fill=(0, 0, 0))
    sheet.save(path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--crops", type=int, default=0)
    args = ap.parse_args(argv)
    rows = attribute(args.run, args.out)
    if args.crops:
        rng = random.Random(0)
        with_cell = [r for r in rows if "cell" in r]
        by = defaultdict(list)
        for r in with_cell:
            by[r["cause"]].append(r)
        picked = []
        per = max(1, args.crops // max(len(by), 1))
        for rs in by.values():
            picked += rng.sample(rs, min(per, len(rs)))
        (args.out / "crops").mkdir(exist_ok=True)
        index = []
        for k, r in enumerate(picked):
            name = f"{k:03d}-{r['cause'].replace(':', '').replace(' ', '_')}.png"
            crop(args.run, r, args.out / "crops" / name)
            index.append(
                {"file": name, **{x: r[x] for x in ("page", "part", "bar", "cell", "cause")}}
            )
        (args.out / "crops" / "index.json").write_text(json.dumps(index, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
