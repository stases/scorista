"""How far two ways of running the models agree on a page: layout boxes and reader marks.

    python -m scorista.infer.compare --models DIR --image PAGE.png [--image ...] \
        [--provider coreml] [--threads N]

compares ONNX Runtime's CPU provider with another provider (CoreML on a Mac) on the same
models folder, page by page: the layout model's boxes, then the reader's detections on the
staves of the reference's layout (so that both read the same strips). First it runs each model
once with ONNX Runtime's profiler on the other provider and prints which provider ran how many
of the graph's kernels for how long: a provider that takes no part fails the check, since the
session would otherwise run on the CPU and agree trivially. It prints one JSON line per page
and exits with status 1 when the two differ by more than rounding (`AGREE`).
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

AGREE = {"box": 0.5, "score": 0.01}  # page px, score: what counts as rounding (docs/app/models.md)


def iou(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def match(ref: list[dict], got: list[dict], iou_min: float = 0.5) -> dict:
    """Detections ({cls, box, score}) of two runs paired by class and box (best IoU first, at
    least `iou_min`): counts, the unpaired of each side, and the largest box-coordinate and
    score differences over the pairs."""
    by_cls: dict[str, list[int]] = {}
    for j, b in enumerate(got):
        by_cls.setdefault(b["cls"], []).append(j)
    pairs = sorted(
        (
            (iou(a["box"], got[j]["box"]), i, j)
            for i, a in enumerate(ref)
            for j in by_cls.get(a["cls"], ())
        ),
        reverse=True,
    )
    used_a, used_b, box, score = set(), set(), 0.0, 0.0
    for v, i, j in pairs:
        if v < iou_min:
            break
        if i in used_a or j in used_b:
            continue
        used_a.add(i)
        used_b.add(j)
        a, b = ref[i], got[j]
        box = max(box, *(abs(p - q) for p, q in zip(a["box"], b["box"], strict=True)))
        score = max(score, abs(a["score"] - b["score"]))
    return {
        "ref": len(ref),
        "got": len(got),
        "paired": len(used_a),
        "only_ref": [ref[i]["cls"] for i in range(len(ref)) if i not in used_a],
        "only_got": [got[j]["cls"] for j in range(len(got)) if j not in used_b],
        "box": round(box, 4),
        "score": round(score, 4),
    }


def agrees(m: dict) -> bool:
    return (
        not m["only_ref"]
        and not m["only_got"]
        and m["box"] <= AGREE["box"]
        and m["score"] <= AGREE["score"]
    )


def compare_page(ref, other, image: Image.Image) -> dict:
    """Layout boxes of both, and reader detections of both on the staves of `ref`'s layout."""
    from scorista.pipeline.layout import build_layout, producer
    from scorista.pipeline.read import detect_staves
    from scorista.pipeline.staves import ink_mask

    gray = image.convert("L")
    boxes_ref, space = ref.detect_layout(gray)
    boxes_got, _ = other.detect_layout(gray)
    layout = build_layout(ink_mask(np.asarray(gray)), boxes_ref, "page", producer("ref"), space)
    staves = [st["id"] for s in layout["systems"] for st in s["staves"]]
    marks_ref = detect_staves(gray, layout, staves, ref)
    marks_got = detect_staves(gray, layout, staves, other)
    return {"layout": match(boxes_ref, boxes_got), "marks": match(marks_ref, marks_got)}


def node_share(events: list[dict]) -> dict:
    """Per provider, the kernels run and their time in µs, from ONNX Runtime's profile."""
    out: dict = {}
    for e in events:
        provider = (e.get("args") or {}).get("provider")
        if e.get("cat") == "Node" and e.get("name", "").endswith("_kernel_time") and provider:
            d = out.setdefault(provider, {"kernels": 0, "us": 0})
            d["kernels"] += 1
            d["us"] += int(e.get("dur", 0))
    return out


def provider_ran(share: dict, provider: str) -> bool:
    """Whether `provider` ran any kernel for any time."""
    d = share.get(provider)
    return bool(d and d["kernels"] and d["us"])


def provider_shares(folder: Path, provider: str, threads: int | None) -> dict:
    """{model: node_share} of one profiled run of each model on `provider` (zero input)."""
    from scorista import infer

    manifest = infer.read_manifest(folder)
    shapes = {"layout": (1, 3, 640, 640), "reader": (1, 3, 416, 1280)}
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        for kind in ("layout", "reader"):
            path = infer.model_file(folder, manifest[kind]["file"])
            sess = infer.session(path, threads, provider, profile=str(Path(tmp) / kind))
            sess.run(None, {"images": np.zeros(shapes[kind], np.float32)})
            out[kind] = node_share(json.loads(Path(sess.end_profiling()).read_text()))
    return out


def main(argv=None) -> int:
    from scorista import infer

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--models", required=True, type=Path)
    ap.add_argument("--image", required=True, type=Path, action="append")
    ap.add_argument("--provider", default="coreml", choices=sorted(infer.PROVIDERS))
    ap.add_argument("--threads", type=int, default=None)
    args = ap.parse_args(argv)
    ok = True
    if args.provider != "cpu":
        shares = provider_shares(args.models, args.provider, args.threads)
        wanted = infer.PROVIDERS[args.provider]
        ran = all(provider_ran(s, wanted) for s in shares.values())
        ok &= ran
        print(json.dumps({"provider": wanted, "ran": ran, "kernels": shares}), flush=True)
    ref = infer.load(args.models, args.threads, "cpu")
    other = infer.load(args.models, args.threads, args.provider)
    for path in args.image:
        with Image.open(path) as im:
            result = compare_page(ref, other, im)
        same = all(agrees(m) for m in result.values())
        ok &= same
        print(json.dumps({"image": path.name, "agree": same, **result}), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
