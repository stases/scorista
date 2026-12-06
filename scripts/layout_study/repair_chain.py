"""Read the pinned 966 clean pages and the 70 guarded real pages, with one CPU model per worker."""

import argparse
import json
import multiprocessing as mp
import os
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image

from scorista import formats, infer
from scorista.eval import compare_musicxml
from scorista.pipeline.edit import reassemble, rescore
from scorista.pipeline.read import has_music, read_page

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline_check"))
import real_to_musicxml as real  # noqa: E402

ROOT = Path(os.environ["SCORISTA_DATA"])
CORPORA = {
    "quartet": ("rendered/m1-quartets-v2", "StringQuartets/scores", "quartets"),
    "song": ("tmp/v3/splits-eval/songs-baseline", "Lieder/scores", "songs"),
    "orchestra": ("tmp/v3/gen-orch/reader-all-01", "Orchestra/data", "orchestra"),
}


def cohort(report):
    rows = []
    for kind, sid, variant, size in re.findall(
        r"\| (quartet|song|orchestra) \| `([\w.]+)` \| `(s\d+)` \| (\d+) \|", report
    ):
        folder, source_dir, table = CORPORA[kind]
        if sid.startswith("Brahms"):
            sub = "orchestra-fourth" if sid.endswith("_4") else "orchestra-clefs-checked"
            folder = "tmp/v3/splits-eval/" + sub
        matches = subprocess.check_output(
            ["git", "grep", "-h", "-F", sid + "\t", "1e59dff5", "--", f"splits/{table}.tsv"],
            text=True,
        ).splitlines()
        [(score_id, split, _, source, _note)] = [
            r.split("\t") for r in matches if r.startswith(sid + "\t")
        ]
        if score_id != sid or split != "render_validation":
            raise ValueError(f"{sid} outside validation cohort")
        rows.append(
            (
                kind,
                sid,
                ROOT / folder / sid / variant,
                int(size),
                ROOT / "openscore" / source_dir / source / (sid + ".mxl"),
            )
        )
    if len(rows) != 45 or sum(r[3] for r in rows) != 966:
        raise ValueError("published cohort changed")
    return rows


def init():
    global models
    models = infer.load(ROOT / "models/layout-v1-reader-v2-a-e033", threads=1, provider="cpu")


def page(job):
    kind, folder, name, number, dest = job
    if kind == "real":
        pages = real.manifest()
        p = pages[folder]
        gray = real.realguard.read_real(p.full, pages, lambda f: Image.open(f).convert("L"))
        pid = f"real/{name}"
    else:
        with Image.open(folder / "pages" / f"{number:04d}" / "page.png") as im:
            gray = im.convert("L")
        pid = f"{name}/{number:04d}"
    dest.mkdir(parents=True, exist_ok=True)
    try:
        files = read_page(gray, models, pid, number)
        for fname in ("layout.json", "symbols.json"):
            formats.dump(files[fname], dest / fname)
    except Exception as exc:
        if kind == "real":
            raise
        (dest / "error.txt").write_text(f"{type(exc).__name__}: {exc}")
    return name


def score(job):
    out, row = job
    kind, name, _, size, source = row
    doc, errors = [], {}
    for number in range(1, size + 1):
        p = out / kind / name / f"{number:04d}"
        if (p / "error.txt").is_file():
            errors[number] = (p / "error.txt").read_text()
            continue
        layout = formats.load(p / "layout.json")
        symbols = formats.load(p / "symbols.json")
        if not has_music(layout):
            errors[number] = "no music"
            continue
        try:
            events, _ = reassemble(layout, symbols, None, set())
            doc.append((layout, events, None, symbols))
        except Exception as exc:
            errors[number] = str(exc)
    xml = "<score-partwise/>"
    if doc:
        try:
            _, xml = rescore(doc)
        except Exception as exc:
            errors["export"] = str(exc)
    rep = compare_musicxml(source, xml)
    return dict(
        kind=kind, score=name, pages=size, failures=errors, notes=rep["notes"], bars=rep["bars"]
    )


def main(out):
    rows = cohort((out / "scripts/pipeline_check/reader_v3_before.md").read_text())
    pages = real.manifest()
    if len(pages) != 70 or not all(p.xml for p in pages.values()):
        raise ValueError("guarded cohort changed")
    jobs = [
        ("real", key, real.name_of(p), p.page, out / "real" / real.name_of(p))
        for key, p in pages.items()
    ]
    for kind, name, folder, size, source in rows:
        if not source.is_file() or not (folder / "pages" / f"{size:04d}" / "page.png").is_file():
            raise ValueError(f"missing published render or source for {name}: {source}, {folder}")
        jobs.extend(
            (kind, folder, name, n, out / kind / name / f"{n:04d}") for n in range(1, size + 1)
        )
    with mp.Pool(12, initializer=init) as pool:
        for i, _ in enumerate(pool.imap_unordered(page, jobs), 1):
            if i % 25 == 0:
                print(i, "/", len(jobs), flush=True)
    with mp.Pool(8) as pool:
        results = list(pool.imap(score, [(out, r) for r in rows]))
    (out / "scores.json").write_text(json.dumps(results))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    main(parser.parse_args().out)
