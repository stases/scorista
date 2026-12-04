"""Label-extraction feasibility spike: Verovio -> SVG -> pixel boxes + staff positions.

    python run_spike.py --out OUT_DIR SCORE [SCORE ...]

For every score x font x page it
  1. renders SVG with Verovio and rasterises it (resvg) at 300 dpi A4 width,
  2. extracts geometric boxes for every symbol (svglabels.py),
  3. computes notehead staff positions geometrically and from pitch + clef
     (staffpos.py) and records every disagreement,
  4. checks a sample of boxes against the isolated rasterised ink (pixelcheck.py),
  5. writes overlays, measure crops, per-page label JSON and a summary.
"""

from __future__ import annotations

import argparse
import collections
import json
import random
import statistics
import sys
import time
from pathlib import Path

import verovio

import overlay
import pixelcheck
import staffpos
import svglabels

FONTS = ["Leipzig", "Bravura", "Leland"]
TARGET_WIDTH_PX = 2480           # A4 at 300 dpi
VRV_OPTIONS = {
    "pageWidth": 2100, "pageHeight": 2970, "scale": 100,
    "svgBoundingBoxes": True, "footer": "none", "breaks": "auto",
}


def make_toolkit(font, extra=None):
    tk = verovio.toolkit()
    tk.setOptions({**VRV_OPTIONS, "font": font, **(extra or {})})
    return tk


def load(tk, path):
    data = Path(path).read_text(encoding="utf-8", errors="replace")
    if not tk.loadData(data):
        raise RuntimeError(f"Verovio could not load {path}: {tk.getLog()}")
    return tk


def note_positions(page, sym, staff_n_of):
    """Compare geometric and symbolic positions for every notehead on a page."""
    by_measure_n = {}
    for si in page.staves.values():
        by_measure_n[(si.measure, staff_n_of.get(si.id))] = si
    rows = []
    for lab in page.labels:
        if lab.cls != "notehead":
            continue
        s = sym.get(lab.note_id, {})
        enc = page.staves.get(lab.staff)
        if enc is None or len(enc.line_ys) != 5:
            continue
        geo_enc, raw_enc = staffpos.geometric_position(lab.box, enc.line_ys)
        drawn = enc
        if s.get("cross"):
            drawn = by_measure_n.get((lab.measure, s["staff_n"]), enc)
        geo, raw = staffpos.geometric_position(lab.box, drawn.line_ys)
        rows.append({"id": lab.note_id, "geo": geo, "raw": raw, "geo_encoded_staff": geo_enc,
                     "sym": s.get("position"), "pitch": f"{s.get('pname')}{s.get('oct')}",
                     "clef": s.get("clef"), "cross": s.get("cross", False), "grace": s.get("grace", False),
                     "oct_ges": s.get("oct_ges"), "glyph": lab.glyph, "measure": lab.measure})
    return rows


def music21_pitch_check(path, mei_text):
    """Secondary check of Verovio's import: compare (measure, step, octave) multisets with music21."""
    try:
        import music21
    except ImportError:
        return None
    from lxml import etree
    try:
        sc = music21.converter.parse(str(path))
    except Exception as e:  # noqa: BLE001
        return {"error": repr(e)}
    a = collections.Counter()
    for n in sc.recurse().notes:
        m = n.getContextByClass("Measure")
        for p in (n.pitches if n.isChord else [n.pitch]):
            if n.duration.isGrace:
                continue
            a[(str(m.number) if m else "?", p.step.lower(), p.octave)] += 1
    b = collections.Counter()
    root = etree.fromstring(mei_text.encode())
    M = staffpos.MEI
    for meas in root.iter(f"{M}measure"):
        for nt in meas.iter(f"{M}note"):
            if nt.get("grace") or nt.get("pname") is None:
                continue
            b[(meas.get("n"), nt.get("pname"), int(nt.get("oct")))] += 1
    inter = sum((a & b).values())
    return {"music21_notes": sum(a.values()), "verovio_notes": sum(b.values()), "matched": inter,
            "only_music21": sorted((a - b).elements())[:10], "only_verovio": sorted((b - a).elements())[:10]}


def run(scores, out, fonts, max_pages, pixel_per_class, seed, vrv_extra=None):
    out.mkdir(parents=True, exist_ok=True)
    for sub in ("overlays", "labels", "crops"):
        (out / sub).mkdir(exist_ok=True)
    rng = random.Random(seed)
    summary = {"scores": {}, "pixel": collections.defaultdict(list), "vrv_vs_geo": collections.defaultdict(list),
               "positions": [], "timing": [], "crop_spill": collections.Counter(),
               "unlabelled": collections.Counter(), "primitives_labelled": 0}
    for score in scores:
        score = Path(score)
        for font in fonts:
            tk = make_toolkit(font, vrv_extra)
            t0 = time.perf_counter()
            load(tk, score)
            t_load = time.perf_counter() - t0
            mei = tk.getMEI()
            sym = staffpos.symbolic_positions(mei)
            staff_n_of = staffpos.staff_ids_by_n(mei)
            n_pages = tk.getPageCount()
            key = f"{score.stem}/{font}"
            info = summary["scores"][key] = {"pages": n_pages, "load_s": round(t_load, 3), "labels": collections.Counter()}
            if font == fonts[0]:
                info["music21"] = music21_pitch_check(score, mei) if score.suffix in (".xml", ".krn", ".musicxml") else None
            for pno in range(1, min(n_pages, max_pages) + 1):
                t0 = time.perf_counter()
                svg = tk.renderToSVG(pno)
                t_svg = time.perf_counter() - t0
                zoom = TARGET_WIDTH_PX / float(svg.split('width="', 1)[1].split("px", 1)[0])
                t0 = time.perf_counter()
                page = svglabels.parse_page(svg, zoom)
                t_parse = time.perf_counter() - t0
                t0 = time.perf_counter()
                img = pixelcheck.rasterise(page.svg(), zoom)
                t_png = time.perf_counter() - t0
                summary["timing"].append({"page": f"{key}/p{pno}", "svg_s": t_svg, "png_s": t_png, "parse_s": t_parse,
                                          "labels": len(page.labels)})
                info["labels"].update(lab.cls for lab in page.labels)
                summary["unlabelled"].update(f"{key}: {c}/{t}" for c, t, _ in page.unlabelled)
                summary["primitives_labelled"] += sum(len(lab.elems) for lab in page.labels)

                rows = note_positions(page, sym, staff_n_of)
                for r in rows:
                    r["page"] = f"{key}/p{pno}"
                summary["positions"].extend(rows)

                for lab in page.labels:
                    if lab.vrv_box is not None and not lab.text_only:
                        summary["vrv_vs_geo"][lab.cls].append(
                            (pixelcheck.edge_errors(lab.box, lab.vrv_box), pixelcheck.iou(lab.box, lab.vrv_box)))

                # pixel check on a per-class sample from the first page
                if pno == 1:
                    by_cls = collections.defaultdict(list)
                    for lab in page.labels:
                        if lab.elems:
                            by_cls[lab.cls].append(lab)
                    for cls, labs in by_cls.items():
                        for lab in rng.sample(labs, min(pixel_per_class, len(labs))):
                            meas = pixelcheck.ink_box(page, lab, zoom)
                            if meas is None:
                                summary["pixel"][cls].append({"id": lab.id, "page": key, "missing": True})
                                continue
                            summary["pixel"][cls].append({
                                "id": lab.id, "page": key, "text_only": lab.text_only,
                                "err": [round(e, 2) for e in pixelcheck.edge_errors(lab.box, meas)],
                                "iou": round(pixelcheck.iou(lab.box, meas), 4),
                                "vrv_err": [round(e, 2) for e in pixelcheck.edge_errors(lab.vrv_box, meas)] if lab.vrv_box else None})

                pos_map = {f"{r['id']}-head": {"geo": r["geo"], "sym": r["sym"]} for r in rows}
                stem = f"{score.stem}_{font}_p{pno}"
                img.save(out / "overlays" / f"{stem}_page.png")
                overlay.draw_page(img, page, pos_map).save(out / "overlays" / f"{stem}_overlay.png")
                write_labels(out / "labels" / f"{stem}.json", page, rows)
                if pno == 1:
                    spill = measure_crops(img, page, pos_map, out / "crops" / f"{stem}_measures.png")
                    summary["crop_spill"].update(spill)
    return summary


def write_labels(path, page, rows):
    pos = {r["id"]: r for r in rows}
    labs = []
    for lab in page.labels:
        d = lab.as_dict()
        if lab.cls == "notehead" and lab.note_id in pos:
            d["staff_position"] = pos[lab.note_id]["geo"]
            d["staff_position_symbolic"] = pos[lab.note_id]["sym"]
        labs.append(d)
    path.write_text(json.dumps({
        "width": page.width, "height": page.height, "labels": labs,
        "staves": {k: {"measure": v.measure, "system": v.system, "line_ys": [round(y, 2) for y in v.line_ys],
                       "box": [round(x, 2) for x in v.line_box]} for k, v in page.staves.items()},
        "measures": {k: {kk: ([round(x, 2) for x in vv] if kk in ("box", "ink") and vv else vv) for kk, vv in v.items()}
                     for k, v in page.measures.items()},
        "systems": [{k: ([round(x, 2) for x in v] if k != "id" and v else v) for k, v in s.items()} for s in page.systems],
    }, indent=1))


def measure_crops(img, page, pos_map, path, n=8):
    """Cut the first n measures out with their own symbols; count symbols spilling outside the crop."""
    from PIL import Image
    spill = collections.Counter()
    crops = []
    space = overlay._space(page)
    for mid, m in page.measures.items():
        if m["box"] is None:
            continue
        b = m["box"]
        crop = (int(b[0]), int(b[1] - 4 * space), int(b[2]) + 1, int(b[3] + 4 * space) + 1)
        mine = [lab for lab in page.labels if lab.measure == mid]
        for lab in mine:
            if lab.box[0] < crop[0] - 1 or lab.box[2] > crop[2] + 1:
                spill[lab.cls + " (x)"] += 1
            elif lab.box[1] < crop[1] or lab.box[3] > crop[3]:
                spill[lab.cls + " (y)"] += 1
        if len(crops) < n:
            sub = img.crop(crop)
            fake = svglabels.Page(page.width, page.height, mine, page.staves, {}, [], None)
            crops.append(overlay.draw_page(sub, fake, pos_map, offset=crop[:2], structure=False))
    if crops:
        w = sum(c.width for c in crops) + 10 * (len(crops) - 1)
        h = max(c.height for c in crops)
        sheet = Image.new("RGB", (w, h), "white")
        x = 0
        for c in crops:
            sheet.paste(c, (x, 0))
            x += c.width + 10
        sheet.save(path)
    return spill


def report(summary, out):
    lines = []
    P = lines.append
    P("== Scores ==")
    for k, v in summary["scores"].items():
        P(f"{k}: pages={v['pages']} load={v['load_s']}s labels={dict(v['labels'])}")
        if v.get("music21"):
            P(f"   music21 pitch check: {v['music21']}")
    rows = summary["positions"]
    P("\n== Staff positions (geometric vs pitch+clef) ==")
    comparable = [r for r in rows if r["sym"] is not None]
    agree = [r for r in comparable if r["sym"] == r["geo"]]
    P(f"noteheads={len(rows)} comparable={len(comparable)} agree={len(agree)} "
      f"rate={len(agree) / max(1, len(comparable)):.5f}")
    naive = [r for r in comparable if r["sym"] == r["geo_encoded_staff"]]
    P(f"  if cross-staff notes are measured against their encoded staff: agree={len(naive)}")
    raws = [abs(r["raw"] - r["geo"]) for r in rows]
    P(f"  |raw - rounded| geometric residual (half-spaces): max={max(raws):.4f} mean={statistics.mean(raws):.4f}")
    P(f"  cross-staff noteheads={sum(r['cross'] for r in rows)} grace={sum(r['grace'] for r in rows)} "
      f"under-8va (oct.ges set)={sum(1 for r in rows if r['oct_ges'])}")
    hist = collections.Counter(r["geo"] for r in rows)
    P(f"  position histogram: {dict(sorted(hist.items()))}")
    P("  disagreements:")
    for r in comparable:
        if r["sym"] != r["geo"]:
            P(f"    {r['page']} {r['id']} pitch={r['pitch']} clef={r['clef']} geo={r['geo']} sym={r['sym']} "
              f"cross={r['cross']} grace={r['grace']} oct.ges={r['oct_ges']}")
    none = [r for r in rows if r["sym"] is None]
    P(f"  noteheads without symbolic position: {len(none)} e.g. {[ (r['page'], r['id'], r['pitch'], r['clef']) for r in none[:5]]}")

    P("\n== Pixel check: geometric box minus isolated-ink box (px, edges x0,y0,x1,y1) ==")
    for cls, items in sorted(summary["pixel"].items()):
        ok = [i for i in items if not i.get("missing")]
        miss = len(items) - len(ok)
        if not ok:
            P(f"{cls:22s} n=0 missing={miss}")
            continue
        errs = [abs(e) for i in ok for e in i["err"]]
        within1 = sum(all(abs(e) <= 1.0 for e in i["err"]) for i in ok) / len(ok)
        vr = [abs(e) for i in ok if i["vrv_err"] for e in i["vrv_err"]]
        P(f"{cls:22s} n={len(ok):4d} missing={miss} mean|err|={statistics.mean(errs):.2f} max|err|={max(errs):.2f} "
          f"all-edges<=1px={within1:.3f} meanIoU={statistics.mean(i['iou'] for i in ok):.3f}"
          + (f" | verovio bbox mean|err|={statistics.mean(vr):.2f} max={max(vr):.2f}" if vr else "")
          + (" (text: box itself comes from an isolated render, so this is not an independent check)" if any(i["text_only"] for i in ok) else ""))
    P("\n== Verovio svgBoundingBoxes vs geometric box (px) ==")
    for cls, items in sorted(summary["vrv_vs_geo"].items()):
        errs = [abs(e) for err, _ in items for e in err]
        P(f"{cls:22s} n={len(items):5d} mean|diff|={statistics.mean(errs):.2f} max|diff|={max(errs):.2f} "
          f"meanIoU={statistics.mean(i for _, i in items):.3f}")
    P("\n== Drawn primitives owned by no label (should be empty) ==")
    P(f"labelled primitives={summary['primitives_labelled']} unlabelled={sum(summary['unlabelled'].values())}")
    for k, v in sorted(summary["unlabelled"].items()):
        P(f"  {k}: {v}")
    P("\n== Measure crops: labels of a measure that extend outside its crop ==")
    P(str(dict(summary["crop_spill"])))
    t = summary["timing"]
    P("\n== Timing per page (s) ==")
    for f in ("svg_s", "png_s", "parse_s"):
        v = [x[f] for x in t]
        P(f"{f}: mean={statistics.mean(v):.4f} median={statistics.median(v):.4f} max={max(v):.4f}")
    text = "\n".join(lines)
    (out / "report.txt").write_text(text)
    print(text)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scores", nargs="+")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--fonts", default=",".join(FONTS))
    ap.add_argument("--max-pages", type=int, default=3)
    ap.add_argument("--pixel-per-class", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--vrv", type=json.loads, default={}, help='extra Verovio options as JSON, e.g. \'{"scale": 60}\'')
    a = ap.parse_args()
    summary = run(a.scores, a.out, a.fonts.split(","), a.max_pages, a.pixel_per_class, a.seed, a.vrv)
    (a.out / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    report(summary, a.out)


if __name__ == "__main__":
    sys.exit(main())
