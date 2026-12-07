"""Paired CPU study on the layout review's frozen predictions and validation roster."""

import copy
import json
import multiprocessing as mp
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import real_to_musicxml as real
from lxml import etree
from PIL import Image

from scorista import formats
from scorista.eval import compare_musicxml
from scorista.pipeline.edit import reassemble, rescore
from scorista.pipeline.read import has_music

DATA = Path(os.environ["SCORISTA_DATA"])
RUN = DATA / "tmp/night/l2-layout/319828-after"
OUT = DATA / "tmp/night/orch-parts"
LOG = Path(os.environ["SCORISTA_LOGS"]) / "night/orch-parts"
MODE, PANEL = sys.argv[1:3]
ROOTS = {
    "quartet": "rendered/m1-quartets-v2",
    "song": "tmp/v3/splits-eval/songs-baseline",
    "orchestra": "tmp/v3/gen-orch/reader-all-01",
}


def cohort():
    report = subprocess.check_output(
        ["git", "show", "1e59dff5:scripts/pipeline_check/reader_v3_before.md"], text=True
    )
    rows = []
    for kind, sid, variant, size in re.findall(
        r"\| (quartet|song|orchestra) \| `([\w.]+)` \| `(s\d+)` \| (\d+) \|", report
    ):
        root = DATA / ROOTS[kind]
        if sid.startswith("Brahms") and kind == "orchestra":
            sub = "orchestra-fourth" if sid.endswith("_4") else "orchestra-clefs-checked"
            root = DATA / "tmp/v3/splits-eval" / sub
        rows.append((kind, sid, root / sid / variant, int(size)))
    assert len(rows) == 45 and sum(r[3] for r in rows) == 966
    return rows


def labels(image, layout):
    from scorista.infer.part_names import LabelReader, transcribe

    global reader
    if "reader" not in globals():
        reader = LabelReader(DATA / "tmp/night/side-names/latin-v5")
    return transcribe(image, layout, reader)


def cache_page(job):
    kind, sid, folder, n = job
    key = Path(kind) / sid
    if kind != "real":
        key /= f"{n:04d}"
    src, dest = RUN / key, OUT / "pages" / key
    dest.mkdir(parents=True, exist_ok=True)
    if MODE == "labels" and (dest / "skip").exists():
        return
    if (src / "error.txt").exists():
        (dest / "skip").write_text((src / "error.txt").read_text())
        return
    layout = formats.load(src / "layout.json")
    if not has_music(layout):
        (dest / "skip").write_text("no music")
        return
    if MODE == "cache":
        symbols = formats.load(src / "symbols.json")
        try:
            ev, _ = reassemble(layout, symbols, None, set())
        except Exception as exc:
            (dest / "skip").write_text(str(exc))
            return
        formats.dump(ev, dest / "events.json")
    if kind == "real":
        guard = real.manifest()
        image = real.realguard.read_real(
            guard[folder].full, guard, lambda p: Image.open(p).convert("L")
        )
    else:
        with Image.open(folder / "pages" / f"{n:04d}" / "page.png") as im:
            image = im.convert("L")
    name = "text-after.json" if MODE == "labels" else "text.json"
    formats.dump(labels(image, layout), dest / name)


def predicted(key, use_names):
    dest = OUT / "pages" / key
    if (dest / "skip").exists():
        return None
    load = formats.load
    return (
        load(RUN / key / "layout.json"),
        load(dest / "events.json"),
        load(dest / ("text.json" if MODE == "before" else "text-after.json"))
        if use_names
        else None,
        load(RUN / key / "symbols.json"),
    )


def staves(layout):
    return [s for sy in layout["systems"] for s in sy["staves"]]


def oracle(layout, truth):
    """Match physical staves once across the page, preserving predicted system membership."""
    rows = staves(truth)
    used = set()
    for st in staves(layout):
        y = st["lines"][2][0][1]
        near = min(rows, key=lambda s: abs(s["lines"][2][0][1] - y))
        if abs(near["lines"][2][0][1] - y) > near["staff_space"] or near["id"] in used:
            raise ValueError("ambiguous or distant oracle row")
        used.add(near["id"])
        st["part"] = near["part"]


def measure(doc, source, dest, tag):
    xml = rescore(doc)[1] if doc else "<score-partwise/>"
    (dest / (tag + ".musicxml")).write_text(xml)
    report = compare_musicxml(source, xml)
    return {k: report[k] for k in ("notes", "bars", "differences")}


def source_file(kind, sid, folder):
    if kind == "orchestra" and sid.startswith("Brahms"):
        [source] = (DATA / "openscore/Orchestra/data/Brahms,_Johannes").glob("*/*/" + sid + ".mxl")
        return source
    return folder.parent / (sid + ".mxl")


def one(row):
    kind, sid, folder, size = row
    if kind == "real":
        guarded = real.manifest()
        source = real.realguard.read_real(
            guarded[folder].xml, guarded, lambda p: Path(p).read_bytes()
        )
        pred = [predicted(Path(kind) / sid, MODE != "original")]
    else:
        source = source_file(kind, sid, folder)
        pred = (
            []
            if MODE == "known"
            else [
                predicted(Path(kind) / sid / f"{n:04d}", MODE not in ("corners", "original"))
                for n in range(1, size + 1)
            ]
        )
    dest = OUT / MODE / kind / sid
    dest.mkdir(parents=True, exist_ok=True)

    def score(doc, tag):
        return measure([p for p in doc if p is not None], source, dest, tag)

    if MODE == "corners":
        truth = []
        for n in range(1, size + 1):
            here = folder / "pages" / f"{n:04d}"
            truth.append(
                (
                    formats.load(here / "layout.json"),
                    formats.load(here / "events.json"),
                    None,
                    formats.load(here / "symbols.json"),
                )
            )
        result = {"pred_guess": score(pred, "pred_guess"), "true_ids": score(truth, "true_ids")}
        for p, t in zip(pred, truth, strict=True):
            if p is not None:
                oracle(p[0], t[0])
            for s in staves(t[0]):
                s["part"] = None
        result.update(pred_ids=score(pred, "pred_ids"), true_guess=score(truth, "true_guess"))
    elif MODE == "known":
        truth = []
        for n in range(1, size + 1):
            here = folder / "pages" / f"{n:04d}"
            text = formats.load(here / "text.json")
            text["blocks"] = [b for b in text["blocks"] if b["role"] == "instrument_name"]
            truth.append(
                (
                    formats.load(here / "layout.json"),
                    formats.load(here / "events.json"),
                    text,
                    formats.load(here / "symbols.json"),
                )
            )
        result = score(truth, "known")
    else:
        result = score(pred, MODE)
    (LOG / f"{MODE}-{sid}.json").write_text(json.dumps(result))
    print(MODE, sid, flush=True)


def fixed_systems(row):
    """Repeat the crossed corners keeping each page arm's original system and bar decisions."""
    from scorista.export import musicxml
    from scorista.stitch import parts
    from scorista.stitch.build import Page, _Builder

    kind, sid, folder, size = row
    pred, truth, truth_rows = [], [], {}
    for n in range(1, size + 1):
        here = folder / "pages" / f"{n:04d}"
        layout = formats.load(here / "layout.json")
        p = predicted(Path(kind) / sid / f"{n:04d}", False)
        if p:
            marked = copy.deepcopy(p[0])
            oracle(marked, layout)
            truth_rows.update({(len(pred), s["id"]): s["part"] for s in staves(marked)})
            pred.append(Page(len(pred), *p))
        for st in staves(layout):
            st["part"] = None
        truth.append(
            (layout, formats.load(here / "events.json"), None, formats.load(here / "symbols.json"))
        )
    src = source_file(kind, sid, folder)
    out = {}

    class Fixed(_Builder):
        def _document_systems(self):
            super()._document_systems()
            self.parts.clear()
            self.template_pairs.clear()
            self.template_clefs.clear()
            for page, sy in self.systems:
                for st in sy["staves"]:
                    st["part"] = truth_rows[page.k, st["id"]]

    xml = musicxml(Fixed(pred, "document").run())
    out["pred_ids"] = compare_musicxml(src, xml)["notes"]
    with patch.object(
        parts, "join_split", lambda systems, *args: [(s, [s["id"]]) for s in systems]
    ):
        out["true_guess"] = compare_musicxml(src, rescore(truth)[1])["notes"]
    (LOG / f"fixed-{sid}.json").write_text(json.dumps(out))


def attribution(row):
    """Counterfactual on true pages: replace only transpose with the source interval.
    An octave-change-only transpose is counted separately from a keyed interval."""
    kind, sid, folder, _ = row
    source = source_file(kind, sid, folder)
    with ZipFile(source) as z:
        [member] = [
            n
            for n in z.namelist()
            if n.endswith((".xml", ".musicxml")) and not n.startswith("META-INF/")
        ]
        ref = etree.fromstring(z.read(member))
    xml = etree.parse(OUT / "corners" / kind / sid / "true_ids.musicxml").getroot()
    before = compare_musicxml(source, etree.tostring(xml))
    # These validation parts have a constant instrument interval. Refuse an alignment
    # or a change that would need a measure-by-measure counterfactual.
    parts = {}
    for sp, a, b in zip(
        ref.findall("part-list/score-part"), ref.findall("part"), xml.findall("part"), strict=True
    ):
        assert len(a.findall("measure")) == len(b.findall("measure"))
        tr = a.findall("measure/attributes/transpose")
        values = {
            (
                int(t.findtext("diatonic", "0")),
                int(t.findtext("chromatic", "0")),
                int(t.findtext("octave-change", "0")),
            )
            for t in tr
        }
        assert len(values) <= 1
        if tr:
            b.find("measure/attributes").append(copy.deepcopy(tr[0]))
        parts[a.get("id")] = dict(
            name=sp.findtext("part-name").strip(), interval=list(values)[0] if values else None
        )
    after = compare_musicxml(source, etree.tostring(xml))

    def misses(rep):
        assert rep["notes"]["expected"] == rep["notes"]["got"]
        counts = Counter(
            m["part_id"]
            for m in rep["mismatches"]
            if m["kind"]
            in ("pitch", "octave", "alter", "missing note", "grace", "duration", "onset")
            and m["expected"]
            and not m["expected"].startswith("rest")
        )
        assert sum(counts.values()) == rep["notes"]["expected"] - rep["notes"]["found"]
        return counts

    pre, post = misses(before), misses(after)
    for pid, part in parts.items():
        delta = pre[pid] - post[pid]
        interval = part["interval"]
        part["lost"] = pre[pid]
        part["octave"] = delta if interval and interval[2] and not interval[1] else 0
        part["transpose"] = delta - part["octave"]
        part["remaining"] = post[pid]
        part["metadata"] = dict(
            Counter(
                m["kind"]
                for m in before["mismatches"]
                if m["part_id"] == pid and m["kind"] in ("key", "clef", "transpose")
            )
        )
    (LOG / f"attribution-{sid}.json").write_text(json.dumps(parts))


def guard_changes(row):
    """Compare serialized part-measures, including everything the notes metric ignores."""
    kind, sid, folder, _ = row
    if kind == "orchestra":
        return
    versions = {
        v: (OUT / v / kind / sid / (v + ".musicxml")).read_bytes()
        for v in ("original", "before", "after")
    }
    result = {}
    for baseline in ("original", "before"):

        def measures(data):
            xml = etree.fromstring(data)
            return {
                (p.get("id"), i + 1): etree.tostring(b, method="c14n")
                for p in xml.findall("part")
                for i, b in enumerate(p.findall("measure"))
            }

        a, b = measures(versions[baseline]), measures(versions["after"])
        changed = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
        entry = {"changes": changed}
        if changed:
            if kind == "real":
                guarded = real.manifest()
                source = real.realguard.read_real(
                    guarded[folder].xml, guarded, lambda p: Path(p).read_bytes()
                )
            else:
                source = source_file(kind, sid, folder)
            reps = [compare_musicxml(source, versions[v]) for v in (baseline, "after")]
            entry["parts"] = [
                len(etree.fromstring(versions[v]).findall("part")) for v in (baseline, "after")
            ]
            bad = [
                {(m["part_id"], m["bar"] + 1) for m in r["mismatches"] if m["bar"] is not None}
                for r in reps
            ]
            entry["new_differences"] = sorted(bad[1] - bad[0])
            entry["resolved_differences"] = sorted(bad[0] - bad[1])
        result[baseline] = entry
    (LOG / f"guard-{sid}.json").write_text(json.dumps(result))


def folds(row):
    from scorista.stitch import parts
    from scorista.stitch.build import Page, _Builder

    kind, sid, folder, size = row
    docs, target = [], {}
    for n in range(1, size + 1):
        p = predicted(Path(kind) / sid / f"{n:04d}", True)
        if p is None:
            continue
        page = Page(len(docs), *p)
        doc = copy.deepcopy(p[0])
        oracle(doc, formats.load(folder / "pages" / f"{n:04d}" / "layout.json"))
        for st in staves(doc):
            target[page.k, st["id"]] = st["part"]
        docs.append(page)
    results = []
    for weight in (4, 6, 8):
        for margin in (0, 1, 2):
            parts.GROUP_WEIGHT, parts.CLOSE_MARGIN = weight, margin
            builder = _Builder(docs, "grid")
            builder._document_systems()
            builder._number_bars()
            # Run the normal system reader, including the clef in force after each bar.
            for page, system in builder.systems:
                builder._read_system(page, system)
            hit = sum(target[k] == pid for k, pid in builder.staff_part.items())
            small = {
                (p.k, st["id"])
                for p, sy in builder.systems
                if len(sy["staves"]) < len(builder.parts)
                for st in sy["staves"]
            }
            weak = sum(builder.staff_part[k] == target[k] for k in small)
            ambiguous = {flag["bar"] for flag in builder.flags if flag["kind"] == "parts"}
            errors = [
                (
                    p.k + 1,
                    sy["id"],
                    st["id"],
                    target[p.k, st["id"]],
                    builder.staff_part[p.k, st["id"]],
                    builder.cell_bar[p.k, p.idx.staff_cells[st["id"]][0]][0] in ambiguous,
                )
                for p, sy in builder.systems
                for st in sy["staves"]
                if target[p.k, st["id"]] != builder.staff_part[p.k, st["id"]]
            ]
            results.append(
                dict(
                    group=weight,
                    margin=margin,
                    correct=hit,
                    total=len(target),
                    reduced_correct=weak,
                    reduced_total=len(small),
                    errors=errors,
                )
            )
    (LOG / f"folds-{sid}.json").write_text(json.dumps(results))


def cross_validate(rows):
    # Both folds contain both composers and condensed systems. Score each row once.
    four = {"Beethoven_Op.21_1", "Beethoven_Op.21_3", "Brahms_Op.98_1", "Brahms_Op.98_2"}
    data = {sid: json.loads((LOG / f"folds-{sid}.json").read_text()) for _, sid, _, _ in rows}
    assert four <= data.keys() and len(data) == 7
    fits = []
    for fit in (four, data.keys() - four):
        totals = Counter()
        for sid in fit:
            for r in data[sid]:
                totals[r["group"], r["margin"]] += r["correct"]
        # Prefer the smallest bracket weight and one point (weak key evidence) on ties.
        chosen = max(totals, key=lambda w: (totals[w], -w[0], -abs(w[1] - 1), -w[1]))
        held = [
            r for sid in data.keys() - fit for r in data[sid] if (r["group"], r["margin"]) == chosen
        ]
        fits.append(
            dict(
                tuned=sorted(fit),
                tested=sorted(data.keys() - fit),
                weights=chosen,
                correct=sum(r["correct"] for r in held),
                total=sum(r["total"] for r in held),
                reduced_correct=sum(r["reduced_correct"] for r in held),
                reduced_total=sum(r["reduced_total"] for r in held),
            )
        )
    (LOG / "cross-validation.json").write_text(json.dumps(fits))


def main():
    rows = cohort()
    guarded = real.manifest()
    scans = [("real", real.name_of(p), key, 1) for key, p in guarded.items()]
    assert len(scans) == 70
    if MODE in ("cache", "labels"):
        jobs = [(k, s, f, n) for k, s, f, size in rows + scans for n in range(1, size + 1)]
        with mp.Pool(8) as pool:
            for i, _ in enumerate(pool.imap_unordered(cache_page, jobs), 1):
                if i % 100 == 0:
                    print(i, flush=True)
        return
    if MODE in ("corners", "attribution", "folds", "fixed", "known"):
        rows = [r for r in rows if r[0] == "orchestra"]
    if MODE == "original":
        rows = [r for r in rows if r[0] != "orchestra"]
    if len(sys.argv) > 3:
        rows = [r for r in rows if r[1] == sys.argv[3]]
    with mp.Pool(4) as pool:
        pool.map(
            {
                "attribution": attribution,
                "folds": folds,
                "fixed": fixed_systems,
                "guards": guard_changes,
            }.get(MODE, one),
            scans if PANEL == "real" else rows,
            chunksize=1,
        )

    if MODE == "folds" and len(sys.argv) == 3:
        cross_validate(rows)


if __name__ == "__main__":
    main()
