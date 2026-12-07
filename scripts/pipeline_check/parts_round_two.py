"""Crossed staff-identity experiment, final named export, and canonical part-bar guards."""

import copy
import hashlib
import json
import multiprocessing as mp
import os
import sys
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import hidden_parts as study
from lxml import etree
from PIL import Image

from scorista import formats
from scorista.eval import compare_musicxml
from scorista.export import musicxml
from scorista.pipeline.edit import rescore
from scorista.stitch import parts
from scorista.stitch.build import Page, _Builder

LOG = Path(os.environ["ROUND_LOG"])
BASE = study.OUT / "after"


LABEL_CACHE = Path(os.environ["ROUND_LABELS"]) if "ROUND_LABELS" in os.environ else None


def refresh_label(job):
    kind, sid, folder, n = job
    key = Path(kind) / sid
    if kind != "real":
        key /= f"{n:04d}"
    if (study.OUT / "pages" / key / "skip").exists():
        return
    layout = formats.load(study.RUN / key / "layout.json")
    if kind == "real":
        manifest = study.real.manifest()
        pixels = study.real.realguard.read_real(
            manifest[folder].full, manifest, lambda p: Image.open(p).convert("L")
        )
    else:
        with Image.open(folder / "pages" / f"{n:04d}" / "page.png") as im:
            pixels = im.convert("L")
    dest = LABEL_CACHE / key
    dest.mkdir(parents=True, exist_ok=True)
    formats.dump(study.labels(pixels, layout), dest / "text.json")


def predicted(key):
    p = study.predicted(key, LABEL_CACHE is None)
    if p and LABEL_CACHE:
        return p[0], p[1], formats.load(LABEL_CACHE / key / "text.json"), p[3]
    return p


def read_reference(source):
    with ZipFile(source) as archive:
        [name] = [
            s
            for s in archive.namelist()
            if s.endswith((".xml", ".musicxml")) and not s.startswith("META-INF/")
        ]
        return etree.fromstring(archive.read(name))


def interval(part):
    values = {
        int(t.findtext("chromatic", "0")) + 12 * int(t.findtext("octave-change", "0"))
        for t in part.findall("measure/attributes/transpose")
    }
    assert len(values) <= 1
    return next(iter(values), None)


def sounding_interval(part):
    """Written staff position to sound: source octave clefs may encode the octave directly."""
    clef = chromatic = diatonic = 0
    values = set()
    for m in part.findall("measure"):
        for element in m:
            if element.tag == "attributes":
                c = element.find("clef")
                if c is not None:
                    clef = int(c.findtext("clef-octave-change", "0"))
                t = element.find("transpose")
                if t is not None:
                    octaves = int(t.findtext("octave-change", "0"))
                    chromatic = int(t.findtext("chromatic", "0")) + 12 * octaves
                    diatonic = int(t.findtext("diatonic", "0")) + 7 * octaves
            elif element.tag == "note" and element.find("pitch") is not None:
                values.add((chromatic + 12 * clef, diatonic + 7 * clef))
    return values


def movement(row):
    kind, sid, folder, size = row
    source = study.source_file(kind, sid, folder)
    ref = read_reference(source).findall("part")
    results = {}
    seen = {}

    def record(tag, xml):
        digest = hashlib.sha256(xml.encode()).digest()
        if digest not in seen:
            root = etree.fromstring(xml.encode())
            rep = compare_musicxml(source, xml)
            out = root.findall("part")
            applied = [(i, interval(p)) for i, p in enumerate(out) if interval(p) is not None]
            encoding = [(i, v) for i, v in applied if i >= len(ref) or v != (interval(ref[i]) or 0)]
            wrong = [
                (i, v)
                for i, v in applied
                if i >= len(ref) or sounding_interval(out[i]) != sounding_interval(ref[i])
            ]
            schema_errors = []
            if tag == "final":
                sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "score"))
                from checks import xsd_problems

                schema_errors = xsd_problems(xml)
            seen[digest] = dict(
                notes=rep["notes"],
                applied=applied,
                wrong=wrong,
                transpose_encoding=encoding,
                schema_errors=schema_errors,
                parts=len(out),
            )
        results[tag] = seen[digest]

    pred, named, truth, true_map = [], [], [], {}
    for n in range(1, size + 1):
        here = folder / "pages" / f"{n:04d}"
        layout = formats.load(here / "layout.json")
        p = predicted(Path(kind) / sid / f"{n:04d}")
        if p:
            marked = copy.deepcopy(p[0])
            study.oracle(marked, layout)
            true_map.update({(len(pred), st["id"]): st["part"] for st in study.staves(marked)})
            pred.append((p[0], p[1], None, p[3]))
            named.append(p)
        truth.append(
            (layout, formats.load(here / "events.json"), None, formats.load(here / "symbols.json"))
        )
    builder = _Builder([Page(i, *p) for i, p in enumerate(named)], sid)
    score = builder.run()
    named_xml = musicxml(score)
    record("final", named_xml)
    # Check every physical row receiving a transpose against its own oracle ID,
    # including a row that was accidentally assigned to a different player.
    reference_by_id = {p.get("id"): sounding_interval(p) for p in ref}
    target_parts = dict(
        zip(
            (p["id"] for p in score["parts"]),
            etree.fromstring(named_xml.encode()).findall("part"),
            strict=True,
        )
    )
    applied = {
        pid: sounding_interval(p) for pid, p in target_parts.items() if interval(p) is not None
    }
    moved = [
        (key, applied[builder.score_part[pid]])
        for key, pid in builder.staff_part.items()
        if builder.score_part[pid] in applied
    ]
    results["final"]["transposed_rows"] = len(moved)
    results["final"]["wrong_rows"] = [
        key for key, pitch in moved if pitch != reference_by_id[true_map[key]]
    ]
    if sys.argv[1] == "intervals":
        (LOG / f"rows-{sid}.json").write_text(json.dumps(results["final"]))
        return
    record("pred_guess", rescore(pred)[1])

    class Fixed(_Builder):
        def _document_systems(self):
            super()._document_systems()
            self.parts.clear()
            self.template_pairs.clear()
            self.template_clefs.clear()
            for page, system in self.systems:
                for st in system["staves"]:
                    st["part"] = true_map[page.k, st["id"]]

    record("pred_ids", musicxml(Fixed([Page(i, *p) for i, p in enumerate(pred)], sid).run()))
    record("true_ids", rescore(truth)[1])
    for layout, *_ in truth:
        for st in study.staves(layout):
            st["part"] = None
    with patch.object(
        parts, "join_split", lambda systems, *args: [(s, [s["id"]]) for s in systems]
    ):
        record("true_guess", rescore(truth)[1])
    (LOG / f"{sid}.json").write_text(json.dumps(results))
    print(sid, {k: v["notes"]["found"] for k, v in results.items()}, flush=True)


def bars(xml):
    return {
        (p.get("id"), i): etree.tostring(b, method="c14n")
        for p in etree.fromstring(xml).findall("part")
        for i, b in enumerate(p.findall("measure"))
    }


def guard(row):
    kind, sid, _, size = row
    docs = [
        predicted(Path(kind) / sid if kind == "real" else Path(kind) / sid / f"{n:04d}")
        for n in range(1, size + 1)
    ]
    docs = [p for p in docs if p]
    actual = rescore(docs)[1].encode() if docs else b"<score-partwise/>"
    before = bars((BASE / kind / sid / "after.musicxml").read_bytes())
    after = bars(actual)
    named_changes = sorted(k for k in before.keys() | after if before.get(k) != after.get(k))
    anonymous = [(layout, ev, None, marks) for layout, ev, _, marks in docs]
    xml = rescore(anonymous)[1].encode() if docs else b"<score-partwise/>"
    digests = {
        f"{pid}/{bar}": hashlib.sha256(data).hexdigest() for (pid, bar), data in bars(xml).items()
    }
    reference = Path(os.environ["ROUND_GUARDS"]) / kind / f"{sid}.json"
    if os.environ.get("RECORD_GUARDS"):
        reference.parent.mkdir(parents=True, exist_ok=True)
        reference.write_text(json.dumps(digests))
    baseline = json.loads(reference.read_text())
    unnamed_changes = sorted(
        k for k in baseline.keys() | digests if baseline.get(k) != digests.get(k)
    )
    return kind, sid, len(before), named_changes, len(baseline), unnamed_changes


if __name__ == "__main__":
    cohort = study.cohort()
    scans = [("real", study.real.name_of(p), key, 1) for key, p in study.real.manifest().items()]
    assert len(scans) == 70
    if sys.argv[1] == "refresh":
        with mp.Pool(8) as pool:
            pool.map(
                refresh_label,
                [(k, s, f, n) for k, s, f, size in cohort + scans for n in range(1, size + 1)],
                chunksize=1,
            )
        sys.exit(0)
    with mp.Pool(4) as pool:
        pool.map(movement, [r for r in cohort if r[0] == "orchestra"], chunksize=1)
        if sys.argv[1] == "intervals":
            sys.exit(0)
        guards = pool.map(guard, [r for r in cohort if r[0] != "orchestra"] + scans, chunksize=1)
    (LOG / "guards.json").write_text(json.dumps(guards))
    changed = [sum(len(r[i]) for r in guards) for i in (3, 5)]
    print("changed part-bars", *changed)
    if any(changed):
        raise SystemExit("Guard measures changed; see guards.json")
