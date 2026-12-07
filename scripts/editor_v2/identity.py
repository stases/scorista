"""Compare complete MusicXML documents from the original and editor stitch paths on delta.

Use --baseline-src with the src directory of the unmodified checkout. With no
baseline checkout, compare the two position precedence settings of this checkout.
Only the quartet validation split and the pipeline study's named render roster
supply data paths. No scan or mixed orchestra/song split table is needed.
"""

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from scorista import formats
from scorista.assemble import assemble_page
from scorista.eval.round_trip import score_variants
from scorista.export import musicxml
from scorista.stitch import build_score

ROOT = Path(__file__).resolve().parents[2]


def documents(data):
    for fixture in sorted((ROOT / "tests/data/fixtures").glob("*/pages")):
        yield "fixture", fixture
    for root in sorted((data / "rendered").iterdir()):
        if root.is_dir():
            variants, _ = score_variants(root, "render_validation", None)
            for variant in variants:
                yield "quartet", variant / "pages"
    sys.path.insert(0, str(ROOT / "scripts/pipeline_check"))
    from part_names import renders

    for kind, sid, pages in renders():
        if kind == "quartet" or not pages.is_dir():
            continue
        if sid == "beethoven21_1":
            # The orchestral page study sampled disjoint bars, one page per document.
            for page in sorted(pages.glob("*/layout.json")):
                yield kind, page.parent
        else:
            yield kind, pages
    # Four additional orchestral documents in the pipeline study's validation roster.
    report = subprocess.check_output(
        ["git", "show", "1e59dff5:scripts/pipeline_check/reader_v3_before.md"], cwd=ROOT, text=True
    )
    for sid, variant in re.findall(r"\| orchestra \| `(Beethoven_[\w.]+)` \| `(s\d+)`", report):
        pages = data / "tmp/v3/gen-orch/reader-all-01" / sid / variant / "pages"
        if pages.is_dir():
            yield "orchestra", pages
    # Saved model predictions from the engine study, keyed by validation score.
    variants, _ = score_variants(data / "rendered/m1-quartets-v2", "render_validation", None)
    ids = sorted({v.parent.name for v in variants})
    for sid in ids:
        saved = data / "tmp/night/side-flags/render" / sid
        if (saved / "layout.json").is_file():
            yield "damaged render", saved
    for run in sorted((data / "tmp/night/ed2-engine").glob("*/")):
        for sid in ids:
            saved = run / (sid + ".json")
            if saved.is_file():
                yield "stored render", saved


def baseline(src):
    if src is None:
        return lambda pages: build_score(
            pages, overrides={"notes": {"position_first": False}}
        ), musicxml
    # Import the old stitcher and writer together under a second package name.
    spec = importlib.util.spec_from_file_location("original_scorista", src / "scorista/__init__.py")
    package = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = package
    spec.loader.exec_module(package)
    from original_scorista.export import musicxml as write
    from original_scorista.stitch import build_score as build

    return build, write


def compare(path, src):
    if path.is_file():
        pages = [json.loads(path.read_text())["stages"]]
    else:
        pages = []
        folders = [path] if (path / "layout.json").is_file() else sorted(path.glob("*/"))
        for folder in folders:
            layout = formats.load(folder / "layout.json")
            symbols = formats.load(folder / "symbols.json")
            text = folder / "text.json"
            pages.append(
                (
                    layout,
                    assemble_page(layout, symbols),
                    formats.load(text) if text.exists() else None,
                    symbols,
                )
            )
    if not pages:
        raise ValueError("empty document")
    count = different = 0
    for _, events, _, symbols in pages:
        heads = {m["id"]: m["position"] for m in symbols["marks"]}
        for cell in events["cells"]:
            for event in cell["events"]:
                for note in event["notes"]:
                    if note.get("head"):
                        count += 1
                        different += note["position"] != heads[note["head"]]
    build, write = baseline(src)
    before = write(build(pages)).encode()
    equal = all(
        musicxml(build_score(pages, overrides=option)).encode() == before
        for option in ({"notes": {"position_first": True}}, None, {})
    )
    return len(pages), count, different, equal


def checked(path, src):
    # A worker's baseline modules are private. Transfer ordinary exceptions to the parent.
    try:
        return compare(path, src)
    except Exception as exc:
        raise RuntimeError(f"{type(exc).__name__}: {exc}") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-src", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    jobs = list(documents(Path(os.environ["SCORISTA_DATA"])))
    counts = dict(documents=len(jobs), identical=0, pages=0, heads=0, position_differences=0)
    with ProcessPoolExecutor(args.workers) as pool:
        running = {
            pool.submit(checked, path, args.baseline_src): (kind, path) for kind, path in jobs
        }
        for future in as_completed(running):
            kind, path = running[future]
            try:
                pages, heads, diff, equal = future.result()
                counts["identical"] += equal
                counts["pages"] += pages
                counts["heads"] += heads
                counts["position_differences"] += diff
                print(kind, path, pages, heads, diff, equal, flush=True)
            except Exception as exc:
                print(kind, path, type(exc).__name__, str(exc), flush=True)
    print(json.dumps(counts), flush=True)
    return int(counts["identical"] != len(jobs) or bool(counts["position_differences"]))


if __name__ == "__main__":
    sys.exit(main())
