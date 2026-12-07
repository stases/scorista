"""Measure flags against aligned MusicXML part-bars and draw every silent real mismatch.

Run with jobs/flag_study.sbatch. Rows include bars on either side of alignment gaps.
Truth enters only after assembly, export and extraction of the candidate signals.
"""

import argparse
import hashlib
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image, ImageDraw

from scorista import formats
from scorista.assemble import read_page
from scorista.assemble.cell import centre
from scorista.checks import flags
from scorista.checks.rhythm import staff_onsets
from scorista.eval import musicxml as mx
from scorista.eval.compare import midi
from scorista.export import musicxml
from scorista.formats import geometry as geo
from scorista.formats.schema import family
from scorista.stitch.build import Page, _Builder
from scorista.stitch.pitch import FLATS, SHARPS, STEPS, diatonic, key_alter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scan_look"))
import realguard  # noqa: E402

BASE = {"bar_duration", "overlap", "empty"}


def aligned(expected, output):
    """Reuse the evaluator's pairing, column alignment, and definition of note-exact."""
    exp, got = mx.parse(expected), mx.parse(output) if output else {"parts": []}
    pairs = mx._pair_parts(exp, got, [])
    columns = mx.align(
        mx._columns(exp, [p for p, _ in pairs]), mx._columns(got, [p for _, p in pairs])
    )
    for pe, pg in pairs:
        a, b = exp["parts"][pe]["bars"], got["parts"][pg]["bars"]
        for i, j in columns:
            x = a[i] if i is not None and i < len(a) else None
            y = b[j] if j is not None and j < len(b) else None
            if x is None and y is None:
                continue
            res = mx._compare_bar(x, y, i == j == 0) if x and y else None
            yield pe, pg, i if x else None, j if y else None, res
    for pe, part in enumerate(exp["parts"]):
        if all(pe != p for p, _ in pairs):
            for i in range(len(part["bars"])):
                yield pe, None, i, None, None
    for pg, part in enumerate(got["parts"]):
        if all(pg != p for _, p in pairs):
            for j in range(len(part["bars"])):
                yield None, pg, None, j, None


def short_columns(page, layout, idx):
    """Repeated, unanimously short bars against the prevailing length on one page."""
    from fractions import Fraction

    columns = defaultdict(dict)
    meters = set()
    for c in layout["cells"]:
        r = page.readings[c["id"]]
        for s in r.signs:
            if s.kind == "time":
                meters.add(Fraction(s.value["beats"], s.value["beat_type"]))
        ends = [
            i.onset + i.value
            for i in r.items
            if not i.grace and i.value is not None and i.onset is not None and not i.whole_bars
        ]
        columns[(idx.staff_system[c["staff"]], c["left"], c["right"])][c["id"]] = max(
            ends, default=None
        )

    def consensus(col):
        lens = [v for v in col.values() if v is not None]
        return lens[0] if len(lens) >= 2 and len(set(lens)) == 1 else None

    cols = list(columns.values())
    lengths = [consensus(col) for col in cols]
    modes = Counter(t for t in lengths if t is not None).most_common()
    if not modes or modes[0][1] < 4 or len(modes) > 1 and modes[0][1] < 2 * modes[1][1]:
        return set()
    normal = modes[0][0]
    if meters and meters != {normal}:
        return set()
    return {
        cid
        for j, (col, t) in enumerate(zip(cols, lengths, strict=True))
        if t == normal / 2
        and (j > 0 and lengths[j - 1] == t or j + 1 < len(cols) and lengths[j + 1] == t)
        for cid, v in col.items()
        if v is not None
    }


def isolated_keys(page, layout, idx):
    """Where just one staff changes written key inside a system, away from a clef."""
    suspect = set()
    for system in layout["systems"]:
        rows = [idx.staff_cells[st["id"]] for st in system["staves"]]
        if len(rows) < 3 or len({len(row) for row in rows}) != 1:
            continue
        clefs, keys, before = {}, {}, {}
        for j, ids in enumerate(zip(*rows, strict=True)):
            if len({(idx.cells[c]["left"], idx.cells[c]["right"]) for c in ids}) != 1:
                break
            signs = {k: page.readings[c].signs for k, c in enumerate(ids)}
            printed = {k for k, ss in signs.items() if any(s.kind == "key" for s in ss)}
            for k, cid in enumerate(ids):
                for sg in signs[k]:
                    if sg.kind == "clef":
                        clefs[k] = sg.value
                    elif sg.kind == "key":
                        new = sg.value["fifths"]
                        if (
                            j
                            and printed == {k}
                            and keys.get(k, 0) != new
                            and all(s.kind != "clef" for s in signs[k])
                        ):
                            before.setdefault(k, keys.get(k, 0))
                        else:
                            before.pop(k, None)
                        keys[k] = new
                if k not in before or clefs.get(k, {}).get("sign") not in ("G", "F", "C"):
                    continue
                for it in page.readings[cid].items:
                    for h in it.heads:
                        step = STEPS[diatonic(clefs[k], h["position"]) % 7]
                        if h["id"] not in it.accidentals and key_alter(keys[k], step) != key_alter(
                            before[k], step
                        ):
                            suspect.add(cid)
    return suspect


def features(page, layout, symbols):
    """Evidence available at inference, indexed by layout cell."""
    idx = formats.LayoutIndex(layout)
    out = defaultdict(dict)
    for cid in isolated_keys(page, layout, idx):
        out[cid]["isolated_key"] = 1
    for cid in short_columns(page, layout, idx):
        out[cid]["short_run"] = 1
    marks = {m["id"]: m for m in symbols["marks"]}
    for finding in staff_onsets(layout, page.events, marks):
        out[finding["cell"]]["onset_votes"] = 1
    for entry in page.events["cells"]:
        cid = entry["cell"]
        r = page.readings[cid]
        st = idx.staves[idx.cells[cid]["staff"]]
        values = out[cid]
        heads = []
        for e in entry["events"]:
            if e["grace"] or len(e["notes"]) != 1:
                heads.append(None)
            else:
                heads.append(e["notes"][0].get("position"))
        for a, b, c in zip(heads, heads[1:], heads[2:], strict=False):
            if None not in (a, b, c) and (b - a) * (b - c) > 0:
                values["pitch_spike"] = max(
                    values.get("pitch_spike", 0), min(abs(b - a), abs(b - c))
                )
        for it in r.items:
            if it.grace:
                continue
            if it.beams and it.flags:
                values["beam_and_flag"] = 1
            for _, beam in it.beams:
                thick = 2 * abs(beam["geometry"]["offset"][1]) / st["staff_space"]
                values["beam_width"] = max(values.get("beam_width", 0), round(thick, 4))
        for sp in entry["spans"]:
            if sp["kind"] == "tie" and (sp["start"] is None or sp["end"] is None):
                values["open_tie"] = 1
    for cids in idx.staff_cells.values():
        clef = None
        suspect_steps = set()
        signatures = []
        for cid in cids:
            r = page.readings[cid]
            for sg in sorted(r.signs, key=lambda s: s.x):
                if sg.kind == "clef":
                    clef = sg.value
                if sg.kind == "key" and clef and clef["sign"] in ("C", "G", "F"):
                    fifths = sg.value["fifths"]
                    order = (SHARPS if fifths > 0 else FLATS)[: abs(fifths)]
                    seen = {
                        STEPS[diatonic(clef, marks[m]["position"]) % 7]
                        for m in sg.marks
                        if marks[m]["position"] is not None
                        and marks[m]["cls"].split(".")[1] in ("sharp", "flat")
                    }
                    suspect_steps = set(order) ^ seen
            items = [it for it in r.items if not it.grace]
            if suspect_steps and clef and clef["sign"] in ("C", "G", "F"):
                if any(
                    STEPS[diatonic(clef, h["position"]) % 7] in suspect_steps
                    for it in items
                    for h in it.heads
                ):
                    out[cid]["key_pattern"] = 1
            signatures.append(
                tuple(
                    (it.voice, it.onset, it.value, tuple(h["position"] for h in it.heads))
                    for it in items
                )
            )
        for j in range(1, len(cids) - 1):
            a, b, c = signatures[j - 1 : j + 2]
            if (
                a == c
                and len(a) == len(b)
                and len(b) >= 3
                and sum(x != y for x, y in zip(a, b, strict=True)) == 1
            ):
                out[cids[j]]["repeated_pattern"] = 1
    for m in symbols["marks"]:
        cid, score = m["cell"], m["score"]
        if not cid or score is None or m["id"] in page.readings[cid].copies:
            continue
        f = family(m["cls"])
        values = out[cid]
        if f == "notehead":
            raw = geo.raw_position(idx.staves[m["staff"]], *centre(m))
            delta = abs(raw - m["position"])
            values["head_offset"] = max(values.get("head_offset", 0), round(delta, 4))
        if f in ("notehead", "accidental", "clef", "rest", "beam", "flag", "stem", "dot", "tuplet"):
            values[f"weak_{f}"] = max(values.get(f"weak_{f}", 0), round(1 - score, 4))
    return out


def draw_tile(image, idx, cid, marks, title, detail, path):
    tile = Image.new("RGB", (380, 125), "white")
    if cid:
        st = idx.staves[idx.cells[cid]["staff"]]
        s = st["staff_space"]
        left, right = idx.cell_x_range(cid)
        x = (left + right) / 2
        y = geo.line_y(st["lines"][2], x)
        box = (int(left - s / 2), int(y - 6 * s), int(right + s / 2), int(y + 6 * s))
        crop = image.crop(box).convert("RGB")
        draw = ImageDraw.Draw(crop)
        for m in marks:
            if m["cell"] != cid or family(m["cls"]) not in (
                "notehead",
                "beam",
                "flag",
                "accidental",
            ):
                continue
            x0, y0, x1, y1 = m["box"]
            color = "#d55211" if m["score"] is not None and m["score"] < 0.5 else "#5991ae"
            draw.rectangle(
                (x0 - box[0], y0 - box[1], x1 - box[0], y1 - box[1]), outline=color, width=2
            )
        crop.save(path)
        crop.thumbnail((378, 93))
        tile.paste(crop, (1, 16))
    else:
        context = image.copy()
        context.thumbnail((1200, 1200))
        context.save(path)
        context.thumbnail((378, 93))
        tile.paste(context, (1, 16))
    draw = ImageDraw.Draw(tile)
    draw.text((2, 0), title, fill="black")
    draw.text((2, 108), detail[:74], fill="black")
    return tile


def measure(folder, expected, work, image, dest):
    layout = formats.load(folder / "layout.json")
    symbols = formats.load(folder / "symbols.json")
    page = read_page(layout, symbols)
    reasons = defaultdict(set)
    signals = features(page, layout, symbols)
    mark_map = {m["id"]: m for m in symbols["marks"]}
    for f in flags(layout, symbols, page.events):
        kinds = {f["kind"], *f.get("also", [])}
        reasons[f["cell"]].update(kinds)
        if "unattached" in kinds and f["cell"] is not None:
            for mid in f["marks"]:
                signals[f["cell"]]["orphan_" + family(mark_map[mid]["cls"])] = 1
    idx = formats.LayoutIndex(layout)
    builder = _Builder([Page(0, layout, page.events, None, symbols)], "document")
    refs = defaultdict(list)
    score = builder.run()
    for c in layout["cells"]:
        start, count = builder.cell_bar[(0, c["id"])]
        part = builder.score_part[builder.staff_part[(0, c["staff"])]]
        for j in range(start, start + count):
            refs[(part, j)].append(c["id"])
    for finding in score["flags"]:
        if finding["kind"] == "tie" and finding["bar"] is not None:
            for cid in refs.get((finding["part"], finding["bar"]), []):
                signals[cid]["unresolved_tie"] = 1
    # An oracle diagnostic for these named quartet parts. A general reader lacks their names.
    if len(score["parts"]) == 4:
        floors = dict(zip([p["id"] for p in score["parts"]], (55, 55, 48, 36), strict=True))
        for measure in score["measures"]:
            low = any(
                midi(n) < floors[measure["part"]] for e in measure["events"] for n in e["notes"]
            )
            if low:
                for cid in refs.get((measure["part"], measure["bar"]), []):
                    signals[cid]["below_quartet_range"] = 1
    try:
        output = musicxml(score)
    except ValueError as exc:
        print(folder.name, str(exc), flush=True)
        output = ""
    rows, tiles = [], []
    matches = list(aligned(expected, output))
    default_report = mx.compare_musicxml(expected, output)
    default_wrong = {(d["part"], d["bar"], d["got_bar"]) for d in default_report["mismatches"]}
    for pe, pg, i, j, res in matches:
        part = score["parts"][pg]["id"] if pg is not None else None
        cells = refs[(part, j)]
        ks = sorted(set().union(*(reasons[c] for c in cells)))
        feat = {}
        for cid in cells:
            for k, v in signals[cid].items():
                feat[k] = max(feat.get(k, 0), v)
        kinds = (
            sorted({d["kind"] for d in res.differences})
            if res
            else ["extra bar" if i is None else "missing bar"]
        )
        row = dict(
            work=work,
            page=folder.name,
            part=(pe if pe is not None else pg) + 1,
            bar=i,
            got_part=None if pg is None else pg + 1,
            got_bar=j,
            cells=cells,
            wrong=res is None or not res.exact_notes,
            kinds=kinds,
            default_only=not kinds and (pe + 1, i, j) in default_wrong,
            flags=ks,
            signals=feat,
        )
        if (kinds or row["default_only"]) and not BASE.intersection(ks) and image is not None:
            k = len(tiles)
            row["sheet"] = f"{folder.name}-{k // 24 + 1}.jpg"
            row["tile"] = k % 24 + 1
            cid = cells[0] if cells else None
            caption = (
                f"{row['tile']}   part {row['part']}   ref {i}   read {j}   {cid or 'no cell'}"
            )
            if cid is None and part and i is not None:
                neighbors = [
                    (abs(ri - i), gj)
                    for ep, gp, ri, gj, _ in matches
                    if ep == pe and ri is not None and gj is not None and refs.get((part, gj))
                ]
                if neighbors:
                    gj = min(neighbors)[1]
                    cid = refs[(part, gj)][0]
                    caption += f" (near read {gj})"
            detail = ",".join(kinds) or "initial meter stated on one side"
            if res and res.differences:
                first = res.differences[0]
                detail += f"  {first['expected']} > {first['got']}"
            row["crop"] = f"{folder.name}-part{row['part']}-ref{i}-read{j}.png"
            tiles.append(
                draw_tile(
                    image, idx, cid, symbols["marks"], caption, detail, dest / "crops" / row["crop"]
                )
            )
        rows.append(row)
    report = mx.compare_musicxml(expected, output, single_page=True)["bars"]
    totals = {
        "expected": sum(r["bar"] is not None for r in rows),
        "got": sum(r["got_bar"] is not None for r in rows),
        "exact": sum(not r["kinds"] for r in rows),
        "exact_notes": sum(not r["wrong"] for r in rows),
    }
    for field, n in totals.items():
        if n != report[field]:
            raise ValueError(f"{folder.name} {field}: {n} against evaluator {report[field]}")
    if totals["exact"] - sum(r["default_only"] for r in rows) != default_report["bars"]["exact"]:
        raise ValueError(f"{folder.name}: default MusicXML exact count differs")
    for start in range(0, len(tiles), 24):
        group = tiles[start : start + 24]
        sheet = Image.new("RGB", (380 * 3, 125 * ((len(group) + 2) // 3)), "white")
        for k, tile in enumerate(group):
            sheet.paste(tile, (k % 3 * 380, k // 3 * 125))
        sheet.save(dest / f"{folder.name}-{start // 24 + 1}.jpg", quality=89)
    summary = {
        "page": folder.name,
        **totals,
        "default_exact": default_report["bars"]["exact"],
        "xml_sha256": hashlib.sha256(output.encode()).hexdigest(),
        "stage_cells": len(layout["cells"]),
    }
    return rows, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=("real", "render"))
    parser.add_argument("--no-pictures", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.dataset == "real":
        if not args.no_pictures:
            (args.out / "crops").mkdir(exist_ok=True)
        pages = realguard.manifest(Path(os.environ["SCORISTA_DATA"]))
        inputs = [(f"{p.work}_p{p.page:03d}", p) for p in pages.values() if p.xml is not None]
    else:
        inputs = [(d.name, None) for d in args.run.iterdir() if d.is_dir()]
    summaries = []
    with (args.out / f"{args.dataset}.jsonl").open("w") as file:
        for name, p in sorted(inputs):
            folder = args.run / name
            if p is None:
                expected, image = folder / "expected.musicxml", None
            else:
                expected = realguard.read_real(p.xml, pages, lambda f: Path(f).read_bytes())
                image = (
                    None
                    if args.no_pictures
                    else realguard.read_real(p.full, pages, lambda f: Image.open(f).convert("L"))
                )
            rows, summary = measure(folder, expected, p.work if p else "render", image, args.out)
            summaries.append(summary)
            for row in rows:
                file.write(json.dumps(row) + "\n")
            file.flush()
            print(name, len(rows), sum(r["wrong"] for r in rows), flush=True)

    (args.out / f"{args.dataset}-pages.json").write_text(json.dumps(summaries, indent=1))


if __name__ == "__main__":
    main()
