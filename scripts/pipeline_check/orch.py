"""Orchestral and song pages through the whole pipeline, against their truth.

1. `render --out DIR`: renders the scores of `SCORES` (OpenScore orchestral movements, the
   fixture `tests/data/layout_orchestra.mei`, OpenScore songs and the song fixture) with the
   generator (`generator.write.write_score`: page.png and every stage file, truth.json and
   events.json included) into DIR/<set>/<score>/<variant>/. Set `a4`: pages 2480 px wide,
   as a vector PDF rasterised at 300 dpi gives them (orchestral staves at about 12 to 14 px
   per staff space); set `px30`: the same page settings at 30 px per staff space, clean and
   with `engraved_inked_full`.
2. `read --models DIR --data DIR --out RUN`: `pipeline.read_page` on every page (the layout
   model's boxes kept as boxes.json), then assembly, checks, stitcher and MusicXML writer on
   the page alone (page.musicxml); the same downstream on the page's true layout and events
   (truth.musicxml).
3. `measure --data DIR --run RUN`: per page, systems and staves per system found against the
   truth (staves matched by their middle line), bars per staff row, the exported score
   (parts, bars, notes per part) and its notes F1 against truth.musicxml; writes
   RUN/report.json and prints a table.
4. `overlay --data DIR --run RUN --out PNGDIR`: the page with the predicted systems (one
   colour each, a band at the left), staves, cells, barline crossings and groups, and the
   layout model's system boxes (dashed), next to the truth.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
import traceback
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ORCH = "openscore/Orchestra/data"
LIEDER = "openscore/Lieder/scores"
# (name, source, kind, settings overrides, pages): staff counts about 8, 12, 17, 20; hidden
# empty staves on and off; one and two systems per page. Beethoven Op. 21 is a validation work
# of the layout dataset (never trained on); Bach, Bruckner and Haydn are training works; the
# songs are validation songs.
# The owner's page (a Mozart symphony, two systems of 11 staves per A4 page, about 11 px per
# staff space, barlines through each instrument group, a thin left line and no brackets),
# rebuilt from the first movement of Beethoven's Op. 21 (OpenScore has no Mozart symphony):
# flute, oboe, clarinet and bassoon 1, horns 1 and 2, the five strings; groups without symbol
# whose barlines are drawn through: woodwinds, horns, strings.
MOZART_LIKE = {
    "keep": ["P1", "P3", "P5", "P7", "P9", "P10", "P14", "P15", "P16", "P17", "P18"],
    "groups": [["P1", "P7"], ["P9", "P10"], ["P14", "P18"]],
}
SCORES = [
    (
        "mozart_like11",
        f"{ORCH}/Beethoven,_Ludwig_van/Symphony_No.1,_Op.21/1/Beethoven_Op.21_1.mxl",
        "orchestra",
        {
            "staff_spaces_across": 225.0,
            "hide_empty_staves": False,
            "barlines": "score",
            "spacing_staff": 12,
            "spacing_system": 12,
            "justify_vertically": True,
        },
        [1, 2, 3],
    ),
    (
        "beethoven21_1",
        f"{ORCH}/Beethoven,_Ludwig_van/Symphony_No.1,_Op.21/1/Beethoven_Op.21_1.mxl",
        "orchestra",
        {"staff_spaces_across": 185.0, "hide_empty_staves": False, "barlines": "group"},
        [1, 2, 5],
    ),
    (
        "beethoven21_1h",
        f"{ORCH}/Beethoven,_Ludwig_van/Symphony_No.1,_Op.21/1/Beethoven_Op.21_1.mxl",
        "orchestra",
        {"staff_spaces_across": 195.0, "hide_empty_staves": True, "barlines": "group"},
        [2, 3, 6],
    ),
    (
        "bruckner105_1",
        f"{ORCH}/Bruckner,_Anton/Symphony_No.5,_WAB.105/1/Bruckner_WAB.105_1.mxl",
        "orchestra",
        {"staff_spaces_across": 200.0, "hide_empty_staves": True, "barlines": "group"},
        [2, 4, 7],
    ),
    (
        "haydn104_1",
        f"{ORCH}/Haydn,_Franz/Symphony_No.104/1/Haydn_104_1.mxl",
        "orchestra",
        {"staff_spaces_across": 210.0, "hide_empty_staves": True, "barlines": "group"},
        [1, 3, 5],
    ),
    (
        "bach1049_1",
        f"{ORCH}/Bach,_Johann_Sebastian/Brandenburg_Concerto_No.4,_BWV.1049/1/Bach_BWV.1049_1.mxl",
        "orchestra",
        {"staff_spaces_across": 175.0, "hide_empty_staves": False, "barlines": "staff"},
        [1, 2],
    ),
    (
        "fixture20",
        "tests/data/layout_orchestra.mei",
        "orchestra",
        {"staff_spaces_across": 200.0, "hide_empty_staves": True, "barlines": "group"},
        None,
    ),
    (
        "song_guitare",
        f"{LIEDER}/Bizet,_Georges/Feuilles_d’album/4_Guitare/lc5079521.mxl",
        "song",
        {},
        [1],
    ),
    (
        "song_bluemchen",
        f"{LIEDER}/Beethoven,_Ludwig_van/8_Lieder,_Op.52/8_Das_Blümchen_Wunderhold/lc6491478.mxl",
        "song",
        {},
        [1],
    ),
    ("song_fixture", "tests/data/layout_song.musicxml", "song", {}, [1]),
]
SETS = {"a4": (None, [None]), "px30": (30.0, [None, "engraved_inked_full"])}
SEED = 20261206


def data_root() -> Path:
    return Path(os.environ["SCORISTA_DATA"])


def source_path(src: str) -> Path:
    return ROOT / src if src.startswith("tests/") else data_root() / src


# ---------------------------------------------------------------- render


def render(args) -> None:
    from scorista.generator import pagesettings, source, write
    from scorista.layout.dataset import red_lyrics_removed

    # the generator has no class for the divider Verovio draws between two systems of a page
    # (two systems per page are what this check needs), so none is drawn
    options = pagesettings.vrv_options
    pagesettings.vrv_options = lambda settings: {**options(settings), "systemDivider": "none"}

    for name, src, kind, over, pages in SCORES:
        if args.only and name not in args.only:
            continue
        for set_name, (px, presets) in SETS.items():
            folder = args.out / set_name / name
            folder.mkdir(parents=True, exist_ok=True)
            settings = {**pagesettings.sample(SEED), **over}
            if px:
                settings["px_per_space"] = px
            with tempfile.TemporaryDirectory() as tmp:
                path = source_path(src)
                if path.suffix == ".mxl":
                    path, _ = red_lyrics_removed(path, Path(tmp))
                if name == "mozart_like11":
                    path = parts_kept(path, Path(tmp), **MOZART_LIKE)
                mei = source.prepare(path, folder / "source.mei")
                for preset in presets:
                    variant = "clean" if preset is None else preset
                    out = folder / variant
                    if (out / "score.json").exists():
                        continue
                    rec = write_variant(write, mei, out, settings, name, variant, pages, preset)
                    rec = {"kind": kind, "source": src, **rec}
                    (folder / f"{variant}.json").write_text(json.dumps(rec, indent=1) + "\n")
                    print(set_name, name, variant, rec.get("error") or rec["pages"], flush=True)


def parts_kept(path: Path, tmp: Path, keep: list, groups: list) -> Path:
    """The score with only the parts `keep` and the part groups `groups` ([first, last] part
    ids; no symbol, barlines drawn through), as MusicXML in `tmp`."""
    import zipfile

    from lxml import etree

    if path.suffix == ".mxl":
        with zipfile.ZipFile(path) as z:
            name = re.search(r'full-path="([^"]+)"', z.read("META-INF/container.xml").decode())[1]
            data = z.read(name)
    else:
        data = path.read_bytes()
    root = etree.fromstring(data, etree.XMLParser(resolve_entities=False, huge_tree=True))
    plist = root.find("part-list")
    for el in list(plist):
        if el.tag == "part-group" or (el.tag == "score-part" and el.get("id") not in keep):
            plist.remove(el)
    for part in root.findall("part"):
        if part.get("id") not in keep:
            root.remove(part)
    for k, (first, last) in enumerate(groups, start=1):
        start = etree.Element("part-group", type="start", number=str(k))
        etree.SubElement(start, "group-symbol").text = "none"
        etree.SubElement(start, "group-barline").text = "yes"
        plist.find(f"score-part[@id='{first}']").addprevious(start)
        plist.find(f"score-part[@id='{last}']").addnext(
            etree.Element("part-group", type="stop", number=str(k))
        )
    out = tmp / f"{path.stem}_parts.musicxml"
    out.write_bytes(etree.tostring(root, xml_declaration=True, encoding="UTF-8"))
    return out


def write_variant(write, mei, out, settings, name, variant, pages, preset) -> dict:
    """write_score; a page the damage cannot map (an error naming pages/NNNN) is left out and
    the rest written again."""
    left_out = []
    while True:
        try:
            summary = write.write_score(
                mei,
                out,
                settings,
                None,
                score_id=name,
                variant=variant,
                pages=pages,
                damage=preset and (preset, SEED),
            )
            return {**summary, "left_out": left_out}
        except Exception as e:
            traceback.print_exc()
            bad = re.search(r"pages/(\d{4})/", str(e))
            if preset is None or bad is None:
                return {"error": f"{type(e).__name__}: {e}", "left_out": left_out}
            left_out.append(int(bad[1]))
            if pages is None:
                n = len(write.pagesettings.render_score(mei, settings).svgs)
                pages = list(range(1, n + 1))
            pages = [p for p in pages if p != int(bad[1])]
            if not pages:
                return {"error": "every page left out", "left_out": left_out}


def aligned(args) -> None:
    """The owner's page with the bars of both systems aligned: page 2 of the clean A4 render of
    `mozart_like11` with its first system copied over its second (the same music, so every
    barline at the same x), with (`mozart_like11_aligned`) and without
    (`mozart_like11_aligned_nodiv`) the two slanted divider strokes drawn into the image at both
    margins of the gap. Only page.png, page.json and layout.json (truth: system 1 and its copy)
    are written: a layout test, no notes."""
    import copy

    import numpy as np
    from PIL import Image

    from scorista import formats
    from scorista.formats import geometry as geo

    src = args.data / "a4" / "mozart_like11" / "clean"
    page = src / "pages" / "0002"
    truth = formats.load(page / "layout.json")
    a = np.asarray(Image.open(page / "page.png").convert("L")).copy()
    one, two = truth["systems"]
    s = one["staves"][0]["staff_space"]

    def span(system):
        x = geo.staff_x_range(system["staves"][0])[0]
        return (
            round(geo.line_y(system["staves"][0]["lines"][0], x) - 5 * s),
            round(geo.line_y(system["staves"][-1]["lines"][4], x) + 5 * s),
        )

    (a0, a1), (b0, _) = span(one), span(two)
    dy = b0 - a0
    a[b0:] = 255
    a[b0 : b0 + (a1 - a0)] = a[a0:a1]
    new = copy.deepcopy(one)
    ids = {}
    for st in new["staves"]:
        ids[st["id"]] = st["id"] + "c"
        st["id"] = ids[st["id"]]
        st["lines"] = [[[x, y + dy] for x, y in line] for line in st["lines"]]
    truth["systems"][1] = {**new, "id": two["id"], "barlines": [], "groups": []}
    truth["cells"] = [c for c in truth["cells"] if c["staff"] in ids] + [
        {**c, "id": c["id"] + "c", "staff": ids[c["staff"]]}
        for c in truth["cells"]
        if c["staff"] in ids
    ]
    xa, xb = geo.staff_x_range(one["staves"][0])
    gap = (span(one)[1] - 5 * s + b0 + 5 * s) / 2  # middle of the gap between the systems
    for name, strokes in (("mozart_like11_aligned", True), ("mozart_like11_aligned_nodiv", False)):
        b = a.copy()
        if strokes:  # two parallel strokes rising to the right, 2.5 spaces long, at both ends
            for x0 in (xa - 1.5 * s, xb - 2.0 * s):
                for d in (-0.5 * s, 0.5 * s):
                    for t in np.linspace(0, 1, 200):
                        x, y = x0 + 2.5 * s * t, gap + d + 0.6 * s - 1.2 * s * t
                        b[round(y - 0.2 * s) : round(y + 0.2 * s) + 1, round(x)] = 0
        out = args.data / "a4" / name / "clean"
        folder = out / "pages" / "0002"
        folder.mkdir(parents=True, exist_ok=True)
        Image.fromarray(b).save(folder / "page.png")
        page_json = formats.load(page / "page.json")
        formats.dump({**page_json, "id": f"{name}/clean/0002"}, folder / "page.json")
        (folder / "layout.json").write_text(json.dumps(truth) + "\n")
        (out / "score.json").write_text((src / "score.json").read_text())
        print(folder, flush=True)


def page_folders(data: Path):
    """(set, score, variant, page folder) of every rendered page."""
    for set_dir in sorted(p for p in data.iterdir() if p.is_dir()):
        for score in sorted(p for p in set_dir.iterdir() if p.is_dir()):
            for variant in sorted(p for p in score.iterdir() if (p / "score.json").exists()):
                for page in sorted((variant / "pages").iterdir()):
                    yield set_dir.name, score.name, variant.name, page


# ---------------------------------------------------------------- read


def downstream(layout, symbols, events=None):
    from scorista.pipeline.edit import reassemble, rescore

    if events is None:
        events, _ = reassemble(layout, symbols, None, set())
    score, xml = rescore([(layout, events, None, symbols)])
    return score, xml


def read(args) -> None:
    from PIL import Image

    from scorista import formats
    from scorista.pipeline import read as reader
    from scorista.pipeline.read import load_models, read_page

    models = load_models(args.models, threads=args.threads)
    calls = []  # per model call: its staff space and seconds
    used = {}  # the boxes the layout was built from
    detect, build = models.detect_layout, reader.build_layout

    def recording(gray, space=None):
        t = time.time()
        boxes, space = detect(gray, space=space) if space else detect(gray)
        calls.append({"staff_space": space, "seconds": round(time.time() - t, 2)})
        return boxes, space

    def building(ink, boxes, page_id, producer, space, *rest):
        used.update(staff_space=space, boxes=boxes)
        return build(ink, boxes, page_id, producer, space, *rest)

    models.detect_layout = recording
    reader.build_layout = building
    for set_name, score, variant, page in page_folders(args.data):
        out = args.out / set_name / score / variant / page.name
        if (out / "page.musicxml").exists() or (
            args.only and not any(o in str(out) for o in args.only)
        ):
            continue
        out.mkdir(parents=True, exist_ok=True)
        truth_page = formats.load(page / "page.json")
        with Image.open(page / "page.png") as im:
            gray = im.convert("L")
        calls.clear()
        files = read_page(gray, models, truth_page["id"], truth_page["page_number"])
        for fname, obj in files.items():
            formats.dump(obj, out / fname)
        (out / "boxes.json").write_text(json.dumps({**used, "calls": calls}) + "\n")
        for label in ("page", "truth"):
            try:
                if label == "page":
                    args_ = (files["layout.json"], files["symbols.json"])
                else:  # a layout test page has no symbols and events: an error, recorded
                    args_ = [formats.load(page / f) for f in ("layout.json", "symbols.json")]
                    args_.append(formats.load(page / "events.json"))
                score_json, xml = downstream(*args_)
                (out / f"{label}.score.json").write_text(json.dumps(score_json) + "\n")
            except Exception as e:
                xml = ""
                (out / f"{label}.error.txt").write_text(f"{type(e).__name__}: {e}\n")
            (out / f"{label}.musicxml").write_text(xml)
        print(out, flush=True)


# ---------------------------------------------------------------- measure


def staff_mid(st) -> float:
    from scorista.formats import geometry as geo

    xa, xb = geo.staff_x_range(st)
    return geo.line_y(st["lines"][2], (xa + xb) / 2)


def compare_layouts(truth: dict, pred: dict) -> dict:
    """Systems and staves of a predicted layout against the truth: predicted staves matched to
    true ones one to one, nearest middle lines first (within 1.5 staff spaces)."""
    t_staves = [(si, st) for si, s in enumerate(truth["systems"]) for st in s["staves"]]
    p_staves = [(si, st) for si, s in enumerate(pred["systems"]) for st in s["staves"]]
    match = {}  # predicted staff id -> (true system index, true staff id), one to one
    pairs = sorted(
        (abs(staff_mid(t[1]) - staff_mid(p[1])), j, k)
        for j, t in enumerate(t_staves)
        for k, p in enumerate(p_staves)
        if abs(staff_mid(t[1]) - staff_mid(p[1])) < 1.5 * t[1]["staff_space"]
    )
    used_t, used_p = set(), set()
    for _, j, k in pairs:
        if j not in used_t and k not in used_p:
            used_t.add(j)
            used_p.add(k)
            match[p_staves[k][1]["id"]] = (t_staves[j][0], t_staves[j][1]["id"])
    t_parts = sorted(tuple(st["id"] for st in s["staves"]) for s in truth["systems"])
    p_parts = sorted(
        tuple(match.get(st["id"], (None, "?"))[1] for st in s["staves"]) for s in pred["systems"]
    )
    t_cells = Counter(c["staff"] for c in truth["cells"])
    p_cells = Counter(c["staff"] for c in pred["cells"])
    bars_right = sum(1 for pid, (_, tid) in match.items() if p_cells[pid] == t_cells[tid])
    # bar boundaries shared across a system's staves
    from scorista.formats import LayoutIndex

    idx = LayoutIndex(pred)
    uneven = 0
    for s in pred["systems"]:
        counts = {len(idx.staff_cells.get(st["id"], [])) for st in s["staves"]}
        uneven += len(counts) > 1
    return {
        "systems_true": len(truth["systems"]),
        "systems_found": len(pred["systems"]),
        "staves_true": [len(s["staves"]) for s in truth["systems"]],
        "staves_found": [len(s["staves"]) for s in pred["systems"]],
        "staves_matched": len(match),
        "systems_right": t_parts == p_parts,
        "bars_true": [t_cells[st["id"]] for s in truth["systems"] for st in s["staves"]],
        "bars_found": [p_cells[st["id"]] for s in pred["systems"] for st in s["staves"]],
        "staff_rows_bars_right": bars_right,
        "staff_rows_true": len(t_staves),
        "systems_with_uneven_bars": uneven,
        "groups_true": [
            (g["kind"], len(g["staves"])) for s in truth["systems"] for g in s["groups"]
        ],
        "groups_found": [
            (g["kind"], len(g["staves"])) for s in pred["systems"] for g in s["groups"]
        ],
        "flags": [f for s in pred["systems"] for f in s.get("flags", [])] + pred.get("flags", []),
    }


def model_systems(boxes: dict, truth: dict) -> dict:
    """The layout model's system and staff boxes (score >= 0.5) against the truth: how many
    system boxes, and per true system how many system boxes hold its staves' middles."""
    from scorista.pipeline.layout import STRUCTURE_SCORE, nms

    sys_boxes = nms(
        [b for b in boxes["boxes"] if b["cls"] == "system" and b["score"] >= STRUCTURE_SCORE]
    )
    staff_boxes = nms(
        [b for b in boxes["boxes"] if b["cls"] == "staff" and b["score"] >= STRUCTURE_SCORE]
    )
    per_system = []
    for s in truth["systems"]:
        holders = []
        for st in s["staves"]:
            y = staff_mid(st)
            holders.append(
                tuple(k for k, b in enumerate(sys_boxes) if b["box"][1] <= y <= b["box"][3])
            )
        per_system.append(holders)
    return {
        "system_boxes": len(sys_boxes),
        "system_scores": [round(b["score"], 2) for b in sys_boxes],
        "staff_boxes": len(staff_boxes),
        "staff_space_used": round(boxes["staff_space"], 2),
        "true_staves_in_no_system_box": sum(h == () for hs in per_system for h in hs),
        "true_systems_whole_in_one_box": sum(
            1 for hs in per_system if hs and len({h for h in hs}) == 1 and hs[0] != ()
        ),
    }


def measure(args) -> None:
    from scorista import formats
    from scorista.eval import compare_musicxml

    rows = []
    for set_name, score, variant, page in page_folders(args.data):
        run = args.run / set_name / score / variant / page.name
        if not (run / "layout.json").exists():
            continue
        truth = formats.load(page / "layout.json")
        pred = formats.load(run / "layout.json")
        row = {"page": f"{set_name}/{score}/{variant}/{page.name}"}
        row.update(compare_layouts(truth, pred))
        row["model"] = model_systems(json.loads((run / "boxes.json").read_text()), truth)
        txml, pxml = (run / "truth.musicxml").read_text(), (run / "page.musicxml").read_text()
        row["export"] = {"page": export_shape(pxml), "truth": export_shape(txml)}
        if txml:
            rep = compare_musicxml(txml, pxml, single_page=True)
            row["notes_f1"] = round(rep["notes"]["f1"], 3)
            row["bars_exact"] = [rep["bars"]["exact"], rep["bars"]["expected"]]
        for label in ("page", "truth"):
            err = run / f"{label}.error.txt"
            if err.exists():
                row[f"{label}_error"] = err.read_text().strip()
        rows.append(row)
    (args.run / "report.json").write_text(json.dumps(rows, indent=1) + "\n")
    print_table(rows)


def export_shape(xml: str) -> dict:
    """Parts, bars per part and notes per part of a MusicXML text."""
    if not xml:
        return {"parts": 0}
    from lxml import etree

    root = etree.fromstring(xml.encode())
    parts = root.findall("part")
    return {
        "parts": len(parts),
        "bars": [len(p.findall("measure")) for p in parts],
        "notes": [sum(1 for n in p.iter("note") if n.find("rest") is None) for p in parts],
        # bars per part that hold a note (not only rests)
        "sounding_bars": [
            sum(
                1
                for m in p.findall("measure")
                if any(n.find("rest") is None for n in m.iter("note"))
            )
            for p in parts
        ],
    }


def print_table(rows) -> None:
    print(
        f"{'page':48} {'sys t/f':8} {'staves t':14} {'staves f':22} {'sysOK':5} "
        f"{'bars ok':9} {'parts t/f':9} {'F1':6} flags"
    )
    for r in rows:
        st = ",".join(map(str, r["staves_true"]))
        sf = ",".join(map(str, r["staves_found"]))
        e = r["export"]
        print(
            f"{r['page'][:48]:48} {r['systems_true']}/{r['systems_found']:<6} {st[:14]:14} "
            f"{sf[:22]:22} {'yes' if r['systems_right'] else 'NO':5} "
            f"{r['staff_rows_bars_right']}/{r['staff_rows_true']:<6} "
            f"{e['truth'].get('parts')}/{e['page'].get('parts'):<6} {r.get('notes_f1', '-'):<6} "
            f"{len(r['flags'])}"
        )
    n = len(rows)
    print(
        f"pages {n}: systems right {sum(r['systems_right'] for r in rows)}, "
        f"staff rows with bars right {sum(r['staff_rows_bars_right'] for r in rows)}"
        f" of {sum(r['staff_rows_true'] for r in rows)}"
    )


# ---------------------------------------------------------------- overlay

COLOURS = [
    (230, 25, 75),
    (60, 180, 75),
    (0, 130, 200),
    (245, 130, 48),
    (145, 30, 180),
    (70, 240, 240),
    (240, 50, 230),
    (128, 128, 0),
]


def draw_layout(image, layout, boxes=None):
    from PIL import ImageDraw

    from scorista.formats import LayoutIndex
    from scorista.formats import geometry as geo

    img = image.convert("RGB")
    d = ImageDraw.Draw(img, "RGBA")
    idx = LayoutIndex(layout)
    s0 = next((st["staff_space"] for s in layout["systems"] for st in s["staves"]), 10)
    w = max(2, round(s0 * 0.25))
    if boxes:
        for b in boxes["boxes"]:
            if b["cls"] == "system" and b["score"] >= 0.5:
                x0, y0, x1, y1 = b["box"]
                for k in range(int(y0), int(y1), round(4 * s0)):
                    d.line((x0, k, x0, min(k + 2 * s0, y1)), fill=(0, 0, 0, 200), width=w)
                    d.line((x1, k, x1, min(k + 2 * s0, y1)), fill=(0, 0, 0, 200), width=w)
                d.line((x0, y0, x1, y0), fill=(0, 0, 0, 200), width=w)
                d.line((x0, y1, x1, y1), fill=(0, 0, 0, 200), width=w)
    for si, s in enumerate(layout["systems"]):
        c = COLOURS[si % len(COLOURS)]
        ys = [staff_mid(st) for st in s["staves"]]
        x0 = min(geo.staff_x_range(st)[0] for st in s["staves"])
        top = min(geo.line_y(st["lines"][0], x0) for st in s["staves"])
        bot = max(geo.line_y(st["lines"][4], x0) for st in s["staves"])
        d.rectangle((x0 - 3 * s0, top, x0 - 1.5 * s0, bot), fill=(*c, 220))
        for st in s["staves"]:
            cells = idx.staff_cells.get(st["id"], [])
            for k, cid in enumerate(cells):
                a, b = idx.cell_x_range(cid)
                yt = geo.line_y(st["lines"][0], (a + b) / 2)
                yb = geo.line_y(st["lines"][4], (a + b) / 2)
                d.rectangle((a, yt, b, yb), fill=(*c, 40 if k % 2 else 90))
        for b in s["barlines"]:
            for cr in b["crossings"]:
                st = next(x for x in s["staves"] if x["id"] == cr["staff"])
                y = geo.line_y(st["lines"][2], cr["x"])
                d.line((cr["x"], y - 2.5 * s0, cr["x"], y + 2.5 * s0), fill=(*c, 255), width=w)
        for g in s["groups"]:
            x0g, y0g, x1g, y1g = g["box"]
            d.rectangle((x0g - 4, y0g - 4, x1g + 4, y1g + 4), outline=(0, 0, 0, 255), width=w)
        label = f"{s['id']} {len(s['staves'])} st" + (" FLAGGED" if s.get("flags") else "")
        d.text((x0 - 3 * s0, top - 2 * s0), label, fill=(*c, 255), font_size=round(1.5 * s0))
        del ys
    return img


def overlay(args) -> None:
    from PIL import Image

    from scorista import formats

    args.out.mkdir(parents=True, exist_ok=True)
    for set_name, score, variant, page in page_folders(args.data):
        run = args.run / set_name / score / variant / page.name
        if not (run / "layout.json").exists():
            continue
        if args.only and not any(o in str(run) for o in args.only):
            continue
        with Image.open(page / "page.png") as im:
            base = im.convert("RGB")
        boxes = json.loads((run / "boxes.json").read_text())
        left = draw_layout(base, formats.load(run / "layout.json"), boxes)
        right = draw_layout(base, formats.load(page / "layout.json"))
        both = Image.new("RGB", (left.width * 2 + 20, left.height), "white")
        both.paste(left, (0, 0))
        both.paste(right, (left.width + 20, 0))
        k = args.max_side / max(both.size)
        if k < 1:
            both = both.resize((round(both.width * k), round(both.height * k)), Image.LANCZOS)
        name = f"{args.tag}{set_name}_{score}_{variant}_{page.name}.png"
        both.save(args.out / name)
        print(args.out / name, flush=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="step", required=True)
    r = sub.add_parser("render")
    r.add_argument("--out", required=True, type=Path)
    r.add_argument("--only", nargs="*")
    d = sub.add_parser("read")
    d.add_argument("--models", required=True, type=Path)
    d.add_argument("--data", required=True, type=Path)
    d.add_argument("--out", required=True, type=Path)
    d.add_argument("--threads", type=int, default=8)
    d.add_argument("--only", nargs="*", help="pages whose path holds one of these")
    m = sub.add_parser("measure")
    m.add_argument("--data", required=True, type=Path)
    m.add_argument("--run", required=True, type=Path)
    g = sub.add_parser("aligned")
    g.add_argument("--data", required=True, type=Path)
    o = sub.add_parser("overlay")
    o.add_argument("--data", required=True, type=Path)
    o.add_argument("--run", required=True, type=Path)
    o.add_argument("--out", required=True, type=Path)
    o.add_argument("--only", nargs="*")
    o.add_argument("--tag", default="")
    o.add_argument("--max-side", type=int, default=3000)
    args = ap.parse_args(argv)
    {"render": render, "read": read, "measure": measure, "overlay": overlay, "aligned": aligned}[
        args.step
    ](args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
