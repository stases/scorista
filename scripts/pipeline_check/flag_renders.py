"""Read the damaged first page of one variant of each rendered validation quartet."""

import argparse
import os
from pathlib import Path
from statistics import median

from lxml import etree
from PIL import Image

from scorista import formats
from scorista.damage import sample_recipe
from scorista.damage.fast import apply_fast
from scorista.eval.musicxml_events import read_mxl
from scorista.eval.round_trip import score_variants
from scorista.pipeline.read import load_models, read_page


def run(models, out):
    root = Path(os.environ["SCORISTA_DATA"]) / "rendered" / "m1-quartets-v2"
    variants, _ = score_variants(root, "render_validation", None)
    first = {}
    for variant in variants:
        first.setdefault(variant.parent.name, variant)
    for k, (sid, variant) in enumerate(sorted(first.items())):
        dest = out / sid
        if (dest / "expected.musicxml").is_file():
            continue
        page = variant / "pages" / "0001"
        truth = formats.load(page / "layout.json")
        indices = sorted({c["bar"]["index"] for c in truth["cells"]})
        if indices != list(range(len(indices))) or any(
            c["bar"]["count"] != 1 for c in truth["cells"]
        ):
            raise ValueError(f"{sid}: first page must cover complete consecutive bars from zero")
        space = median(s["staff_space"] for sys in truth["systems"] for s in sys["staves"])
        preset = ("engraved_inked_full", "engraved_inked_low")[k % 2]
        with Image.open(page / "page.png") as clean:
            recipe = sample_recipe(preset, clean.size, space, k)
            damaged = apply_fast(clean, recipe, k)
        files = read_page(damaged, models, sid, 1)
        dest.mkdir(parents=True, exist_ok=True)
        for name, obj in files.items():
            formats.dump(obj, dest / name)
        source = read_mxl(variant.parent / f"{sid}.mxl")
        for part in source.iter("part"):
            measures = part.findall("measure")
            if len(measures) < len(indices):
                raise ValueError(f"{sid}: source has too few bars")
            for measure in measures[len(indices) :]:
                part.remove(measure)
        (dest / "expected.musicxml").write_bytes(etree.tostring(source))
        print(sid, variant.name, preset, k, len(indices), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(load_models(args.models), args.out)
