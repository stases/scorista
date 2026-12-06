"""Audit rejected reader candidates on the guarded validation scans, outside the chain."""

import argparse
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

from PIL import Image

from scorista import formats
from scorista.formats.schema import family
from scorista.pipeline.marks import decode
from scorista.pipeline.read import load_models, to_reader_staff
from scorista.reader import predict

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scan_look"))
import realguard  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    pages = realguard.manifest(Path(os.environ["SCORISTA_DATA"]))
    models = load_models(args.models)
    with args.out.open("w") as file:
        for _, p in sorted(pages.items()):
            if p.xml is None:
                continue
            name = f"{p.work}_p{p.page:03d}"
            layout = formats.load(args.run / name / "layout.json")
            idx = formats.LayoutIndex(layout)
            staves = [st for s in layout["systems"] for st in s["staves"]]
            image = realguard.read_real(p.full, pages, lambda f: Image.open(f).convert("L"))
            dets = predict.read_page(
                image,
                [to_reader_staff(st) for st in staves],
                models.detect_windows,
                models.reader_classes,
                score_min=0.02,
            )
            kept = defaultdict(list)
            candidates = defaultdict(dict)
            for d in sorted(dets, key=lambda d: -d["score"]):
                fam = family(decode(d["cls"])[0])
                if fam not in {"notehead", "accidental", "rest", "flag", "beam", "dot"}:
                    continue
                boxes = kept[(d["staff"], fam)]
                box = d["box"]
                if d["score"] >= predict.SCORE_MIN:
                    boxes.append(box)
                    continue
                if any(predict.iou(box, b) >= 0.4 for b in boxes):
                    continue
                cid = idx.cell_at(staves[d["staff"]]["id"], (box[0] + box[2]) / 2)
                if cid is not None:
                    candidates[cid].setdefault("candidate_" + fam, d["score"])
            file.write(json.dumps({"page": name, "signals": candidates}) + "\n")
            file.flush()
            print(name, flush=True)


if __name__ == "__main__":
    main()
