"""Measure printed instrument labels on clean renders and the guarded quartet scans."""

import argparse
import base64
import io
import json
import os
import re
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from scorista import infer
from scorista.infer.part_names import LabelReader, accept, name_crop
from scorista.pipeline.layout import iou
from scorista.pipeline.read import read_page
from scorista.stitch.instruments import instrument

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scan_look"))
import realguard  # noqa: E402

DATA = Path(os.environ["SCORISTA_DATA"])
SCRATCH = DATA / "tmp/night/side-names"
REAL = DATA / "derived/sa_models/real70-final/e033-best"
# Preselected full-pipeline validation rosters. No mixed split table is read.
SONGS = """lc29589143 lc30321236 lc30890405 lc5062136 lc5062141 lc5101299 lc5133353
lc6012947 lc6177442 lc6178990 lc6247913 lc6322601 lc6378373 lc6601006 lc6609847
lc6610193 lc6611741 lc6645039 lc6650388 lc8708253""".split()


def read(path):
    return json.loads(path.read_text())


def renders():
    root = DATA / "rendered/m1-quartets-v2"
    scores = set()
    for line in (root / "manifest.jsonl").read_text().splitlines():
        r = json.loads(line)
        if r.get("split") == "render_validation" and r["done"] and r["score"] not in scores:
            scores.add(r["score"])
            yield "quartet", r["score"], root / r["score"] / r["variant"] / "pages"
    root = DATA / "tmp/v3/splits-eval"
    for score in SONGS:
        yield from (("song", score, p) for p in (root / "songs-baseline" / score).glob("s*/pages"))
    for i, folder in enumerate(
        (
            "orchestra-clefs-checked",
            "orchestra-clefs-checked",
            "orchestra-clefs",
            "orchestra-fourth",
        ),
        1,
    ):
        score = f"Brahms_Op.98_{i}"
        yield from (("orchestra", score, p) for p in (root / folder / score).glob("s*/pages"))
    yield "orchestra", "beethoven21_1", DATA / "tmp/orch/rendered/a4/beethoven21_1/clean/pages"


def names(layout):
    return [t for t in layout["text_blocks"] if t["role"] == "instrument_name"]


def rows(layout):
    return [st for sy in layout["systems"] for st in sy["staves"]]


def centre(st):
    return st["lines"][2][0][1]


def match(truth, pred):
    """Match one-to-one by descending box IoU, without using the transcription or owner."""
    pairs = sorted((iou(t["box"], p["box"]), t["id"], p["id"]) for t in truth for p in pred)
    used, matches = set(), {}
    for overlap, tid, pid in reversed(pairs):
        if overlap >= 0.5 and tid not in used and pid not in matches:
            matches[pid] = tid
            used.add(tid)
    return matches


def store_page(out, image, layout, reference=None, strings=None):
    out.mkdir(parents=True, exist_ok=False)
    pred, staves = names(layout), {s["id"]: s for s in rows(layout)}
    truth = names(reference) if reference else []
    matched = match(truth, pred)
    targets = {t["id"]: t for t in truth}
    actual = rows(reference) if reference else []
    # The generator can assign separate part ids to each staff of a piano. Allow a
    # two-staff brace only when one printed name serves the pair.
    groups = []
    for sy in (reference or {}).get("systems", []):
        for g in sy["groups"]:
            if g["kind"] == "brace" and len(g["staves"]) == 2:
                owners = {t["owner"] for t in truth} & set(g["staves"])
                if len(owners) == 1:
                    groups.append(set(g["staves"]))
    obs = []
    for t in pred:
        tid = matched.get(t["id"])
        target = targets.get(tid)
        st = staves.get(t["owner"])
        nearest = min(actual, key=lambda a: abs(centre(a) - centre(st))) if actual and st else None
        same = group = False
        if target and nearest and abs(centre(nearest) - centre(st)) <= nearest["staff_space"]:
            same = target["owner"] == nearest["id"]
            group = any({target["owner"], nearest["id"]} <= g for g in groups)
        crop = name_crop(image, t["box"])
        if crop is not None:
            crop.save(out / (t["id"] + ".png"))
        obs.append(dict(block=t, target=tid, staff=same, part=same or group))
    (out / "metrics.json").write_text(
        json.dumps(dict(truth=strings or {}, predicted=obs, systems=layout["systems"]))
    )


def collect(out):
    models = infer.load(DATA / "models/layout-v1-reader-v2-a-e033", threads=6)
    # Layout is the normal page reader's, including second pass and tiles. Skip symbol inference.
    models.read = lambda gray, staves: []
    for kind, score, folder in renders():
        for page in sorted(folder.glob("[0-9][0-9][0-9][0-9]"))[:2]:
            if not (page / "text.json").exists():
                continue
            with Image.open(page / "page.png") as im:
                gray = im.convert("L")
            truth = read(page / "layout.json")
            strings = {
                b["block"]: b["string"]
                for b in read(page / "text.json")["blocks"]
                if b["role"] == "instrument_name"
            }
            layout = read_page(gray, models, page.name)["layout.json"]
            store_page(out / kind / score / page.name, gray, layout, truth, strings)
            print(kind, score, page.name, flush=True)


def collect_real(out):
    manifest = realguard.manifest(DATA)
    for (work, number), entry in sorted(manifest.items()):
        image = realguard.read_real(entry.full, manifest, lambda p: Image.open(p).convert("L"))
        layout = read(REAL / f"{work}_p{number:03}" / "layout.json")
        store_page(out / "real" / work / f"{number:04}", image, layout)


def sheet(work, start):
    """View the left margin across the full height of every scan, independently of text boxes."""
    manifest = realguard.manifest(DATA)
    items = [p for (w, n), p in sorted(manifest.items()) if w == work and start <= n < start + 10]
    img = Image.new("L", (len(items) * 135, 1010), 255)
    for i, p in enumerate(items):
        low = realguard.read_real(p.low, manifest, lambda f: Image.open(f).convert("L"))
        tile = low.crop((0, 0, round(low.width * 0.25), low.height)).resize((135, 980))
        img.paste(tile, (135 * i, 25))
        ImageDraw.Draw(img).text((135 * i + 5, 6), str(p.page), fill=0)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=78)
    print(base64.b64encode(buf.getvalue()).decode())


# Hand-checked against the scan margins and stored detector coordinates. The IDs describe
# this fixed layout run. Each pair is the detected block ID and its true row in system 1.
REAL_TRUTH = {
    "Dvorak_Op51": ("t3", "t6", "t8", "t10"),
    "Haydn_Op76No2": ("t3", "t5", "t7", "t9"),
}
REAL_NAMES = ("Violino I", "Violino II", "Viola", "Violoncello")


def real_truth(m, work, number):
    if number == "0001":
        m["truth"] = dict(zip(REAL_TRUTH[work], REAL_NAMES, strict=True))
        for p in m["predicted"]:
            block = p["block"]["id"]
            if block in m["truth"]:
                p["target"] = block
                n = REAL_TRUTH[work].index(block)
                p["staff"] = p["part"] = p["block"]["owner"] == m["systems"][0]["staves"][n]["id"]


def score(out):
    from name_templates import Templates

    t0 = time.perf_counter()
    reader = LabelReader(SCRATCH / "latin-v5")
    t1 = time.perf_counter()
    templates = Templates()
    print("startup", t1 - t0, time.perf_counter() - t1, len(templates.labels), file=sys.stderr)
    manifest = realguard.manifest(DATA)
    for f in sorted(out.glob("*/*/*/metrics.json")):
        kind, work, number = f.parent.relative_to(out).parts
        if kind == "real" and (work, int(number)) not in manifest:
            raise realguard.SealedAccess("cache entry outside the validation manifest")
        m = read(f)
        owners = {st["id"]: (st, sy) for sy in m["systems"] for st in sy["staves"]}
        if kind == "real":
            real_truth(m, work, number)
        result = []
        for b in m["predicted"]:
            path = f.parent / (b["block"]["id"] + ".png")
            if not path.exists():
                result.append([b["block"]["id"], "", 0, 0, False, "", 0])
                continue
            with Image.open(path) as crop:
                tic = time.perf_counter()
                string, confidence = reader.read(crop)
                accepted = accept(
                    string, confidence, b["block"]["box"], *owners[b["block"]["owner"]], crop
                )
                took = time.perf_counter() - tic
                tic = time.perf_counter()
                template, _ = templates.read(crop)
                result.append(
                    [
                        b["block"]["id"],
                        string,
                        confidence,
                        took,
                        accepted,
                        template,
                        time.perf_counter() - tic,
                    ]
                )
        print(
            json.dumps(
                [
                    str(f.parent.relative_to(out)),
                    m["truth"],
                    [[p["block"], p["target"], p["staff"], p["part"]] for p in m["predicted"]],
                    result,
                ]
            ),
            flush=True,
        )


def crosscheck(out):
    """Reuse the fixed detector boxes, but take every crop anew from its source page."""
    reader = LabelReader(SCRATCH / "latin-v5")
    folders = {(kind, work): folder for kind, work, folder in renders()}
    manifest = realguard.manifest(DATA)
    observations = []
    for f in sorted(out.glob("*/*/*/metrics.json")):
        kind, work, number = f.parent.relative_to(out).parts
        m = read(f)
        if kind == "real":
            entry = manifest[work, int(number)]
            image = realguard.read_real(entry.full, manifest, lambda p: Image.open(p).convert("L"))
            real_truth(m, work, number)
        else:
            with Image.open(folders[kind, work] / number / "page.png") as im:
                image = im.convert("L")
        owners = {st["id"]: (st, sy) for sy in m["systems"] for st in sy["staves"]}
        for pred in m["predicted"]:
            block = pred["block"]
            crop = name_crop(image, block["box"])
            string, conf = reader.read(crop)
            string = " ".join(string.split())
            allowed = accept(string, conf, block["box"], *owners[block["owner"]], crop, (0, 0))
            truth = m["truth"].get(pred["target"])
            correct = bool(truth and pred["part"] and string.casefold() == truth.casefold())
            label = instrument(string)
            row = dict(
                kind=kind,
                page=f"{work}/{number}",
                block=block["id"],
                text=string,
                truth=truth,
                correct=correct,
                eligible=allowed,
                confidence=conf,
                keyed=bool(label and label.key),
            )
            print(json.dumps(row), flush=True)
            observations.append(row)
        matched = {p["target"] for p in m["predicted"]}
        if set(m["truth"]) - matched:
            raise ValueError(f"unmatched reference in fixed detector audit: {f}")

    kinds = {"quartet", "song", "orchestra"}
    for held in ["quartet", "song", "orchestra", None]:
        fit = kinds - {held}
        train = [r for r in observations if r["kind"] in fit and r["eligible"]]
        limits = []
        for keyed in [False, True]:
            rows = [r for r in train if r["keyed"] == keyed]
            # Maximize coverage at zero training errors. Prefer the strictest tie.
            options = []
            for limit in [0.80, 0.85, 0.90, 0.95, 0.97, 0.99, 0.995, 1.0, float("inf")]:
                keep = [r for r in rows if r["confidence"] >= limit]
                if all(r["correct"] for r in keep):
                    options.append((len(keep), limit))
            limits.append(max(options)[1])
        for kind in [held, "real"] if held else sorted(kinds | {"real"}):
            rows = [r for r in observations if r["kind"] == kind]
            keep = [r for r in rows if r["eligible"] and r["confidence"] >= limits[r["keyed"]]]
            print(
                "FOLD",
                sorted(fit),
                limits,
                kind,
                "printed",
                sum(bool(r["truth"]) for r in rows),
                "detected",
                len(rows),
                "accepted",
                len(keep),
                "refused",
                len(rows) - len(keep),
                "wrong",
                sum(not r["correct"] for r in keep),
                flush=True,
            )


def export_real():
    from xml.etree import ElementTree as ET

    from scorista.infer.part_names import transcribe
    from scorista.pipeline.edit import reassemble, rescore

    reader = LabelReader(SCRATCH / "latin-v5")
    manifest = realguard.manifest(DATA)
    for work in sorted({p.work for p in manifest.values()}):
        pages = []
        for (w, n), entry in sorted(manifest.items()):
            if w != work:
                continue
            folder = REAL / f"{w}_p{n:03}"
            layout = read(folder / "layout.json")
            symbols = read(folder / "symbols.json")
            gray = realguard.read_real(entry.full, manifest, lambda p: Image.open(p).convert("L"))
            text = transcribe(gray, layout, reader)
            events, _ = reassemble(layout, symbols, None, set())
            pages.append((layout, events, text, symbols))
        _, xml = rescore(pages)
        root = ET.fromstring(xml)
        print(
            work,
            len(pages),
            [p.text for p in root.findall(".//part-name")],
            len(root.findall(".//transpose")),
            flush=True,
        )


def export_render(selected):
    from xml.etree import ElementTree as ET

    from scorista.pipeline.edit import reassemble, rescore

    models = infer.load(DATA / "models/layout-v1-reader-v2-a-e033", threads=6)
    models.label_reader = LabelReader(SCRATCH / "latin-v5")
    for kind, work, folder in renders():
        first = folder / "0001/page.png"
        if kind != selected or not first.is_file():
            continue
        with Image.open(first) as im:
            files = read_page(im.convert("L"), models, "opening")
        layout, symbols = files["layout.json"], files["symbols.json"]
        events, _ = reassemble(layout, symbols, None, set())
        _, xml = rescore([(layout, events, files["text.json"], symbols)])
        root = ET.fromstring(xml)
        print(
            work,
            [
                (n.text, p.findtext("measure/attributes/staves", "1"))
                for n, p in zip(root.findall(".//part-name"), root.findall("part"), strict=True)
            ],
            [
                (p.get("id"), p.findtext(".//transpose/chromatic"))
                for p in root.findall("part")
                if p.find(".//transpose") is not None
            ],
            flush=True,
        )


def spellings():
    """Targeted positive and negative readings, independently of page layout."""

    reader = LabelReader(SCRATCH / "latin-v5")
    labels = (
        "Violino I",
        "Violino II",
        "Vln. II",
        "Violine 2",
        "Flöte",
        "Flûte",
        "Hautbois",
        "Clarinette en si bémol",
        "Clarinetto in A",
        "Cl. in A",
        "Klarinette in B",
        "B♭ Clarinet 2",
        "A♭ Clarinet 2",
        "E♭ Horn 1",
        "Clarinet in Bb",
        "Horn in F",
        "Piano",
        "Pno.",
        "V.",
        "II",
        "Allegro",
    )
    font = ImageFont.truetype("/usr/share/fonts/dejavu/DejaVuSans.ttf", 44)
    for label in labels:
        x, y, r, b = font.getbbox(label)
        crop = Image.new("L", (r - x + 16, b - y + 16), 255)
        ImageDraw.Draw(crop).text((8 - x, 8 - y), label, fill=0, font=font)
        string, conf = reader.read(crop)
        staff = {"staff_space": 30, "lines": [[(crop.width + 20, crop.height / 2)]] * 5}
        accepted = accept(
            string, conf, (0, 0, crop.width, crop.height), staff, {"groups": []}, crop
        )
        print(label, repr(string), round(conf, 4), accepted)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "mode",
        choices=[
            "render",
            "real",
            "sheet",
            "score",
            "crosscheck",
            "export-real",
            "export-render",
            "spellings",
        ],
    )
    ap.add_argument("arg", nargs="?")
    ap.add_argument("start", type=int, nargs="?")
    args = ap.parse_args()
    if args.mode == "spellings":
        spellings()
    elif args.mode == "export-real":
        export_real()
    elif args.mode == "export-render":
        if args.arg not in ("quartet", "song", "orchestra"):
            ap.error("supply a rendered score kind")
        export_render(args.arg)
    elif args.mode == "sheet":
        sheet(args.arg, args.start)
    else:
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", args.arg or ""):
            ap.error("supply a run name inside the part-name scratch directory")
        {"render": collect, "real": collect_real, "score": score, "crosscheck": crosscheck}[
            args.mode
        ](SCRATCH / args.arg)
