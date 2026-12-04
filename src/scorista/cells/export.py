"""Publish a YOLO dataset from page folders. The input pages are read-only."""

import hashlib
import json
import os
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from scorista import formats
from scorista.formats.schema import SYMBOLS

from .cutter import DEFAULT_PARAMS, _inputs, _render, _samples
from .labels import IGNORE

SPLITS = {"render_train": "train", "render_validation": "val", "real_validation": "val"}


def _classes(vocab):
    rows = sorted(vocab["classes"], key=lambda r: r["id"])
    if not rows or any(type(r["id"]) is not int or r["id"] != i for i, r in enumerate(rows)):
        raise ValueError("vocabulary ids must be consecutive integers from zero")
    classes = []
    ids = {}
    names = set()
    for r in rows:
        name = r["name"]
        source = r.get("cls", name)
        if not name or name in names or source in ids or IGNORE in (name, source):
            raise ValueError(f"duplicate, empty or reserved vocabulary class: {r}")
        names.add(name)
        ids[source] = r["id"]
        classes.append({"kind": "other", "type": None, "position": None, **r})
    return classes, ids


def _write_labels(dest, stem, cut, labels, ids, page):
    lines = []
    for mark in labels["targets"]:
        if mark["cls"] not in ids:
            raise ValueError(f"{page}: no vocabulary id for {mark['cls']}")
        x0, y0, x1, y1 = mark["box"]
        w, h = cut["width"], cut["height"]
        coords = ((x0 + x1) / (2 * w), (y0 + y1) / (2 * h), (x1 - x0) / w, (y1 - y0) / h)
        lines.append(f"{ids[mark['cls']]} " + " ".join(f"{n:.12g}" for n in coords) + "\n")
    (dest / f"{stem}.txt").write_text("".join(lines), encoding="utf-8")


def export_dataset(
    pages, name, vocabulary, params=DEFAULT_PARAMS, *, label_set="classes", data_root=None
):
    """Publish under data_root/derived/name (data_root defaults to SCORISTA_DATA)."""
    for part in (name, label_set):
        if not part or part in (".", "..") or Path(part).name != part:
            raise ValueError("name and label_set must be single directory names")
    derived = Path(data_root if data_root is not None else os.environ["SCORISTA_DATA"]) / "derived"
    final = derived / name
    if os.path.lexists(final):
        raise FileExistsError(final)
    vocab = formats.load(vocabulary)
    classes, ids = _classes(vocab)
    derived.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=f".{name}-", dir=derived) as temp:
        dataset = Path(temp) / name
        dest = dataset / label_set
        for split in ("train", "val"):
            for sub in ("images", "labels", "annotations"):
                (dest / sub / split).mkdir(parents=True)
        seen = set()
        totals = {
            split: Counter(pages=0, images=0, targets=0, ignore=0) for split in ("train", "val")
        }
        kinds = Counter()
        for folder in pages:
            folder = Path(folder)
            page = formats.load(folder / "page.json")
            split = SPLITS.get(page["split"])
            if split is None:
                raise ValueError(f"{page['id']}: cannot export split {page['split']!r}")
            pid = page["id"]
            if pid in seen:
                raise ValueError(f"duplicate page id {pid}")
            seen.add(pid)
            files = _inputs(folder)
            if SYMBOLS not in files or files[SYMBOLS]["vocabulary"] != vocab["vocabulary"]:
                raise ValueError(f"{pid}: missing symbols or mismatched vocabulary")
            totals[split]["pages"] += 1
            prefix = hashlib.sha256(pid.encode()).hexdigest()
            with Image.open(folder / formats.IMAGE_NAME) as image:
                for cut, residual, parent, labels in _samples(files, params):
                    if (
                        parent is None
                        and cut["kind"] == "strip"
                        and params.max_width is not None
                        and cut["width"] > params.max_width
                    ):
                        continue
                    stem = f"{prefix}-{cut['id']}"
                    _render(image, cut).save(dest / "images" / split / f"{stem}.png")
                    _write_labels(dest / "labels" / split, stem, cut, labels, ids, pid)
                    formats.dump(
                        {
                            "page": pid,
                            "cut": {**cut, "image": f"images/{split}/{stem}.png"},
                            "parent": parent,
                            "line_fit": residual,
                            **labels,
                        },
                        dest / "annotations" / split / f"{stem}.json",
                    )
                    totals[split].update(
                        images=1, targets=len(labels["targets"]), ignore=len(labels["ignore"])
                    )
                    kinds[cut["kind"]] += 1
        spec = "path: null\ntrain: images/train\nval: images/val\nnames:\n"
        spec += "".join(f"  {r['id']}: {json.dumps(r['name'])}\n" for r in classes)
        (dest / "data.yaml").write_text(spec, encoding="utf-8")
        formats.dump(
            {**vocab, "classes": classes, "parameters": asdict(params)}, dest / "meta.json"
        )
        formats.dump(
            {"splits": totals, "images_by_kind": dict(sorted(kinds.items()))},
            dataset / "REPORT.json",
        )
        # A concurrent publisher's completed (nonempty) directory cannot be replaced by rename.
        if os.path.lexists(final):
            raise FileExistsError(final)
        dataset.rename(final)
    return final
