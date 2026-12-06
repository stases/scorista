"""Measure the assembler on rendered ground truth: truth symbols in, truth events expected.

    python -m scorista.assemble.measure --set m1-quartets-v2 --split render_validation \
        --out DIR [--damage delete|shift|relabel --rate 0.03] [--limit N] [--workers 8]

A cell matches when its visible events agree with the ground truth in kind, onset, duration,
voice (up to renaming), grace, the staff positions of its notes, tie starts and
articulations (as sets). Pitch is not compared: the assembler passes staff positions; a
truth note's position is that of its notehead mark (truth.json links them). Events the
score hides are left out of the truth, and cells that hold any are counted apart.

Writes DIR/summary.json, DIR/cells.jsonl (one line per mismatched or flagged cell) and, for
each error category, crops of three example cells (DIR/crops/<category>-<n>.png, listed with
their page and cell in DIR/crops/index.json).

With --damage, the marks are first damaged at the given rate (`damage`), and the summary
also counts how often a flag fires on damaged and on undamaged cells.
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import random
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from pathlib import Path

from scorista import formats
from scorista.checks import flags
from scorista.formats import geometry as geo
from scorista.formats.schema import family
from scorista.generator import vocabulary

from .page import read_page


def data_root() -> Path:
    return Path(os.environ.get("SCORISTA_DATA", "/nvmestore/thadziv/scorista"))


def pages_of(set_name: str, split: str) -> list:
    root = data_root() / "rendered" / set_name
    out = []
    for line in (root / "manifest.jsonl").read_text().splitlines():
        rec = json.loads(line)
        if rec.get("split") != split or not rec.get("done"):
            continue
        folder = root / rec["score"] / rec["variant"] / "pages"
        out += sorted(p for p in folder.iterdir() if p.is_dir())
    return out


# ---- damage ----------------------------------------------------------------------------------
SAME_FAMILY = {}
for _cls in set(vocabulary.GLYPHS.values()):
    SAME_FAMILY.setdefault(family(_cls), []).append(_cls)


def damage(layout: dict, symbols: dict, kind: str, rate: float, seed: int) -> tuple[dict, dict]:
    """A copy of `symbols` with marks deleted, shifted (by up to half a staff space in x and
    y; a notehead's position is measured again) or relabelled (to another class of the same
    family), each mark with probability `rate`. Returns the copy and, per cell of a damaged
    mark (before and after a shift), what was done to which class."""
    rng = random.Random(seed)
    idx = geo.LayoutIndex(layout)
    out, hit = [], {}
    for m in symbols["marks"]:
        if m["staff"] is None or rng.random() >= rate:
            out.append(m)
            continue
        m = json.loads(json.dumps(m))
        what = f"{kind} {m['cls']}"
        if kind == "delete":
            hit.setdefault(m["cell"], []).append(what)
            continue
        if kind == "relabel":
            others = [c for c in SAME_FAMILY.get(family(m["cls"]), []) if c != m["cls"]]
            if not others:
                out.append(m)
                continue
            m["cls"] = rng.choice(sorted(others))
            if family(m["cls"]) not in ("notehead", "accidental", "clef"):
                m["position"] = None
        else:
            st = idx.staves[m["staff"]]
            s = st["staff_space"]
            dx, dy = rng.uniform(-0.5, 0.5) * s, rng.uniform(-0.5, 0.5) * s
            m["box"] = [round(v + d, 2) for v, d in zip(m["box"], (dx, dy, dx, dy), strict=True)]
            g = m["geometry"]
            if g is not None and g["kind"] == "segments":
                g["segments"] = [
                    [[round(x + dx, 2), round(y + dy, 2)] for x, y in seg] for seg in g["segments"]
                ]
            elif g is not None:
                g["points"] = [[round(x + dx, 2), round(y + dy, 2)] for x, y in g["points"]]
            hit.setdefault(m["cell"], []).append(what)
            m["cell"] = idx.cell_at(m["staff"], geo.anchor(m)[0])
            if family(m["cls"]) == "notehead":
                m["position"] = geo.measured_position(st, m["box"])
        if what not in hit.get(m["cell"], []):
            hit.setdefault(m["cell"], []).append(what)
        out.append(m)
    hit.pop(None, None)
    return {**symbols, "marks": formats.sort_marks({**symbols, "marks": out})["marks"]}, hit


# ---- comparison ------------------------------------------------------------------------------
def _key(e, pos_of, voice) -> tuple:
    return (
        e["kind"],
        Fraction(e["onset"]),
        Fraction(e["duration"]),
        voice,
        e["grace"],
        tuple(sorted(pos_of(n) for n in e["notes"])),
        tuple(sorted(pos_of(n) for n in e["notes"] if n["tie"])),
        tuple(sorted(set(e["articulations"]))),
    )


def compare_cell(want: list, got: list, truth_pos: dict, classes: list) -> tuple[bool, list]:
    """Whether the cell matches, and the error categories found when it does not. `classes`
    are the classes of the cell's marks."""

    def tp(n):  # a note drawn without a notehead mark has no position: -999
        p = truth_pos.get(n["id"])
        return -999 if p is None else p

    def gp(n):
        return n["position"]

    voices_w = sorted({e["voice"] for e in want})
    voices_g = sorted({e["voice"] for e in got})
    best, best_map = None, {}
    for perm in itertools.permutations(voices_g):
        vmap = dict(zip(perm, voices_w, strict=False))
        a = sorted(_key(e, tp, e["voice"]) for e in want)
        b = sorted(_key(e, gp, vmap.get(e["voice"], 0)) for e in got)
        diff = len(set(a) ^ set(b)) + abs(len(a) - len(b))
        if best is None or diff < best:
            best, best_map = diff, vmap
    a = sorted(_key(e, tp, e["voice"]) for e in want)
    b = sorted(_key(e, gp, best_map.get(e["voice"], 0)) for e in got)
    if a == b:
        return True, []
    return False, _categories(want, got, a, b, classes)


def _categories(want, got, a, b, classes) -> list:
    cats = []
    heads_w = sorted(k[5] for k in a)
    heads_g = sorted(k[5] for k in b)
    if heads_w != heads_g:
        if [k for k in heads_w if k] != [k for k in heads_g if k]:
            cats.append("notes grouped differently")
        else:
            cats.append("rest missing or extra")
    durs_w = sorted((k[5], k[0], k[2]) for k in a)
    durs_g = sorted((k[5], k[0], k[2]) for k in b)
    if durs_w != durs_g and not cats:
        bad = set(durs_w) ^ set(durs_g)
        dw = [Fraction(e["duration"]) for e in want]
        if any(e.get("whole_bars") for e in got) and any(
            e["kind"] == "rest" and len(want) <= 2 for e in want
        ):
            cats.append("whole-bar rest")
        elif any(e["grace"] for e in want + got) and any(k[0] == "note" for k in bad):
            cats.append("grace note")
        elif any(
            d.denominator % 3 == 0 or d.denominator % 5 == 0 or d.denominator % 7 == 0 for d in dw
        ):
            cats.append("tuplet duration")
        elif any(e.get("tremolo") and e["tremolo"]["type"] != "single" for e in got):
            cats.append("tremolo duration")
        elif any(e.get("dots") for e in got) or any(
            d.numerator == 3 or d.numerator == 7 for d in dw
        ):
            cats.append("dotted duration")
        else:
            cats.append("duration")
    if not cats:
        if sorted(k[:3] + k[4:6] for k in a) != sorted(k[:3] + k[4:6] for k in b):
            cats.append("onset")
        elif sorted(k[:6] for k in a) != sorted(k[:6] for k in b):
            cats.append("voice")
        elif sorted(k[:7] for k in a) != sorted(k[:7] for k in b):
            cats.append("tie")
        elif sorted(k[:6] + k[7:] for k in a) != sorted(k[:6] + k[7:] for k in b):
            drawn = sum(1 for c in classes if c.split(".")[0] in ("artic", "breath", "caesura"))
            wanted = sum(len(k[7]) for k in a)
            cats.append("articulation" if drawn >= wanted else "articulation without a mark")
        else:
            cats.append("other")
    return cats


def measure_page(args) -> dict:
    folder, dmg, rate, seed = args
    folder = Path(folder)
    layout = formats.load(folder / "layout.json")
    symbols = formats.load(folder / "symbols.json")
    truth = formats.load(folder / "truth.json")
    want_ev = formats.load(folder / "events.json")
    hit = {}
    if dmg:
        symbols, hit = damage(layout, symbols, dmg, rate, seed)
    truth_pos, head_of = {}, {}  # truth note id -> position, notehead mark id
    for m in formats.load(folder / "symbols.json")["marks"]:
        row = truth["marks"][m["id"]]
        if family(m["cls"]) == "notehead" and row["events"]:
            truth_pos[row["events"][0]] = m["position"]
            head_of[row["events"][0]] = m["id"]
    page = read_page(layout, symbols)
    got_ev = page.events
    classes: dict = {}
    for m in symbols["marks"]:
        classes.setdefault(m["cell"], []).append(m["cls"])
    fl = flags(layout, symbols, got_ev)
    flagged = Counter(f["cell"] for f in fl)
    kinds = {}
    for f in fl:
        kinds.setdefault(f["cell"], set()).update((f["kind"], *f.get("also", [])))
    got = {c["cell"]: c["events"] for c in got_ev["cells"]}
    rows = []
    idx = geo.LayoutIndex(layout)
    for c in want_ev["cells"]:
        cid = c["cell"]
        visible = [e for e in c["events"] if e["visible"]]
        hidden = len(visible) != len(c["events"])
        ok, cats = compare_cell(visible, got.get(cid, []), truth_pos, classes.get(cid, []))
        if hidden and not ok:
            cats = ["hidden events in the score", *cats]
        voices = len({e["voice"] for e in visible})
        notes = _note_scores(visible, got.get(cid, []), head_of)
        rows.append(
            {
                "page": str(folder),
                "cell": cid,
                "staff": idx.cells[cid]["staff"],
                "ok": ok,
                "cats": cats,
                "voices": voices,
                "hidden": hidden,
                "damaged": cid in hit,
                "damage": hit.get(cid, []),
                "flags": sorted(kinds.get(cid, [])),
                "n_flags": flagged.get(cid, 0),
                **notes,
            }
        )
    return {"rows": rows}


def _note_scores(want, got, head_of) -> dict:
    """Notes of the cell, and how many the assembler read with the right onset and
    duration (joined by notehead)."""
    g = {}
    for e in got:
        for n in e["notes"]:
            g[n["head"]] = (Fraction(e["onset"]), Fraction(e["duration"]))
    total = right = 0
    for e in want:
        for n in e["notes"]:
            h = head_of.get(n["id"])
            if h is None:
                continue
            total += 1
            right += g.get(h) == (Fraction(e["onset"]), Fraction(e["duration"]))
    return {"notes": total, "notes_right": right}


# ---- summary and crops -----------------------------------------------------------------------
def summarise(rows: list) -> dict:
    def share(sel, key="ok"):
        sel = list(sel)
        return {"cells": len(sel), "exact": sum(r[key] for r in sel), "share": _share(sel, key)}

    single = [r for r in rows if r["voices"] <= 1]
    multi = [r for r in rows if r["voices"] > 1]
    out = {
        "pages": len({r["page"] for r in rows}),
        "all cells": share(rows),
        "single-voice cells": share(single),
        "single-voice cells without hidden events": share(r for r in single if not r["hidden"]),
        "multi-voice cells": share(multi),
        "multi-voice cells without hidden events": share(r for r in multi if not r["hidden"]),
        "notes": sum(r["notes"] for r in rows),
        "notes with right onset and duration": sum(r["notes_right"] for r in rows),
        "categories (first per cell)": dict(
            Counter(r["cats"][0] for r in rows if not r["ok"]).most_common()
        ),
        "categories in multi-voice cells": dict(
            Counter(r["cats"][0] for r in multi if not r["ok"]).most_common()
        ),
        "flags on wrong cells": _rate([r for r in rows if not r["ok"]]),
        "flags on right cells": _rate([r for r in rows if r["ok"]]),
        "flag kinds": dict(Counter(k for r in rows for k in r["flags"]).most_common()),
    }
    if any(r["damaged"] for r in rows):
        dmg = [r for r in rows if r["damaged"]]
        out["damaged cells"] = share(dmg)
        out["flags on damaged cells"] = _rate(dmg)
        out["flags on damaged cells read wrong"] = _rate([r for r in dmg if not r["ok"]])
        out["damaged cells read wrong without a flag"] = sum(
            1 for r in dmg if not r["ok"] and not r["n_flags"]
        )
        out["flags on undamaged cells"] = _rate([r for r in rows if not r["damaged"]])
        out["undamaged cells read wrong"] = sum(1 for r in rows if not r["damaged"] and not r["ok"])
        silent = [r for r in dmg if not r["ok"] and not r["n_flags"]]
        out["damage in cells read wrong without a flag"] = dict(
            Counter(w for r in silent for w in r["damage"]).most_common(25)
        )
    return out


def _share(sel, key) -> float:
    return round(sum(r[key] for r in sel) / len(sel), 5) if sel else None


def _rate(sel) -> dict:
    return {
        "cells": len(sel),
        "flagged": sum(1 for r in sel if r["n_flags"]),
        "share": round(sum(1 for r in sel if r["n_flags"]) / len(sel), 4) if sel else None,
    }


def crop(row: dict, path: Path, got_events: dict | None = None) -> None:
    """The cell's region of the page, with a margin, its truth marks boxed: noteheads blue,
    everything else grey; written to `path`."""
    from PIL import Image, ImageDraw

    folder = Path(row["page"])
    layout = formats.load(folder / "layout.json")
    symbols = formats.load(folder / "symbols.json")
    idx = geo.LayoutIndex(layout)
    st = idx.staves[idx.cells[row["cell"]]["staff"]]
    s = st["staff_space"]
    x0, x1 = idx.cell_x_range(row["cell"])
    top, bottom = st["lines"][0][0][1], st["lines"][4][0][1]
    box = (int(x0 - 2 * s), int(top - 6 * s), int(x1 + 2 * s), int(bottom + 6 * s))
    img = Image.open(folder / "page.png").convert("RGB").crop(box)
    d = ImageDraw.Draw(img)
    for m in symbols["marks"]:
        if m["cell"] != row["cell"]:
            continue
        b = [m["box"][0] - box[0], m["box"][1] - box[1], m["box"][2] - box[0], m["box"][3] - box[1]]
        colour = (40, 90, 220) if family(m["cls"]) == "notehead" else (170, 170, 170)
        d.rectangle(b, outline=colour)
    d.text((4, 4), f"{row['cell']} {', '.join(row['cats'])}", fill=(200, 30, 30))
    img.save(path)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--set", default="m1-quartets-v2")
    ap.add_argument("--split", default="render_validation")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--damage", choices=("delete", "shift", "relabel"))
    ap.add_argument("--rate", type=float, default=0.0)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args(argv)
    pages = pages_of(a.set, a.split)
    if a.limit:
        pages = random.Random(0).sample(pages, min(a.limit, len(pages)))
    jobs = [(str(p), a.damage, a.rate, k) for k, p in enumerate(pages)]
    with ProcessPoolExecutor(a.workers) as ex:
        results = list(ex.map(measure_page, jobs, chunksize=4))
    rows = [r for res in results for r in res["rows"]]
    a.out.mkdir(parents=True, exist_ok=True)
    summary = summarise(rows)
    summary["settings"] = {"set": a.set, "split": a.split, "damage": a.damage, "rate": a.rate}
    (a.out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    with open(a.out / "cells.jsonl", "w") as f:
        for r in rows:
            if not r["ok"] or r["n_flags"]:
                f.write(json.dumps(r) + "\n")
    crops = a.out / "crops"
    crops.mkdir(exist_ok=True)
    by_cat = {}
    for r in rows:
        if not r["ok"]:
            by_cat.setdefault(r["cats"][0], []).append(r)
    index = []
    for cat, rs in by_cat.items():
        for k, r in enumerate(random.Random(1).sample(rs, min(3, len(rs)))):
            name = f"{cat.replace(' ', '_')}-{k}.png"
            crop(r, crops / name)
            page = "/".join(Path(r["page"]).parts[-4:-2] + Path(r["page"]).parts[-1:])
            index.append({"file": name, "page": page, "cell": r["cell"], "categories": r["cats"]})
    (crops / "index.json").write_text(json.dumps(index, indent=1) + "\n")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
